"""Host orchestration for the isolated IHTP published-start worker."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import random
import re
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isolation
from research_state import atomic_json, FileLock
from problems.ihtc.verify import check
from problems.ihtc_b.certificate import RUNS, HERE, instance, sha, today, certify

IMAGE = "discovery-ihtc:local"
KINDS = ["theater", "joint", "roster", "beds", "admission", "overload", "roster"]
SOURCE = HERE / "lns.py"


def daytime(now):
    return (
        max(0, (now.replace(hour=21, minute=0, second=0, microsecond=0) - now).total_seconds()) if now.hour >= 6 else 0
    )


def execute(image, t, s, seconds, seed, stop, kinds, solver):
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        sub = stage / "problems/ihtc_b"
        sub.mkdir(parents=True)
        (stage / "worker_entry.py").write_text(isolation._WORKER_SCRIPT, encoding="utf8")
        (stage / "solver.py").write_bytes(solver)
        isolation._copy(HERE.parent / "ihtc" / "verify.py", sub / "verify.py", "verification helper")
        for name, obj in (
            ("instance", instance(t)),
            ("start", s),
            ("repair", dict(stop_below=stop, neighborhoods=kinds, slice=0.85)),
        ):
            (sub / (name + ".json")).write_text(json.dumps(obj), encoding="utf8")
        name = "ihtc-" + uuid.uuid4().hex
        cmd = isolation._docker_command(stage, "ihtc_b", t, seconds, seed, image, name)
        cmd[cmd.index("--cpus") + 1] = "1"
        result, data = isolation._worker_result(isolation._execute_container(cmd, seconds + 35, name))
        if result.returncode or not data:
            raise RuntimeError(result.stderr[-800:] or "no worker result")
        return json.loads(data)


def damage(x, s, seed):
    """Perturb an otherwise feasible starting point, without exposing the original to the worker."""
    rng = random.Random(seed)
    shifts = defaultdict(list)
    for n in s["nurses"]:
        for a in n["assignments"]:
            shifts[a["day"], a["shift"]].append(a)
    for entries in rng.sample(list(shifts.values()), min(3, len(shifts))):
        rooms = [r for a in entries for r in a["rooms"]]
        for a in entries:
            a["rooms"] = []
        rng.choice(entries)["rooms"] = rooms
    # Move surgeries to feasible spare theaters. Keep admissions and all hard rules intact.
    avail = {t["id"]: t["availability"][:] for t in x["operating_theaters"]}
    duration = {p["id"]: p["surgery_duration"] for p in x["patients"]}
    assigned = [a for a in s["patients"] if a["admission_day"] != "none"]
    for a in assigned:
        avail[a["operating_theater"]][a["admission_day"]] -= duration[a["id"]]
    rng.shuffle(assigned)
    moved = 0
    for a in assigned:
        d, w = a["admission_day"], duration[a["id"]]
        other = next((t for t, room in avail.items() if t != a["operating_theater"] and room[d] >= w), None)
        if other:
            avail[a["operating_theater"]][d] += w
            avail[other][d] -= w
            a["operating_theater"] = other
            moved += 1
            if moved == 3:
                break
    return s


def one(row, folder, seconds, seed, image, calibration, kinds, night=False):
    t = row["target"]
    x = instance(t)
    run_dir = folder / t
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "checkpoint.json"
    raw = (RUNS / "sources" / (row["solution_hash"] + ".json")).read_bytes()
    if sha(raw) != row["solution_hash"]:
        raise ValueError("start changed")
    solver = SOURCE.read_bytes()
    record = dict(
        kind="calibration" if calibration else "scored",
        target=t,
        start_hash=sha(raw),
        solver_hash=sha(solver),
        image=image,
        seed=seed,
        threads=1,
        budget=seconds,
        neighborhoods=kinds,
    )
    if path.exists():
        saved = json.loads(path.read_bytes())
        if any(saved[k] != v for k, v in record.items()):
            raise ValueError("checkpoint configuration changed")
        record = saved
        s = json.loads((run_dir / record["file"]).read_bytes())
        if sha((run_dir / record["file"]).read_bytes()) != record["file_hash"]:
            raise ValueError("checkpoint changed")
    else:
        s = json.loads(raw)
        if calibration:
            s = damage(x, s, seed)
        initial = check(x, s)["cost"]
        record.update(
            initial=initial,
            cost=initial,
            elapsed=0,
            subproblems=0,
            checks=0,
            moves={},
            chunks=[],
            started=datetime.now().astimezone().isoformat(),
        )
    if check(x, s)["cost"] != record["cost"]:
        raise ValueError("checkpoint cost changed")
    while record["elapsed"] < seconds - 0.95 and (calibration or record["cost"] >= row["best"]):
        duration = (
            min(100, seconds - record["elapsed"]) if seconds - record["elapsed"] > 101 else seconds - record["elapsed"]
        )
        if not night and daytime(datetime.now().astimezone()) < duration + 50:
            raise TimeoutError("daytime cutoff")
        if not calibration and row["downloaded"] != today() and not night:
            raise ValueError("refresh before screening")
        actual_seed = seed + len(record["chunks"])
        result = execute(image, t, s, duration, actual_seed, 0 if calibration else row["best"], kinds, solver)
        s = result["solution"]
        cost = check(x, s)["cost"]
        if cost != result["cost"] or cost > record["cost"] or not result["subproblems"]:
            raise ValueError("worker check failed")
        for k, v in result["moves"].items():
            record["moves"][k] = dict(Counter(record["moves"].get(k, {})) + Counter(v))
        for k in ("elapsed", "subproblems", "checks"):
            record[k] += result[k]
        record["chunks"].append(dict(seed=actual_seed, seconds=result["elapsed"], cost=cost))
        filename = f"schedule-{len(record['chunks']):03d}.json"
        atomic_json(run_dir / filename, s)
        record.update(
            file=filename,
            file_hash=sha((run_dir / filename).read_bytes()),
            cost=cost,
            rate=record["subproblems"] / record["elapsed"],
        )
        atomic_json(path, record)
        print(
            record["kind"],
            t,
            record["initial"],
            cost,
            round(record["elapsed"], 2),
            round(record["rate"], 2),
            record["checks"],
            flush=True,
        )
    if calibration:
        lost = record["initial"] - row["cost"]
        print(
            "calibration recovery",
            t,
            round((record["initial"] - record["cost"]) / lost, 4) if lost > 0 else None,
            flush=True,
        )
    elif record["cost"] < row["best"]:
        proof = certify(row, s, record)
        atomic_json(run_dir / "certificate.json", proof)
        print("QUALIFIED", t, record["cost"], flush=True)
    return record


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["calibrate", "screen", "night"])
    ap.add_argument("--seconds", type=int, required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--seed", type=int, default=431)
    ap.add_argument("--targets", nargs="+")
    ap.add_argument("--jobs", type=int, choices=range(1, 7), default=1)
    a = ap.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", a.run_id) or a.seconds <= 0:
        ap.error("invalid run")
    ranking = json.loads((RUNS / "ranking.json").read_bytes())
    rows = {v["target"]: v for v in ranking}
    targets = a.targets or list(rows)[:12]
    if len(targets) != len(frozenset(targets)) or any(t not in rows for t in targets):
        ap.error("invalid targets")
    if a.mode == "night":
        ap.error("night path awaits value integration")
    folder = RUNS / a.mode / a.run_id
    folder.mkdir(parents=True, exist_ok=True)
    image = isolation.preflight(image=IMAGE)["details"]["image_id"]
    errors = []

    def run(t):
        try:
            return one(rows[t], folder, a.seconds, a.seed, image, a.mode == "calibrate", KINDS)
        except Exception as exc:
            print(t, repr(exc), flush=True)
            errors.append(t)
            atomic_json(folder / t / "failure.json", dict(error=str(exc), target=t))

    with FileLock(RUNS / "search.lock"), ThreadPoolExecutor(a.jobs) as pool:
        output = list(pool.map(run, targets))
    print("completed", sum(r is not None for r in output), "failures", errors)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
