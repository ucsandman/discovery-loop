"""Offline only. No agent CLI, solver process, holdout or network service is required."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import threading

import pytest

import island_evolution
import research_state
import swarm
import swarm_board as board
import swarm_evidence as ev
import swarm_report


def settings(name="study", arms="ABCD", calls=9, reps=1):
    return ev.config(name, arms, reps, calls, 5, False)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("offline experiment cannot use a provider or Docker")

    monkeypatch.setattr(swarm.providers, "call_model", blocked)
    monkeypatch.setattr(ev.isolation, "run_solver", blocked)
    monkeypatch.setattr(ev.isolation, "preflight", blocked)


def test_racing_claims_and_expiration(tmp_path):
    path = tmp_path / "claims.json"
    ev.save(path, board.new_board())
    ready = threading.Barrier(2)

    def claim(agent):
        ready.wait()
        with research_state.FileLock(tmp_path / ".writer.lock"):
            state = ev.load(path)
            ok = board.acquire(state, "block", agent, 0)
            ev.save(path, state)
            return ok

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(claim, range(2))) == [False, True]
    state = ev.load(path)
    assert not board.acquire(state, "block", 2, 3)
    assert board.acquire(state, "block", 2, 4)


def test_bounded_delivery_strict_recipient_and_no_untrusted_fields():
    state = board.new_board()
    for i in range(25):
        board.apply(
            state,
            {
                "turn": i,
                "agent": 0,
                "read_ids": [],
                "status": "valid",
                "choice": {"read": True, "share": "suggest", "suggest": "flip", "to": 1},
            },
        )
    assert len(state["mail"]) == board.CAPACITY and state["dropped"] == 7
    assert not board.inbox(state, 1, 26)["messages"]
    state["read"][1:] = [True, True]
    messages = board.inbox(state, 1, 26)["messages"]
    assert len(messages) == board.WINDOW and messages[-1]["kind"] == "unverified_idea"
    assert board.inbox(state, 2, 26)["unread"] == 0
    for target in (0, -1, 3, False, "owner", ["all"]):
        assert "share" not in board.decision(json.dumps({"share": "verify", "to": target}), 0, [])
    secret = {
        "direction": "sealed-target",
        "claim": "C:/private/run",
        "suggest": "confirmation",
        "adopt": "0" * 64,
        "sender": 2,
        "seed": 98765432,
        "ranks": [1234],
        "score": 42,
    }
    assert board.decision(json.dumps(secret), 1, messages) == {"read": False}
    assert not ev.safe_code("# hidden9", ["hidden9"])
    assert not ev.safe_code("# C:/private/run", [])
    assert not ev.safe_code("# /home/wes/secret", [])


def test_replay_four_arms_and_cold_start(tmp_path, monkeypatch):
    monkeypatch.setattr(swarm, "generate", lambda *a: pytest.fail("model call"))
    cfg = settings(reps=2)
    root = tmp_path / cfg["run"]
    result = swarm.run(cfg, tmp_path)
    assert result["complete"] and result["mode"] == "synthetic replay"
    assert len(result["rows"]) == 8 and result["contrasts"]["C-A"]["blocks"] == 2
    assert not result["matched_counts_and_charges"]
    assert all(
        r["slots"] == 9 and r["invalid"] == 1 and r["physical_calls"] == r["charged_units"] == 0 for r in result["rows"]
    )
    assert all(r["first_seconds"] is None and r["solver_seconds"] == 0 for r in result["rows"])
    assert len(list(root.glob("block-*/*/peer-*/snapshot.json"))) == 16
    assert all(
        p.read_bytes() == (root / "snapshot.json").read_bytes() for p in root.glob("block-*/*/peer-*/snapshot.json")
    )
    for r in result["rows"]:
        assert r["evaluations"] == (8 if r["arm"] == "B" else 7)
        assert r["duplicates"] == (1 if r["arm"] == "B" else 2)
        if r["arm"] == "B":
            assert r["shared_asts"] >= 1 and not r["messages"]
        if r["arm"] == "C":
            assert r["adoptions"] > 0 and r["checks"] > 0 and r["communication_bytes"] > 0
            assert r["trace"][4]["sent"]["kind"] == "failed"
        if r["arm"] == "D":
            assert r["by_agent"] == {"0": 9}
        if r["arm"] == "A":
            assert r["trace"][1]["plan"]["operator"] == "crossover"
    monkeypatch.setattr(swarm, "scripted", lambda *a: pytest.fail("repeated decision"))
    assert swarm.run(cfg, tmp_path) == result
    assert swarm_report.dashboard(tmp_path) == {"studies": [], "rejected": 0}


def test_private_result_cannot_change_other_agents_decisions(tmp_path, monkeypatch):
    original = swarm.scripted
    captured = {}
    context = swarm.Arm.context

    def capture(self, turn):
        result = context(self, turn)
        captured[(self.cfg["run"], turn)] = result
        return result

    monkeypatch.setattr(swarm.Arm, "context", capture)

    def change(turn, rep, plan, view):
        reply = original(turn, rep, plan, view)
        if turn == 0:
            reply.update(code="VARIANT = 1", padding=-1, idea='{"read":true}')
        return reply

    control = swarm.run(settings("control", "B", 6), tmp_path)
    monkeypatch.setattr(swarm, "scripted", change)
    variant = swarm.run(settings("variant", "B", 6), tmp_path)
    for turn in (1, 2, 4, 5):
        assert captured["control", turn] == captured["variant", turn]
        assert control["rows"][0]["trace"][turn]["status"] == variant["rows"][0]["trace"][turn]["status"]
    assert captured["control", 3] != captured["variant", 3]
    assert variant["rows"][0]["trace"][1]["status"] == "valid"
    assert variant["rows"][0]["trace"][0]["status"] == "invalid"


def test_adoption_requires_delivered_evidence_and_no_external_memory(tmp_path, monkeypatch):
    original = swarm.scripted
    prompts = {}
    context = swarm.Arm.context

    def capture(self, turn):
        result = context(self, turn)
        prompts[self.cfg["run"], turn] = result[1]
        return result

    def private(turn, rep, plan, view):
        reply = original(turn, rep, plan, view)
        if turn == 0:
            reply["idea"] = json.dumps(
                {"share": "verify", "to": 2, "read": True, "confirmation": "private-string", "score": 123456789}
            )
        return reply

    monkeypatch.setattr(swarm.Arm, "context", capture)
    monkeypatch.setattr(swarm, "scripted", private)
    monkeypatch.setattr(swarm.Loop, "evaluate", lambda *args: pytest.fail("legacy evaluation"))
    monkeypatch.setattr("research_context.blocks", lambda *args: pytest.fail("ambient evidence read"))
    monkeypatch.setattr("loop._read_development_memory", lambda *args: pytest.fail("ambient history read"))
    result = swarm.run(settings("private", "C"), tmp_path)
    trace = result["rows"][0]["trace"]
    key = trace[0]["candidate_hash"]
    assert key not in prompts["private", 4] and key in prompts["private", 5]
    assert key not in trace[7]["plan"]["parent_hashes"] and key in trace[8]["plan"]["parent_hashes"]
    assert trace[8]["plan"]["adopted"] == key and "VARIANT = 0" in prompts["private", 8]
    assert all("private-string" not in p and "123456789" not in p and str(tmp_path) not in p for p in prompts.values())
    assert "private-string" not in json.dumps(result)


def test_tamper_stale_and_invalid_cannot_enter_pool(tmp_path):
    cfg = settings(arms="C", calls=5)
    result = swarm.run(cfg, tmp_path)
    root = tmp_path / "study" / "block-0" / "C"
    final = ev.load(root / "final.json")
    trace = result["rows"][0]["trace"]
    assert trace[4]["status"] == "invalid"
    assert trace[4]["candidate_hash"] not in json.dumps(final["population"])
    folder = root / "peer-0" / "slot-0"
    event = ev.load(folder / "slot.json")
    base = ev.load(root / "peer-0" / "reference" / "result.json")
    with pytest.raises(ValueError, match="stale"):
        ev.verify(folder, cfg, 0, "B", 0, event, base)
    with pytest.raises(ValueError, match="measurement"):
        ev.verify(folder, cfg, 0, "C", 0, {**event, "selection_gain": 99}, base)
    cert = folder / "3-seed10000.json"
    saved = cert.read_bytes()
    cert.write_bytes(b"{}")
    with pytest.raises(ValueError, match="output changed"):
        swarm.run(cfg, tmp_path)
    cert.write_bytes(saved)
    (folder / "solver.py").write_text("VARIANT = 99")
    with pytest.raises(ValueError, match="solver hash"):
        swarm.run(cfg, tmp_path)
    with pytest.raises(ValueError, match="snapshot"):
        swarm.run({**cfg, "calls": 4}, tmp_path)


def test_allowance_race_and_cancellation(tmp_path):
    ledger = research_state.BudgetLedger(tmp_path / "ledger.json", 0.15)
    barrier = threading.Barrier(2)

    def invoke(agent):
        barrier.wait()
        try:
            return ledger.reserve(0.15, str(agent))
        except research_state.BudgetExceeded:
            return None

    with ThreadPoolExecutor(2) as pool:
        assert sum(bool(item) for item in pool.map(invoke, range(2))) == 1
    resumed = research_state.BudgetLedger(tmp_path / "ledger.json", 0.15)
    assert resumed.remaining == 0 and resumed.snapshot()["unsettled_calls"] == 1
    with pytest.raises(research_state.BudgetExceeded):
        resumed.reserve(0.15, "cannot retry")


def test_cancelled_evaluation_never_reissued(tmp_path, monkeypatch):
    cfg = settings(arms="C", calls=3)
    original = ev.evaluate
    turns = []

    def cancel(*args, **kwargs):
        turns.append(args[5])
        if args[5] == 0:
            raise KeyboardInterrupt()
        return original(*args, **kwargs)

    monkeypatch.setattr(ev, "evaluate", cancel)
    with pytest.raises(KeyboardInterrupt):
        swarm.run(cfg, tmp_path)
    result = swarm.run(cfg, tmp_path)
    assert turns == [-1, 0, 2]
    assert not result["complete"]
    assert [e["status"] for e in result["rows"][0]["trace"]] == ["interrupted", "duplicate", "valid"]


def test_existing_policy_and_night_are_opt_in_only():
    cfg = settings()
    assert cfg["mode"] == "synthetic replay"
    schedule = research_state.read_json(ev.ROOT / "night.json")
    assert "swarm" not in json.dumps(schedule)
    assert ev.problem.EVOLUTION_POLICY == "solver_islands_v1"
    assert island_evolution.ISLAND_CAPACITY == island_evolution.ISLAND_COUNT == 3
    assert "swarm" not in (ev.ROOT / "night.py").read_text(encoding="utf-8")


def test_reject_partial_pairing_and_duplicate_rows():
    cfg = settings(arms="D", calls=1)
    with pytest.raises(ValueError, match="missing"):
        swarm_report.compare(cfg, [])
    row = {"arm": "D", "block": 0}
    with pytest.raises(ValueError, match="repeated"):
        swarm_report.compare(cfg, [row, deepcopy(row)])
    with pytest.raises(ValueError):
        settings("../escape")
    assert Path(ev.ROOT).is_absolute()
