"""Download data only. Build and execute the independent validator in networkless containers."""

import hashlib
import json
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from problems.ihtc.verify import check
from problems.ihtc.cases import cases
from problems.ihtc_b.problem import TABLE, CACHE

BASE = "https://ihtc2024.github.io/assets/files/"


def fetch(name, url):
    p = CACHE / name
    if not p.exists():
        p.write_bytes(urllib.request.urlopen(url, timeout=45).read())
    return p


def prepare():
    CACHE.mkdir(exist_ok=True, parents=True)
    for tag in ("competition", "final"):
        name = f"ihtc2024_{tag}_instances.zip"
        with zipfile.ZipFile(fetch(name, BASE + name)) as z:
            for f in z.namelist():
                if Path(f).stem in TABLE and f.endswith(".json"):
                    (CACHE / Path(f).name).write_bytes(z.read(f))
    for t, v in TABLE.items():
        for f, key in [(fetch(f"sol_{t}.json", v["url"]), "solution_hash"), (CACHE / f"{t}.json", "instance_hash")]:
            if hashlib.sha256(f.read_bytes()).hexdigest() != v[key]:
                raise ValueError(f"{t} changed, review costs and author before refreezing")
    fetch("IHTP_Validator.cc", BASE + "IHTP_Validator.cc")
    fetch("json.hpp", "https://raw.githubusercontent.com/nlohmann/json/v3.11.3/single_include/nlohmann/json.hpp")
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{CACHE}:/src",
            "-w",
            "/src",
            "node:20-bookworm",
            "g++",
            "-std=c++17",
            "IHTP_Validator.cc",
            "-o",
            "validator",
        ],
        check=True,
        timeout=120,
    )


def audit():
    jobs = {
        t: (json.loads((CACHE / f"{t}.json").read_bytes()), json.loads((CACHE / f"sol_{t}.json").read_bytes()))
        for t in TABLE
    }
    for key, x, y in cases():
        k = key.replace(" ", "_")
        jobs[k] = x, y
        for name, data in ((k, x), ("sol_" + k, y)):
            (CACHE / (name + ".json")).write_text(json.dumps(data))
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "65532:65532",
            "--memory",
            "2g",
            "--pids-limit",
            "64",
            "-v",
            f"{CACHE}:/src:ro",
            "-w",
            "/src",
            "node:20-bookworm",
            "sh",
            "-c",
            'for t do echo "CASE $t"; ./validator "$t.json" "sol_$t.json" 2>&1; done',
            "audit",
            *jobs,
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    mismatches = {}
    rows = {}
    for item in result.stdout.split("CASE ")[1:]:
        k, _, body = item.partition("\n")
        x, y = jobs[k]
        violation = re.search(r"Total violations = (\d+)", body)
        # The reference rejects off-roster assignments while parsing, before it prints totals.
        off_duty = k == "H8_duty" and "Assigning a non-working nurse" in body
        if not violation and not off_duty:
            raise ValueError((k, body[-200:], result.stderr[-200:]))
        if k.startswith("H"):
            try:
                check(x, y)
            except ValueError as err:
                if str(err) != k.replace("_", " ") or not (off_duty or int(violation[1]) > 0):
                    raise
            else:
                raise ValueError("invalid accepted " + k)
            rows[k] = "rejected"
        else:
            a = check(x, y)
            components = list(map(int, re.findall(r"\.{2,}(\d+)\s+\(", body)))
            if (
                int(violation[1])
                or list(a["components"].values()) != components
                or a["cost"] != int(re.search(r"Total cost = (\d+)", body)[1])
            ):
                raise ValueError((k, a, body))
            rows[k] = a["cost"]
            if k in TABLE and TABLE[k]["cost"] != a["cost"]:
                mismatches[k] = [TABLE[k]["cost"], a["cost"]]
    if rows.keys() != jobs.keys() or len(TABLE) != 60:
        raise ValueError("incomplete audit")
    report = {
        "official_sha256": hashlib.sha256((CACHE / "IHTP_Validator.cc").read_bytes()).hexdigest(),
        "binary_sha256": hashlib.sha256((CACHE / "validator").read_bytes()).hexdigest(),
        "rows": rows,
        "mismatches": mismatches,
    }
    (CACHE / "audit.json").write_text(json.dumps(report, indent=2))
    print(
        f"published={len(TABLE)} components={8 * len(TABLE)} invalid={len(rows) - len(TABLE) - 1} control=1 mismatches={mismatches}"
    )
    if mismatches:
        raise ValueError("use recomputed file costs before continuing")


if __name__ == "__main__":
    prepare()
    audit()
