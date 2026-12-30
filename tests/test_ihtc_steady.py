import json
import time

import pytest
import delivery
from scripts import ihtc_search as search
from problems.ihtc_b import certificate as cert
from research_state import atomic_json


def setup_row(root, monkeypatch):
    monkeypatch.setattr(search, "RUNS", root)
    monkeypatch.setattr(cert, "RUNS", root)
    monkeypatch.setattr(search, "daytime", lambda now: 8000)
    for module in (cert, search):
        monkeypatch.setattr(module, "instance", lambda t: {})
        monkeypatch.setattr(module, "check", lambda x, s: dict(cost=s["cost"]))
    raw = b'{"cost":100}'
    h = cert.sha(raw)
    (root / "sources").mkdir(parents=True)
    (root / "sources" / (h + ".json")).write_bytes(raw)
    return dict(
        target="i01",
        url=cert.TABLE["i01"]["url"],
        cell=100,
        best=100,
        cost=100,
        solution_hash=h,
        author="Example",
        downloaded=cert.today(),
        lower_bound=80,
    )


def test_first_gain_is_saved_before_continuation_and_final_is_certified(tmp_path, monkeypatch):
    row = setup_row(tmp_path, monkeypatch)
    events = []

    def execute(image, t, s, seconds, seed, stop, *_):
        events.append(("search", s["cost"]))
        value = s["cost"] - 1
        return dict(cost=value, solution={"cost": value}, moves={}, elapsed=seconds, subproblems=1, checks=1)

    def certify(start, s, run):
        events.append(("certify", s["cost"]))
        return dict(run=run, python=s)

    monkeypatch.setattr(search, "execute", execute)
    monkeypatch.setattr(search, "certify", certify)
    monkeypatch.setattr(cert, "listing", lambda: {"i01": row})
    monkeypatch.setattr(cert, "refresh", lambda r: r)
    result = search.one(row, tmp_path, 200, 431, "image", False, search.KINDS)
    assert events == [("search", 100), ("certify", 99), ("search", 99), ("certify", 98)]
    assert result["elapsed"] == 200
    assert json.loads((tmp_path / "i01/first-certificate.json").read_bytes())["python"]["cost"] == 99
    assert json.loads((tmp_path / "i01/certificate.json").read_bytes())["python"]["cost"] == 98


def test_refresh_at_start_and_before_extension_and_fail_closed_offline(tmp_path, monkeypatch):
    row = setup_row(tmp_path, monkeypatch)
    monkeypatch.setattr(cert, "snapshot", lambda: [row])
    audit = []
    assert search.night_starts(audit) == [row]
    atomic_json(tmp_path / "ranking.json", [row])
    monkeypatch.setattr(cert, "snapshot", lambda: (_ for _ in ()).throw(OSError("offline")))
    cached = search.night_starts(audit)
    assert cached[0]["offline"] and audit
    monkeypatch.setattr(cert, "listing", lambda: {"i01": row})
    monkeypatch.setattr(cert, "refresh", lambda r: dict(r, best=92, cell=92))
    assert search.recheck(cached[0], audit)["best"] == 92
    monkeypatch.setattr(cert, "listing", lambda: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(
        search,
        "execute",
        lambda *args: dict(cost=95, solution={"cost": 95}, moves={}, elapsed=60, subproblems=1, checks=1),
    )
    report = search.one(cached[0], tmp_path, 60, 1, "image", False, ["roster"], night=True)
    assert report["cost"] == 95 and report["limitations"]
    assert not (tmp_path / "i01/certificate.json").exists()
    (tmp_path / "sources" / (row["solution_hash"] + ".json")).write_bytes(b"{}")
    with pytest.raises(ValueError):
        search.night_starts([])


def test_certificate_history_does_not_blacklist_a_target(tmp_path, monkeypatch):
    row = setup_row(tmp_path, monkeypatch)
    data = b'{"cost":98}'
    folder = tmp_path / "screen/previous/i01"
    folder.mkdir(parents=True)
    (folder / "schedule-001.json").write_bytes(data)
    proof = dict(
        start=row,
        run=dict(kind="scored", target="i01", file="schedule-001.json", file_hash=cert.sha(data)),
        python=dict(cost=98, violations=0),
        official=dict(cost=98, violations=0),
        solution_hash=cert.sha(json.dumps(json.loads(data), sort_keys=True).encode()),
    )
    atomic_json(folder / "certificate.json", proof)
    assert search.best_start(row)["continuation"]["cost"] == 98
    assert "continuation" not in search.best_start(dict(row, best=97))
    assert search.best_start(dict(row, best=98))["best"] == 98


def test_night_parallelism_cap_and_deadline(tmp_path, monkeypatch):
    assert search.cpu_jobs(0.5, 16) == 6
    assert search.cpu_jobs(0.25, 8) == 2
    assert search.cpu_jobs(0.5, 4) == 2
    with pytest.raises(TimeoutError):
        search.worker_timeout(100, time.time() - 1)
    assert 0 < search.worker_timeout(100, time.time() + 35) < 35
    monkeypatch.setattr(search, "RUNS", tmp_path)
    import threading

    barrier = threading.Barrier(2, timeout=3)

    def job(row, *args, **kwargs):
        assert kwargs["night"] and row["_deadline"] > time.time()
        assert args[-1] == ["roster", "theater"]
        barrier.wait()
        return dict(seed=1, cost=11, elapsed=1, subproblems=1, initial=11)

    monkeypatch.setattr(search, "one", job)
    monkeypatch.setattr(search, "recheck", lambda row, events: row)
    rows = {t: dict(target=t, best=11) for t in ["i01", "i02"]}
    path = tmp_path / "evidence.json"
    search.run_cpu_slot(rows, tmp_path, path, "image", 95, "2026-12-30", jobs=2, max_passes=1)
    assert len(json.loads(path.read_bytes())["development"]["results"]) == 2


def test_ready_separates_stale_corrupt_and_sent_packages(tmp_path, monkeypatch):
    root = tmp_path / "runs/ihtc-b"
    row = setup_row(root, monkeypatch)
    folder = root / "screen/example/i01"
    folder.mkdir(parents=True)
    data = b'{"cost":98}'
    (folder / "schedule-001.json").write_bytes(data)
    run = dict(
        kind="scored",
        target="i01",
        start_hash=row["solution_hash"],
        solver_hash=cert.sha(search.SOURCE.read_bytes()),
        initial=100,
        cost=98,
        seed=3,
        elapsed=5,
        budget=5,
        threads=1,
        file="schedule-001.json",
        file_hash=cert.sha(data),
    )
    monkeypatch.setattr(cert, "official", lambda t, s: dict(cost=s["cost"], violations=0))
    monkeypatch.setattr(cert, "listing", lambda: {"i01": row})
    monkeypatch.setattr(cert, "refresh", lambda r: r)
    atomic_json(folder / "checkpoint.json", run)
    atomic_json(folder / "certificate.json", cert.certify(row, json.loads(data), run))
    out = delivery.hospital_package(folder.parent)
    assert "Subject: IHTP-UB - Wes Sander" in (out / "DRAFT.txt").read_text(encoding="utf8")
    assert delivery.ready(tmp_path)[0]["folder"] == out.relative_to(tmp_path).as_posix()
    row["cell"] = row["best"] = 98
    stale = []
    assert delivery.ready(tmp_path, stale) == [] and "best" in stale[0]["reason"]
    row["cell"] = row["best"] = 100
    atomic_json(
        root / "submissions/i01-sent.json", dict(instance="i01", candidate=98, status="sent_pending_independent_review")
    )
    assert delivery.hospital_package(folder.parent) is None
    stale = []
    assert delivery.ready(tmp_path, stale) == [] and "sent" in stale[0]["reason"]
    (out / "sol_i01.json").write_bytes(b"{}")
    stale = []
    assert delivery.ready(tmp_path, stale) == [] and "hash" in stale[0]["reason"]


def test_daily_uses_best_unsent_cost_with_original_author_and_configured_signature(tmp_path, monkeypatch):
    from scripts import publish_draft

    root = tmp_path / "runs/ihtc-b"
    row = setup_row(root, monkeypatch)
    monkeypatch.setattr(cert, "official", lambda t, s: dict(cost=s["cost"], violations=0))
    monkeypatch.setattr(cert, "listing", lambda: {"i01": row})
    monkeypatch.setattr(cert, "refresh", lambda r: r)
    monkeypatch.setattr(publish_draft, "IHTP_CREDIT", "Test Submitter")
    for group, cost in [("screen/test", 99), ("night/test/pass-0", 96), ("night/test/pass-1", 97)]:
        folder = root / group / "i01"
        folder.mkdir(parents=True)
        data = json.dumps({"cost": cost}).encode()
        (folder / "schedule-001.json").write_bytes(data)
        run = dict(
            kind="scored",
            target="i01",
            start_hash=row["solution_hash"],
            solver_hash=cert.sha(search.SOURCE.read_bytes()),
            initial=100,
            cost=cost,
            seed=4,
            elapsed=10,
            budget=10,
            threads=1,
            file="schedule-001.json",
            file_hash=cert.sha(data),
        )
        atomic_json(folder / "checkpoint.json", run)
        atomic_json(folder / "certificate.json", cert.certify(row, json.loads(data), run))
    atomic_json(root / "submissions/i01-sent.json", dict(instance="i01", candidate=99, status="sent"))
    out = delivery.hospital_package(root / "daily")
    draft = (out / "DRAFT.txt").read_text(encoding="utf8")
    assert "Subject: IHTP-UB - Test Submitter" in draft and "Thanks,\nTest Submitter\n" in draft
    assert "by Example" in draft and "replaces the 99 schedule" in draft and "4 points (4.0000%)" in draft
    assert json.loads((out / "sol_i01.json").read_bytes()) == {"cost": 96}
    assert delivery.ready(tmp_path)[0]["targets"] == ["i01"]
    monkeypatch.setattr(publish_draft, "IHTP_CREDIT", "Updated Name")
    reasons = []
    assert delivery.ready(tmp_path, reasons) == [] and "credit" in reasons[0]["reason"]


def test_cost_neutral_continuation_does_not_earn_progress(tmp_path, monkeypatch):
    row = setup_row(tmp_path, monkeypatch)
    row = search.continuation(row, b'{"cost":98}', "local certificate", certificate_hash="c" * 64)
    monkeypatch.setattr(
        search,
        "execute",
        lambda *args: dict(cost=98, solution={"cost": 98}, moves={}, elapsed=30, subproblems=1, checks=1),
    )
    monkeypatch.setattr(search, "certify", lambda *args: pytest.fail("tie credited again"))
    report = search.one(row, tmp_path, 30, 1, "image", False, ["roster"], night=True)
    assert report["cost"] == report["initial"] == 98
    assert not (tmp_path / "i01/certificate.json").exists()


def test_value_preview_and_launcher_share_the_same_cpu_limit(tmp_path, monkeypatch):
    import night
    import value_ledger

    cfg = night.load_schedule()
    cfg["night"]["cpu_fraction"] = 0.25
    atomic_json(tmp_path / "tmp/ihtc/audit.json", {"rows": {"i01": 5}})
    atomic_json(tmp_path / "runs/ihtc-b/ranking.json", [{"best": 5, "lower_bound": 3}])
    monkeypatch.setattr(search, "cpu_jobs", lambda fraction: int(8 * fraction))
    slots, _ = value_ledger.plan(cfg, tmp_path)
    slot = next(s for s in slots if s["kind"] == "cpu")
    cmd = night._research_command(slot, "2026-12-30", None, tmp_path, 5, deadline=12345)
    assert slot["workers"] == 2 and cmd[cmd.index("--jobs") + 1] == "2"
    assert cmd[cmd.index("--cpu-fraction") + 1] == "0.25"
    assert cmd[cmd.index("--deadline-epoch") + 1] == "12345"


def test_pending_continuation_needs_live_comparison_and_unchanged_parent(tmp_path, monkeypatch):
    root = tmp_path / "runs/ihtc-b"
    row = setup_row(root, monkeypatch)
    parent = b'{"cost":97}'
    start = search.continuation(row, parent, "operator continuation")
    monkeypatch.setattr(
        search,
        "execute",
        lambda *args: dict(cost=97, solution={"cost": 97}, moves={}, elapsed=30, subproblems=1, checks=1),
    )
    monkeypatch.setattr(cert, "official", lambda t, s: dict(cost=s["cost"], violations=0))
    monkeypatch.setattr(cert, "listing", lambda: (_ for _ in ()).throw(OSError("offline")))
    folder = root / "night/example/pass-0"
    search.one(dict(start, offline=True), folder, 30, 77, "image", False, ["roster"], night=True)
    assert (folder / "i01/pending.json").exists()
    assert not (folder / "i01/certificate.json").exists()
    assert delivery.hospital_package(root / "daily") is None
    monkeypatch.setattr(cert, "listing", lambda: {"i01": row})
    monkeypatch.setattr(cert, "refresh", lambda r: r)
    out = delivery.hospital_package(root / "daily")
    assert (out / "sol_i01.json").read_bytes() == parent
    assert (folder / "i01/certificate.json").is_file()
    (root / "sources" / (cert.sha(parent) + ".json")).write_bytes(b'{"cost":96}')
    reasons = []
    assert delivery.hospital_package(root / "daily", reasons) is None
    assert "continuation changed" in reasons[0]
