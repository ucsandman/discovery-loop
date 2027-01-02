"""Explicit, frozen Test A/B comparisons; never promotes or integrates a solver."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
import uuid
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import ihtc_search as old, ihtc_strong as strong  # noqa: E402
from research_state import atomic_json  # noqa: E402

TARGETS = ("i23", "i26", "i27", "m26", "i19", "i29", "m21", "m28")
LEADERS = {"i23": 36457, "i26": 60208, "i27": 46865, "m26": 67125}
EASTERN = ZoneInfo("America/New_York")
RESERVE = 180  # Per wave: startup, independent validator (45s), and host cleanup.


def workload(test, revision=False):
    if test not in ("A", "B") or (test == "B" and revision):
        raise ValueError("revision is only the second Test A")
    targets = TARGETS if test == "A" else tuple(LEADERS)
    seeds = (711, 712, 713) if revision else ((701, 702, 703) if test == "A" else (701, 702))
    return [
        dict(target=t, seed=s, arm=a, seconds=600 if test == "A" else 3600)
        for t in targets
        for s in seeds
        for a in (("old", "new") if test == "A" else ("new",))
    ]


def window(now, jobs, tasks):
    """Refuse the complete workload before any image inspection or solver launch."""
    if not 1 <= jobs <= 6 or not tasks:
        raise ValueError("invalid worker count or empty workload")
    now = now.astimezone(EASTERN)
    begin = now.replace(hour=6, minute=0, second=0, microsecond=0)
    end = now.replace(hour=20, minute=30, second=0, microsecond=0)
    required = math.ceil(len(tasks) / jobs) * (max(t["seconds"] for t in tasks) + RESERVE)
    if now < begin or (end - now).total_seconds() < required:
        raise RuntimeError(f"insufficient daytime: need {required} seconds for {len(tasks)} runs")
    return end


def valid(row):
    python, official = row.get("python", {}), row.get("official", {})
    return (
        row.get("status") == "ok"
        and python.get("violations") == 0
        and official.get("violations") == 0
        and isinstance(python.get("cost"), int)
        and python["cost"] == official.get("cost")
    )


def verify_new_result(result, start, actual_cost=None):
    if result.get("status") != "ok":
        raise ValueError("strong worker failed; see worker receipt")
    if result.get("start_hash") != start["solution_hash"]:
        raise ValueError("strong worker used a different frozen start")
    if result.get("selected") not in ("solution.json", "cp-solution.json"):
        raise ValueError("unexpected strong selected solution")
    if not isinstance(result.get("selected_cost"), int):
        raise ValueError("missing strong selected cost")
    if actual_cost is not None and actual_cost != result["selected_cost"]:
        raise ValueError("strong selected cost mismatch")


def exit_code(summary):
    if not summary["complete"]:
        return 1
    return 2 if summary["test"] == "A" and not summary["gate"] else 0


def summarize(test, rows, starts, revision=False):
    expected = workload(test, revision)
    keys = [(r["target"], r["seed"], r["arm"]) for r in rows]
    complete = (
        len(rows) == len(expected)
        and len(set(keys)) == len(keys)
        and set(keys) == {(r["target"], r["seed"], r["arm"]) for r in expected}
        and all(valid(r) for r in rows)
    )
    result = dict(
        test=test,
        revision=revision,
        expected_runs=len(expected),
        recorded_runs=len(rows),
        valid_runs=sum(valid(r) for r in rows),
        complete=complete,
        medians={},
        total_gains={"old": None, "new": None},
        gate=False if test == "A" else None,
    )
    for target in TARGETS if test == "A" else tuple(LEADERS):
        result["medians"][target] = {}
        for arm in ("old", "new") if test == "A" else ("new",):
            group = [r for r in rows if r["target"] == target and r["arm"] == arm]
            count = 3 if test == "A" else 2
            result["medians"][target][arm] = (
                statistics.median(r["python"]["cost"] for r in group)
                if len(group) == count
                and all(valid(r) for r in group)
                and {r["seed"] for r in group}
                == {r["seed"] for r in expected if r["target"] == target and r["arm"] == arm}
                else None
            )
    if complete:
        for arm in ("old", "new") if test == "A" else ("new",):
            result["total_gains"][arm] = sum(
                starts[r["target"]]["cost"] - r["python"]["cost"] for r in rows if r["arm"] == arm
            )
    if test == "A" and complete:
        better = sum(v["new"] < v["old"] for v in result["medians"].values())
        worse = sum(v["new"] > v["old"] for v in result["medians"].values())
        gains = result["total_gains"]
        result.update(
            lower_medians=better,
            higher_medians=worse,
            gate=better >= 6 and worse == 0 and gains["new"] >= 100 and gains["new"] >= 10 * gains["old"],
        )
    if test == "B":
        result["gap_closed_percent"] = [
            dict(
                target=r["target"],
                seed=r["seed"],
                percent=100
                * (starts[r["target"]]["cost"] - r["python"]["cost"])
                / (starts[r["target"]]["cost"] - LEADERS[r["target"]])
                if valid(r)
                else None,
            )
            for r in rows
        ]
    return result


def frozen_inputs(tasks):
    manifest = json.loads((ROOT / "docs/ihtc-strong-starts.json").read_bytes())
    starts = manifest["test_a"]
    if manifest["test_b_leaders"] != LEADERS:
        raise ValueError("fixed Test B leaders changed")
    for target in dict.fromkeys(t["target"] for t in tasks):
        row = starts[target]
        if not row.get("author") or row["instance_hash"] != old.cert.TABLE[target]["instance_hash"]:
            raise ValueError("missing credit or frozen instance drift")
        instance = old.cert.instance(target)
        data = old.source_bytes(row["solution_hash"])
        if old.check(instance, json.loads(data))["cost"] != row["cost"]:
            raise ValueError("frozen starting cost drift")
    return starts


def run_task(task, folder, image, end, starts, solver, finish):
    row = dict(task, status="failed")
    path = folder / f"{task['target']}-{task['seed']}-{task['arm']}"
    path.mkdir()
    try:
        if time.time() + task["seconds"] + RESERVE > end.timestamp():
            raise TimeoutError("insufficient time for queued run and verification")
        target, seed, seconds = task["target"], task["seed"], task["seconds"]
        # Recheck content-addressed input separately for every run, including ties.
        start = json.loads(old.source_bytes(starts[target]["solution_hash"]))
        if old.check(old.cert.instance(target), start)["cost"] != starts[target]["cost"]:
            raise ValueError("starting cost changed")
        if task["arm"] == "old":
            result = old.execute(
                image,
                target,
                start,
                seconds,
                seed,
                0,
                old.KINDS,
                solver,
                deadline=min(end.timestamp() - 90, time.time() + seconds + 60),
            )
            solution = result.pop("solution")
            row["worker"] = result
        else:
            cp_seconds = seconds // 10 if finish else 0
            result = strong.run_one(
                target,
                seconds - cp_seconds,
                seed,
                5,
                False,
                image,
                path,
                end,
                frozen_group="test_a",
                cp=finish,
                cp_seconds=cp_seconds,
            )
            row["worker"] = result
            verify_new_result(result, starts[target])
            solution = json.loads((path / target / result["selected"]).read_bytes())
        atomic_json(path / "final.json", solution)
        row["python"] = dict(old.check(old.cert.instance(target), solution), violations=0)
        if task["arm"] == "new":
            verify_new_result(result, starts[target], row["python"]["cost"])
        if time.time() + 50 > end.timestamp():
            raise TimeoutError("insufficient time for official validator")
        row["official"] = old.cert.official(target, solution)
        if row["python"]["cost"] != row["official"]["cost"] or row["official"]["violations"]:
            raise ValueError("final validators disagree or report violations")
        if task["arm"] == "old" and row["python"]["cost"] != result["cost"]:
            raise ValueError("old worker reported cost mismatch")
        row["status"] = "ok"
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
    atomic_json(path / "run.json", row)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", required=True, choices=("A", "B"))
    parser.add_argument("--revision", action="store_true")
    parser.add_argument("--finish", action="store_true", help="use retained 10-percent CP finishing share")
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=6)
    args = parser.parse_args()
    tasks = workload(args.test, args.revision)
    jobs = min(args.jobs, old.cpu_jobs(0.5))
    end = window(datetime.now(EASTERN), jobs, tasks)
    starts = frozen_inputs(tasks)
    inspected = subprocess.run(
        ["docker", "image", "inspect", strong.IMAGE, "--format", "{{.Id}}"],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    image = inspected.stdout.strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("immutable strong image ID required")
    window(datetime.now(EASTERN), jobs, tasks)
    folder = old.cert.RUNS / "strong-comparisons" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    solver = old.SOURCE.read_bytes()
    atomic_json(
        folder / "plan.json",
        dict(
            test=args.test,
            revision=args.revision,
            finish=args.finish,
            jobs=jobs,
            image_id=image,
            deadline=end.isoformat(),
            tasks=tasks,
            starts=starts,
            old_solver_hash=old.sha(solver),
            candidate_source_hash=old.sha((ROOT / "problems/ihtc_b/strong/search.cpp").read_bytes()),
            manifest_hash=old.sha((ROOT / "docs/ihtc-strong-starts.json").read_bytes()),
            preregistration_hash=old.sha((ROOT / "docs/VALUE-PLAN.md").read_bytes()),
        ),
    )
    rows = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(run_task, task, folder, image, end, starts, solver, args.finish) for task in tasks]
        for future in as_completed(futures):
            rows.append(future.result())
            atomic_json(folder / "runs.json", rows)
    summary = summarize(args.test, rows, starts, args.revision)
    atomic_json(folder / "summary.json", summary)
    print(json.dumps(summary, indent=2))
    print(f"Evidence: {folder}")
    return exit_code(summary)


if __name__ == "__main__":
    raise SystemExit(main())
