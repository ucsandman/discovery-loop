"""Known-instance certificates only. This module cannot promote a solver."""

import hashlib
import html
from http.client import HTTPException
import json
import re
import subprocess
import tempfile
import urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from problems.ihtc.verify import check
from .problem import TABLE, CACHE, HERE
from research_state import atomic_json

ROOT = HERE.parents[1]
RUNS = ROOT / "runs" / "ihtc-b"
SITE = "https://ihtc2024.github.io/ihtp/index.html"
BOUNDS = json.loads((HERE / "lower_bounds.json").read_bytes())["bounds"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def today():
    return datetime.now().astimezone().date().isoformat()


def download(url):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            if (
                r.url != url
                or parsedate_to_datetime(r.headers.get("Date", "")).astimezone().date().isoformat() != today()
            ):
                raise ValueError("stale or redirected source")
            data = r.read(4_000_001)
            if len(data) > 4_000_000:
                raise ValueError("oversized response")
            return data
    except HTTPException as exc:
        raise OSError("incomplete public reference response") from exc


def listing():
    page = download(SITE)
    rows = {}
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page.decode(), re.S | re.I):
        cells = [
            html.unescape(re.sub("<[^>]+>", "", s)).strip()
            for s in re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)
        ]
        if len(cells) != 5 or cells[0] not in TABLE:
            continue
        t, cost, _, author, date = cells
        if not author or t in rows or TABLE[t]["url"].split(".io/")[1] not in tr:
            raise ValueError("review source link " + t)
        rows[t] = dict(
            target=t,
            cell=int(cost),
            author=author,
            last_improved=datetime.strptime(date, "%d/%m/%Y").date().isoformat(),
            downloaded=today(),
            table_sha256=sha(page),
            url=TABLE[t]["url"],
        )
    if rows.keys() != TABLE.keys():
        raise ValueError(f"expected 60 targets, got {len(rows)}")
    return rows


def instance(t):
    data = (CACHE / f"{t}.json").read_bytes()
    if sha(data) != TABLE[t]["instance_hash"]:
        raise ValueError("instance drift")
    return json.loads(data)


def refresh(row, *, cache=True):
    t = row["target"]
    raw = download(row["url"])
    solution = json.loads(raw)
    x = instance(t)
    verified = check(x, solution)
    h = sha(raw)
    location = RUNS / "sources" / (h + ".json")
    if location.exists() and sha(location.read_bytes()) != h:
        raise ValueError("cached solution hash mismatch")
    if cache and not location.exists():
        location.parent.mkdir(exist_ok=True, parents=True)
        location.write_bytes(raw)
    cost = verified["cost"]
    best = min(cost, row["cell"])
    return {
        **row,
        **verified,
        "best": best,
        "solution_hash": h,
        "instance_hash": TABLE[t]["instance_hash"],
        "lower_bound": BOUNDS[t],
        "gap": round((best - BOUNDS[t]) / BOUNDS[t], 5),
        "patients": len(x["patients"]),
    }


def snapshot():
    rows = listing()
    with ThreadPoolExecutor(4) as pool:
        catalog = list(pool.map(refresh, rows.values()))
    catalog.sort(key=lambda r: -r["gap"])
    atomic_json(RUNS / "ranking.json", catalog)
    return catalog


def official(t, solution):
    # Mount only the frozen executable, a single instance and the candidate data.
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        binary = (CACHE / "validator").read_bytes()
        audited = json.loads((CACHE / "audit.json").read_bytes())
        pinned = json.loads((HERE.parent / "ihtc" / "audit.json").read_bytes())
        if (
            audited.get("binary_sha256") != sha(binary)
            or audited["official_sha256"] != pinned["official_sha256"]
            or audited["rows"] != pinned["rows"]
            or audited["mismatches"]
        ):
            raise ValueError("validator differs from audit. Run python scripts/ihtc_audit.py")
        (stage / "validator").write_bytes(binary)
        (stage / "validator").chmod(0o555)
        (stage / "instance.json").write_text(json.dumps(instance(t)), encoding="utf8")
        (stage / "schedule.json").write_text(json.dumps(solution, allow_nan=False), encoding="utf8")
        report = subprocess.run(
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
                "1g",
                "--cpus",
                "1",
                "--pids-limit",
                "32",
                "-v",
                f"{stage}:/proof:ro",
                "-w",
                "/proof",
                "node:20-bookworm",
                "./validator",
                "instance.json",
                "schedule.json",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=45,
        ).stdout

    def total(label):
        matches = re.findall("^Total " + label + r" = (\d+)\s*$", report, re.M)
        if len(matches) != 1:
            raise ValueError("missing official " + label)
        return int(matches[0])

    return dict(violations=total("violations"), cost=total("cost"), output=report, binary_hash=sha(binary))


def qualify(start, reference, ours, cpp, day):
    if start["target"] != reference["target"] or reference["downloaded"] != day:
        raise ValueError("stale or unrelated reference")
    if ours["violations"] != 0 or cpp["violations"] != 0:
        raise ValueError("infeasible")
    if ours["cost"] != cpp["cost"]:
        raise ValueError("validators disagree")
    if ours["cost"] >= min(reference["cost"], reference["cell"], start["cost"]):
        raise ValueError("no strict improvement")
    return f"improved solution for instance {start['target']}, starting from the solution by {start['author']}"


def sent_cost(t):
    """The operator's local receipt excludes duplicates, including cost-neutral rewrites."""
    ceiling = float("inf")
    for p in (RUNS / "submissions").glob("*.json"):
        receipt = json.loads(p.read_bytes())
        if receipt.get("instance") == t and str(receipt.get("status", "")).startswith(
            ("sent", "accepted", "submitted")
        ):
            ceiling = min(ceiling, int(receipt["candidate"]))
    return ceiling


def certify(start, solution, run):
    t = start["target"]
    if (
        not re.fullmatch("[a-f0-9]{64}", start["solution_hash"])
        or start["url"] != TABLE[t]["url"]
        or not start["author"].strip()
        or not re.fullmatch("[a-f0-9]{64}", run["solver_hash"])
        or run["threads"] != 1
        or not isinstance(run["seed"], int)
        or not 0 < run["elapsed"] <= run["budget"] + 1
        or run["initial"] != run.get("continuation", start)["cost"]
    ):
        raise ValueError("missing or changed search provenance")
    if "continuation" in run:
        parent = run["continuation"]
        if (
            not re.fullmatch("[a-f0-9]{64}", parent["sha256"])
            or not parent["origin"]
            or not run["cost"] <= parent["cost"] < start["cost"]
        ):
            raise ValueError("invalid continuation")
        data = (RUNS / "sources" / (parent["sha256"] + ".json")).read_bytes()
        if sha(data) != parent["sha256"] or check(instance(t), json.loads(data))["cost"] != parent["cost"]:
            raise ValueError("continuation changed")
    archive = RUNS / "sources" / (run["solver_hash"] + ".txt")
    if run["solver_hash"] != sha((archive if archive.exists() else HERE / "lns.py").read_bytes()):
        raise ValueError("solver changed")
    original = (RUNS / "sources" / (start["solution_hash"] + ".json")).read_bytes()
    if sha(original) != start["solution_hash"] or check(instance(t), json.loads(original))["cost"] != start["cost"]:
        raise ValueError("starting solution changed")
    if run["kind"] != "scored" or run["target"] != t or run["start_hash"] != start["solution_hash"]:
        raise ValueError("invalid search provenance")
    ours = dict(violations=0, **check(instance(t), solution))
    if ours["cost"] != run["cost"]:
        raise ValueError("recorded cost changed")
    cpp = official(t, solution)
    reference = refresh(listing()[t])
    claim = qualify(start, reference, ours, cpp, today())
    if ours["cost"] >= sent_cost(t):
        raise ValueError("already sent or superseded by a sent schedule")
    return dict(
        claim=claim,
        scope="single published-start schedule only",
        start=start,
        reference=reference,
        python=ours,
        official=cpp,
        run=run,
        solution_hash=sha(json.dumps(solution, sort_keys=True).encode()),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--package")
    args = parser.parse_args()
    if args.package:
        from delivery import hospital_package

        issues = []
        out = hospital_package(RUNS / args.package, issues)
        for reason in issues:
            print(reason)
        print(out or "No certified schedules to package")
        if issues:
            raise SystemExit(1)
        raise SystemExit(0)
    rows = snapshot()
    print(
        "fresh", len(rows), "mismatches", [(r["target"], r["cell"], r["cost"]) for r in rows if r["cell"] != r["cost"]]
    )
    for row in rows:
        print(
            row["target"],
            row["cost"],
            row["lower_bound"],
            row["gap"],
            row["patients"],
            row["last_improved"],
            *row["components"].values(),
        )
