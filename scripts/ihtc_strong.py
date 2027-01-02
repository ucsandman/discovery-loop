"""Audit or run a development-only strong candidate in isolated containers."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import isolation  # noqa: E402
from problems.ihtc.verify import check  # noqa: E402
from problems.ihtc_b import certificate as cert  # noqa: E402

IMAGE = "discovery-ihtc:strong"
AUDIT_COUNT = 100000
TUNING = ("i12", "i22", "m13", "m22")
ARMS = (("warm", "warm", 5, 120, False), ("warm-cp", "warm", 5, 108, True), ("empty", "empty", 200, 120, False))


def cutoff(seconds):
    now = datetime.now().astimezone()
    start = now.replace(hour=6, minute=0, second=0, microsecond=0)
    end = now.replace(hour=20, minute=30, second=0, microsecond=0)
    if now < start or (end - now).total_seconds() < seconds + 120:
        raise RuntimeError("insufficient daytime for run and 120-second reserve")
    return end


def frozen_start(target, instance, audit, frozen_group="tuning"):
    if frozen_group not in ("tuning", "test_a"):
        raise ValueError("invalid frozen group")
    manifest = json.loads((ROOT / "docs" / "ihtc-strong-starts.json").read_bytes())
    row = cert.TABLE[target] if target == "i01" and audit else manifest["test_a" if audit else frozen_group][target]
    if row["instance_hash"] != cert.TABLE[target]["instance_hash"]:
        raise ValueError("frozen instance hash mismatch")
    digest = row["solution_hash"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid frozen solution hash")
    path = cert.CACHE / "sol_i01.json" if target == "i01" and audit else cert.RUNS / "sources" / (digest + ".json")
    data = path.read_bytes()
    if cert.sha(data) != digest:
        raise ValueError("frozen solution hash mismatch")
    if check(instance, json.loads(data))["cost"] != row["cost"]:
        raise ValueError("frozen solution cost mismatch")
    return data, row


def run_one(
    target,
    seconds,
    seed,
    temperature,
    audit,
    image,
    folder,
    end,
    start_mode="warm",
    cp=False,
    frozen_group="tuning",
    cp_seconds=12,
):
    name = "ihtc-strong-" + uuid.uuid4().hex
    run = folder / target
    run.mkdir()
    record = dict(
        target=target,
        seconds=seconds,
        seed=seed,
        temperature=temperature,
        start_mode=start_mode,
        audit_count=AUDIT_COUNT if audit else 0,
        image_id=image,
        container=name,
        started=datetime.now().astimezone().isoformat(),
    )
    started = time.monotonic()
    try:
        cutoff(seconds)
        instance = cert.instance(target)
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "instance.json").write_text(json.dumps(instance), encoding="utf-8")
            start_arg = "-"
            if start_mode == "warm":
                data, row = frozen_start(target, instance, audit, frozen_group)
                (stage / "start.json").write_bytes(data)
                start_arg = "/workspace/start.json"
                record.update(start_hash=row["solution_hash"], start_cost=row["cost"])
            cmd = isolation._docker_command(stage, "ihtc_b", target, seconds, seed, image, name)
            cmd[cmd.index("--cpus") + 1] = "1"
            cmd[cmd.index("--workdir") + 1] = "/workspace"
            args = [
                "/usr/local/bin/strong",
                "/workspace/instance.json",
                "/output/solution.json",
                str(seconds),
                str(seed),
                start_arg,
                str(temperature),
            ]
            if audit:
                args.append(str(AUDIT_COUNT))
            cmd[cmd.index(image) + 1 :] = [
                "python",
                "-c",
                "import os,sys,time; left=min(float(sys.argv[1])-time.time(),float(sys.argv[2])); "
                "left>0 or sys.exit(124); os.execvp('timeout',['timeout','-s','KILL',str(left),*sys.argv[3:]])",
                str(end.timestamp() - 60),
                str(seconds + 20),
                "sh",
                "-c",
                '"$@" 1>&2; rc=$?; if [ -f /output/solution.json ]; then cat /output/solution.json; fi; exit "$rc"',
                "strong",
                *args,
            ]
            with (run / "solution.json").open("wb") as output, (run / "raw.log").open("wb") as log:
                process = subprocess.Popen(cmd, stdout=output, stderr=log)
                try:
                    process.wait(timeout=min(seconds + 35, max(1, end.timestamp() - time.time() - 60)))
                except subprocess.TimeoutExpired:
                    isolation._kill_process_tree(process)
                    raise TimeoutError("host worker timeout") from None
                finally:
                    isolation._remove_container(name)
            record["returncode"] = process.returncode
        log_text = (run / "raw.log").read_text(encoding="utf-8", errors="replace")
        for key in ("evaluated_moves", "audited_moves", "search_seconds", "best_cost"):
            matches = re.findall(rf"(?<!\S){key}=([0-9]+(?:\.[0-9]+)?)(?!\S)", log_text)
            if len(matches) != 1:
                raise ValueError(f"missing or ambiguous {key}")
            record[key] = float(matches[0]) if key == "search_seconds" else int(matches[0])
        if record["evaluated_moves"] <= 0 or record["search_seconds"] <= 0:
            raise ValueError("empty search")
        if audit and record["audited_moves"] < AUDIT_COUNT:
            raise ValueError("audit trial count incomplete")
        if audit and record["audited_moves"] != record["evaluated_moves"]:
            raise ValueError("audit and evaluated move counts differ")
        record["verification"] = check(instance, json.loads((run / "solution.json").read_bytes()))
        if record["verification"]["cost"] != record["best_cost"]:
            raise ValueError("reported best cost mismatch")
        record["moves_per_search_second"] = record["evaluated_moves"] / record["search_seconds"]
        if process.returncode:
            raise RuntimeError(f"solver exited {process.returncode}")
        record["selected"] = "solution.json"
        record["selected_cost"] = record["verification"]["cost"]
        if cp:
            from scripts import ihtc_search

            cp_started = time.monotonic()
            try:
                cutoff(cp_seconds)
                best = json.loads((run / "solution.json").read_bytes())
                cp_result = ihtc_search.execute(
                    image,
                    target,
                    best,
                    cp_seconds,
                    seed,
                    0,
                    ihtc_search.KINDS,
                    ihtc_search.SOURCE.read_bytes(),
                    deadline=end.timestamp() - 60,
                )
                cp_solution = cp_result["solution"]
                cp_cost = check(instance, cp_solution)["cost"]
                if cp_cost != cp_result["cost"]:
                    raise ValueError("CP result cost mismatch")
                record["cp"] = dict(
                    status="ok",
                    cost=cp_cost,
                    subproblems=cp_result.get("subproblems"),
                    worker_elapsed=cp_result.get("elapsed"),
                    elapsed_seconds=round(time.monotonic() - cp_started, 3),
                )
                (run / "cp-solution.json").write_text(json.dumps(cp_solution), encoding="utf-8")
                if cp_cost < record["verification"]["cost"]:
                    record["selected"] = "cp-solution.json"
                    record["selected_cost"] = cp_cost
            except Exception as exc:
                record["cp"] = dict(
                    status="failed",
                    error=f"{type(exc).__name__}: {exc}",
                    elapsed_seconds=round(time.monotonic() - cp_started, 3),
                )
                raise
        record["status"] = "ok"
    except Exception as exc:
        record.update(status="failed", error=f"{type(exc).__name__}: {exc}")
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - started, 3)
        record["finished"] = datetime.now().astimezone().isoformat()
        (run / "receipt.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--tune", action="store_true")
    parser.add_argument("--target")
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--empty", action="store_true")
    args = parser.parse_args()
    if args.audit or args.tune:
        if (
            (args.audit and args.tune)
            or args.target
            or args.seconds is not None
            or args.temperature is not None
            or args.seed is not None
            or args.empty
        ):
            parser.error("audit and tune use fixed targets, seed, temperature, and budget")
        targets, seconds, seed, temperature = ("i01", "i26", "m26"), 180, 701, 5.0
    else:
        if (
            args.seconds is None
            or args.seconds <= 0
            or args.seed is None
            or args.temperature is None
            or not math.isfinite(args.temperature)
            or args.temperature <= 0
        ):
            parser.error("development requires positive seconds and temperature, and a seed")
        if not ((args.empty and args.target == "i26") or (not args.empty and args.target in TUNING)):
            parser.error("use a tuning target, or --empty --target i26")
        targets, seconds, seed, temperature = (args.target,), args.seconds, args.seed, args.temperature
    end = cutoff(420 if args.tune else seconds)
    inspect = subprocess.run(
        ["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    image = inspect.stdout.strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("image inspect did not return an immutable image ID")
    cutoff(420 if args.tune else seconds)
    folder = cert.RUNS / "strong-development" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    results = []
    if args.tune:
        for arm, start_mode, temp, budget, cp in ARMS:
            arm_folder = folder / arm
            arm_folder.mkdir()
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [
                    pool.submit(run_one, t, budget, 701, temp, False, image, arm_folder, end, start_mode, cp)
                    for t in TUNING
                ]
                results.extend(f.result() for f in as_completed(futures))
    else:
        with ThreadPoolExecutor(max_workers=len(targets)) as pool:
            futures = [
                pool.submit(
                    run_one,
                    t,
                    seconds,
                    seed,
                    temperature,
                    args.audit,
                    image,
                    folder,
                    end,
                    "empty" if args.empty else "warm",
                )
                for t in targets
            ]
            results = [f.result() for f in as_completed(futures)]
    for result in results:
        print(json.dumps(result), flush=True)
    print(f"Results: {folder}")
    return 0 if all(result["status"] == "ok" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
