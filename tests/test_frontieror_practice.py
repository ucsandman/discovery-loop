import json

import pytest

from frontieror_practice import practice
from problems.frontieror_practice import problem, replay_solver, seed_solver


def answer(tour, value):
    return {
        "tour": tour,
        "visited_nodes": tour[:-1],
        "edges": [list(pair) for pair in zip(tour, tour[1:])],
        "objective_value": value,
    }


def test_valid_optimum_tour_and_reverse():
    assert problem.verify(answer([1, 3, 4, 1], 16)) == (16, 8)
    assert problem.verify(answer([1, 4, 3, 1], 16)) == (16, 8)
    assert problem.verify(seed_solver.solve(problem.instance(), 1)) == (13, 4)
    assert problem.verify(replay_solver.solve(problem.instance(), 1)) == (16, 8)


@pytest.mark.parametrize(
    "tour, prize, error",
    [
        ([1, 2, 3, 4, 1], 20, "travel budget"),
        ([1, 3, 4, 3, 1], 22, "distinct cities"),
        ([1, 3, 4, 1], 1_000_000, "recomputed prize"),
        ([1, 3, 1], 6, "distinct cities"),
        ([True, 3, 4, 1], 16, "distinct cities"),
    ],
)
def test_rejects_invalid_solutions(tour, prize, error):
    with pytest.raises(ValueError, match=error):
        problem.verify(answer(tour, prize))


def test_supplied_edges_and_nodes_are_checked(tmp_path):
    bad = answer([1, 3, 4, 1], 16)
    bad["edges"][-1] = [4, 2]
    path = tmp_path / "answer.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="edges do not match tour"):
        problem.evaluate(path, "six_city")
    bad = answer([1, 3, 4, 1], 16)
    bad["visited_nodes"] = [1, 3, 3]
    with pytest.raises(ValueError, match="visited nodes do not match tour"):
        problem.verify(bad)


def test_normal_research_path_stays_local_and_unpublishable():
    result = practice()
    assert result["baseline"]["prize"] == 13
    assert result["candidate"]["prize"] == 16
    assert result["candidate"]["travel"] == 8
    assert result["live_model_calls"] == 0
    assert not result["official_checker_run"]
    assert not result["contest_ready"]
