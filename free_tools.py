"""Reviewed comparator declarations. Published records have unknown resources."""

MISSING = "not compared with existing tools"
MATCHED = {"cvrp": "PyVRP 0.14.1 (nearest integer)", "miplib_heur": "HiGHS 1.15.1 (two threads)"}
REFERENCES = {
    "ihtc_b": "IHTP published solution",
    "circle_packing": "Packomania csqv",
    "matrix_multiplication": "Published rank",
    "miplib_open": "MIPLIB best known",
    "miplib": "MIPLIB best known",
    "pglib_opf": "PGLib published reference",
    "ihtc": "No external solver for the synthetic draws",
}


def describe(name, seconds, workers):
    return {
        "tool": MATCHED.get(name, REFERENCES.get(name, MISSING)),
        "seconds_per_case": seconds,
        "cpu_limit": 4,
        "concurrent_cases": workers,
        "method": "same Docker image, target, seed and limits"
        if name in MATCHED
        else "reference only, resources unknown",
        "status": MISSING,
    }


def summarize(evidence):
    info = evidence.get("external") or {}
    if not info.get("rows"):
        return MISSING
    return (
        f"{info['tool']} · {info['method']} · {info['seconds_per_case']}s, {info['cpu_limit']} CPU limit per worker. "
        + " | ".join(
            f"{r['target']}/{r['seed']} incumbent {r['incumbent']}, candidate {r['candidate']}, reference {r['reference']}"
            for r in info["rows"]
        )
    )


def attach(evidence, records):
    info = evidence["external"]
    name = evidence["problem"]
    paired = evidence.get("confirmation") or {}
    baseline = evidence.get("baseline") or {}
    rows = {(r["target"], r["seed"]): r.get("value") for r in baseline.get("rows", []) if not r.get("failed")}
    pairs = paired.get("pairs", [])
    if name == "ihtc_b" and not pairs:
        attempts = evidence["development"].get("candidates", [])
        if attempts:
            pairs = (attempts[-1].get("comparison") or {}).get("pairs", [])
    if name not in MATCHED and name != "ihtc_b":
        return
    results = []
    for p in pairs:
        t, s = p["target"], p["seed"]
        ref = records.get(t) if name == "ihtc_b" else rows.get((t, s))
        if ref is not None:
            results.append(
                dict(
                    target=t,
                    seed=s,
                    incumbent=p.get("incumbent_value"),
                    candidate=p.get("candidate_value"),
                    reference=ref,
                )
            )
    if results:
        info.update(
            rows=results, status="matched" if name in MATCHED and len(results) == len(pairs) else "reference only"
        )
