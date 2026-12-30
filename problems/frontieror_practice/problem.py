"""Independent checker for a synthetic FrontierOR-schema orienteering fixture."""

import json
import math
from pathlib import Path

TITLE = "FrontierOR offline orienteering practice (synthetic)"
NAME = "frontieror_practice"
TARGETS = DEVELOPMENT = ("six_city",)
VALIDATION = ()
CONFIRMATION_ON_DEVELOPMENT = True
DEFAULTS = {"time": 1, "workers": 1}
INFO = {"six_city": "Synthetic six-city routing fixture, maximize prize within a travel budget of eight"}
MAXIMIZE = True
FAIL_SCORE = -1.0
PROMPT = """Improve the synthetic orienteering solver. Keep the solver CLI and output schema unchanged.
Run solver.py --problem fischetti1998 --instance PATH --output PATH --time-limit SECONDS. Read the synthetic instance JSON, and write a
solution object with objective_value, tour, visited_nodes and edges to --output. The tour begins and ends
at the depot; list every visited city once in visited_nodes, and list its consecutive tour edges.
Choose a depot-to-depot tour with at least two distinct nondepot cities and maximize prize subject to
the travel cap. The benchmark independently recomputes the prize and checks visited nodes and edges.
This fixture is not an official contest instance. Avoid tuning to a hard-coded solution."""
TASK = "Return a complete Python solver implementing the documented CLI."
RELEASE_VALIDATION_SUPPORTED = False

_COORDS = ((0, 0), (-1, 0), (3, 0), (3, 1), (4, 0), (-2, 0))
_PRIZES = (0, 4, 6, 10, 8, 9)


def instance():
    return {
        "n": len(_COORDS),
        "depot": 1,
        "t0": 8,
        "prizes": {str(i): p for i, p in enumerate(_PRIZES, 1)},
        "travel_times": {
            f"({i},{j})": abs(a[0] - b[0]) + abs(a[1] - b[1])
            for i, a in enumerate(_COORDS, 1)
            for j, b in enumerate(_COORDS, 1)
            if i < j
        },
    }


def verify(solution):
    fixture = instance()
    depot = fixture["depot"]
    cities = set(range(1, fixture["n"] + 1))
    if not isinstance(solution, dict) or set(solution) != {"objective_value", "tour", "visited_nodes", "edges"}:
        raise ValueError("invalid solution fields")
    tour = solution["tour"]
    if (
        not isinstance(tour, list)
        or not 4 <= len(tour) <= fixture["n"] + 1
        or any(type(city) is not int or city not in cities for city in tour)
        or tour[0] != depot
        or tour[-1] != depot
        or len(set(tour[:-1])) != len(tour) - 1
    ):
        raise ValueError("tour must visit distinct cities and return to the depot")
    nodes = solution["visited_nodes"]
    if (
        not isinstance(nodes, list)
        or any(type(node) is not int for node in nodes)
        or sorted(nodes) != sorted(tour[:-1])
    ):
        raise ValueError("visited nodes do not match tour")
    edges = solution["edges"]
    expected = [sorted(edge) for edge in zip(tour, tour[1:])]
    if (
        not isinstance(edges, list)
        or any(not isinstance(edge, list) or len(edge) != 2 or any(type(n) is not int for n in edge) for edge in edges)
        or sorted(sorted(edge) for edge in edges) != sorted(expected)
    ):
        raise ValueError("edges do not match tour")
    travel = sum(fixture["travel_times"][f"({a},{b})"] for a, b in expected)
    if travel > fixture["t0"]:
        raise ValueError("tour exceeds travel budget")
    prize = sum(fixture["prizes"][str(city)] for city in tour[:-1])
    claimed = solution["objective_value"]
    if type(claimed) not in (int, float) or claimed != prize:
        raise ValueError("objective does not match recomputed prize")
    return prize, travel


def evaluate(path, target):
    if target not in TARGETS:
        raise ValueError("unknown practice target")
    with Path(path).open(encoding="utf-8") as stream:
        solution = json.load(stream, parse_constant=_invalid_constant, object_pairs_hook=_unique)
    return verify(solution)[0], solution


def _invalid_constant(value):
    raise ValueError(f"nonfinite JSON value: {value}")


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def records_load():
    return {"six_city": 13}


def score(value, record):
    if not math.isfinite(value):
        return FAIL_SCORE
    return (value - record) / record


def better(a, b):
    return a > b


def beats(value, record):
    return record is not None and value > record


def validate_release(path, target, *, record=None):
    return {"ok": False, "supported": False, "error": "synthetic offline practice only", "metrics": {}}
