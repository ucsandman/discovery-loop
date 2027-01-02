"""Run four independent scratch searches: python scripts/ihtc_scratch.py.

Requires the locally built discovery-ihtc:strong image and verified instance caches.
Run only between 06:00 and 20:30 local time, with 12 minutes remaining.
Results are stored in runs/ihtc-b/strong-scratch/<unique-id>/.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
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
SECONDS = 600
SEED = 701


def cutoff(now):
    start = now.replace(hour=6, minute=0, second=0, microsecond=0)
    end = now.replace(hour=20, minute=30, second=0, microsecond=0)
    if now < start or (end - now).total_seconds() < SECONDS + 120:
        raise RuntimeError("Need 600 seconds plus a 120-second reserve before 20:30 local time")
    return end


def run_one(kind, target, instance, image, folder, end):
    name = "ihtc-scratch-" + uuid.uuid4().hex
    run = folder / f"{kind}-{target}"
    run.mkdir()
    record = dict(
        solver=kind,
        target=target,
        seed=SEED,
        seconds=SECONDS,
        image_id=image,
        container=name,
        started=datetime.now().astimezone().isoformat(),
    )
    started = time.monotonic()
    process = None
    try:
        cutoff(datetime.now().astimezone())
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "instance.json").write_text(json.dumps(instance), encoding="utf-8")
            cmd = isolation._docker_command(stage, "ihtc_b", target, SECONDS, SEED, image, name)
            cmd[cmd.index("--cpus") + 1] = "1"
            cmd[cmd.index("--workdir") + 1] = "/workspace"
            if kind == "lajci":
                pos = cmd.index(image)
                cmd[pos:pos] = ["--env", "NTH=1", "--env", "STATS=1"]
            args = (
                [
                    "/usr/local/bin/sdu",
                    "/workspace/instance.json",
                    str(SEED),
                    "/output/solution.json",
                    "0",
                    str(SECONDS),
                ]
                if kind == "sdu"
                else [
                    "/usr/local/bin/lajci",
                    "/workspace/instance.json",
                    "/output/solution.json",
                    str(SECONDS),
                    str(SEED),
                ]
            )
            # The 600s solver clock excludes SDU initialization and final JSON serialization.
            # An absolute deadline also covers delayed starts if the host disappears.
            cmd[cmd.index(image) + 1 :] = [
                "python",
                "-c",
                "import os,sys,time; left=min(float(sys.argv[1])-time.time(),float(sys.argv[2])); "
                "left>0 or sys.exit(124); os.execvp('timeout',['timeout','-s','KILL',str(left),*sys.argv[3:]])",
                str(end.timestamp() - 60),
                str(SECONDS + 20),
                "sh",
                "-c",
                '"$@" 1>&2; rc=$?; if [ -f /output/solution.json ]; then cat /output/solution.json; fi; exit "$rc"',
                "scratch",
                *args,
            ]
            with (run / "solution.json").open("wb") as output, (run / "raw.log").open("wb") as log:
                process = subprocess.Popen(cmd, stdout=output, stderr=log)
                try:
                    process.wait(
                        timeout=min(SECONDS + 35, max(1, (end - datetime.now().astimezone()).total_seconds() - 60))
                    )
                except subprocess.TimeoutExpired:
                    isolation._kill_process_tree(process)
                    raise TimeoutError("host worker timeout") from None
                finally:
                    isolation._remove_container(name)
            record["returncode"] = process.returncode
        log_text = (run / "raw.log").read_text(encoding="utf-8", errors="replace")
        if kind == "lajci":
            counters = re.findall(r"^cls (\d+) eval (\d+) imp \d+ zero \d+$", log_text, re.MULTILINE)
            if len(counters) == 7 and {int(c) for c, _ in counters} == set(range(7)):
                record["evaluated_moves"] = sum(int(n) for _, n in counters)
                record["move_count_scope"] = "seven search classes; excludes descent"
        else:
            moves = re.findall(r"^(sa|ils)_evaluated_moves=(\d+)$", log_text, re.MULTILINE)
            search = re.findall(r"^search_seconds=([\d.]+)$", log_text, re.MULTILINE)
            if len(moves) == 2 and {k for k, _ in moves} == {"sa", "ils"}:
                record["evaluated_moves"] = sum(int(n) for _, n in moves)
                record["move_count_scope"] = "SA and ILS hard deltas, excluding perturbation internals"
            if search:
                record["search_seconds"] = float(search[-1])
        data = (run / "solution.json").read_bytes()
        if not data:
            raise ValueError("solver returned no solution")
        record["verification"] = check(instance, json.loads(data))
        if not record.get("evaluated_moves"):
            raise ValueError("missing or empty evaluation counters")
        record["status"] = "ok" if process.returncode == 0 else "solver_failed_with_solution"
    except Exception as exc:
        record.update(status="failed", error=f"{type(exc).__name__}: {exc}")
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - started, 3)
        if "evaluated_moves" in record and record["elapsed_seconds"]:
            record["moves_per_elapsed_second"] = record["evaluated_moves"] / record["elapsed_seconds"]
        record["finished"] = datetime.now().astimezone().isoformat()
        (run / "receipt.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def main():
    end = cutoff(datetime.now().astimezone())
    instances = {target: cert.instance(target) for target in ("i26", "m26")}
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
    cutoff(datetime.now().astimezone())
    folder = ROOT / "runs" / "ihtc-b" / "strong-scratch" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(run_one, kind, target, instances[target], image, folder, end)
            for kind in ("sdu", "lajci")
            for target in instances
        ]
        results = [future.result() for future in as_completed(futures)]
    for result in results:
        print(json.dumps(result), flush=True)
    print(f"Results: {folder}")
    return 0 if all(result["status"] == "ok" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
