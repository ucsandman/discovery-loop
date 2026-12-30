"""Host orchestration for the isolated IHTP published-start worker."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import os
import subprocess
from pathlib import Path
import random
import re
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isolation
from problems.ihtc_b import certificate as cert
from research_state import atomic_json, FileLock
from problems.ihtc.verify import check
from problems.ihtc_b.certificate import RUNS, HERE, instance, sha, today, certify

IMAGE = "discovery-ihtc:local"
KINDS = ["theater", "joint", "roster", "beds", "admission", "overload", "surgeon", "ward", "roster"]
SOURCE = HERE / "lns.py"


def daytime(now):
    return (
        max(0, (now.replace(hour=21, minute=0, second=0, microsecond=0) - now).total_seconds()) if now.hour >= 6 else 0
    )


def execute(image, t, s, seconds, seed, stop, kinds, solver, *, deadline=None):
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
        if deadline is not None:
            # Inside-container watchdog survives loss of the Windows orchestrator or Docker CLI.
            pos = cmd.index(image) + 1
            cmd[pos:pos] = [
                "python",
                "-c",
                "import os,sys,time; left=float(sys.argv[1])-time.time()-3; "
                "left>0 or sys.exit(124); os.execvp('timeout',['timeout','-s','KILL',str(left),*sys.argv[2:]])",
                str(deadline),
            ]
        result, data = isolation._worker_result(
            isolation._execute_container(cmd, worker_timeout(seconds, deadline), name)
        )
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


def night_starts(events):
    """Refresh all starts atomically. On an outage trust only verified, content-addressed files."""
    try:
        return cert.snapshot()
    except (OSError, ValueError, KeyError) as exc:
        events.append(
            f"Reference refresh failed ({type(exc).__name__}). Using verified cache. No offline certificates."
        )
    rows = json.loads((RUNS / "ranking.json").read_bytes())
    for row in rows:
        data = source_bytes(row["solution_hash"])
        if check(instance(row["target"]), json.loads(data))["cost"] != row["cost"]:
            raise ValueError("cached reference cost mismatch")
        row["offline"] = True
    return rows


def recheck(row, events):
    try:
        return cert.refresh(cert.listing()[row["target"]])
    except (OSError, ValueError, KeyError) as exc:
        events.append(f"{row['target']} reference unavailable ({type(exc).__name__}). No offline certificate.")
        return dict(row, offline=True)


def source_bytes(digest):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("invalid source hash")
    data = (RUNS / "sources" / (digest + ".json")).read_bytes()
    if sha(data) != digest:
        raise ValueError("source changed")
    return data


def continuation(row, data, origin, **details):
    cost = check(instance(row["target"]), json.loads(data))["cost"]
    if cost >= row["cost"]:
        raise ValueError("continuation must improve its original start")
    h = sha(data)
    path = RUNS / "sources" / (h + ".json")
    if not path.exists():
        path.write_bytes(data)
    return dict(row, continuation=dict(cost=cost, sha256=h, origin=origin, **details))


def best_start(row):
    """Select the strongest still-relevant local certificate, preserving original credit."""
    t = row["target"]
    best = row
    threshold = row["best"]
    for p in RUNS.glob("**/" + t + "/certificate.json"):
        try:
            proof = json.loads(p.read_bytes())
            run = proof["run"]
            cost = proof["python"]["cost"]
            if (
                cost >= threshold
                or proof["official"]["cost"] != cost
                or proof["official"]["violations"]
                or proof["python"]["violations"]
                or run["target"] != t
                or run["kind"] != "scored"
                or not re.fullmatch(r"schedule-\d+\.json", run["file"])
            ):
                continue
            raw = (p.parent / run["file"]).read_bytes()
            if sha(raw) != run["file_hash"] or check(instance(t), json.loads(raw))["cost"] != cost:
                continue
            original = proof["start"]
            if original["target"] != t:
                continue
            best = continuation(original, raw, "local certificate", certificate_hash=sha(p.read_bytes()))
            # Do not relabel the original author or download date when a later table changes.
            best.update(best=row["best"], _reference=row, offline=row.get("offline", False))
            threshold = cost
        except (ValueError, KeyError, OSError, TypeError):
            continue
    return best


def cpu_jobs(fraction, cores=None):
    if not 0 < fraction <= 1:
        raise ValueError("invalid CPU fraction")
    if not cores:
        try:
            import psutil

            cores = psutil.cpu_count(logical=False)
        except ImportError:
            cores = None
    return min(6, max(1, int((cores or os.cpu_count() or 1) * min(0.5, fraction))))


def worker_timeout(seconds, deadline):
    if deadline is None:
        return seconds + 35
    remaining = deadline - time.time() - 5
    if remaining <= 0:
        raise TimeoutError("hospital worker deadline")
    return min(seconds + 35, remaining)


def one(row, folder, seconds, seed, image, calibration, kinds, night=False, *, solver=None):
    t = row["target"]
    reference = row.get("_reference", row)
    if not calibration and not night and reference["downloaded"] != today():
        raise ValueError("refresh before screening")
    x = instance(t)
    run_dir = folder / t
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "checkpoint.json"
    deadline = row.get("_deadline")
    original = {k: v for k, v in row.items() if k not in ("continuation", "_deadline", "_reference", "offline")}
    parent = row.get("continuation")
    raw = source_bytes(row["solution_hash"])
    if parent:
        raw = source_bytes(parent["sha256"])
    solver = solver or SOURCE.read_bytes()
    archive = RUNS / "sources" / (sha(solver) + ".txt")
    if not archive.exists():
        archive.write_bytes(solver)
    record = dict(
        kind="calibration" if calibration else "scored",
        target=t,
        start_hash=row["solution_hash"],
        solver_hash=sha(solver),
        image=image,
        seed=seed,
        threads=1,
        budget=seconds,
        neighborhoods=kinds,
    )
    if parent:
        record["continuation"] = parent
    if path.exists():
        saved = json.loads(path.read_bytes())
        if any(saved.get(k) != v for k, v in record.items()):
            raise ValueError("checkpoint configuration changed")
        record = saved
        if not re.fullmatch(r"schedule-\d+\.json", record["file"]):
            raise ValueError("invalid checkpoint file")
        data = (run_dir / record["file"]).read_bytes()
        if sha(data) != record["file_hash"]:
            raise ValueError("checkpoint changed")
        s = json.loads(data)
    else:
        atomic_json(run_dir / "reference.json", original)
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
    limits = record.setdefault("limitations", [])
    # Replaying a certified schedule unchanged must not reset the five-run pause clock.
    ceiling = record["initial"] if parent and parent.get("certificate_hash") else float("inf")
    first = run_dir / "first-certificate.json"
    last = run_dir / "certificate.json"
    if row.get("offline"):
        limits.append("Offline start. A live comparison is required for certification.")

    def save_proof():
        # A network outage must leave a recoverable input, never an offline certificate.
        try:
            proof = certify(original, s, record)
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
            limits.append(f"Uncertified {t} cost {record['cost']}: {type(exc).__name__} {str(exc)[:120]}")
            atomic_json(path, record)
            atomic_json(
                run_dir / "pending.json",
                dict(start=original, run=record, solution_hash=sha(json.dumps(s, sort_keys=True).encode())),
            )
            return
        if not first.exists():
            atomic_json(first, proof)
        atomic_json(last, proof)
        print("QUALIFIED", t, record["cost"], flush=True)

    while record["elapsed"] < seconds - 0.95:
        left = seconds - record["elapsed"]
        duration = min(100, left) if left > 101 else left
        if not night and daytime(datetime.now().astimezone()) < duration + 50:
            raise TimeoutError("daytime cutoff")
        if not calibration and record["chunks"] and "url" in row:
            reference = recheck(reference, limits)
            if reference["best"] < record["cost"] and reference["solution_hash"] != row["solution_hash"]:
                limits.append("A cheaper published schedule superseded this start. Rebase next pass.")
                break
        if deadline is not None:
            duration = min(duration, deadline - time.time() - 12)
            if duration < 1:
                limits.append("CPU deadline reached")
                break
        actual_seed = seed + len(record["chunks"])
        # The first strict gain returns control to the host for an immediate independent certificate.
        # Further chunks search from the checked schedule, never repeatedly stopping on a tie.
        stop = 0 if calibration or first.exists() else min(record["cost"], reference["best"])
        args = (image, t, s, duration, actual_seed, stop, kinds, solver)
        result = execute(*args, deadline=deadline) if deadline is not None else execute(*args)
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
        if parent and cost == parent["cost"] and record["elapsed"] >= seconds - 0.95:
            # Preserve the exact supplied bytes when a neutral step ties an imported schedule.
            s = json.loads(raw)
            (run_dir / filename).write_bytes(raw)
        else:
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
        if not calibration and not first.exists() and cost < min(reference["best"], ceiling, cert.sent_cost(t)):
            save_proof()
    if calibration:
        lost = record["initial"] - row["cost"]
        print(
            "calibration recovery",
            t,
            round((record["initial"] - record["cost"]) / lost, 4) if lost > 0 else None,
            flush=True,
        )
    elif record["cost"] < min(reference["best"], ceiling, cert.sent_cost(t)) and record["chunks"]:
        if not last.exists() or json.loads(last.read_bytes())["run"]["file_hash"] != record["file_hash"]:
            save_proof()
        elif json.loads(last.read_bytes())["run"] != record or not first.exists():
            save_proof()
    return record


def run_cpu_slot(
    rows, folder, evidence_path, image, seconds, run_id, *, jobs=1, max_passes=None, events=None, night=True
):
    """One bounded queue. Preflight and package time are separate from worker CPU time."""
    from datetime import date
    from time import time as wall_clock

    deadline = time.monotonic() + seconds
    hard = wall_clock() + seconds
    events = events if events is not None else []
    evidence = dict(
        problem="ihtc_b",
        run_id=run_id,
        kind="cpu",
        status="running",
        started_at=datetime.now().astimezone().isoformat(),
        confirmed=False,
        publishable=False,
        usage=dict(calls=0, charged=0),
        solver_seconds=0,
        development=dict(results=[]),
        certificates=[],
        worker_environment=dict(image_id=image, jobs=jobs),
        deadline_epoch=hard,
        limitations=["Single-instance published-start search only. No statistical or clinical claim.", *events],
        errors=[],
    )
    atomic_json(evidence_path, evidence)
    targets = list(rows)
    results = evidence["development"]["results"]
    offset = date.fromisoformat(run_id[:10]).toordinal()
    cycle = 0
    priority = {}
    if not 1 <= jobs <= 6 or not targets:
        raise ValueError("invalid pool or empty target list")
    with ThreadPoolExecutor(jobs) as pool:
        while (max_passes is None or cycle < max_passes) and time.monotonic() + 46 < deadline:
            group = folder / f"pass-{cycle}"
            cheap = cycle == 0 and len(targets) > 1
            kinds = ["roster", "theater"] if cheap else KINDS
            order = sorted(targets, key=lambda t: priority.get(t, 0), reverse=True)
            budget = min(30 if cheap else 600, int(deadline - time.monotonic()) - 40)

            def process(t):
                if wall_clock() + 25 >= hard:
                    return None
                warnings = []
                row = rows[t]
                if cycle:
                    row = recheck(row, warnings)
                    rows[t] = row
                if "target" in row:
                    row = best_start(row)
                limit = min(budget, int(hard - wall_clock()) - 15)
                checkpoint = group / t / "checkpoint.json"
                if checkpoint.is_file():
                    saved = json.loads(checkpoint.read_bytes())
                    limit = saved["budget"]
                    # Reconstruct the original continuation on resume, even after the first gain.
                    if saved["start_hash"] != row["solution_hash"]:
                        raise ValueError("source changed on resume")
                    row.pop("continuation", None)
                    if saved.get("continuation"):
                        row["continuation"] = saved["continuation"]
                if limit <= 0:
                    return None
                record = one(
                    dict(row, _deadline=hard), group, limit, offset + cycle * 100, image, False, kinds, night=night
                )
                return record, warnings

            pending = {pool.submit(process, t): t for t in order}
            completed = 0
            for future in as_completed(pending):
                t = pending[future]
                try:
                    output = future.result()
                    if output is None:
                        continue
                    record, warnings = output
                    completed += 1
                    cost = record["cost"]
                    priority[t] = (record["initial"] - cost) / max(record["elapsed"], 0.001)
                    results.append(
                        dict(
                            target=t,
                            seed=record["seed"],
                            value=cost,
                            seconds=record["elapsed"],
                            steps=record["subproblems"],
                            initial=record["initial"],
                            phase=cycle,
                        )
                    )
                    evidence["solver_seconds"] += record["elapsed"]
                    evidence["limitations"].extend(warnings + record.get("limitations", []))
                    if (
                        cost < record["initial"]
                        and (group / t / "certificate.json").exists()
                        and t not in evidence["certificates"]
                    ):
                        evidence["certificates"].append(t)
                except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                    evidence["errors"].append(dict(target=t, error=type(exc).__name__, reason=str(exc)[:180]))
                atomic_json(evidence_path, evidence)
            if not completed:
                break
            cycle += 1
    if results and (any(RUNS.glob("**/certificate.json")) or any(RUNS.glob("**/pending.json"))):
        from delivery import hospital_package

        try:
            package = hospital_package(RUNS / "daily", evidence["limitations"])
            if package:
                evidence["package"] = package.relative_to(ROOT).as_posix()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            evidence["limitations"].append(f"Package withheld: {exc}")
    evidence.update(
        status=("partial" if evidence["errors"] else "completed") if results else "error",
        finished_at=datetime.now().astimezone().isoformat(),
    )
    atomic_json(evidence_path, evidence)
    if not results:
        raise RuntimeError("CPU slot completed no checked schedules")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["calibrate", "screen", "night"])
    ap.add_argument("--seconds", type=int, required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--seed", type=int, default=431)
    ap.add_argument("--targets", nargs="+")
    ap.add_argument("--evidence-root", type=Path)
    ap.add_argument("--jobs", type=int, choices=range(1, 7))
    ap.add_argument("--cpu-fraction", type=float, default=0.5)
    ap.add_argument("--deadline-epoch", type=float)
    a = ap.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", a.run_id) or a.seconds <= 0:
        ap.error("invalid run")
    end = min(time.time() + a.seconds, a.deadline_epoch or float("inf"))
    jobs = min(a.jobs or (6 if a.mode == "night" else 1), cpu_jobs(a.cpu_fraction))
    events = []
    folder = RUNS / a.mode / a.run_id
    folder.mkdir(parents=True, exist_ok=True)
    preflight = isolation.preflight(image=IMAGE)
    if not preflight["ok"]:
        raise RuntimeError("separate hospital worker unavailable")
    image = preflight["details"]["image_id"]
    if a.mode == "night":
        if not a.evidence_root or not a.evidence_root.resolve().is_relative_to(ROOT / "runs"):
            ap.error("CPU slot requires a local evidence root")
        checkpoint = a.evidence_root / a.run_id / "night.json"
        schedule = json.loads(checkpoint.read_bytes())
        if (
            schedule["run_id"] != a.run_id
            or schedule["schedule_plan"]["mode"] != "value"
            or not any(s["kind"] == "cpu" and s["problem"] == "ihtc_b" for s in schedule["value_slots"])
        ):
            ap.error("night CPU search requires an opted-in value schedule")
        with FileLock(RUNS / "search.lock"):
            rows = {v["target"]: v for v in night_starts(events)}
            run_cpu_slot(
                rows,
                folder,
                a.evidence_root / a.run_id / "ihtc_b" / "evidence.json",
                image,
                max(0, end - time.time()),
                a.run_id,
                jobs=jobs,
                events=events,
            )
        return
    ranking = cert.snapshot() if a.mode == "screen" else json.loads((RUNS / "ranking.json").read_bytes())
    rows = {v["target"]: v for v in ranking}
    targets = a.targets or list(rows)[:12]
    if len(targets) != len(frozenset(targets)) or any(t not in rows for t in targets):
        ap.error("invalid targets")
    errors = []

    def run(t):
        try:
            row = rows[t]
            if a.mode == "screen":
                checkpoint = folder / t / "checkpoint.json"
                if checkpoint.exists():
                    saved = json.loads(checkpoint.read_bytes())
                    if saved.get("continuation"):
                        source = json.loads((folder / t / "reference.json").read_bytes())
                        row = dict(source, continuation=saved["continuation"], _reference=row)
                else:
                    row = best_start(row)
            return one(row, folder, a.seconds, a.seed, image, a.mode == "calibrate", KINDS)
        except Exception as exc:
            print(t, repr(exc), flush=True)
            errors.append(t)
            atomic_json(folder / t / "failure.json", dict(error=str(exc), target=t))

    with FileLock(RUNS / "search.lock"), ThreadPoolExecutor(jobs) as pool:
        output = list(pool.map(run, targets))
    print("completed", sum(r is not None for r in output), "failures", errors)
    if a.mode == "screen":
        from delivery import hospital_package

        issues = []
        print(hospital_package(RUNS / "daily", issues) or "No certified schedules to package")
        for issue in issues:
            print(issue)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
