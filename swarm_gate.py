"""Prespecified screen and rough planning estimates. No inference from scripted replay."""

import math
import statistics

from swarm_routes import gain

CALLS = 18
GATE_BLOCKS = 2
SECONDS = 5
FINAL_CASES = 8
GATE_SECONDS = 3 * 3600
EFFECT = 0.02
ARMS = "ABCDE"


def blocks_needed(sd):
    return max(20, math.ceil(((1.96 + 0.842) * math.sqrt(2) * sd / EFFECT) ** 2))


def screen(rows, elapsed, live):
    if [(r["arm"], r["block"]) for r in rows] != [("D", 0), ("D", 1)]:
        raise ValueError("a gate requires exactly two D blocks")
    failures = []
    for r in rows:
        label = f"block {r['block'] + 1}"
        if r["slots"] != CALLS or r["unsettled"] or any(e["status"] == "interrupted" for e in r["trace"]):
            failures.append(f"{label} incomplete")
        if r["unique_valid"] < 12 or r["gain"] < 0.01:
            failures.append(f"{label} insufficient valid improvement")
        first = max([0.0] + [e["selection_gain"] for e in r["trace"][: CALLS // 2] if e["status"] == "valid"])
        if r["gain"] <= first:
            failures.append(f"{label} early plateau")
        bound_ratio = 1 - gain(r["bound"], r["incumbent"])
        if 1 - r["gain"] < 1.02 * bound_ratio:
            failures.append(f"{label} close to lower bound")
    if sum(r["lost"] for r in rows) > 1:
        failures.append("more than one unavailable call")
    if abs(rows[0]["gain"] - rows[1]["gain"]) < 0.001:
        failures.append("indistinguishable scores")
    sd = statistics.stdev(r["gain"] for r in rows)
    result = {
        "passed": not failures,
        "failures": failures,
        "sample_sd": sd,
        "basis": "two D blocks" if live else "fixture only",
        "eligible_for_subscription": live and not failures,
    }
    if failures or not live:
        return result
    tokens = None
    if all(r["usage_complete"] for r in rows):
        tokens = sum(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows)
    for name, spread in (("estimate", sd), ("double_sd", 2 * sd)):
        blocks = blocks_needed(spread)
        calls = len(ARMS) * CALLS * blocks
        scale = calls / (GATE_BLOCKS * CALLS)
        result[name] = {
            "blocks": blocks,
            "calls": calls,
            "tokens_at_D_rate": math.ceil(tokens * scale) if tokens is not None else None,
            "hours_at_D_rate": round((elapsed * scale + blocks * (len(ARMS) + 1) * FINAL_CASES * SECONDS) / 3600, 2),
            "planned_solver_hours": round(
                blocks * ((len(ARMS) * CALLS + 1) * 4 + (len(ARMS) + 1) * FINAL_CASES) * SECONDS / 3600, 2
            ),
        }
    return result
