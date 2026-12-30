"""Offline checks of the host boundaries. Never import the generated worker."""

from datetime import datetime
import json

import pytest

import delivery
import night
from problems.ihtc_b import certificate as cert
from research_state import atomic_json
from scripts import ihtc_search as search
from value_ledger import plan, ledger


def ready(root):
    atomic_json(root / "tmp/ihtc/audit.json", {"rows": {"m04": 4}})
    atomic_json(root / "runs/ihtc-b/ranking.json", [{"best": 4, "lower_bound": 2}])


def test_value_uses_minutes_with_zero_cpu_allowance(tmp_path):
    ready(tmp_path)
    cfg = night.load_schedule()
    before = night.planned_slots(cfg, "2026-12-30")
    slots, info = plan(cfg, tmp_path)
    assert sum(s["minutes"] for s in slots) == 540
    assert info["unassigned_minutes"] == 0
    assert info["model_allowance"] == 15
    assert info["unassigned_allowance"] == 90
    assert [(s["problem"], s["minutes"]) for s in slots] == [
        ("matrix_multiplication", 54),
        ("ihtc_b", 456),
        ("pglib_opf", 30),
    ]
    cpu = slots[1]
    assert cpu["kind"] == "cpu" and cpu["minutes"] <= 540 * info["maximum_share"]
    assert cpu["retro_budget_usd"] == cpu["slot_budget_usd"] == 0
    cmd = night._research_command(cpu, "2026-12-30", None, tmp_path, 2)
    assert "night" in cmd and "120" in cmd and "--provider" not in cmd
    probes = []

    def sandbox(**opts):
        probes.append(opts.get("image"))
        return {"ok": True}

    checks = night._preflight(cfg, [cpu], lambda **_kw: pytest.fail("model route used"), sandbox)
    assert checks["ok"] and search.IMAGE in probes
    assert night.planned_slots(cfg, "2026-12-30") == before


def test_pause_applies_to_matrix_and_cpu(tmp_path):
    ready(tmp_path)
    for n in range(5):
        for name, kind in [("matrix_multiplication", "research"), ("ihtc_b", "cpu")]:
            atomic_json(
                tmp_path / f"runs/research/2026-12-2{n}/{name}/evidence.json",
                dict(
                    problem=name,
                    kind=kind,
                    status="completed",
                    usage={"charged": int(kind == "research")},
                    solver_seconds=2,
                    finished_at=f"2026-12-2{n}",
                ),
            )
    table = ledger(tmp_path)
    assert table["matrix_multiplication"]["paused"] and table["ihtc_b"]["paused"]
    assert table["ihtc_b"]["recent_run_ids"][0] == "2026-12-24"
    slots, _ = plan(night.load_schedule(), tmp_path)
    assert all(s["problem"] not in ("matrix_multiplication", "ihtc_b") for s in slots)


def test_window_and_checkpoint(tmp_path, monkeypatch):
    assert [search.daytime(datetime(2026, 12, 30, h)) for h in (5, 6, 20, 21)] == [0, 54000, 3600, 0]
    monkeypatch.setattr(search, "RUNS", tmp_path)
    monkeypatch.setattr(search, "instance", lambda t: {})
    monkeypatch.setattr(search, "check", lambda x, s: {"cost": s["cost"]})
    monkeypatch.setattr(search, "daytime", lambda _: 6000)
    start = b'{"cost":13}'
    h = cert.sha(start)
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / (h + ".json")).write_bytes(start)
    row = dict(target="i01", solution_hash=h, downloaded=cert.today(), best=13)
    seeds = []

    def execute(image, t, s, seconds, seed, *args):
        assert image == "image" and t == "i01"
        seeds.append(seed)
        if len(seeds) == 2:
            raise TimeoutError("interrupted")
        return dict(cost=13, solution=s, moves={}, elapsed=seconds, subproblems=1, checks=1)

    monkeypatch.setattr(search, "execute", execute)
    args = (row, tmp_path, 200, 431, "image", False, search.KINDS)
    with pytest.raises(TimeoutError):
        search.one(*args)
    rec = search.one(*args)
    assert rec["elapsed"] == 200 and seeds == [431, 432, 432]
    assert not (tmp_path / "i01/certificate.json").exists()
    with pytest.raises(ValueError, match="configuration"):
        search.one(row, tmp_path, 200, 333, "image", False, search.KINDS)


def test_cpu_slot_records_real_work_without_model(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "RUNS", tmp_path)

    def simulated(row, group, budget, seed, image, calibration, kinds, night):
        assert night and not calibration and budget <= 600
        assert group == tmp_path / "pass-0" and image == "image" and kinds == search.KINDS
        return dict(seed=seed, cost=10, elapsed=55, subproblems=32, initial=10)

    monkeypatch.setattr(search, "one", simulated)
    ticks = iter([0, 0, 0, 55])
    from types import SimpleNamespace

    monkeypatch.setattr(search, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    path = tmp_path / "evidence.json"
    search.run_cpu_slot({"i01": {}}, tmp_path, path, "image", 95, "2026-12-30")
    e = json.loads(path.read_bytes())
    assert night.evidence_work_count(e) == 1
    assert e["usage"] == dict(calls=0, charged=0)
    assert e["solver_seconds"] == 55 and not e["publishable"]


def test_package_requires_fresh_proof_and_exact_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(cert, "RUNS", tmp_path)
    folder = tmp_path / "screen/example"
    sub = folder / "i01"
    atomic_json(sub / "schedule-001.json", {"cost": 9})
    data = (sub / "schedule-001.json").read_bytes()
    src = b'{"cost":10}'
    h = cert.sha(src)
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / (h + ".json")).write_bytes(src)
    start = dict(target="i01", cost=10, solution_hash=h, author="Fixture Author", url=cert.TABLE["i01"]["url"])
    run = dict(
        kind="scored",
        target="i01",
        start_hash=h,
        solver_hash=cert.sha((cert.HERE / "lns.py").read_bytes()),
        file="schedule-001.json",
        file_hash=cert.sha(data),
        seed=4,
        elapsed=5,
        threads=1,
        budget=5,
        initial=10,
        cost=9,
    )
    monkeypatch.setattr(cert, "instance", lambda t: {})
    monkeypatch.setattr(cert, "check", lambda x, s: dict(cost=s["cost"]))
    monkeypatch.setattr(cert, "official", lambda t, s: dict(cost=9, violations=0))
    ref = dict(target="i01", cell=10, cost=10, best=10, downloaded=cert.today())
    monkeypatch.setattr(cert, "listing", lambda: {"i01": ref})
    monkeypatch.setattr(cert, "refresh", lambda row: row)
    with pytest.raises(ValueError):
        cert.certify(start, json.loads(data), dict(run, kind="calibration"))
    atomic_json(sub / "certificate.json", cert.certify(start, json.loads(data), run))
    atomic_json(sub / "checkpoint.json", run)
    out = delivery.hospital_package(folder)
    assert (out / "sol_i01.json").read_bytes() == data
    draft = (out / "DRAFT.txt").read_text(encoding="utf8")
    assert "IHTP-UB - Wes" in draft and "Fixture Author" in draft
    ref["cell"] = 9
    with pytest.raises(ValueError, match="strict"):
        delivery.hospital_package(folder)
    (sub / "schedule-001.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="schedule changed"):
        delivery.hospital_package(folder)


def test_brief_keeps_cpu_certificates_separate_from_confirmations(tmp_path):
    from morning_brief import build_brief
    from value_ledger import attest

    run_id = "2026-12-30-scheduled"
    folder = tmp_path / "runs/research" / run_id
    slot = dict(id="cpu", kind="cpu", problem="ihtc_b", status="completed", stages={"research": {"work_count": 3}})
    atomic_json(
        folder / "night.json", dict(run_id=run_id, status="completed", slots=[slot], started_at="2026-12-30T04:00:00Z")
    )
    atomic_json(
        folder / "ihtc_b/evidence.json",
        dict(
            problem="ihtc_b",
            solver_seconds=300,
            certificates=["m04"],
            status="completed",
            kind="cpu",
            usage=dict(calls=0, charged=0),
        ),
    )
    brief = build_brief(tmp_path)["last_night"]
    assert brief["slots"][0]["certificates"] == ["m04"]
    assert brief["slots"][0]["solver_seconds"] == 300
    assert brief["totals"]["confirmed"] == brief["totals"]["publishable"] == 0
    assert ledger(tmp_path)["ihtc_b"]["level"] is None
    attest(tmp_path, dict(problem="ihtc_b", level=2, proof="Reply: Example accepted"))
    assert ledger(tmp_path)["ihtc_b"]["level"] == 2


def test_night_can_run_cpu_and_validation_during_provider_outage(tmp_path, monkeypatch):
    ready(tmp_path)
    cfg = night.load_schedule()
    cfg["night"]["mode"] = "value"
    cfg["arc"]["enabled"] = False
    run_id = "2026-12-30"
    monkeypatch.setattr(night, "ROOT", tmp_path)
    monkeypatch.setattr(night, "HERE", str(tmp_path))
    monkeypatch.setattr(night, "STATUS", str(tmp_path / "runs/night-status.json"))
    monkeypatch.setattr(night, "LOCK", tmp_path / "runs/night.lock")
    monkeypatch.setattr(night, "paused", lambda _: False)
    jobs = []

    def simulate(cmd, *_):
        if "night" in cmd:
            assert cmd[2].endswith("ihtc_search.py") and "--budget" not in cmd
            assert 450 * 60 <= int(cmd[cmd.index("--seconds") + 1]) <= 459 * 60
            problem = "ihtc_b"
        else:
            assert "--eval-only" in cmd
            problem = cmd[cmd.index("--problem") + 1]
        jobs.append(problem)
        atomic_json(
            tmp_path / "runs/research" / run_id / problem / "evidence.json",
            dict(status="completed", usage=dict(calls=0, charged=0), development=dict(results=[1])),
        )
        return 0, "exited"

    monkeypatch.setattr(night, "_run_bounded", simulate)
    status = night.run_night(
        cfg, run_id, provider_check=lambda **_: {"ok": False}, sandbox_check=lambda **_: {"ok": True}
    )
    assert jobs == ["ihtc_b", "pglib_opf"]
    assert status["slots"][0]["reason"] == "provider_unavailable"
    assert status["slots"][1]["status"] == "completed" and status["budget_used_api_equivalent"] == 0


def test_empty_screen_and_legacy_evidence_cannot_authorize_a_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(cert, "RUNS", tmp_path / "runs/ihtc-b")
    screen = cert.RUNS / "screen/example"
    screen.mkdir(parents=True)
    assert delivery.hospital_package(screen) is None
    with pytest.raises(ValueError, match="scored"):
        delivery.hospital_package(cert.RUNS / "calibrate/example")
    legacy = tmp_path / "runs/research/example/ihtc_b/evidence.json"
    atomic_json(legacy, dict(problem="ihtc_b", confirmed=True, publishable=True, claim_type="benchmark_record"))
    assert delivery.assemble(tmp_path, legacy) is None
    assert delivery.ready(tmp_path) == []


def test_organizer_draft_credits_each_start_once():
    from scripts.publish_draft import recipient_text

    evidence = dict(problem="ihtc_b", day="2026-12-30", starts={"i01": "Example A", "m04": "Example B"})
    summary, message = recipient_text(evidence, [("i01", 9, 10), ("m04", 999, 1000)], [], "recheck", False, False)
    assert "2026-12-30" in summary and "recheck" in summary
    assert message.count("Subject: IHTP-UB - Wes") == 1
    assert message.count("Example A") == message.count("Example B") == 1
    assert "sol_i01.json" in message and "sol_m04.json" in message
    assert "zero violations" in message and "down from 1,000" in message
