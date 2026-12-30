import pytest
import night
from value_ledger import machine_level, ledger, attest, plan
from research_state import atomic_json


def test_evidence_ladder(tmp_path):
    pairs = [
        dict(target="x", seed=n, candidate_value=1, incumbent_value=2, incumbent_failed=False, candidate_failed=False)
        for n in range(3)
    ]
    e = dict(
        problem="cvrp",
        candidate_hash="a" * 64,
        status="completed",
        confirmed=True,
        confirmation=dict(pairs=pairs, passes=True),
        worker_environment={"image_id": "sha256:" + "b" * 64},
        usage={"charged": 1},
    )
    assert machine_level(e) == 0
    e.update(
        baseline=dict(solver_hash="d" * 64, comparison=dict(passes=True, pairs=pairs)),
        external=dict(
            tool="PyVRP 0.14.1 (nearest integer)",
            cpu_limit=4,
            seconds_per_case=2,
            status="matched",
            rows=[dict(target="x", seed=n, candidate=1, reference=2) for n in range(3)],
        ),
    )
    assert machine_level(e) == 1
    e["external"]["rows"][0]["seed"] = 10
    assert machine_level(e) == 0
    e["confirmed"] = False
    assert machine_level(e) is None
    for n in range(5):
        atomic_json(tmp_path / f"runs/research/{n}/cvrp/evidence.json", e)
    assert ledger(tmp_path)["cvrp"]["paused"]
    entry = dict(problem="cvrp", level=4, proof="https://example.org/receipt")
    with pytest.raises(ValueError):
        attest(tmp_path, entry)
    attest(tmp_path, dict(entry, user="Example", use="routes", metric="minutes", before=45, after=40))
    assert ledger(tmp_path)["cvrp"]["level"] == 4


def test_value_is_bounded_and_opt_in(tmp_path):
    cfg = night.load_schedule()
    before = night.planned_slots(cfg, "2026-12-30")
    slots, summary = plan(cfg, tmp_path)
    assert slots[0]["problem"] == "ihtc" and slots[0]["minutes"] == 54
    assert sum(s["minutes"] for s in slots) <= 540 and summary["unassigned_allowance"] >= 0
    assert before == night.planned_slots(cfg, "2026-12-30")
    assert "mode" not in cfg["night"] or cfg["night"]["mode"] == "trial"
