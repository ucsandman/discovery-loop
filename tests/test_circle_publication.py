import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import morning_brief
import publish
from problems.circle_packing import problem
from problems.circle_packing import records
from scripts import loop_report


def summary(n, value, path=None):
    return {
        "problem": "circle_packing",
        "target": f"n={n}",
        "best": {"metric": "sum_of_radii", "value": value, "higher_is_better": True},
        "best_known": {"value": value - 0.001, "source": "old run"},
        "verifications": {"exact": True, "independent": True, "breaker": "survived"},
        "result_file": str(path) if path else None,
    }


@pytest.mark.parametrize(
    "n,value,baseline",
    [
        (101, 5.259928816266, 5.291939042347),
        (103, 5.317769166253, 5.346473029193),
        (104, 5.343082925714, 5.374249672894),
        (105, 5.369902862707, 5.401448182925),
        (112, 5.548767199690, 5.579854618222),
    ],
)
def test_retired_packings_cannot_alert(n, value, baseline, tmp_path, monkeypatch):
    monkeypatch.setattr(loop_report, "_write_latest_pointer", lambda *_: None)
    result = loop_report.write_all(str(tmp_path), summary(n, value))
    report = result["report"]
    assert report["publish"]["recommended"] is False
    assert report["record_break"]["broke"] is False
    assert report["publish"]["status"] == "retired"
    assert report["publish"]["reason"] == "below Packomania baseline"
    assert json.loads(Path(records.PATH).read_text())[str(n)] >= baseline
    assert not (tmp_path / "publish").exists()


@pytest.fixture
def packing(tmp_path, monkeypatch):
    monkeypatch.setattr(records, "REQUIRED", {1})
    path = tmp_path / "records.json"
    monkeypatch.setattr(records, "PATH", str(path))
    checked = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps({"_meta": {"source": records.URL, "checked_at": checked}, "1": 0.39}))
    result = tmp_path / "packing.json"
    result.write_text('{"n": 1, "circles": [[0.5, 0.5, 0.4]]}')
    return summary(1, 0.4, result)


def test_alert_requires_fresh_verified_win(packing, caplog):
    assert loop_report.build_report(packing)["publish"]["recommended"] is True
    path = Path(records.PATH)
    table = json.loads(path.read_text())
    table["1"] = 0.4
    path.write_text(json.dumps(table))
    assert not loop_report.build_report(packing)["publish"]["recommended"]
    table["1"] = 0.39
    table["_meta"]["checked_at"] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    path.write_text(json.dumps(table))
    report = loop_report.build_report(packing)
    assert not report["publish"]["recommended"] and not report["record_break"]["broke"]
    assert "stale" in caplog.text.lower() and "Packomania" in caplog.text


def test_alert_rechecks_exact_coordinates_and_verification_flags(packing):
    packing["verifications"]["exact"] = False
    assert not loop_report.build_report(packing)["publish"]["recommended"]
    packing["verifications"]["exact"] = True
    # Rounds to a feasible tangent circle in binary64, outside the square in decimal.
    Path(packing["result_file"]).write_text('{"n":1,"circles":[[0.3999999999999999999,0.5,0.4]]}')
    assert not loop_report.build_report(packing)["publish"]["recommended"]


def test_snapshot_expires_after_seven_days(packing):
    path = Path(records.PATH)
    table = json.loads(path.read_text())
    checked = datetime.fromisoformat(table["_meta"]["checked_at"])
    assert records.current(now=checked + timedelta(days=7)) == {"1": 0.39}
    assert not records.current(now=checked + timedelta(days=7, microseconds=1))
    assert not records.current(now=checked - timedelta(seconds=1))
    for meta in (
        {},
        {"source": records.URL, "checked_at": "invalid"},
        {"source": "other", "checked_at": checked.isoformat()},
    ):
        path.write_text(json.dumps({"1": 0.39, "_meta": meta}))
        assert not records.current()


def test_stored_approvals_and_incumbents_expire_together(tmp_path, packing):
    table = tmp_path / "problems/circle_packing/records.json"
    table.parent.mkdir(parents=True)
    result = Path(packing["result_file"]).read_bytes()
    run = tmp_path / "runs/research/night/circle_packing"
    run.mkdir(parents=True)
    artifact = run / "solution.json"
    artifact.write_bytes(result)
    name = artifact.relative_to(tmp_path).as_posix()
    evidence = {
        "problem": "circle_packing",
        "claim_type": "benchmark_record",
        "confirmed": True,
        "publishable": True,
        "artifacts": {name: hashlib.sha256(result).hexdigest()},
        "artifact_targets": {name: "1"},
    }
    evidence_path = run / "evidence.json"
    evidence_path.write_text(json.dumps(evidence))
    best = tmp_path / "best"
    (best / "pck").mkdir(parents=True)
    (best / "pck/csqv1.json").write_bytes(result)
    (best / "scores.json").write_text('{"1":{"value":0.4,"record":0.1}}')
    for days, eligible in [(0, True), (8, False)]:
        checked = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        snapshot = json.dumps({"_meta": {"source": records.URL, "checked_at": checked}, "1": 0.39})
        table.write_text(snapshot)
        Path(records.PATH).write_text(snapshot)
        from prize_report import _evidence_summary
        from scripts.research_ledger import run_rows

        assert morning_brief.publishable_now(tmp_path, evidence_path, evidence) is eligible
        assert _evidence_summary(tmp_path, "circle_packing")["publishable"] == int(eligible)
        assert run_rows(tmp_path)[0]["publishable"] is eligible
        if not eligible:
            from delivery import assemble

            assert assemble(tmp_path, evidence_path) is None
        rows = morning_brief.incumbents(tmp_path)
        assert bool(morning_brief.awaiting_publication(tmp_path, [], rows)) is eligible
        assert bool(publish.candidates(problem, best, {"1": 0.1}, {})) is eligible


def test_partial_refresh_preserves_snapshot(packing, monkeypatch):
    from io import BytesIO

    previous = Path(records.PATH).read_bytes()
    monkeypatch.setattr(records.urllib.request, "urlopen", lambda *_args, **_kwargs: BytesIO(b"101 5.291939042347\n"))
    with pytest.raises(ValueError, match="Incomplete"):
        records.fetch()
    assert Path(records.PATH).read_bytes() == previous


@pytest.mark.parametrize("fresh", [True, False])
def test_nightly_dashboard_offline(packing, tmp_path, monkeypatch, caplog, capsys, fresh):
    import sys
    import time
    from unittest.mock import Mock

    from problems.circle_packing import smart_loop
    from scripts import publish_draft

    # Exercise the same imports as the CLI, without touching pointers or writing drafts.
    monkeypatch.setitem(sys.modules, "loop_report", loop_report)
    monkeypatch.setitem(sys.modules, "publish_draft", publish_draft)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(loop_report, "_write_latest_pointer", lambda *_: None)
    draft = Mock(return_value={"ok": True, "drafts": []})
    monkeypatch.setattr(publish_draft, "generate", draft)
    offline = Mock(side_effect=OSError("offline"))
    monkeypatch.setattr(records.urllib.request, "urlopen", offline)
    path = Path(records.PATH)
    if not fresh:
        table = json.loads(path.read_text())
        table["_meta"]["checked_at"] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        path.write_text(json.dumps(table))
    before = path.read_bytes()
    baseline = records.load().get(1)
    assert baseline == (0.39 if fresh else None)
    assert offline.call_count == int(not fresh)
    best = (0.4, [[0.5, 0.5, 0.4]], {"operator": "fixture", "seed": 1})
    breaker = {"verdict": "survived", "reverify": {"ok": True}, "attempts": 1}
    data = smart_loop._dashboard_summary(
        1, 0, 1, time.time(), best, baseline, breaker, [], [], packing["result_file"], "fixture", []
    )
    smart_loop._write_dashboard(str(tmp_path), data)
    report = json.loads((tmp_path / "loop_report.json").read_text())
    assert report["record_break"]["broke"] is fresh
    assert report["publish"]["recommended"] is fresh
    assert draft.call_count == int(fresh)
    assert ("Publishing recommended" in capsys.readouterr().out) is fresh
    assert path.read_bytes() == before and not (tmp_path / "publish").exists()
    if not fresh:
        assert "refresh failed" in caplog.text


def test_saved_recommendation_cannot_bypass_gate(packing, tmp_path):
    from scripts import publish_draft

    report = loop_report.build_report(packing)
    assert report["publish"]["recommended"]
    Path(records.PATH).write_text('{"1":0.39}')
    assert not publish_draft.generate(tmp_path, report)["ok"]
    assert not (tmp_path / "publish").exists()


@pytest.mark.parametrize(
    "row",
    [
        "1 0.390000000000",
        "2 0.390000000000",
        "2 0.380000000000",
        "2 nan",
        "2 inf",
        "2 -1",
        "2 0.000000000000",
        "garbage",
        "# malformed row",
        "2 0.41",
        "2 0.410000000000 x",
    ],
)
def test_bad_download_is_never_installed(packing, monkeypatch, row):
    from io import BytesIO

    path = Path(records.PATH)
    before = path.read_bytes()
    body = f"1 0.390000000000\n{row}\n".encode()
    monkeypatch.setattr(records.urllib.request, "urlopen", lambda *a, **kw: BytesIO(body))
    with pytest.raises(ValueError):
        records.fetch()
    assert path.read_bytes() == before


def test_refresh_installs_sorted_table_and_metadata(packing, monkeypatch):
    from io import BytesIO

    path = Path(records.PATH)
    path.write_text("{}")
    monkeypatch.setattr(
        records.urllib.request,
        "urlopen",
        lambda *a, **kw: BytesIO(b"#\r\n# radii for csqv\r\n#\r\n2\t0.500000000000\r\n1\t0.390000000000\r\n"),
    )
    assert records.load() == {1: 0.39, 2: 0.5}
    assert records.current() == {"1": 0.39, "2": 0.5}
    assert json.loads(path.read_text())["_meta"]["source"] == records.URL


@pytest.mark.parametrize("extra", ['"1":0.39', '"2":0.38', '"2":true', '"2":NaN', '"00":1', '"2":0'])
def test_corrupt_cache_suppresses_every_target(packing, extra):
    path = Path(records.PATH)
    path.write_text(path.read_text()[:-1] + "," + extra + "}")
    assert not records.current()
    assert not loop_report.build_report(packing)["publish"]["recommended"]


def test_full_table_gate_includes_sparse_tail(tmp_path, monkeypatch, caplog):
    from io import BytesIO

    rows = {str(n): n / 10 for n in sorted(records.REQUIRED)}
    assert len(rows) == 5112
    path = tmp_path / "records.json"
    meta = {"source": records.URL, "checked_at": datetime.now(timezone.utc).isoformat()}
    path.write_text(json.dumps({"_meta": meta, **rows}))
    assert records.current(path) == rows
    for key in ("500", "9802", "10000"):
        path.write_text(json.dumps({"_meta": meta, **{k: v for k, v in rows.items() if k != key}}))
        assert not records.current(path)
    rows["9802"] = rows["9801"]
    path.write_text(json.dumps({"_meta": meta, **rows}))
    before = path.read_bytes()
    body = "".join(f"{k} {v:.12f}\n" for k, v in rows.items()).encode()
    monkeypatch.setattr(records.urllib.request, "urlopen", lambda *a, **kw: BytesIO(body))
    assert records.load(path) == {}
    assert "non-increasing" in caplog.text and "refresh failed" in caplog.text
    assert path.read_bytes() == before


def test_failed_replace_keeps_old_bytes_and_removes_temp(packing, monkeypatch, tmp_path):
    from io import BytesIO
    from unittest.mock import Mock

    path = Path(records.PATH)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setattr(records.urllib.request, "urlopen", lambda *a, **kw: BytesIO(b"1 0.400000000000\n"))
    monkeypatch.setattr(records.os, "replace", Mock(side_effect=OSError("disk failure")))
    with pytest.raises(OSError):
        records.fetch(path)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before
