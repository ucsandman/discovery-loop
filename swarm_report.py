"""Post-run statistics. No report data is read by the proposal path."""

from collections import Counter
import random
import statistics

import swarm_evidence as ev
from research_state import read_json


def summarize(arm):
    rows = arm.events
    valid = [e for e in rows if e["status"] == "valid"]
    improved = [e for e in valid if e["passes"]]
    best = max(improved, key=lambda e: e["selection_gain"], default=arm.base)
    counts = Counter(e["status"] for e in rows)
    # Compute intersection only after all peers have finished. Never return it to an island.
    seen = {}
    for e in rows:
        if e.get("fingerprint"):
            seen.setdefault(e["fingerprint"], set()).add(e["agent"])
    ledgers = [ledger.snapshot() for ledger in arm.ledgers.values()]
    attempts = [
        a
        for home in arm.homes.values()
        for a in read_json(home / "routing.json", {}).get("attempts", [])
        if a["physical"]
    ]
    charged = round(sum(b["spent"] + b["reserved"] for b in ledgers), 8)
    usage = Counter()
    for a in attempts:
        for key in ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens"):
            if key in a["usage"]:
                usage[key] += a["usage"][key]
    return {
        "arm": arm.arm,
        "block": arm.rep,
        "incumbent": arm.base["ranks"],
        "ranks": best["ranks"],
        "best_hash": best["candidate_hash"],
        "gain": best["selection_gain"],
        "first_seconds": improved[0]["elapsed"] if improved and arm.live else None,
        "first_slot": improved[0]["turn"] + 1 if improved else None,
        "seconds": max(e.get("elapsed", 0) for e in rows),
        "unique_valid": len({e["fingerprint"] for e in valid}),
        "duplicates": counts["duplicate"],
        "shared_asts": sum(len(peers) > 1 for peers in seen.values()),
        "invalid": counts["invalid"],
        "lost": counts["unavailable"] + counts["interrupted"],
        "slots": len(rows),
        "physical_calls": len(attempts),
        "usage": dict(usage),
        "reported_units": sum(b["reported_cost"] for b in ledgers),
        "charged_units": charged,
        "unsettled": sum(b["unsettled_calls"] for b in ledgers),
        "gain_per_unit": best["selection_gain"] / charged if charged else None,
        "cash_billed": None if arm.live else 0,
        "review_calls": 0,
        "retro_calls": 0,
        "checks": sum("rechecked" in e for e in rows),
        "check_seconds": sum(e.get("check_seconds", 0) for e in rows),
        "messages": sum("sent" in e for e in rows),
        "adoptions": sum("adopted" in e["plan"] for e in rows),
        "communication_bytes": sum(e.get("communication_bytes", 0) for e in rows),
        "prompt_bytes": sum(e["prompt_bytes"] for e in rows),
        "solver_seconds": sum(e.get("solver_seconds", 0) for e in rows),
        "reference_seconds": arm.base["solver_seconds"],
        "evaluations": sum("evidence" in e for e in rows),
        "cells": sum(e.get("cells", 0) for e in rows),
        "by_agent": dict(Counter(str(e["agent"]) for e in rows)),
        "trace": [
            {
                key: e[key]
                for key in (
                    "turn",
                    "agent",
                    "status",
                    "direction",
                    "fingerprint",
                    "proposal_hash",
                    "rejection",
                    "reason",
                    "failure",
                    "plan",
                    "candidate_hash",
                    "evidence",
                    "selection_gain",
                    "ranks",
                    "read_ids",
                    "sent",
                    "rechecked",
                    "choice",
                    "acquired",
                    "prompt_hash",
                )
                if key in e
            }
            for e in rows
        ],
    }


def interval(deltas):
    rng = random.Random(731)
    samples = sorted(statistics.mean(rng.choices(deltas, k=len(deltas))) for _ in range(2000))
    return {
        "blocks": len(deltas),
        "mean": statistics.mean(deltas),
        "percentile95": [samples[49], samples[1949]] if len(deltas) > 1 else None,
        "paired": deltas,
    }


def learning(rows):
    """Development-only diagnostics after all arms finish. Never used to construct prompts."""
    operations = {}
    directions = {}
    failures = Counter()
    advances = []
    offers = adopted = improved_after_adoption = 0
    for row in rows:
        gains = {}
        for event in row["trace"]:
            plan = event["plan"]
            parents = list(plan["parent_hashes"])
            offers += int("offer" in plan)
            if "adopted" in plan:
                parents.append(plan["adopted"])
                adopted += 1
            outcome = event["status"]
            if outcome == "valid":
                # The frozen starter has zero gain. Compare with the strongest actual input.
                gain = event["selection_gain"]
                delta = gain - max(gains.get(key, 0.0) for key in parents)
                gains[event["candidate_hash"]] = gain
                outcome = "beat_parents" if delta > 0 else "no_advance"
                if delta > 0:
                    improved_after_adoption += int("adopted" in plan)
                    advances.append(
                        {
                            "block": row["block"],
                            "turn": event["turn"],
                            "agent": event["agent"],
                            "candidate": event["candidate_hash"],
                            "delta": delta,
                            "evidence": event["evidence"],
                        }
                    )
            else:
                failures[event.get("failure") or event.get("reason") or outcome] += 1
            for table, tag in ((operations, plan["operator"]), (directions, event.get("direction", "unlabeled"))):
                table.setdefault(tag, Counter())[outcome] += 1
    return {
        "operators": {k: dict(v) for k, v in operations.items()},
        "directions": {k: dict(v) for k, v in directions.items()},
        "failure_counts": dict(failures),
        "advances": advances,
        "offered_turns": offers,
        "reported_adoptions": adopted,
        "beat_parents_after_adoption": improved_after_adoption,
    }


def review(cfg, rows):
    """Expose the allocation and every imbalance. Never equalize by dropping an attempt."""
    work = ("slots", "physical_calls", "evaluations", "cells", "charged_units", "lost", "unsettled")
    differences = []
    costs = []
    for block in range(cfg["replicates"]):
        group = [r for r in rows if r["block"] == block]
        if len({tuple(r["incumbent"]) for r in group}) != 1:
            raise ValueError("unmatched reference scores")
        unequal = {k: {r["arm"]: r[k] for r in group} for k in work if len({r[k] for r in group}) > 1}
        if unequal:
            differences.append({"block": block, "by_arm": unequal})
        costs.append(
            {
                "block": block,
                "by_arm": {
                    r["arm"]: {
                        "solver_seconds": r["solver_seconds"],
                        "input_tokens": r["usage"].get("input_tokens") if r["usage_complete"] else None,
                        "output_tokens": r["usage"].get("output_tokens") if r["usage_complete"] else None,
                        "reported_units": r["reported_units"],
                        "charged_units": r["charged_units"],
                    }
                    for r in group
                },
            }
        )
    by_arm = {}
    for arm in cfg["strategies"]:
        group = [r for r in rows if r["arm"] == arm]
        by_arm[arm] = learning(group)
        by_arm[arm]["usage"] = {
            k: sum(r[k] for r in group)
            for k in ("prompt_bytes", "communication_bytes", "solver_seconds", "check_seconds")
        }
        for k in ("input_tokens", "output_tokens", "cached_input_tokens"):
            by_arm[arm]["usage"][k] = (
                sum(r["usage"][k] for r in group)
                if all(r["usage_complete"] and k in r["usage"] for r in group)
                else None
            )
    next_checks = []
    if differences or any(r["lost"] or r["unsettled"] for r in rows):
        next_checks.append("Investigate unmatched work and failed calls before comparing efficiency.")
    if any(r["invalid"] for r in rows):
        next_checks.append("Inspect rejected mutations by operator and failure category.")
    if any(r["duplicates"] for r in rows):
        next_checks.append("Compare repeated structures and skipped evaluations by arm.")
    if "C" in by_arm:
        next_checks.append("Review offered sources and parent gains. Reported adoption alone cannot establish benefit.")
    return {
        "development_only": True,
        "by_arm": by_arm,
        "unequal_blocks": differences,
        "realized_costs": costs,
        "next_checks": next_checks or ["Review how often later proposals beat their parents."],
    }


def compare(cfg, rows):
    expected = {(arm, i) for arm in cfg["strategies"] for i in range(cfg["replicates"])}
    index = {(row["arm"], row["block"]): row for row in rows}
    if not expected or set(index) != expected or len(index) != len(rows):
        raise ValueError("missing or repeated matched arm")
    totals = {}
    for arm in cfg["strategies"]:
        group = [row for row in rows if row["arm"] == arm]
        totals[arm] = {
            key: sum(r[key] for r in group)
            for key in (
                "slots",
                "evaluations",
                "cells",
                "unique_valid",
                "duplicates",
                "shared_asts",
                "invalid",
                "lost",
                "messages",
                "adoptions",
                "communication_bytes",
                "checks",
                "physical_calls",
                "charged_units",
                "reported_units",
                "solver_seconds",
            )
        }
        totals[arm]["mean_gain"] = statistics.mean(r["gain"] for r in group)
    contrasts = {}
    if cfg["strategies"] == "ABCD":
        for other in "ABD":
            contrasts["C-" + other] = interval(
                [index["C", i]["gain"] - index[other, i]["gain"] for i in range(cfg["replicates"])]
            )
    complete = all(not (r["lost"] or r["unsettled"]) and r["slots"] == cfg["calls"] for r in rows)
    matched = (
        complete
        and len(cfg["strategies"]) > 1
        and all(r["cells"] for r in rows)
        and all(
            len({(r["physical_calls"], r["cells"], r["charged_units"]) for r in rows if r["block"] == i}) == 1
            for i in range(cfg["replicates"])
        )
    )
    return {
        "run": cfg["run"],
        "mode": cfg["mode"],
        "fixture": cfg["fixture"],
        "config_hash": ev.digest(cfg),
        "model": cfg["model"]["model"],
        "calls": cfg["calls"],
        "seconds": cfg["seconds"],
        "blocks": cfg["replicates"],
        "unit_cap_per_arm_block": round(cfg["unit"] * cfg["calls"], 8),
        "complete": complete,
        "matched_counts_and_charges": matched,
        "interpretation": (
            "Scripted outcomes. No evidence of solver improvement."
            if cfg["fixture"]
            else "Development feasibility pilot. Equal reservations do not establish equal subscription consumption."
        ),
        "totals": totals,
        "contrasts": contrasts,
        **({"research": review(cfg, rows)} if cfg.get("benchmark") == "synthetic-cvrp" else {}),
        "rows": rows,
    }


def dashboard(root):
    base = root / "runs" / "swarm"
    studies = []
    rejected = 0
    if base.resolve() != base or not base.is_dir():
        return {"studies": [], "rejected": 0}
    for path in sorted(base.glob("*/comparison.json")):
        try:
            if path.resolve() != path or path.stat().st_size > 8_000_000:
                raise ValueError("invalid comparison file")
            study = ev.load(path)
            manifest = ev.load(path.parent / "manifest.json")
            if study["config_hash"] != ev.digest(manifest):
                raise ValueError("comparison manifest mismatch")
            if manifest.get("benchmark") == "synthetic-cvrp" and manifest["version"] >= 3:
                from swarm_cvrp import completion

                if ev.load(path.parent / "completed.json") != completion(path.parent, study):
                    raise ValueError("changed comparison")
            studies.append(study)
        except (OSError, TypeError, KeyError, ValueError):
            rejected += 1
    return {"studies": studies, "rejected": rejected}
