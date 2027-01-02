from datetime import datetime

import pytest

from scripts import ihtc_compare as compare


def fixture_rows():
    starts = {t: {"cost": 10000} for t in compare.TARGETS}
    rows = [
        dict(
            t,
            status="ok",
            python={"cost": 9990 if t["arm"] == "new" else 10000, "violations": 0},
            official={"cost": 9990 if t["arm"] == "new" else 10000, "violations": 0},
        )
        for t in compare.workload("A")
    ]
    return starts, rows


def test_workload_fixed():
    a, b = compare.workload("A"), compare.workload("B")
    assert len(a) == 48 and len(b) == 8
    assert {r["seconds"] for r in a} == {600}
    assert {r["seconds"] for r in b} == {3600}
    assert {r["seed"] for r in compare.workload("A", True)} == {711, 712, 713}
    assert {r["seed"] for r in b} == {701, 702}
    assert {r["target"] for r in b} == set(compare.LEADERS)
    with pytest.raises(ValueError):
        compare.workload("B", True)


def test_gate_positive_and_exact_six_medians():
    starts, rows = fixture_rows()
    assert compare.summarize("A", rows, starts)["gate"]
    for row in rows:
        if row["target"] in compare.TARGETS[-2:]:
            row["python"]["cost"] = row["official"]["cost"] = 10000
    summary = compare.summarize("A", rows, starts)
    assert summary["gate"] and summary["lower_medians"] == 6
    assert summary["total_gains"] == {"old": 0, "new": 180}
    assert compare.exit_code(summary) == 0


@pytest.mark.parametrize(
    "failure", ["missing", "duplicate", "failed", "disagree", "violations", "worse", "five", "too_small", "ratio"]
)
def test_gate_negative(failure):
    starts, rows = fixture_rows()
    if failure == "missing":
        rows.pop()
    elif failure == "duplicate":
        rows[-1] = rows[0].copy()
    elif failure == "failed":
        rows[0]["status"] = "failed"
    elif failure == "disagree":
        rows[0]["official"]["cost"] -= 1
    elif failure == "violations":
        rows[0]["official"]["violations"] = 1
    else:
        for row in rows:
            cost = row["python"]["cost"]
            if failure == "worse" and row["arm"] == "new" and row["target"] == compare.TARGETS[-1]:
                cost = 10001
            if failure == "five" and row["target"] in compare.TARGETS[-3:]:
                cost = 10000
            if failure == "too_small" and row["arm"] == "new":
                cost = 9999
            if failure == "ratio" and row["arm"] == "old":
                cost = 9998
            row["python"]["cost"] = row["official"]["cost"] = cost
    summary = compare.summarize("A", rows, starts)
    assert summary["gate"] is False
    assert compare.exit_code(summary) == (2 if summary["complete"] else 1)
    if failure == "missing":
        assert summary["medians"][compare.TARGETS[-1]]["new"] is None
        assert summary["total_gains"]["new"] is None


@pytest.mark.parametrize(
    "hour,minute,allowed",
    [(5, 59, False), (6, 0, True), (18, 0, True), (20, 0, False), (20, 30, False), (21, 0, False)],
)
def test_day_window(hour, minute, allowed):
    now = datetime(2027, 1, 1, hour, minute, tzinfo=compare.EASTERN)
    if allowed:
        assert compare.window(now, 6, compare.workload("A")).hour == 20
    else:
        with pytest.raises(RuntimeError, match="insufficient daytime"):
            compare.window(now, 6, compare.workload("A"))


def test_window_reduces_parallel_capacity():
    now = datetime(2027, 1, 1, 18, 0, tzinfo=compare.EASTERN)
    compare.window(now, 6, compare.workload("A"))
    with pytest.raises(RuntimeError):
        compare.window(now, 1, compare.workload("A"))


def test_b_gap_each_seed_and_invalid_kept():
    starts = {t: {"cost": v + 100} for t, v in compare.LEADERS.items()}
    rows = [
        dict(
            t,
            status="ok",
            python={"cost": starts[t["target"]]["cost"] - 25, "violations": 0},
            official={"cost": starts[t["target"]]["cost"] - 25, "violations": 0},
        )
        for t in compare.workload("B")
    ]
    summary = compare.summarize("B", rows, starts)
    assert summary["complete"] and summary["gate"] is None
    assert len(summary["gap_closed_percent"]) == 8
    assert {r["percent"] for r in summary["gap_closed_percent"]} == {25}
    rows[0]["status"] = "failed"
    summary = compare.summarize("B", rows, starts)
    assert not summary["complete"]
    assert summary["gap_closed_percent"][0]["percent"] is None


@pytest.mark.parametrize(
    "field,value",
    [("start_hash", "different"), ("status", "failed"), ("selected_cost", None), ("selected", "../outside.json")],
)
def test_new_result_fails_closed(field, value):
    row = dict(status="ok", start_hash="frozen", selected="solution.json", selected_cost=12)
    compare.verify_new_result(row, {"solution_hash": "frozen"})
    row[field] = value
    with pytest.raises(ValueError):
        compare.verify_new_result(row, {"solution_hash": "frozen"})


def test_new_result_rejects_selected_cost_disagreement():
    row = dict(status="ok", start_hash="frozen", selected="solution.json", selected_cost=12)
    with pytest.raises(ValueError, match="selected cost mismatch"):
        compare.verify_new_result(row, {"solution_hash": "frozen"}, 13)
