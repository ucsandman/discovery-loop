"""Offline Looped-RSI mechanics fixture; no provider, solver subprocess or live run I/O.

Only trusted built-in decomposition data is used. This is not a new solver
generation path, promotion mechanism, statistical trial, or record attempt.
"""
from __future__ import annotations

import hashlib
import json
import statistics

import evaluation
from problems.matrix_multiplication import problem, seed_solver, verify

TARGETS = ("2", "3", "4")
SEED_COUNT = 3
BASE_SEED = 10_000
MIN_EFFECT = 0.0001
MAX_SOURCES = 2


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def fixture():
    """Return fresh data for one deliberately constructed development population."""
    parent = {"2": seed_solver.factors_for(2),
              "3": seed_solver.naive_factors(3),
              "4": seed_solver.naive_factors(4)}
    sources = [
        {"2": seed_solver.factors_for(2), "3": seed_solver.factors_for(3), "4": []},
        {"2": seed_solver.factors_for(2), "3": [], "4": seed_solver.factors_for(4)},
    ]
    return parent, sources


def _rows(artifact, references):
    if set(artifact) != set(TARGETS):
        raise ValueError("artifact must contain exactly the frozen development targets")
    rows = []
    for cell in evaluation.build_matrix(TARGETS, SEED_COUNT, BASE_SEED):
        target = cell["target"]
        result = verify.check(artifact[target], int(target))
        if result["feasible"]:
            rows.append(dict(cell, value=result["rank"]))
        else:
            rows.append(dict(cell, error="exact_verification_failed"))
    return evaluation.score_rows(problem, references, rows)


def _compare(parent_rows, candidate_rows):
    return evaluation.compare_paired(
        parent_rows, candidate_rows, min_effect=MIN_EFFECT, min_seeds=SEED_COUNT,
        policy=problem.COMPARISON_POLICY,
    )


def _packet(parent, sources, references):
    """Construct bounded proposal evidence from real verifier receipts, never claims."""
    if len(sources) > MAX_SOURCES:
        raise ValueError("fixture source budget exceeded")
    parent_rows = _rows(parent, references)
    if any(row["failed"] for row in parent_rows):
        raise ValueError("parent must be independently verified on every development cell")
    evidence = []
    outcomes = []
    verified_sources = {}
    for source in sources:
        source_hash = _digest(source)
        if source_hash in verified_sources:
            raise ValueError("duplicate fixture source")
        comparison = _compare(parent_rows, _rows(source, references))
        verified_sources[source_hash] = source
        outcomes.append({
            "candidate_hash": source_hash,
            "development_verified": comparison["candidate_failures"] == 0,
            "candidate_failures": comparison["candidate_failures"],
            "passes_development_gate": comparison["passes"],
            "median_gain": comparison["median_gain"],
        })
        # Only globally rejected sources are partial-evidence inputs. They are
        # not parents (even if a particular rejected source is fully feasible).
        if comparison["passes"]:
            continue
        for target in TARGETS:
            cells = [p for p in comparison["pairs"] if p["target"] == target]
            if (len(cells) != SEED_COUNT or
                any(p["candidate_failed"] or p["incumbent_failed"] or p["gain"] <= 0 for p in cells)):
                continue
            evidence.append({
                "candidate_hash": source_hash,
                "target": target,
                "factor_hash": _digest(source[target]),
                "candidate_development_verified": comparison["candidate_failures"] == 0,
                "candidate_failures": comparison["candidate_failures"],
                "verified_cells": len(cells),
                "median_gain": statistics.median(p["gain"] for p in cells),
            })
    packet = {
        "schema": "offline_factor_consolidation_fixture_v1",
        "parent": {"artifact_hash": _digest(parent), "development_verified": True},
        "development_matrix": evaluation.build_matrix(TARGETS, SEED_COUNT, BASE_SEED),
        "partial_evidence": sorted(evidence, key=lambda e: (e["target"], e["candidate_hash"])),
        "source_outcomes": sorted(outcomes, key=lambda o: o["candidate_hash"]),
        "source_budget": MAX_SOURCES,
        "reference_hash": _digest(references),
        "min_effect": MIN_EFFECT,
    }
    return packet, parent_rows, verified_sources


def _proposal(packet, parent, verified_sources):
    """Select a target-local composition from verified references only."""
    result = dict(parent)
    selected = []
    for target in TARGETS:
        candidates = [e for e in packet["partial_evidence"] if e["target"] == target]
        if not candidates:
            continue
        winner = min(candidates, key=lambda e: (-e["median_gain"], e["candidate_hash"]))
        source = verified_sources[winner["candidate_hash"]]
        if _digest(source) != winner["candidate_hash"]:
            raise ValueError("evidence source hash mismatch")
        factors = source[target]
        if _digest(factors) != winner["factor_hash"]:
            raise ValueError("evidence factor hash mismatch")
        result[target] = factors
        selected.append({"target": target, "factor_hash": winner["factor_hash"],
                         "candidate_hash": winner["candidate_hash"]})
    return result, selected


def run_fixture():
    parent, sources = fixture()
    references = problem.records_load()
    packet, parent_rows, verified_sources = _packet(parent, sources, references)
    frozen_hash = _digest(packet)
    source_hash = _digest([parent, sources, references])
    # Equal fixture evaluation allowance: both arms receive one independently
    # verified final artifact after the same frozen development search/evidence.
    # Control preserves the verified parent; scripted treatment composes pieces.
    proposal, selected = _proposal(packet, parent, verified_sources)
    result = {
        "mode": "fixture_only",
        "population_packet": packet,
        "population_packet_hash": frozen_hash,
        "proposal": {"parent_hash": packet["parent"]["artifact_hash"], "selected": selected},
        "arms": {},
        "shared_development_cells": len(parent_rows) * (1 + len(sources)),
        "model_calls": 0,
        "production_changes": False,
        "release_holdout_used": False,
        "limitations": [
            "Known exact decomposition data, not generated programs or research results.",
            "The control is scripted; this is not evidence of a model or swarm effect.",
            "Repeated deterministic cells test the gate, not statistical independence.",
            "No sealed holdout, promotion, publication or cost claim beyond zero model calls.",
        ],
    }
    for name, artifact in (("no_consolidation", parent), ("consolidation", proposal)):
        rows = _rows(artifact, references)
        comparison = _compare(parent_rows, rows)
        result["arms"][name] = {
            "artifact_hash": _digest(artifact),
            "development_verified": comparison["candidate_failures"] == 0,
            "candidate_failures": comparison["candidate_failures"],
            "passes_development_gate": comparison["passes"],
            "verified_ranks": {r["target"]: r["value"] for r in rows if not r["failed"]},
            "best_target_gain": comparison["selection_gain"],
            "record_breaks": sorted({r["target"] for r in rows if not r["failed"]
                                     and problem.beats(r["value"], references[r["target"]])}),
            "assessment_cells": len(rows),
            "promotion_attempted": False,
        }
    if _digest(packet) != frozen_hash or _digest([parent, sources, references]) != source_hash:
        raise RuntimeError("frozen fixture inputs mutated")
    return result


if __name__ == "__main__":
    print(json.dumps(run_fixture(), indent=2, sort_keys=True))
