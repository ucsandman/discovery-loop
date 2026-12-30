"""Create local recipient files. No network, dynamic imports from drafts, or send capability."""

import hashlib
import json
from pathlib import Path
import re
from research_state import atomic_json
from scripts.publish_draft import recipient_text
from value_ledger import machine_level, PORTFOLIO


def digest(data):
    return hashlib.sha256(data).hexdigest()


def assemble(root, source, sample=False):
    from publish import _inside
    from problem_loader import load_problem

    root = Path(root).resolve()
    if sample:
        from problems.ihtc.cases import cases
        from problems.ihtc.verify import check

        _, x, y = next(cases())
        e = {"problem": "ihtc_b", "run_id": "SAMPLE", "candidate_hash": None}
        raw = json.dumps(e).encode()
        contents = {"instance.json": json.dumps(x).encode(), "sol_demo.json": json.dumps(y).encode()}
        values = [("demo", check(x, y)["cost"], None)]
        credits = ["Artificial teaching example. No published start or record."]
        comparative = False
    else:
        source = Path(source).resolve()
        if not source.is_relative_to(root / "runs/research") or source.name != "evidence.json":
            raise ValueError("invalid evidence location")
        raw = source.read_bytes()
        e = json.loads(raw)
        name = e["problem"]
        if name == "ihtc_b":
            return None  # Only an independently certified, freshly compared schedule can be drafted.
        comparative = machine_level(e) == 1
        if name not in PORTFOLIO or not (
            comparative
            or (
                e.get("confirmed") is True
                and e.get("publishable") is True
                and e.get("claim_type") == "benchmark_record"
            )
        ):
            return None
        plugin = load_problem(name)
        rec = plugin.records_load()
        solver = _inside(root, e["candidate_path"]).read_bytes()
        if digest(solver) != e["candidate_hash"]:
            raise ValueError("solver changed")
        contents = {"solver.py": solver}
        credits = []
        values = []
        for j, (rel, h) in enumerate(e["artifacts"].items()):
            f = _inside(root, rel)
            target = e["artifact_targets"][rel]
            if target not in plugin.TARGETS and target not in getattr(plugin, "HOLDOUT", []):
                raise ValueError("unknown target")
            data = f.read_bytes()
            if digest(data) != h:
                raise ValueError("solution changed")
            v, _ = plugin.evaluate(str(f), target)
            if f.read_bytes() != data:
                raise ValueError("solution changed during verification")
            if not comparative and not plugin.beats(v, rec.get(target)):
                raise ValueError("record not beaten")
            contents[f"result-{j}.json"] = data
            values.append((target, v, rec.get(target)))
        if not values or source.read_bytes() != raw:
            raise ValueError("missing or changed evidence")
    name = e["problem"]
    if name == "ihtc_b":
        credits.append(
            "IHTC 2024, https://ihtc2024.github.io/ . Ceschia et al. (2025), https://doi.org/10.1016/j.ordal.2025.200481 . Instances CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ ."
        )
    else:
        credits.append(
            {"cvrp": "CVRPLIB X, Uchoa et al. (2017). Comparator PyVRP.", "miplib_heur": "MIPLIB 2017 and HiGHS."}.get(
                name, PORTFOLIO[name][0]
            )
        )
    key = "SAMPLE" if sample else digest(raw)[:24]
    out = _inside(root, "runs/deliveries/" + key)
    command = "python publish.py --check-package " + key
    summary, message = recipient_text(e, values, sorted(set(credits)), command, sample, comparative)
    contents.update({"SUMMARY.md": summary.encode(), "DRAFT.txt": message.encode()})
    manifest = dict(
        sample=sample,
        problem=name,
        evidence=None if sample else source.relative_to(root).as_posix(),
        evidence_hash=digest(raw),
        candidate_hash=e.get("candidate_hash"),
        values=values,
        files={k: digest(v) for k, v in contents.items()},
    )
    return _stage(root, out, manifest, contents)


def _stage(root, out, manifest, contents):
    from publish import _inside, scan_export

    for k, v in contents.items():
        scan_export(v.decode("utf8"))
        if Path(k).name != k:
            raise ValueError("unsafe name")
    out.mkdir(parents=True, exist_ok=True)
    for k, v in contents.items():
        f = _inside(root, (out / k).relative_to(root).as_posix())
        if f.exists():
            if f.read_bytes() != v:
                raise ValueError("package already exists with different contents")
        else:
            with f.open("xb") as stream:
                stream.write(v)
    receipt = out / "manifest.json"
    if receipt.exists() and json.loads(receipt.read_bytes()) != json.loads(json.dumps(manifest)):
        raise ValueError("manifest changed")
    atomic_json(receipt, manifest)
    return out


def hospital_package(folder):
    """Re-certify each saved schedule against today's two references before staging any files."""
    from problems.ihtc_b import certificate as cert
    from publish import _inside

    relative = Path(folder).resolve().relative_to(cert.RUNS).as_posix()
    if not re.fullmatch(r"(screen/[\w-]+|night/[\w-]+/pass-\d+)", relative):
        raise ValueError("only scored search folders are eligible")
    folder = _inside(cert.RUNS, relative)
    contents, credits, values, starts = {}, [], [], {}
    for path in sorted(folder.glob("*/certificate.json")):
        t = path.parent.name
        if t not in cert.TABLE:
            raise ValueError("unexpected target")
        path = _inside(folder, t + "/certificate.json")
        prior = json.loads(path.read_bytes())
        run = json.loads(_inside(folder, t + "/checkpoint.json").read_bytes())
        if run != prior["run"] or run["target"] != t or not re.fullmatch(r"schedule-\d+\.json", run["file"]):
            raise ValueError("checkpoint changed")
        data = _inside(folder, t + "/" + run["file"]).read_bytes()
        if digest(data) != run["file_hash"]:
            raise ValueError("schedule changed")
        start = prior["start"]
        proof = cert.certify(start, json.loads(data), run)
        if proof["solution_hash"] != prior["solution_hash"]:
            raise ValueError("proof changed")
        contents[f"sol_{t}.json"] = data
        contents[f"proof_{t}.json"] = json.dumps(proof, indent=2, allow_nan=False).encode()
        values.append((t, proof["python"]["cost"], proof["reference"]["best"]))
        starts[t] = start["author"]
        credits.append(proof["claim"] + ". Source " + start["url"])
    if not values:
        return None
    credits.append(
        "IHTC 2024, Ceschia et al. (2025), https://doi.org/10.1016/j.ordal.2025.200481 . Instances CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ ."
    )
    command = "python -m problems.ihtc_b.certificate --package " + relative
    summary, message = recipient_text(
        {"problem": "ihtc_b", "starts": starts, "day": cert.today()}, values, credits, command, False, False
    )
    summary += "\nBoth validators reported zero violations and agreed on each total. Attach only sol_*.json in one email for the day. Recheck on the day you send.\n"
    contents.update({"SUMMARY.md": summary.encode(), "DRAFT.txt": message.encode()})
    manifest = dict(day=cert.today(), source=relative, files={k: digest(v) for k, v in contents.items()})
    key = digest(json.dumps(manifest, sort_keys=True).encode())[:24]
    out = _inside(cert.RUNS, "packages/" + key)
    return _stage(cert.RUNS, out, manifest, contents)


def verify_package(root, key, require_approval=True):
    from publish import approved_evidence, _inside
    from problem_loader import load_problem

    root = Path(root).resolve()
    if not re.fullmatch("SAMPLE|[0-9a-f]{24}", key):
        raise ValueError("bad package id")
    folder = _inside(root, "runs/deliveries/" + key)
    m = json.loads(_inside(root, "runs/deliveries/" + key + "/manifest.json").read_bytes())
    if not m["files"] or {p.name for p in folder.iterdir()} != set(m["files"]) | {"manifest.json"}:
        raise ValueError("file set changed")
    for name, h in m["files"].items():
        f = _inside(root, "runs/deliveries/" + key + "/" + name)
        if f.parent != folder or digest(f.read_bytes()) != h:
            raise ValueError("file hash mismatch")
    if m["sample"]:
        from problems.ihtc.verify import check

        if (
            key != "SAMPLE"
            or check(
                json.loads((folder / "instance.json").read_bytes()), json.loads((folder / "sol_demo.json").read_bytes())
            )["cost"]
            != 7
        ):
            raise ValueError("invalid sample")
    else:
        src = _inside(root, m["evidence"])
        if digest(src.read_bytes()) != m["evidence_hash"] or key != m["evidence_hash"][:24]:
            raise ValueError("evidence changed")
        e = json.loads(src.read_bytes())
        if require_approval:
            approved_evidence(src, root / "runs/research/approvals" / (e["candidate_hash"] + ".json"), root)
        if e["problem"] != m["problem"] or m["files"]["solver.py"] != e["candidate_hash"]:
            raise ValueError("candidate mismatch")
        plugin = load_problem(e["problem"])
        for rel, h in e["artifacts"].items():
            path = _inside(root, rel)
            if digest(path.read_bytes()) != h:
                raise ValueError("artifact mismatch")
            plugin.evaluate(str(path), e["artifact_targets"][rel])
        # Rebuilding is idempotent and checks all derived recipient files against source.
        if assemble(root, src) != folder:
            raise ValueError("no matching claim")
    return m


def ready(root):
    rows = []
    for path in (Path(root) / "runs/deliveries").glob("*/manifest.json"):
        if path.parent.name == "SAMPLE":
            continue
        try:
            m = verify_package(root, path.parent.name)
            rows.append(dict(problem=m["problem"], folder=path.parent.relative_to(root).as_posix()))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError):
            continue
    return rows
