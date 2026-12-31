"""Synthetic CVRP cells, isolated worker staging and independent verification."""

import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import tempfile
import time

import isolation
from problems.cvrp import verify as checker
from research_memory import analyze_candidate
import swarm_basic
import swarm_evidence as ev

GENERATOR_SEED = 71390541
SIZES = (75, 100, 125, 150)
STARTER = ev.ROOT / "swarm_basic.py"


def instance(stream, index):
    """No dependency on benchmark caches. Domain separation keeps the streams disjoint."""
    rng = random.Random(f"{GENERATOR_SEED}/{stream}/{index}")
    n = SIZES[index % len(SIZES)]
    coords = [(500, 500)]
    centers = [(rng.randint(100, 900), rng.randint(100, 900)) for _ in range(6)]
    while len(coords) <= n:
        if index % 2:
            x, y = rng.choice(centers)
            point = (x + rng.randint(-90, 90), y + rng.randint(-90, 90))
        else:
            point = (rng.randrange(1000), rng.randrange(1000))
        if point not in coords:
            coords.append(point)
    lines = [
        "NAME : case",
        "TYPE : CVRP",
        f"DIMENSION : {n + 1}",
        "CAPACITY : 80",
        "EDGE_WEIGHT_TYPE : EUC_2D",
        "NODE_COORD_SECTION",
    ]
    lines.extend(f"{i} {x} {y}" for i, (x, y) in enumerate(coords, 1))
    lines.extend(["DEMAND_SECTION", "1 0"])
    lines.extend(f"{i} {rng.randint(2, 18)}" for i in range(2, n + 2))
    lines.extend(["DEPOT_SECTION", "1", "-1", "EOF"])
    return ("\n".join(lines) + "\n").encode()


def tree_bound(distance):
    """A connected route union spans all vertices. Prim gives a conservative lower bound."""
    import numpy as np

    costs = distance[0].copy()
    used = np.zeros(len(costs), dtype=bool)
    total = 0
    for _ in costs:
        vertex = int(np.argmin(np.where(used, 10**12, costs)))
        used[vertex] = True
        total += int(costs[vertex])
        costs = np.minimum(costs, distance[vertex])
    return total


def trusted_fixture(data, steps):
    """Only trusted replay operations run locally. No proposal is imported or interpreted."""
    distances = checker.dist_matrix(data["coords"])
    routes = swarm_basic.construct(data["demand"], data["capacity"], distances)
    for _ in range(steps):
        move = None
        for route in routes:
            path = [0, *route, 0]
            for i in range(1, len(route)):
                a, b = path[i - 1 : i + 1]
                for j in range(i + 1, len(route) + 1):
                    c, d = path[j : j + 2]
                    saving = distances[a, b] + distances[c, d] - distances[a, c] - distances[b, d]
                    if saving > 0 and (move is None or saving > move[0]):
                        move = (saving, route, i - 1, j)
        if not move:
            break
        _, route, left, end = move
        route[left:end] = reversed(route[left:end])
    return {"routes": routes}


def validate(solution, data):
    result = checker.check_instance(solution, data)
    if not result["feasible"]:
        raise ValueError("infeasible route set")
    return int(result["obj"])


def remaining(deadline):
    if deadline is not None and time.time() >= deadline - 90:
        raise TimeoutError("research window exhausted")


def solve(folder, raw, solver, config, seed, steps, deadline):
    """Only one neutral case and trusted helpers enter the worker. All raw outputs stay temporary."""
    problem = folder / "problems" / "cvrp"
    cases = problem / "instances"
    cases.mkdir(parents=True)
    path = cases / "case.vrp"
    path.write_bytes(raw)
    data = checker.load_instance_path(path, "case")
    if config["mode"] == "subscription":
        shutil.copyfile(ev.ROOT / "problems" / "cvrp" / "verify.py", problem / "verify.py")
        # The plugin helper normally falls back to a public downloader. Stage only a single-case resolver.
        (problem / "records.py").write_text(
            "from pathlib import Path\n"
            "def instance_path(name):\n"
            "    if name != 'case': raise ValueError('unexpected input')\n"
            "    return Path(__file__).parent / 'instances' / 'case.vrp'\n",
            encoding="utf-8",
        )
        out = folder / "result.json"
        remaining(deadline)
        process = isolation.run_solver(
            "cvrp",
            solver,
            "case",
            config["seconds"],
            seed,
            out,
            root=folder,
            image=config["image"],
            start_docker=False,
            deadline=min(time.time() + config["seconds"] + 5, deadline - 50),
        )
        if process.returncode:
            raise RuntimeError("worker_failed")
        solution = json.loads(out.read_bytes())
    else:
        solution = trusted_fixture(data, steps)
    if not isinstance(solution, dict):
        raise ValueError("invalid output")
    cost = validate(solution, data)
    return {"routes": solution["routes"]}, cost, tree_bound(checker.dist_matrix(data["coords"]))


def gain(costs, reference):
    return statistics.mean(1 - cost / base for cost, base in zip(costs, reference, strict=True))


class Development:
    """The arm only receives development data. Final scoring is outside this adapter."""

    def call_deadline(self):
        remaining(self.deadline)
        return min(self.deadline - 60, time.time() + 240)

    def replay(self, turn, rep, plan, view):
        direction = "two-opt"
        choice = {"share": "result", "direction": direction}
        code = f"VARIANT = {turn}\n"
        if plan.get("offer"):
            choice["adopt"] = plan["offer"]
            code += f"DONOR = {plan['offer']!r}\n"
        return {"code": code, "idea": json.dumps(choice), "padding": 1 + turn // 2 + rep % 2}

    def __init__(self, cfg, deadline):
        self.deadline = deadline
        self.inputs = [instance(cfg["stream"], i) for i in range(len(SIZES))]
        if [ev.sha(raw) for raw in self.inputs] != cfg["development_hashes"]:
            raise ValueError("development manifest changed")
        self.data = []
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "case.vrp"
            for raw in self.inputs:
                path.write_bytes(raw)
                self.data.append(checker.load_instance_path(path, "case"))

    def evaluate(self, engine, folder, config, rep, arm, turn, code_hash, steps, baseline=None):
        solver = folder / "solver.py"
        code = ev.source(solver, code_hash)
        cells = []
        elapsed = 0.0
        for raw, seed in zip(self.inputs, config["seeds"][rep], strict=True):
            remaining(self.deadline)
            start = time.monotonic()
            try:
                with tempfile.TemporaryDirectory() as name:
                    solution, cost, bound = solve(Path(name), raw, solver, config, seed, steps, self.deadline)
                cells.append({"solution": solution, "cost": cost, "bound": bound})
            except (OSError, RuntimeError, ValueError, TypeError, RecursionError, subprocess.SubprocessError):
                remaining(self.deadline)
                cells.append({"failure": "worker_or_checker_rejected"})
            elapsed += time.monotonic() - start
        ev.source(solver, code_hash)
        proof = {"binding": [ev.digest(config), rep, arm, turn, code_hash], "cells": cells}
        if config["mode"] != "subscription":
            proof["fixture_steps"] = steps
        ev.save(folder / "development.json", proof)
        result = self.measure(proof, code, baseline)
        result["solver_seconds"] = elapsed if config["mode"] == "subscription" else 0
        return result

    def measure(self, proof, code, baseline):
        cells = proof["cells"]
        valid = all("failure" not in c for c in cells)
        result = {
            "candidate_hash": ev.sha(code.encode()),
            "fingerprint": analyze_candidate(code)["fingerprint"],
            "evidence": ev.digest(proof),
            "cells": len(cells),
            "development_verified": valid,
            "valid": valid,
            "status": "valid" if valid else "invalid",
        }
        if "fixture_steps" in proof:
            result["fixture_steps"] = proof["fixture_steps"]
        if not valid:
            return {**result, "failure": "worker_or_checker_rejected"}
        costs = [c["cost"] for c in cells]
        score = gain(costs, baseline["ranks"]) if baseline else 0.0
        result.update(ranks=costs, selection_gain=score, median_gain=score, passes=score > 0)
        if baseline is None:
            result["bound"] = [c["bound"] for c in cells]
        return result

    def verify(self, folder, config, rep, arm, turn, record, baseline=None, *, exact=True):
        proof = ev.load(folder / "development.json")
        key = record["candidate_hash"]
        code = ev.source(folder / "solver.py", key)
        if proof["binding"] != [ev.digest(config), rep, arm, turn, key]:
            raise ValueError("stale CVRP evidence")
        for data, cell in zip(self.data, proof["cells"], strict=True):
            if exact and "failure" not in cell:
                if validate(cell["solution"], data) != cell["cost"]:
                    raise ValueError("CVRP cost changed")
                if baseline is None and tree_bound(checker.dist_matrix(data["coords"])) != cell["bound"]:
                    raise ValueError("CVRP bound changed")
        if any(record.get(k) != v for k, v in self.measure(proof, code, baseline).items()):
            raise ValueError("CVRP receipt mismatch")
        return code
