"""Trusted replay baseline for the original local fixture. Not a contest entry."""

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

    route = [depot]
    travel = 0
    while remaining:
        here = route[-1]
        options = [node for node in remaining if travel + distance(here, node) + distance(node, depot) <= cap]
        if not options:
            break
        node = min(options, key=lambda n: (distance(here, n), n))
        travel += distance(here, node)
        route.append(node)
        remaining.remove(node)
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
