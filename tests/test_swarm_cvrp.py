"""All CVRP experiment tests use synthetic inputs and offline transports."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

import swarm
import swarm_cvrp as cv
import swarm_evidence as ev
import swarm_gate as gate
import swarm_routes as routes


@pytest.fixture(autouse=True)
def no_external_calls(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("offline experiment touched an external source")

    monkeypatch.setattr(swarm.providers, "call_model", blocked)
    monkeypatch.setattr(cv.isolation, "run_solver", blocked)
    monkeypatch.setattr(cv.isolation, "preflight", blocked)
    monkeypatch.setattr(routes.checker, "instance_path", blocked)
    monkeypatch.setattr("problems.cvrp.records.instance_path", blocked)


def make_arm(root, label):
    cfg = cv.configuration("fixture", "study", False, 1, "synthetic")
    root.mkdir(exist_ok=True)
    shutil.copyfile(routes.STARTER, root / "solver.py")
    ev.save(root / "snapshot.json", {"history": []})
    dev = routes.Development(cfg, None)
    base = swarm.reference(root, cfg, 0, dev)
    return cv.RouteArm(root, cfg, 0, label, dev, base)


def test_instances_are_fresh_deterministic_and_independently_checked(tmp_path):
    cfg = cv.configuration("fixture", "study", False, 3)
    assert cfg["orders"] == cv.configuration("other", "study", False, 3)["orders"]
    assert all(sorted(order) == list("ABCDE") for order in cfg["orders"]) and len(set(cfg["orders"])) > 1
    assert cfg["calls"] == 18 and cfg["seconds"] == 5
    assert cfg["incumbent"] == ev.sha(routes.STARTER.read_bytes())
    assert set(cfg["development_hashes"]).isdisjoint(cv.configuration("screen", "gate", False, 2)["development_hashes"])
    assert all(ev.sha(routes.instance("evaluation", i)) not in cfg["development_hashes"] for i in range(8))
    dev = routes.Development(cfg, None)
    assert [data["n"] for data in dev.data] == list(routes.SIZES)
    for data in dev.data:
        solution = routes.trusted_fixture(data, 0)
        cost = routes.validate(solution, data)
        improved = routes.validate(routes.trusted_fixture(data, 20), data)
        assert 0 < routes.tree_bound(routes.checker.dist_matrix(data["coords"])) <= improved <= cost
        solution["routes"][0].append(solution["routes"][0][0])
        with pytest.raises(ValueError):
            routes.validate(solution, data)


def test_first_delivery_can_change_this_proposal_and_can_be_ignored(tmp_path, monkeypatch):
    arm = make_arm(tmp_path, "C")
    arm.play(0)
    key = arm.events[0]["candidate_hash"]
    plan, prompt, view, _ = arm.context(1)
    assert view["messages"][0]["sender"] == 0 and "VARIANT = 0" in prompt
    assert plan["offer"] == key and "adopted" not in plan
    arm.play(1)
    assert arm.events[1]["read_ids"] == [1]
    assert arm.events[1]["plan"]["adopted"] == key
    assert key in (arm.folder(1) / "solver.py").read_text()
    monkeypatch.setattr(
        arm.engine, "replay", lambda *a: {"idea": '{"adopt":"made-up"}', "code": "NEW = 1", "padding": 1}
    )
    arm.play(2)
    assert "offer" in arm.events[2]["plan"] and "adopted" not in arm.events[2]["plan"]
    restored = make_arm(tmp_path, "C")
    for i in range(3):
        restored.play(i)
    assert restored.board == arm.board
    assert restored.events == arm.events


def test_control_e_has_only_the_c_duplicate_filter(tmp_path, monkeypatch):
    for label in "BCE":
        arm = make_arm(tmp_path / label, label)

        def identical(turn, *args):
            return {"idea": '{"share":"result"}', "code": f"# {turn}\nSAME = 1", "padding": 1}

        monkeypatch.setattr(arm.engine, "replay", identical)
        arm.play(0)
        _, prompt, view, _ = arm.context(1)
        assert bool(view["messages"]) == (label == "C")
        assert ("SAME = 1" in prompt) == (label == "C")
        arm.play(1)
        assert arm.events[1]["status"] == ("valid" if label == "B" else "duplicate")
        assert (arm.folder(1) / "development.json").exists() == (label == "B")
        assert len(arm.homes) == 3


def test_held_back_cases_have_no_path_to_selection_or_logs(tmp_path, monkeypatch, capsys):
    arm = make_arm(tmp_path, "C")
    raw_instance = cv.instance
    marker = "PRIVATE-SYNTHETIC-MARKER"
    made = []

    def guarded(stream, index):
        assert (tmp_path / "locked.json").exists()
        made.append(index)
        return raw_instance(stream, index).replace(b"NAME : case", marker.encode())

    monkeypatch.setattr(cv, "instance", guarded)
    arm.play(0)
    prompt = arm.context(1)[1]
    assert not made and marker not in prompt and marker not in json.dumps(arm.board)
    rows = [{"block": 0, "arm": label, "best_hash": arm.cfg["incumbent"]} for label in "ABCDE"]
    with pytest.raises(ValueError, match="all arms"):
        cv.final_scores(tmp_path, arm.cfg, rows[:-1], arm.engine)

    def fake_selection(*args):
        assert not made
        return {(0, label): (arm.cfg["incumbent"], tmp_path / "solver.py", 0) for label in "ABCDE"}

    monkeypatch.setattr(cv, "selected", fake_selection)
    contrasts = cv.final_scores(tmp_path, arm.cfg, rows, arm.engine)
    assert list(contrasts) == ["C-E", "C-A", "C-B", "C-D"]
    assert made == list(range(gate.FINAL_CASES))
    assert marker not in json.dumps([rows, contrasts, arm.board, arm.events])
    assert marker not in str(capsys.readouterr())
    assert all(marker.encode() not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    with pytest.raises(RuntimeError, match="consumed"):
        cv.final_scores(tmp_path, arm.cfg, rows, arm.engine)


def test_final_failure_consumes_study_and_hides_details(tmp_path, monkeypatch):
    cfg = cv.configuration("test", "study", False, 1, "fixture")
    winner = (cfg["incumbent"], routes.STARTER, 0)
    monkeypatch.setattr(cv, "selected", lambda *a: {(0, i): winner for i in "ABCDE"})
    trace = []

    def fail(*args):
        trace.append(True)
        raise ValueError("private raw data")

    monkeypatch.setattr(cv, "solve", fail)
    rows = [{"block": 0, "arm": i, "best_hash": winner[0]} for i in "ABCDE"]
    for message in ("one-use", "consumed"):
        with pytest.raises(RuntimeError, match=message) as error:
            cv.final_scores(tmp_path, cfg, rows, SimpleNamespace(deadline=None))
        assert "private raw data" not in str(error.value)
    assert trace == [True]


def gate_rows():
    return [
        {
            "block": i,
            "arm": "D",
            "gain": score,
            "unique_valid": 16,
            "slots": 18,
            "lost": 0,
            "unsettled": 0,
            "bound": [50] * 4,
            "incumbent": [100] * 4,
            "trace": [{"status": "valid", "selection_gain": 0.01}] * 9
            + [{"status": "valid", "selection_gain": score}] * 9,
            "usage_complete": True,
            "usage": {"input_tokens": 72000, "output_tokens": 18000},
        }
        for i, score in enumerate((0.06, 0.08))
    ]


def test_gate_thresholds_and_cost_sensitivity():
    rows = gate_rows()
    report = gate.screen(rows, 3600, True)
    assert report["passed"] and report["estimate"]["blocks"] == 20
    assert report["estimate"]["calls"] == 720 and report["estimate"]["tokens_at_D_rate"] == 3600000
    assert report["double_sd"]["blocks"] > report["estimate"]["blocks"]
    assert report["estimate"]["hours_at_D_rate"] > 20 and gate.GATE_SECONDS == 10800
    assert gate.screen([rows[0], {**rows[0], "block": 1}], 3600, True)["passed"]
    assert not gate.screen(rows, 1, False)["eligible_for_subscription"]
    for change in (
        {"gain": 0.005},
        {"unique_valid": 11},
        {"lost": 2},
        {"gain": 0.495},
        {"unsettled": 1},
    ):
        altered = deepcopy(rows)
        altered[1].update(change)
        assert not gate.screen(altered, 1000, True)["passed"]
    rows[1]["trace"][0] = {"status": "valid", "selection_gain": 0.08}
    assert "block 2 early plateau" in gate.screen(rows, 100, True)["failures"]


def test_gate_is_d_only_and_failed_gate_stops_before_study(tmp_path, monkeypatch):
    def forbidden(*a, **k):
        pytest.fail("gate touched final scoring")

    monkeypatch.setattr(cv, "final_scores", forbidden)
    monkeypatch.setattr(
        routes.Development, "replay", lambda self, turn, *args: {"code": f"STEP = {turn}", "padding": 5}
    )
    report = cv.experiment(tmp_path, "fixture")
    assert report["orders"] == ["D", "D"] and report["totals"]["D"]["slots"] == 36
    assert report["screen"]["failures"] == ["block 1 early plateau", "block 2 early plateau"]
    with pytest.raises(ValueError, match="gate failed"):
        cv.experiment(tmp_path, "prohibited", "study", False, "fixture")
    assert not (tmp_path / "prohibited").exists()
    with pytest.raises(ValueError, match="identity"):
        cv.experiment(tmp_path, "prohibited", "study", True, "fixture")
    assert cv.experiment(tmp_path, "fixture") == report


def test_worker_uses_one_synthetic_input_and_no_public_data(tmp_path, monkeypatch):
    def worker(problem, solver, target, budget, seed, out, *, root, deadline, image, start_docker):
        assert problem == "cvrp" and budget == 5 and target == "case" and not start_docker
        assert image == "pinned" and deadline is not None
        stage = tmp_path / "stage"
        stage.mkdir()
        cv.isolation._stage_inputs(root, problem, solver, target, stage)
        assert not list(stage.rglob("records.json"))
        assert len(list(stage.rglob("*.vrp"))) == 1
        data = routes.checker.load_instance_path(stage / "problems" / "cvrp" / "instances" / "case.vrp")
        Path(out).write_text(json.dumps(routes.trusted_fixture(data, 0)))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(cv.isolation, "run_solver", worker)
    cfg = {"mode": "subscription", "image": "pinned", "seconds": 5}
    raw = routes.instance("gate", 0)
    assert routes.solve(tmp_path / "job", raw, routes.STARTER, cfg, 45, 0, cv.time.time() + 300)[1] > 0
    with pytest.raises(TimeoutError):
        routes.remaining(cv.time.time() + 5)


def test_recorded_gate_rechecks_evidence_without_spending_again(tmp_path, monkeypatch):
    """Exercise subscription accounting with in-memory responses and no external processes."""
    calls = []
    cells = []

    def preflight(*, start_docker):
        assert not start_docker
        return {"ok": True, "details": {"image_id": "offline-image"}}

    def fake_model(prompt, *, provider, timeout, ledger, max_cost, **kwargs):
        assert provider == "openai" and 0 < timeout <= 240
        assert "Mail:" not in prompt and "evaluation/" not in prompt
        ticket = ledger.reserve(max_cost, "mock")
        calls.append(len(calls))
        ledger.settle(ticket, None)
        return {"code": f"VARIANT = {calls[-1]}", "usage": {"input_tokens": 100, "output_tokens": 20}}

    def fake_worker(problem, solver, target, budget, seed, out, *, root, **kwargs):
        assert budget == 5 and target == "case" and problem == "cvrp"
        cells.append(seed)
        data = routes.checker.load_instance_path(root / "problems" / "cvrp" / "instances" / "case.vrp")
        steps = 0
        if solver.parent.name != "reference":
            number = int(solver.read_text().split(" = ")[1])
            steps = 1 + (number % 18) // (4 if number < 18 else 2)
        out.write_text(json.dumps(routes.trusted_fixture(data, steps)))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(cv.isolation, "preflight", preflight)
    monkeypatch.setattr(cv.isolation, "run_solver", fake_worker)
    monkeypatch.setattr(swarm.providers, "call_model", fake_model)
    monkeypatch.setattr(swarm, "paused", lambda root: False)
    monkeypatch.setattr(cv, "paused", lambda root: False)
    report = cv.experiment(tmp_path, "mock", live=True)
    assert report["screen"]["passed"] and report["screen"]["estimate"]["tokens_at_D_rate"] == 86400
    assert report["totals"]["D"]["physical_calls"] == 36
    assert all(r["charged_units"] == 18 and r["cash_billed"] is None for r in report["rows"])
    assert cv.gate_receipt(tmp_path, "mock", True)[1] == report
    with pytest.raises(ValueError, match="separate exact"):
        cv.experiment(tmp_path, "blocked", "study", True, "mock")
    assert not (tmp_path / "blocked").exists()
    report["rows"][1]["gain"] += 0.005
    report["screen"] = gate.screen(report["rows"], report["elapsed"], True)
    ev.save(tmp_path / "mock" / "comparison.json", report)
    with pytest.raises(ValueError, match="measurements changed"):
        cv.gate_receipt(tmp_path, "mock", True)
    assert len(calls) == 36 and len(cells) == 152


@pytest.mark.parametrize("label", ["B", "C", "E"])
def test_undelivered_result_cannot_change_peer_context(tmp_path, monkeypatch, label):
    # Compare a valid but unshared verified program with an invalid private attempt.
    first = make_arm(tmp_path / "valid", label)
    second = make_arm(tmp_path / "invalid", label)
    monkeypatch.setattr(first.engine, "replay", lambda *a: {"code": "PRIVATE = 1", "padding": 12})
    monkeypatch.setattr(second.engine, "replay", lambda *a: {"code": "bad("})
    first.play(0)
    second.play(0)
    assert first.events[0]["status"] == "valid" and second.events[0]["status"] == "invalid"
    assert first.context(1) == second.context(1)
    assert "PRIVATE" not in first.context(1)[1]


def test_both_donors_are_usable_on_first_visit(tmp_path, monkeypatch):
    arm = make_arm(tmp_path, "C")
    arm.play(0)
    arm.play(1)
    first = arm.events[0]["candidate_hash"]
    plan, prompt, view, _ = arm.context(2)
    assert len(view["messages"]) == 2 and plan["alternatives"] == [first]
    assert "VARIANT = 0" in prompt and "VARIANT = 1" in prompt
    monkeypatch.setattr(
        arm.engine, "replay", lambda *a: {"idea": json.dumps({"adopt": first}), "code": "LOCAL = 1", "padding": 2}
    )
    arm.play(2)
    assert arm.events[2]["plan"]["adopted"] == first


def test_selected_solver_is_bound_to_checked_local_winner(tmp_path):
    arm = make_arm(tmp_path, "C")
    row = arm.run()
    winner = cv.selected(tmp_path, arm.cfg, [row], arm.engine)[0, "C"]
    assert winner[0] == row["best_hash"] != arm.cfg["incumbent"]
    assert row["by_agent"] == {"0": 6, "1": 6, "2": 6}
    assert row["adoptions"] == 17 and row["messages"] == 18
    with pytest.raises(ValueError, match="selection changed"):
        cv.selected(tmp_path, arm.cfg, [{**row, "best_hash": arm.cfg["incumbent"]}], arm.engine)
    proof_file = winner[1].with_name("development.json")
    proof = ev.load(proof_file)
    proof["cells"][0]["cost"] -= 1
    ev.save(proof_file, proof)
    with pytest.raises(ValueError, match="cost changed"):
        cv.selected(tmp_path, arm.cfg, [row], arm.engine)
