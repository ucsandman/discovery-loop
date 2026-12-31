"""Frozen matrix development evidence. No confirmation, queue, release or solver imports."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess

import evaluation
import isolation
from problems.matrix_multiplication import problem
from research_memory import analyze_candidate, mentions_target
from research_state import atomic_json, read_json

ROOT = Path(__file__).resolve().parent
NAME = "matrix_multiplication"
TARGETS = ["2", "3", "4"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode())


def save(path, data):
    atomic_json(path, {"sha256": digest(data), "data": data})


def load(path):
    item = read_json(path)
    if not isinstance(item, dict) or digest(item.get("data")) != item.get("sha256"):
        raise ValueError("checkpoint integrity failure")
    return item["data"]


def source(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing or linked solver")
    data = path.read_bytes()
    if sha(data) != expected:
        raise ValueError("solver hash changed")
    return data.decode("utf-8")


def safe_code(code, hidden):
    # An absolute path in generated source must not become shared prompt context.
    return (
        isinstance(code, str)
        and 0 < len(code.encode("utf-8")) <= 64000
        and not any(mentions_target(code, target) for target in hidden)
        and not re.search(
            r"(?i)(?:[a-z]:[\\/]|\\\\|(?<![\w/])/(?:[\w.-]+/)+|~/|\.\.[/\\]|"
            r"\b(?:holdout|sealed|confirmation)\b)",
            code,
        )
    )


def config(run_id, strategies, replicates, calls, seconds, pilot, *, fixture="overlap"):
    import model_registry

    if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", run_id) or strategies not in ("ABCD", "A", "B", "C", "D"):
        raise ValueError("invalid experiment name or strategy")
    if not (1 <= replicates <= 32 and 1 <= calls <= 60 and 1 <= seconds <= 300):
        raise ValueError("invalid allocation")
    manifest = evaluation.build_manifest(problem, NAME)
    if (
        manifest["development"] != TARGETS
        or manifest["concealed"]
        or getattr(problem, "HOLDOUT", ())
        or problem.COMPARISON_POLICY != "per_target_pareto"
    ):
        raise ValueError("matrix development contract changed")
    model = model_registry.model_spec("astra")
    image = None
    unit = 0.15 if pilot else 0
    disabled = []
    if pilot:
        schedule = read_json(ROOT / "night.json")
        route = model_registry.routing_config(schedule)
        disabled = route["disabled_families"]
        if (
            "astra" not in route["chain"]
            or model["family"] in disabled
            or "astra" not in model_registry.policy_chain(route["policy"], route["chain"], "astra")
        ):
            raise ValueError("subscription route is disabled")
        slot = next((s for s in schedule["slots"] if s.get("id") == "matmul-research"), {})
        cap = min(slot.get("slot_budget_usd", 0), schedule["night"]["provider_caps_usd"].get("astra", 0), 12)
        if unit > slot.get("per_call_budget_usd", 0) or unit * calls * len(strategies) * replicates > cap + 1e-9:
            raise ValueError("pilot exceeds matrix slot allowance")
        ready = isolation.preflight(start_docker=False)
        image = ready["details"].get("image_id")
        if not ready["ok"] or not image:
            raise RuntimeError("existing isolated Docker worker is required")
    files = [
        "swarm.py",
        "swarm_board.py",
        "swarm_evidence.py",
        "swarm_report.py",
        "island_evolution.py",
        "evaluation.py",
        "isolation.py",
        "research_memory.py",
        "research_state.py",
        "postmortem.py",
        "loop.py",
        "providers.py",
        "routing.py",
        "model_registry.py",
        *[
            f"problems/{NAME}/{f}"
            for f in ("problem.py", "records.py", "records.json", "verify.py", "seed_solver.py", "crossover.py")
        ],
    ]
    return {
        "version": 1,
        "run": run_id,
        "mode": "subscription" if pilot else "synthetic replay",
        "fixture": None if pilot else fixture,
        "strategies": strategies,
        "replicates": replicates,
        "calls": calls,
        "seconds": seconds,
        "workers": 1,
        "model": model if pilot else {"alias": "script", "model": "script", "family": "offline"},
        "unit": unit,
        "disabled": disabled,
        "image": image,
        "records": problem.records_load(),
        "matrices": [evaluation.build_matrix(TARGETS, 3, 10000 + 3 * i) for i in range(replicates)],
        "incumbent": sha((ROOT / f"best-{NAME}/solver.py").read_bytes()),
        "sources": {name: sha((ROOT / name).read_bytes()) for name in files},
    }


def fixture_runner(padding):
    """Replay trusted test certificates. The proposed Python is inert and never imported or run."""
    from problems.matrix_multiplication.seed_solver import factors_for

    def run(_name, _solver, target, _budget, _seed, output, **_kwargs):
        factors = factors_for(int(target))
        if target == "3":
            if padding < 0:
                factors = []
            else:
                factors += [[[[0] * 3 for _ in range(3)]] * 3] * padding
        Path(output).write_text(json.dumps({"factors": factors}, separators=(",", ":")), encoding="utf-8")
        return subprocess.CompletedProcess([], 0)

    return run


def cell_path(folder, cell):
    return folder / f"{cell['target']}-seed{cell['seed']}.json"


def evaluate(engine, folder, config, rep, arm, turn, code_hash, padding, baseline=None):
    from functools import partial

    solver = folder / "solver.py"
    code = source(solver, code_hash)
    matrix = config["matrices"][rep]
    live = config["mode"] == "subscription"
    runner = (
        partial(isolation.run_solver, image=config["image"], start_docker=False) if live else fixture_runner(padding)
    )
    rows = engine.evaluate_matrix(str(solver), matrix, config["seconds"], str(folder), 1, runner)
    source(solver, code_hash)
    cells = []
    for key, row in zip(matrix, rows, strict=True):
        path = cell_path(folder, key)
        cell = {**key, "value": row.get("value"), "output": sha(path.read_bytes()) if path.is_file() else None}
        if row.get("error"):
            # Never forward raw exception text, solver stderr or an output path.
            cell["failure"] = "output_rejected" if path.is_file() and not row.get("returncode") else "worker_failed"
        cells.append(cell)
    proof = {"config": digest(config), "block": rep, "arm": arm, "turn": turn, "solver": code_hash, "cells": cells}
    save(folder / "development.json", proof)
    result = measure(proof, code, config, baseline)
    result["solver_seconds"] = sum(row["secs"] for row in rows) if live else 0
    return result


def measure(proof, code, config, baseline):
    rows = [{**c, "error": "failed"} if c["value"] is None else c for c in proof["cells"]]
    scored = evaluation.score_rows(problem, config["records"], rows)
    valid = all(not row["failed"] for row in scored)
    result = {
        "candidate_hash": proof["solver"],
        "evidence": digest(proof),
        "status": "valid" if valid else "invalid",
        "fingerprint": analyze_candidate(code)["fingerprint"],
        "valid": valid,
        "development_verified": valid,
        "cells": len(rows),
    }
    if not valid:
        result["failure"] = next(row["failure"] for row in scored if row["failed"])
    if valid:
        result["ranks"] = [statistics.median(r["value"] for r in rows if r["target"] == t) for t in TARGETS]
        if baseline is None:
            result.update(selection_gain=0.0, median_gain=0.0, passes=False, reference=scored)
        else:
            paired = evaluation.compare_paired(baseline["reference"], scored, 0.0001, policy=problem.COMPARISON_POLICY)
            result.update({key: paired[key] for key in ("selection_gain", "median_gain", "passes")})
    return result


def verify(folder, config, rep, arm, turn, record, baseline=None, *, exact=True):
    """Rebind to the local slot, matrix and solver. Never use model-supplied ranks."""
    proof = load(folder / "development.json")
    matrix = config["matrices"][rep]
    if (
        digest(proof) != record["evidence"]
        or proof["config"] != digest(config)
        or (proof["block"], proof["arm"], proof["turn"]) != (rep, arm, turn)
        or proof["solver"] != record["candidate_hash"]
        or len(proof["cells"]) != len(matrix)
    ):
        raise ValueError("stale or mismatched development evidence")
    code = source(folder / "solver.py", proof["solver"])
    for key, cell in zip(matrix, proof["cells"], strict=True):
        path = cell_path(folder, key)
        if (
            any(cell[k] != v for k, v in key.items())
            or path.is_symlink()
            or (sha(path.read_bytes()) if path.is_file() else None) != cell["output"]
        ):
            raise ValueError("development output changed")
        if exact and cell["value"] is not None and problem.evaluate(path, key["target"])[0] != cell["value"]:
            raise ValueError("development rank changed")
    measured = measure(proof, code, config, baseline)
    if any(record.get(key) != value for key, value in measured.items()):
        raise ValueError("development measurement changed")
    return code
