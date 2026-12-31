"""Ask for one search change. Only aggregate neighborhood telemetry leaves the run."""

from pathlib import Path
import sys
import json
import argparse
import csv
from collections import Counter, defaultdict
import re

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from problems.ihtc_b.certificate import RUNS, sha, instance, official
from problems.ihtc.verify import check
from providers import call_model
from research_state import BudgetLedger, atomic_json


def changes(solution, start):
    def assignments(s):
        patients = {
            p["id"]: (p["admission_day"], p["room"], p["operating_theater"])
            for p in s["patients"]
            if p["admission_day"] != "none"
        }
        nurses = {(r, a["day"], a["shift"]): n["id"] for n in s["nurses"] for a in n["assignments"] for r in a["rooms"]}
        return patients, nurses

    after, nurses = assignments(solution)
    before, old = assignments(start)
    diff = {}
    for j, name in enumerate(["date", "room", "theater"]):
        diff[name + "_changes"] = sum(
            before.get(k, (None,) * 3)[j] != after.get(k, (None,) * 3)[j] for k in before.keys() | after.keys()
        )
    diff["nurse_changes"] = sum(old.get(k) != nurses.get(k) for k in old.keys() | nurses.keys())
    return diff


def measure(folder):
    """Recheck saved end points without any model call. Keep cost-neutral moves separate."""
    table = {r["solution_hash"]: r for r in json.loads((RUNS / "ranking.json").read_bytes())}
    moves = defaultdict(Counter)
    records = []
    for path in sorted(folder.glob("*/checkpoint.json")):
        r = json.loads(path.read_bytes())
        t = r["target"]
        row = table.get(r["start_hash"]) or json.loads((path.parent / "reference.json").read_bytes())
        if row["solution_hash"] != r["start_hash"]:
            raise ValueError("reference changed")
        if row["target"] != t or path.parent.name != t or not re.fullmatch(r"schedule-\d+\.json", r["file"]):
            raise ValueError("invalid checkpoint")
        data = (path.parent / r["file"]).read_bytes()
        original = r.get("continuation", {}).get("sha256", r["start_hash"])
        if not re.fullmatch(r"[0-9a-f]{64}", original):
            raise ValueError("invalid start hash")
        raw = (RUNS / "sources" / (original + ".json")).read_bytes()
        if sha(raw) != original or sha(data) != r["file_hash"]:
            raise ValueError("changed schedule")
        s = json.loads(data)
        local = check(instance(t), s)
        cpp = official(t, s)
        if cpp["violations"] or local["cost"] != cpp["cost"] or local["cost"] != r["cost"]:
            raise ValueError("endpoint disagreement " + t)
        atomic_json(path.parent / "endpoint.json", dict(python=dict(violations=0, **local), official=cpp))
        record = dict(
            run=folder.name,
            kind=r["kind"],
            target=t,
            author=row["author"],
            day=row["downloaded"],
            start=r["initial"],
            final=r["cost"],
            best=row["best"],
            seconds=round(r["elapsed"], 3),
            threads=r["threads"],
            seeds=" ".join(str(c["seed"]) for c in r["chunks"]),
            steps=r["subproblems"],
            rate=round(r["rate"], 2),
            checks=r["checks"],
            official_cost=cpp["cost"],
            hard=cpp["violations"],
            **changes(s, json.loads(raw)),
            solver_hash=r["solver_hash"],
            start_hash=original,
            published_hash=r["start_hash"],
            final_hash=r["file_hash"],
        )
        print(
            t,
            record["start"],
            record["final"],
            record["best"],
            record["seconds"],
            record["steps"],
            record["rate"],
            record["date_changes"],
            record["room_changes"],
            record["theater_changes"],
            record["nurse_changes"],
            flush=True,
        )
        records.append(record)
        for kind, stats in r["moves"].items():
            moves[kind].update(stats)
    if not records:
        raise ValueError("no checkpoints")
    with (folder / "endpoints.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    atomic_json(folder / "neighborhoods.json", moves)
    print(
        "verified endpoints",
        len(records),
        "steps",
        sum(r["steps"] for r in records),
        "checks",
        sum(r["checks"] for r in records),
    )
    for k, v in sorted(moves.items()):
        print(k, v["steps"], round(v["steps"] / v["seconds"], 2), v["gain_units"], v["UNKNOWN"], v["INFEASIBLE"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["calibrate", "screen"])
    ap.add_argument("run_id")
    ap.add_argument("--measure-only", action="store_true")
    a = ap.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", a.run_id):
        ap.error("invalid id")
    folder = RUNS / a.mode / a.run_id
    if a.measure_only:
        return measure(folder)
    report = {}
    for path in folder.glob("*/checkpoint.json"):
        r = json.loads(path.read_bytes())
        report[r["target"]] = {
            k: [v["steps"], round(v["steps"] / v["seconds"], 2), v.get("gain_units", 0), v.get("UNKNOWN", 0)]
            for k, v in r["moves"].items()
        }
    if not report:
        raise ValueError("no work to review")
    extra = (
        "Ward exchanges patients in two occupied rooms at fixed dates and theaters. Surgeon releases related delayed operations. Both require strict improvement. Roster spans 1-4 shifts. "
        if any("ward" in v for v in report.values())
        else "Roster uses 1-4 shifts. "
    )
    prompt = (
        "IHTP 2024 published-start CP-SAT LNS. One worker per target. Theater repacks a day. Beds changes rooms; admission changes admission, room and theater with fixed nurses; joint samples 2-3 rooms, 4 patients plus a deferred patient, dates +/- 1 to 4 days, and 3 on-duty nurses per affected shift. Keep only non-worsening moves. "
        + extra
        + "These are "
        + a.mode
        + " data, by target then neighborhood [steps,steps/s,cost units recovered,solver unknowns]. "
        + json.dumps(report)
        + " Suggest exactly ONE targeted neighborhood change for a strict gain on a polished solution, with a measurable test. 90 words, no code."
    )
    ledger = BudgetLedger(RUNS / "idea-budget.json", 20)
    result = call_model(prompt, provider="astra", max_cost=2, timeout=180, ledger=ledger, purpose="generation")
    out = dict(
        observations=report,
        advice=result.get("text"),
        error=result.get("error"),
        model=result.get("model"),
        spent=ledger.spent,
    )
    atomic_json(folder / "ideas.json", out)
    print(len(report), out["model"], out["advice"], out["error"], out["spent"])


if __name__ == "__main__":
    main()
