"""Draft outside the plugin tree. Only trusted, independent fixtures can unlock code review."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import uuid

import arc_catalogue
import isolation
from research_state import atomic_json

ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "runs" / "quarantine"
CURATED = {
    "ihtc_b": dict(
        beneficiary="IHTP research community",
        source="https://ihtc2024.github.io/ihtp/index.html",
        licence="CC BY 4.0",
        route="Eugenia Zanazzo, IHTP-UB",
        alternative="Published solutions, credited in sources.json",
    ),
    "uhhc": dict(
        beneficiary="University of Udine IoLab",
        source="https://github.com/iolab-uniud/uhhc",
        licence="CC BY 4.0",
        toolbox="https://github.com/iolab-uniud/uhhc-toolbox",
        alternative="Published UHHC solutions",
        route="",
        reason="No documented recipient accepting improved schedules in the dataset or toolbox documentation.",
    ),
}
FILES = ("problem.py", "verify.py", "seed_solver.py", "bad.json")


def candidates():
    snapshot = arc_catalogue.load_catalogue() or {}
    # Titles, statements, URLs and starter prompts stay in the catalogue, outside the instruction channel.
    result = {"arc-" + c["id"]: {"sources": c["sources"], "origin": "ARC"} for c in snapshot.get("problems", [])}
    result.update(CURATED)
    return result


def blockers(meta):
    problems = [k for k in ("beneficiary", "source", "route", "alternative") if not meta.get(k)]
    if not meta.get("source", "").startswith("https://"):
        problems.append("beneficiary source")
    if meta.get("licence") not in {"CC BY 4.0", "MIT", "Apache-2.0", "CC0"}:
        problems.append("usable licence")
    return problems


def draft(key, generate=False):
    if not re.fullmatch("[a-z0-9_-]{1,100}", key):
        raise ValueError("Invalid id")
    meta = candidates()[key]
    folder = QUEUE / key / uuid.uuid4().hex
    folder.mkdir(parents=True)
    atomic_json(folder / "source.json", meta)
    if key == "ihtc_b":
        from problems.ihtc.cases import cases

        for f in FILES[:3]:
            source = ROOT / "problems" / ("ihtc" if f == "verify.py" else key) / f
            (folder / f).write_bytes(source.read_bytes())
        atomic_json(folder / "bad.json", [[x, y] for k, x, y in cases() if k != "valid"])
    elif generate:
        from providers import call_model

        # Only an identifier, never externally fetched prose. No tools, keys, network in execution, or admission.
        prompt = (
            "Draft a Python discovery-loop benchmark for the topic identified by these quoted data tokens: "
            + json.dumps(key.split("-"))
            + ". Return a JSON object in text with exactly problem.py, verify.py, seed_solver.py and bad.json as string values. "
            "Verifier defines check(instance,solution) returning a cost dict or raising ValueError. No solver import. "
            "Seed reads instance.json, accepts --target --time --seed --out, writes a JSON solution envelope. "
            "bad.json contains a list of invalid [instance, solution] pairs. Use no tools."
        )
        response = call_model(prompt, provider="astra", purpose="generation", max_cost=2)
        if response.get("error"):
            raise RuntimeError("Subscription draft failed")
        files = json.loads(response["text"])
        if set(files) != set(FILES):
            raise ValueError("Incomplete draft")
        for f in FILES:
            if not isinstance(files[f], str) or len(files[f]) > 300000:
                raise ValueError("invalid draft")
            (folder / f).write_text(files[f], encoding="utf8")
    return folder


HARNESS = """import json,sys
from verify import check
out=[]
for x,y in json.load(open('cases.json')):
    try: out.append(check(x,y)['cost'])
    except ValueError: out.append(None)
json.dump(out,open(sys.argv[-1],'w'))
"""
MUTANT = "def check(instance,solution): return {'cost': 0}"


def sandbox(files, image, target="control"):
    # Each role gets a new workspace. Never put a seed in the verifier's import path.
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        sub = stage / "problems" / "quarantine"
        sub.mkdir(parents=True)
        (stage / "worker_entry.py").write_text(isolation._WORKER_SCRIPT, encoding="utf8")
        for name, data in files.items():
            ((stage if name == "solver.py" else sub) / name).write_bytes(data)
        name = "intake-" + uuid.uuid4().hex
        cmd = isolation._docker_command(stage, "quarantine", target, 2, 42, image, name)
        result, data = isolation._worker_result(isolation._execute_container(cmd, 45, name))
        if result.returncode or not data:
            raise RuntimeError("isolated draft execution failed: " + result.stderr[-240:])
        return json.loads(data)


def gate(key, folder, mutant=False):
    # Independent fixtures are supplied under version control, outside the writable queue.
    fixture = ROOT / "data" / "intake" / (key + ".json")
    reviewed = json.loads(fixture.read_bytes()) if fixture.is_file() else {}
    meta = CURATED.get(key, reviewed.get("metadata", {}))
    issues = blockers(meta)
    if issues:
        return dict(ready=False, blocked=issues, reason=meta.get("reason", "Independent source review required"))
    if key != "ihtc_b":
        return fixture_gate(folder, reviewed, mutant)
    from problems.ihtc_b.problem import TABLE, CACHE
    from problems.ihtc.cases import cases
    from problems.ihtc.verify import check

    audit = json.loads((ROOT / "problems/ihtc/audit.json").read_bytes())
    if json.loads((CACHE / "audit.json").read_bytes()) != audit:
        raise ValueError("repeat official differential")
    files = {k: isolation._regular_source(folder / k, k).read_bytes() for k in FILES}
    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    if files["problem.py"] != (ROOT / "problems/ihtc_b/problem.py").read_bytes():
        raise ValueError("plugin binding changed")
    bad = json.loads(files["bad.json"])
    if not bad or bad != [[x, y] for k, x, y in cases() if k != "valid"]:
        raise ValueError("planted cases changed")
    inputs = []
    expected = []
    for t, row in TABLE.items():
        pair = []
        for name, h in ((t, "instance_hash"), ("sol_" + t, "solution_hash")):
            data = (CACHE / (name + ".json")).read_bytes()
            if hashlib.sha256(data).hexdigest() != row[h]:
                raise ValueError("source drift")
            pair.append(json.loads(data))
        inputs.append(pair)
        expected.append(audit["rows"][t])
    if len(expected) != 60 or len(bad) != 9:
        raise ValueError("incomplete reference")
    image = isolation.preflight()["details"]["image_id"]

    def verify(source):
        return sandbox(
            {"solver.py": HARNESS.encode(), "verify.py": source, "cases.json": json.dumps(inputs + bad).encode()}, image
        )

    observed = verify(MUTANT.encode() if mutant else files["verify.py"])

    def passes(values):
        return values == expected + [None] * len(bad)

    if not passes(observed):
        return dict(
            ready=False,
            blocked=["reference disagreement or accepted planted invalid"],
            accepted_bad=sum(x is not None for x in observed[len(expected) :]),
        )
    if passes(verify(MUTANT.encode())):
        raise ValueError("gate failed mutation control")
    x, y = inputs[0]
    seed = sandbox(
        {
            "solver.py": files["seed_solver.py"],
            "verify.py": files["verify.py"],
            "instance.json": json.dumps(x).encode(),
            "start.json": json.dumps(y).encode(),
        },
        image,
        "i01",
    )
    cost = check(x, seed["solution"])["cost"]
    return dict(
        ready=True,
        approved=False,
        hashes=hashes,
        reference=len(expected),
        rejected=len(bad),
        mutant="rejected",
        target="i01",
        seed_cost=cost,
        published_cost=expected[0],
        credit=TABLE["i01"]["author"],
        image=image,
    )


def fixture_gate(folder, reference, mutant):
    """Use an independently supplied oracle and real competitor on a reviewed input."""
    if not all(reference.get(k) for k in ("oracle", "examples", "instance", "alternative_solver", "invalid")):
        return dict(ready=False, blocked=["independent challenge fixtures"])
    files = {f: isolation._regular_source(folder / f, f).read_bytes() for f in FILES}
    if not files["problem.py"].strip():
        raise ValueError("empty plugin")
    examples = reference["examples"]
    bad = json.loads(files["bad.json"])
    if not bad:
        raise ValueError("draft has no negatives")
    negatives = reference["invalid"] + bad
    image = isolation.preflight()["details"]["image_id"]

    def judge(source, items):
        return sandbox(
            {"solver.py": HARNESS.encode(), "verify.py": source, "cases.json": json.dumps(items).encode()}, image
        )

    instance = reference["instance"]

    def solve(source):
        return sandbox({"solver.py": source, "instance.json": json.dumps(instance).encode()}, image)["solution"]

    solutions = [solve(files["seed_solver.py"]), solve(reference["alternative_solver"].encode())]
    valid = examples + [[instance, s] for s in solutions]
    batch = valid + negatives
    oracle = judge(reference["oracle"].encode(), batch)
    import math

    if (
        not isinstance(oracle, list)
        or len(oracle) != len(batch)
        or not all(type(v) in (int, float) and math.isfinite(v) for v in oracle[: len(valid)])
        or oracle[len(valid) :] != [None] * len(negatives)
    ):
        raise ValueError("invalid reference, seed, comparator or negative")
    broken = judge(MUTANT.encode(), batch)
    if broken == oracle or (broken if mutant else judge(files["verify.py"], batch)) != oracle:
        return dict(ready=False, blocked=["reference disagreement or accepted planted invalid"])
    return dict(
        ready=True,
        approved=False,
        reference=len(valid),
        rejected=len(negatives),
        mutant="rejected",
        seed_cost=oracle[len(examples)],
        alternative_cost=oracle[len(examples) + 1],
        hashes={k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
        image=image,
    )


def review_queue(root):
    rows = []
    for path in (Path(root) / "runs/quarantine").glob("*/*/gate.json"):
        try:
            report = json.loads(path.read_bytes())
            if report.get("ready") and all(
                hashlib.sha256((path.parent / f).read_bytes()).hexdigest() == report["hashes"][f] for f in FILES
            ):
                rows.append(path.parent.relative_to(root).as_posix())
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("slug", nargs="?")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--mutant", action="store_true")
    a = p.parse_args()
    if not a.slug:
        print(json.dumps({"count": len(candidates()), "ids": list(candidates())}))
        return
    folder = draft(a.slug, a.generate)
    report = gate(a.slug, folder, a.mutant)
    report["folder"] = folder.relative_to(ROOT).as_posix()
    atomic_json(folder / "gate.json", report)
    print(json.dumps(report))
    if not report["ready"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
