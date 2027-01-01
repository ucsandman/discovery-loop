"""Offline checkpoint fixtures. No runner, provider, or scheduler required."""

from datetime import date, datetime, timedelta, timezone
import json

import pytest

import dashboard
from research_state import atomic_json

NOW = datetime(2027, 1, 1, 7, tzinfo=timezone.utc)


def slot(problem, status, **fields):
    return {"id": problem, "problem": problem, "kind": "research", "status": status, **fields}


def checkpoint(root, day, status, slots, used=8):
    folder = root / "runs/research" / f"{day}-scheduled"
    atomic_json(
        folder / "night.json",
        dict(
            run_id=folder.name,
            scheduled_run_id=str(day),
            status=status,
            slots=slots,
            started_at=f"{day}T21:00:00Z",
            updated_at=f"{day + timedelta(days=1)}T02:20:00Z",
            budget_used_api_equivalent=used,
            budget_limit_api_equivalent=105,
        ),
    )
    return folder


def result(folder, gain, confirmed=False):
    atomic_json(
        folder / "cvrp/mission.json",
        dict(
            source_title="Shorter vehicle routes",
            beneficiary="Fleet planners",
            baseline="best-cvrp/solver.py",
            bounded_hypothesis="Move stops between routes to reduce distance.",
        ),
    )
    atomic_json(
        folder / "cvrp/evidence.json",
        dict(
            run_id=folder.name,
            problem="cvrp",
            status="completed",
            confirmed=confirmed,
            finished_at=f"{folder.name[:10]}T23:30:00Z",
            usage={"charged": 8, "calls": 2},
            candidate_hash="a" * 64,
            publishable=False,
            publishable_reason="No record win.",
            development={
                "candidates": [
                    dict(iteration=1, status="rejected", median_gain=-0.002, idea="Swap adjacent stops"),
                    dict(
                        iteration=2,
                        status="promising" if gain > 0 else "rejected",
                        median_gain=gain,
                        comparison=dict(median_lower_bound=gain - 0.001, distinct_seeds=3),
                        idea="Exchange two route ends",
                    ),
                ]
            },
            confirmation=dict(
                passes=confirmed,
                median_gain=gain if confirmed else -0.001,
                pairs=[dict(seed=i, gain=gain if confirmed else -0.001, candidate_failed=False) for i in range(3)],
            )
            if gain > 0
            else {},
        ),
    )


def stalled_archive(root, count=119):
    day = date(2026, 12, 31)
    for i in range(1, count):
        old = checkpoint(root, day - timedelta(days=i), "completed", [slot("cvrp", "completed")])
        result(old, 0.003 if i % 9 == 0 else -0.001, i % 9 == 0)
    folder = checkpoint(
        root,
        day,
        "running",
        [
            slot("cvrp", "failed", reason="orphaned_on_resume"),
            slot("cvrp", "completed", provider="astra"),
            slot("matrix_multiplication", "skipped", reason="mission_disabled_by_user"),
            slot("miplib_heur", "running", provider="fable"),
        ],
        18.25,
    )
    result(folder, 0.002)
    atomic_json(
        folder / "cvrp/retro.json",
        dict(
            status="completed",
            analysis=(
                "### Evidence assessment\nThe route exchange lost its advantage on confirmation.\n"
                "### Next experiment\nTest shorter exchanges on tightly constrained routes."
            ),
        ),
    )
    atomic_json(
        root / "runs/quarantine/uhhc/v1/gate.json",
        dict(ready=False, blocked=["route"], reason="No documented recipient accepting improved schedules."),
    )
    return folder


def report(root):
    return dashboard.DashboardApp(root, csrf_token="offline").morning(now=NOW)


def test_frozen_archive_counts_and_read_only_sources(tmp_path):
    folder = stalled_archive(tmp_path)
    files = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob("*.json")}
    data = report(tmp_path)
    assert data["morning_date"] == "2027-01-01"
    assert len(data["nights"]) == 119
    night = data["last_night"]
    assert (night["display_state"], night["age_seconds"], night["date"]) == ("stalled", 16800, "2026-12-31")
    assert night["states"] == {"completed": 1, "stalled": 1, "skipped": 1}
    assert night["attempts"] == 4 and night["totals"] == dict(
        slots=3, completed=1, candidates=2, promising=1, confirmed=0, publishable=0, best_gain=0.002
    )
    prior, latest, disabled, stalled = night["slots"]
    assert not prior["latest"] and prior["reason"] == "orphaned_on_resume" and not prior["candidates"]
    assert latest["retro"]["next_experiment"].startswith("Test shorter")
    assert latest["candidates"][0]["median_gain"] == -0.002
    assert disabled["reason"] == "mission_disabled_by_user"
    assert stalled["status"] == "running" and stalled["label"] == "Stalled" and stalled["tone"] == "warn"
    assert "ownership" in data["recommendation"]
    assert data["trends"] == [
        dict(
            days=7,
            start="2026-12-25",
            end="2026-12-31",
            runs=7,
            attempts=9,
            candidates=14,
            confirmed=0,
            interrupted=1,
            stalled=1,
            gaps=1,
            allowance=66.25,
            missing_allowance=0,
        ),
        dict(
            days=30,
            start="2026-12-02",
            end="2026-12-31",
            runs=30,
            attempts=32,
            candidates=60,
            confirmed=3,
            interrupted=1,
            stalled=1,
            gaps=1,
            allowance=250.25,
            missing_allowance=0,
        ),
    ]
    assert data["attention"][0]["runs"] == [n["run_id"] for n in data["nights"][:5]]
    assert data["attention"][1]["kind"] == "Quarantined"
    assert "route" in data["attention"][1]["reason"]
    assert dashboard.DashboardApp(tmp_path).morning_source(latest["evidence_path"]) == json.loads(
        files[folder / "cvrp/evidence.json"][0]
    )
    assert files == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob("*.json")}


def test_healthy_completed_without_release_or_benefit(tmp_path):
    folder = checkpoint(tmp_path, date(2026, 12, 31), "completed", [slot("cvrp", "completed")])
    result(folder, 0.004, True)
    data = report(tmp_path)
    assert data["attention"] == []
    night = data["last_night"]
    assert night["tone"] == "good" and night["states"] == {"completed": 1}
    assert night["totals"]["confirmed"] == 1 and night["totals"]["publishable"] == 0
    assert data["value"]["cvrp"]["level"] == 0
    assert night["slots"][0]["mission"]["baseline"] == "best-cvrp/solver.py"


def test_mixed_attempts_missing_files_and_zero_work(tmp_path):
    folder = checkpoint(
        tmp_path,
        date(2026, 12, 31),
        "partial",
        [
            slot("cvrp", "running"),
            slot("cvrp", "failed"),
            slot("ihtc", "running"),
            slot("ihtc_b", "completed", kind="cpu"),
            slot("pglib_opf", "completed", kind="validation", stages={"research": {"work_count": 0}}),
        ],
        None,
    )
    result(folder, 0.01, True)
    atomic_json(folder / "pglib_opf/evidence.json", {"status": "completed"})
    data = report(tmp_path)
    night = data["last_night"]
    assert night["states"] == {"failed": 1, "interrupted": 1, "completed": 2}
    assert night["totals"]["confirmed"] == 0
    assert night["slots"][-2]["issue"] == "Missing or unreadable evidence"
    assert night["slots"][-1]["issue"] == "No work recorded"
    assert data["trends"][0]["interrupted"] == 2
    assert data["trends"][0]["allowance"] is None and data["trends"][0]["missing_allowance"] == 1


def test_unchanged_and_disabled_do_not_inherit_a_win(tmp_path):
    older = checkpoint(tmp_path, date(2026, 12, 30), "completed", [slot("cvrp", "completed")])
    result(older, 0.004, True)
    folder = checkpoint(
        tmp_path, date(2026, 12, 31), "completed", [slot("cvrp", "skipped", reason="mission_disabled_by_user")]
    )
    result(folder, 0.004, True)
    data = report(tmp_path)
    night = data["last_night"]
    assert night["tone"] == "neutral" and night["totals"]["completed"] == 0
    assert night["totals"]["confirmed"] == night["totals"]["candidates"] == 0
    assert data["trends"][0]["confirmed"] == data["trends"][0]["attempts"] == 1


def test_heartbeat_threshold_and_unknown_times(tmp_path):
    folder = stalled_archive(tmp_path, 1)
    path = folder / "night.json"
    raw = json.loads(path.read_bytes())
    for stamp, state in [("06:50:00", "running"), ("06:49:59", "stalled"), ("07:00:01", "unknown"), ("bad", "unknown")]:
        atomic_json(path, {**raw, "updated_at": f"2027-01-01T{stamp}Z"})
        assert report(tmp_path)["last_night"]["display_state"] == state


def test_bookmark_control_changed_draft_and_withheld_package(tmp_path):
    import hashlib
    import problem_intake

    folder = checkpoint(tmp_path, date(2026, 12, 31), "completed", [slot("cvrp", "completed")])
    result(folder, -0.001)
    path = (folder / "cvrp/evidence.json").relative_to(tmp_path).as_posix()
    atomic_json(tmp_path / "runs/control.json", dict(paused=True, review_request={"evidence_path": path}))
    gate = tmp_path / "runs/quarantine/example/v1"
    atomic_json(
        gate / "gate.json",
        dict(ready=True, hashes=dict.fromkeys(problem_intake.FILES, hashlib.sha256(b"draft").hexdigest())),
    )
    for name in problem_intake.FILES:
        (gate / name).write_bytes(b"draft")
    atomic_json(tmp_path / "runs/ihtc-b/packages/stale/manifest.json", {})
    rows = report(tmp_path)["attention"]
    assert [r["kind"] for r in rows] == ["Pause requested", "Bookmarked", "Draft withheld", "Code review"]
    assert rows[1]["path"] == path and rows[2]["reason"] == "manifest hash mismatch"
    (gate / "verify.py").write_bytes(b"changed")
    assert report(tmp_path)["attention"][-1]["kind"] == "Quarantined"


def test_links_reject_private_paths_and_symlinks(tmp_path):

    app = dashboard.DashboardApp(tmp_path)
    for bad in (".env", "runs/value/cvrp/4.json", "runs/research/../control.json", "runs/quarantine/a/b/verify.py"):
        with pytest.raises(dashboard.ApiError):
            app.morning_source(bad)
    path = tmp_path / "runs/research/example/night.json"
    path.parent.mkdir(parents=True)
    atomic_json(tmp_path / "private.json", {"private": True})
    try:
        path.symlink_to(tmp_path / "private.json")
    except OSError:
        pytest.skip("symlink creation unavailable")
    with pytest.raises(dashboard.ApiError):
        app.morning_source("runs/research/example/night.json")


def test_conflicting_claim_and_review_reasons(tmp_path):
    folder = checkpoint(tmp_path, date(2026, 12, 31), "completed", [slot("cvrp", "completed")])
    result(folder, 0.004, True)
    path = folder / "cvrp/evidence.json"
    raw = json.loads(path.read_bytes())
    raw["publishable"] = True
    raw["confirmation"]["passes"] = False
    raw["development"]["candidates"][1].update(status="promising_unreviewed", negative_result="review interrupted")
    atomic_json(path, raw)
    data = report(tmp_path)
    assert data["last_night"]["tone"] == "warn"
    assert data["last_night"]["totals"]["confirmed"] == 0
    assert data["last_night"]["totals"]["publishable"] == 0
    assert data["attention"][0]["reason"] == "review interrupted"
    assert not data["awaiting_publication"]
    raw["run_id"] = "different-run"
    atomic_json(path, raw)
    assert report(tmp_path)["last_night"]["totals"]["candidates"] == 0


def test_missing_day_does_not_slide_calendar_or_imply_activity(tmp_path):
    folder = checkpoint(tmp_path, date(2026, 12, 24), "completed", [slot("cvrp", "completed")])
    result(folder, 0.01, True)
    data = report(tmp_path)
    assert data["older_run"] and data["last_night"]["tone"] == "neutral"
    assert data["trends"][0]["runs"] == 0 and data["trends"][1]["confirmed"] == 1


def test_read_only_package_checks_never_stage_or_cache(tmp_path, monkeypatch):
    import delivery
    from problems.ihtc_b import certificate

    folder = tmp_path / "runs/deliveries/test"
    folder.mkdir(parents=True)
    (folder / "DRAFT.txt").write_bytes(b"fixture")
    atomic_json(folder / "manifest.json", {"fixture": True})
    monkeypatch.setattr(delivery, "atomic_json", lambda *_: pytest.fail("inspection wrote a receipt"))
    assert delivery._stage(tmp_path, folder, {"fixture": True}, {"DRAFT.txt": b"fixture"}, read_only=True) == folder
    monkeypatch.setattr(certificate, "RUNS", tmp_path)
    monkeypatch.setattr(certificate, "download", lambda _: b'{"cost": 5}')
    monkeypatch.setattr(certificate, "instance", lambda _: {"patients": []})
    monkeypatch.setattr(certificate, "check", lambda x, data: data)
    assert certificate.refresh(dict(target="i01", cell=6, url="fixture"), cache=False)["best"] == 5
    assert not (tmp_path / "sources").exists()


def test_plan_without_an_attempt_is_not_a_skip(tmp_path):
    folder = checkpoint(tmp_path, date(2026, 12, 31), "failed", [])
    raw = json.loads((folder / "night.json").read_bytes())
    raw["arc"] = {"execution_order": ["cvrp", "matrix"], "disabled_slot_ids": ["matrix"]}
    raw["limitations"] = ["Docker preflight failed"]
    atomic_json(folder / "night.json", raw)
    data = report(tmp_path)
    night = data["last_night"]
    assert night["disabled"] == ["matrix"] and night["unstarted"] == ["cvrp", "matrix"]
    assert night["states"] == {} and night["totals"]["slots"] == 0
    assert data["trends"][0]["attempts"] == 0
