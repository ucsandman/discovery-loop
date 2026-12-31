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
PILOT = "CE"
# Two-sided paired t test, alpha .05, 80% power. (critical t, detectable paired SDs).
SENSITIVITY = {10: (2.26215716, 0.99600137), 20: (2.09302405, 0.66044165)}


def blocks_needed(sd):
    # Round up to complete 10-block designs. The two D draws give a rough proxy only.
    return max(20, 10 * math.ceil(((1.96 + 0.842) * math.sqrt(2) * sd / EFFECT) ** 2 / 10))


def budget(blocks, arms=PILOT):
    calls = len(arms) * CALLS * blocks
    dev = (calls + blocks) * 4
    assessment = (len(arms) + 1) * FINAL_CASES * blocks
    return {
        "blocks": blocks,
        "calls": calls,
        "development_cells": dev,
        "final_cell_cap": assessment,
        "planned_solver_hours": round((dev + assessment) * SECONDS / 3600, 3),
    }


def pilot_assessment(report):
    """Read once after final scoring. This decision is never a search input."""
    paired = report["contrasts"]["C-E"]["paired"]
    n = len(paired)
    critical, detectable = SENSITIVITY[n]
    mean, sd = statistics.mean(paired), statistics.stdev(paired)
    margin = critical * sd / math.sqrt(n)
    result = {
        "paired_sd": sd,
        "mean": mean,
        "minimum_worthwhile": EFFECT,
        "detectable_paired_sds": detectable,
        "interval95": None,
    }
    if report["fixture"]:
        result["decision"] = "scripted equipment check only"
    elif not report["matched_counts_and_charges"]:
        result["decision"] = "inconclusive under unequal or incomplete work"
    elif not sd:
        result["decision"] = "inconclusive with zero observed variance"
    else:
        result["interval95"] = [mean - margin, mean + margin]
        if n == 10:
            result["decision"] = "exploratory only"
        elif mean + margin < EFFECT:
            result["decision"] = "worthwhile effect rejected"
        elif mean - margin > 0 and mean >= EFFECT:
            result["decision"] = "candidate for independent replication under matched caps"
        else:
            result["decision"] = "inconclusive"
    return result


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

    def forecast(blocks):
        plan = budget(blocks)
        scale = plan["calls"] / (GATE_BLOCKS * CALLS)
        return {
            **plan,
            "tokens_at_D_rate": math.ceil(tokens * scale) if tokens is not None else None,
            "hours_at_D_rate": round((elapsed * scale + plan["final_cell_cap"] * SECONDS) / 3600, 2),
        }

    result["estimate"] = forecast(blocks_needed(sd))
    result["double_sd"] = forecast(blocks_needed(2 * sd))
    result["pilot_options"] = [
        {
            **forecast(n),
            "detectable_paired_sds": factor,
            "detectable_gain_at_D_proxy": factor * math.sqrt(2) * sd if sd else None,
        }
        for n, (_, factor) in SENSITIVITY.items()
    ]
    return result
