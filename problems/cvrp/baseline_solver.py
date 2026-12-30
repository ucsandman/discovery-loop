"""PyVRP 0.14.1 on the same staged CVRPLIB file, with nearest-integer distances."""

import argparse
import json
from pathlib import Path
from pyvrp import read, solve
from pyvrp.stop import MaxRuntime

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--time", type=float, required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    instance = read(Path("instances") / (a.target + ".vrp"), round_func="round")
    result = solve(instance, stop=MaxRuntime(a.time), seed=a.seed, collect_stats=False)
    if not result.is_feasible():
        raise ValueError("PyVRP did not find a feasible solution")
    routes = [[v.idx + 1 for v in r if v.is_client()] for r in result.best.routes()]
    Path(a.out).write_text(json.dumps({"solution": {"routes": routes}}))
