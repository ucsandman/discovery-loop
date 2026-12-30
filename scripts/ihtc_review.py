"""Ask for one search change. Only aggregate neighborhood telemetry leaves the run."""

from pathlib import Path
import sys
import json
import argparse
import re

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from problems.ihtc_b.certificate import RUNS
from providers import call_model
from research_state import BudgetLedger, atomic_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["calibrate", "screen"])
    ap.add_argument("run_id")
    a = ap.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", a.run_id):
        ap.error("invalid id")
    folder = RUNS / a.mode / a.run_id
    report = {}
    for path in folder.glob("*/checkpoint.json"):
        r = json.loads(path.read_bytes())
        report[r["target"]] = {
            k: [v["steps"], round(v["steps"] / v["seconds"], 2), v.get("gain_units", 0), v.get("UNKNOWN", 0)]
            for k, v in r["moves"].items()
        }
    if not report:
        raise ValueError("no work to review")
    prompt = (
        "IHTP 2024 published-start CP-SAT LNS. One worker per target. Theater repacks a day. Roster optimizes 1-4 consecutive shifts. Beds changes rooms; admission changes admission, room and theater with fixed nurses; joint samples 2-3 rooms, 4 patients plus a deferred patient, dates +/- 1 to 4 days, and 3 on-duty nurses per affected shift. Keep only non-worsening moves. "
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
