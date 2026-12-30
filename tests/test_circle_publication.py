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
    assert records.load()[n] >= baseline
    assert not (tmp_path / "publish").exists()


@pytest.fixture
def packing(tmp_path, monkeypatch):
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
        "confirmed": True,
        "publishable": True,
        "artifacts": {name: hashlib.sha256(result).hexdigest()},
        "artifact_targets": {name: "1"},
    }
    best = tmp_path / "best"
    (best / "pck").mkdir(parents=True)
    (best / "pck/csqv1.json").write_bytes(result)
    (best / "scores.json").write_text('{"1":{"value":0.4,"record":0.1}}')
    for days, eligible in [(0, True), (8, False)]:
        checked = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        snapshot = json.dumps({"_meta": {"source": records.URL, "checked_at": checked}, "1": 0.39})
        table.write_text(snapshot)
        Path(records.PATH).write_text(snapshot)
        assert morning_brief.publishable_now(tmp_path, run / "evidence.json", evidence) is eligible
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
