"""Protocol v3 boundary tests. No providers, containers or benchmark downloads."""

from collections import Counter
from copy import deepcopy
import json
import shutil

import pytest

import swarm
import swarm_board as board
import swarm_cvrp as cv
import swarm_evidence as ev
import swarm_gate as gate
import swarm_report as report
import swarm_routes as routes


@pytest.fixture(autouse=True)
def no_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected external or ambient data access")

    monkeypatch.setattr(swarm.providers, "call_model", forbidden)
    monkeypatch.setattr(cv.isolation, "preflight", forbidden)
    monkeypatch.setattr(cv.isolation, "run_solver", forbidden)
    monkeypatch.setattr(routes.checker, "instance_path", forbidden)
    monkeypatch.setattr("loop._read_development_memory", forbidden)
    monkeypatch.setattr("research_context.blocks", forbidden)


def prepare(root, label="B"):
    cfg = cv.configuration("fixture", "study", False, 1, "fixture-gate")
    if not (root / "solver.py").exists():
        shutil.copyfile(routes.STARTER, root / "solver.py")
        ev.save(root / "snapshot.json", cv.snapshot(cfg, routes.STARTER.read_bytes().decode()))
    dev = routes.Development(cfg, None)
    base = swarm.reference(root, cfg, 0, dev)
    return cv.RouteArm(root, cfg, 0, label, dev, base)


@pytest.mark.parametrize("arms,n", [("CE", 10), ("CE", 20), ("ABCDE", 10), ("ABCDE", 30)])
def test_balanced_positions_and_ordered_neighbors(arms, n):
    orders = cv.balanced_orders(arms, n)
    assert orders == cv.balanced_orders(arms, n)
    assert len(orders) == n and all(sorted(order) == list(arms) for order in orders)
    for column in zip(*orders, strict=True):
        assert set(Counter(column).values()) == {n // len(arms)}
    pairs = Counter((a, b) for order in orders for a, b in zip(order, order[1:]))
    assert len(pairs) == len(arms) * (len(arms) - 1)
    assert set(pairs.values()) == {n // len(arms)}


def test_pilot_costs_and_no_inference_from_replay():
    assert gate.budget(10) == {
        "blocks": 10,
        "calls": 360,
        "development_cells": 1480,
        "final_cell_cap": 240,
        "planned_solver_hours": 2.389,
    }
    assert gate.budget(20)["calls"] == 720
    assert gate.budget(20)["planned_solver_hours"] == 4.778
    assert cv.configuration("sample", "pilot", False, 10, "gate")["strategies"] == "CE"
    data = {"fixture": "routes", "matched_counts_and_charges": True, "contrasts": {"C-E": {"paired": [0.03, 0.04] * 5}}}
    assert "scripted" in gate.pilot_assessment(data)["decision"]
    data["fixture"] = None
    assert "exploratory" in gate.pilot_assessment(data)["decision"]
    data["contrasts"]["C-E"]["paired"] *= 2
    assert "replication" in gate.pilot_assessment(data)["decision"]
    data["contrasts"]["C-E"]["paired"] = [0.0, 0.001] * 10
    assert "rejected" in gate.pilot_assessment(data)["decision"]
    data["matched_counts_and_charges"] = False
    assert "inconclusive" in gate.pilot_assessment(data)["decision"]


def test_cross_arm_and_peer_noninterference_with_same_host_objects(tmp_path, monkeypatch):
    local = prepare(tmp_path)
    before = local.context(1)
    other = cv.RouteArm(tmp_path, local.cfg, 0, "A", local.engine, local.base)
    other.play(0)
    other.base["ranks"][0] += 777
    other.cfg["seeds"][0][0] += 999
    other.engine.data[0]["demand"][1] = 999
    assert local.cfg["seeds"][0][0] == 20000
    assert local.engine.data[0]["demand"][1] < 20
    assert local.context(1) == before
    # A has already evaluated the same AST. B must be able to evaluate it from scratch.
    local.play(0)
    assert local.events[0]["status"] == "valid"
    assert local.context(1) == before
    assert local.events[0]["candidate_hash"] == other.events[0]["candidate_hash"]
    local.play(1)
    local.play(2)
    local.play(3)
    clean = local.context(4)
    local.events[0]["direction"] = "private-sentinel"
    local.events[3]["ranks"] = [999999]
    local.population["islands"][0]["parents"].clear()
    ev.save(local.homes[0] / "routing.json", {"attempts": ["private-sentinel"]})
    assert local.context(4) == clean
    assert "private-sentinel" not in clean[1]
    copies = list(tmp_path.glob("block-0/*/peer-*/snapshot.json"))
    assert len(copies) == 4 and len({p.read_bytes() for p in copies}) == 1


def test_inbox_is_a_copy_and_forged_receipt_never_reaches_prompt(tmp_path, monkeypatch):
    arm = prepare(tmp_path, "C")
    arm.play(0)
    delivered = board.inbox(arm.board, 1, 1)
    delivered["messages"][0]["costs"][0] = -1
    assert arm.context(1)[2]["messages"][0]["costs"][0] > 0
    arm.board["mail"][0]["costs"][0] = -1
    with pytest.raises(ValueError, match="changed message"):
        arm.context(1)
    arm.board["mail"][0] = deepcopy(arm.events[0]["sent"])
    slot = arm.folder(0) / "slot.json"
    forged = ev.load(slot)
    forged["sent"]["private"] = "sealed-sentinel"
    ev.save(slot, forged)
    with pytest.raises(ValueError, match="changed message"):
        arm.context(1)
    restarted = prepare(tmp_path, "C")
    with pytest.raises(ValueError, match="board evidence"):
        restarted.play(0)
    assert restarted.events == [] and restarted.board["mail"] == []
    assert len(restarted.population["islands"][0]["parents"]) == 1


def test_cancelled_candidate_stays_spent_on_resume(tmp_path, monkeypatch):
    arm = prepare(tmp_path, "C")

    def cancel(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(arm.engine, "evaluate", cancel)
    with pytest.raises(KeyboardInterrupt):
        arm.play(0)
    resumed = prepare(tmp_path, "C")
    monkeypatch.setattr(resumed.engine, "evaluate", lambda *a: pytest.fail("repeated evaluation"))
    resumed.play(0)
    assert resumed.events[0]["status"] == "interrupted"
    assert not resumed.board["mail"]
    monkeypatch.setattr(resumed.engine, "replay", lambda *a: {"code": "# same\nVARIANT=0"})
    resumed.play(1)
    assert resumed.events[1]["status"] == "duplicate"
    assert not (resumed.folder(1) / "development.json").exists()


def test_rehashed_gate_and_missing_clone_fail_closed(tmp_path, monkeypatch):
    original = cv.experiment(tmp_path, "screen")
    assert original["screen"]["passed"] and not original["screen"]["eligible_for_subscription"]
    root = tmp_path / "screen"
    monkeypatch.setattr(cv.RouteArm, "play", lambda *a: pytest.fail("validation generated work"))
    assert cv.gate_receipt(tmp_path, "screen", False)[1] == original
    altered = deepcopy(original)
    altered["totals"]["D"]["cells"] = 0
    ev.save(root / "comparison.json", altered)
    ev.save(root / "completed.json", cv.completion(root, altered))
    with pytest.raises(ValueError, match="inconsistent"):
        cv.experiment(tmp_path, "screen")
    ev.save(root / "comparison.json", original)
    ev.save(root / "completed.json", cv.completion(root, original))
    clone = root / "block-0" / "D" / "peer-0" / "snapshot.json"
    clone.rename(clone.with_suffix(".saved"))
    with pytest.raises(ValueError, match="clone"):
        cv.gate_receipt(tmp_path, "screen", False)
    assert not clone.exists()


def test_learning_never_uses_final_outcomes_and_keeps_unequal_work(tmp_path, monkeypatch):
    c = prepare(tmp_path, "C")
    e = prepare(tmp_path, "E")
    original = e.engine.replay

    def repeated(turn, *args):
        if turn == 2:
            return {"code": "# duplicate\nVARIANT=0"}
        if turn == 3:
            return {"code": "bad("}
        return original(turn, *args)

    monkeypatch.setattr(e.engine, "replay", repeated)
    rows = [c.run(), e.run()]
    cfg = dict(e.cfg, strategies="CE")
    result = report.compare(cfg, rows)
    assert not result["matched_counts_and_charges"]
    review = result["research"]
    assert review["unequal_blocks"][0]["by_arm"]["cells"] == {"C": 72, "E": 64}
    assert review["by_arm"]["E"]["failure_counts"] == {"duplicate": 1, "invalid": 1}
    assert review["by_arm"]["C"]["beat_parents_after_adoption"] > 0
    assert review["by_arm"]["E"]["offered_turns"] == 0
    assert review["by_arm"]["C"]["advances"][0]["evidence"]
    for row in rows:
        row["held_back_gain"] = "secret-final-sentinel"
    assert report.review(cfg, rows) == review
    assert "secret-final" not in json.dumps(review)


def test_dashboard_rejects_rehashed_comparison_with_wrong_seal(tmp_path):
    parent = tmp_path / "runs" / "swarm"
    original = cv.experiment(parent, "saved")
    assert report.dashboard(tmp_path)["studies"] == [original]
    original["research"]["by_arm"]["D"]["offered_turns"] = 123
    ev.save(parent / "saved" / "comparison.json", original)
    assert report.dashboard(tmp_path) == {"studies": [], "rejected": 1}


def test_gate_consumption_survives_lost_local_marker(tmp_path, monkeypatch):
    root = tmp_path / "tiny"
    root.mkdir()
    cfg = cv.configuration("tiny", "pilot", False, 1, "screen")
    cfg["gate_hash"] = "fixture"
    shutil.copyfile(routes.STARTER, root / "solver.py")
    rows = [{"arm": label, "block": 0, "best_hash": cfg["incumbent"]} for label in "CE"]
    winners = {(0, a): (cfg["incumbent"], root / "solver.py", 0) for a in "CE"}
    monkeypatch.setattr(cv, "selected", lambda *args: winners)
    dev = routes.Development(cfg, None)
    assert cv.final_scores(root, cfg, rows, dev)["C-E"]["mean"] == 0
    (root / "locked.json").rename(root / "simulated-missing.json")
    monkeypatch.setattr(cv, "selected", lambda *args: pytest.fail("assessment selected again"))
    with pytest.raises(RuntimeError, match="consumed"):
        cv.final_scores(root, cfg, rows, dev)


def test_private_idea_fields_are_never_relayed_to_peers_or_the_report(tmp_path, monkeypatch):
    arm = prepare(tmp_path, "C")
    marker = "secret-outcome-7821"

    def propose(turn, *args):
        return {
            "code": f"V = {turn}",
            "padding": 2,
            "idea": json.dumps(
                {
                    "direction": "merge",
                    "share": "result",
                    "to": 2,
                    "holdout": marker,
                    "score": marker,
                    "private_path": marker,
                }
            ),
        }

    monkeypatch.setattr(arm.engine, "replay", propose)
    arm.play(0)
    key = arm.events[0]["candidate_hash"]
    assert key not in arm.context(1)[1]
    assert key in arm.context(2)[1]
    assert marker not in json.dumps([arm.context(1), arm.context(2), arm.board, arm.events])
    assert marker not in json.dumps(report.learning([report.summarize(arm)]))


@pytest.mark.parametrize(
    "field,value", [("selection_gain", 0.5), ("failure", "private-marker"), ("rejection", "hidden")]
)
def test_rehashed_invalid_attempt_cannot_inject_development_history(tmp_path, monkeypatch, field, value):
    arm = prepare(tmp_path, "B")
    monkeypatch.setattr(arm.engine, "replay", lambda *a: {"code": "bad("})
    arm.play(0)
    receipt = arm.folder(0) / "slot.json"
    event = ev.load(receipt)
    assert event["rejection"] == "parse_error" and event["proposal_hash"]
    event[field] = value
    ev.save(receipt, event)
    restarted = prepare(tmp_path, "B")
    with pytest.raises(ValueError, match="measurement|detail"):
        restarted.play(0)
    assert restarted.events == []
