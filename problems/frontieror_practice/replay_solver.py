"""Trusted exhaustive replay candidate for the original local fixture. Not a contest entry."""

import argparse
import json
from pathlib import Path


def solve(instance, time_limit_s):
    depot, cap = instance["depot"], instance["t0"]
    remaining = set(range(1, instance["n"] + 1)) - {depot}
    times = instance["travel_times"]

    def distance(a, b):
        lo, hi = sorted((a, b))
        return times[f"({lo},{hi})"]

    # Tiny practice fixture only; this is not intended for official large instances.
    from itertools import permutations

    candidates = (
        (sum(instance["prizes"][str(node)] for node in path), path)
        for size in range(2, len(remaining) + 1)
        for path in permutations(sorted(remaining), size)
        if sum(distance(a, b) for a, b in zip((depot,) + path, path + (depot,))) <= cap
    )
    _, best_path = max(candidates, default=(0, ()))
    route = [depot, *best_path]
    return {
        "objective_value": sum(instance["prizes"][str(n)] for n in route),
        "visited_nodes": route,
        "edges": [list(edge) for edge in zip(route, route[1:] + [depot])],
        "tour": route + [depot],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--problem", required=True, choices=("fischetti1998",))
    parser.add_argument("--instance", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--time-limit", required=True, type=float)
    cli = parser.parse_args()
    answer = solve(json.loads(cli.instance.read_text(encoding="utf-8")), cli.time_limit)
    cli.output.write_text(json.dumps(answer, allow_nan=False), encoding="utf-8")
