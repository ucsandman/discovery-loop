"""Create local recipient files. Only the trusted hospital reference is fetched. Nothing is sent."""

import hashlib
import json
from pathlib import Path
import re
from research_state import atomic_json
from scripts.publish_draft import recipient_text
from value_ledger import machine_level, PORTFOLIO


def digest(data):
    return hashlib.sha256(data).hexdigest()


def assemble(root, source, sample=False, *, read_only=False):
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
        if name == "circle_packing":
            from morning_brief import publishable_now

            if not publishable_now(root, source, e):
                return None
            rec = plugin.records.current(root / "problems/circle_packing/records.json")
            if not rec:
                return None
        else:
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
    return _stage(root, out, manifest, contents, read_only=read_only)


def _stage(root, out, manifest, contents, *, read_only=False):
    from publish import _inside, scan_export

    for k, v in contents.items():
        scan_export(v.decode("utf8"))
        if Path(k).name != k:
            raise ValueError("unsafe name")
    if not read_only:
        out.mkdir(parents=True, exist_ok=True)
    for k, v in contents.items():
        f = _inside(root, (out / k).relative_to(root).as_posix())
        if read_only or f.exists():
            if f.read_bytes() != v:
                raise ValueError("package already exists with different contents")
        else:
            with f.open("xb") as stream:
                stream.write(v)
    receipt = out / "manifest.json"
    if (read_only or receipt.exists()) and json.loads(receipt.read_bytes()) != json.loads(json.dumps(manifest)):
        raise ValueError("manifest changed")
    if not read_only:
        atomic_json(receipt, manifest)
    return out


def hospital_package(folder, issues=None):
    """Recheck live references and pick the cheapest unsent schedule per target across passes."""
    from problems.ihtc_b import certificate as cert
    from publish import _inside
    import subprocess

    relative = Path(folder).resolve().relative_to(cert.RUNS).as_posix()
    daily = relative == "daily"
    if not daily and not re.fullmatch(r"(screen/[\w-]+|night/[\w-]+/pass-\d+)", relative):
        raise ValueError("only scored search folders are eligible")
    if daily:
        paths = [
            p
            for pattern in ("screen/*/*", "night/*/pass-*/*")
            for name in ("certificate.json", "first-certificate.json", "pending.json")
            for p in cert.RUNS.glob(pattern + "/" + name)
        ]
    else:
        paths = list(_inside(cert.RUNS, relative).glob("*/certificate.json"))
    selected = {}
    for path in sorted(paths):
        t = path.parent.name
        try:
            if t not in cert.TABLE:
                raise ValueError("unexpected target")
            path = _inside(cert.RUNS, path.relative_to(cert.RUNS).as_posix())
            prior = json.loads(path.read_bytes())
            run = prior["run"]
            if run["target"] != t or not re.fullmatch(r"schedule-\d+\.json", run["file"]):
                raise ValueError("invalid checkpoint")
            if not daily and run != json.loads(_inside(path.parent, "checkpoint.json").read_bytes()):
                raise ValueError("checkpoint changed")
            if run["cost"] >= cert.sent_cost(t) or (t in selected and run["cost"] >= selected[t][0]["run"]["cost"]):
                continue
            data = _inside(path.parent, run["file"]).read_bytes()
            if digest(data) != run["file_hash"]:
                raise ValueError("schedule changed")
            if prior["solution_hash"] != digest(json.dumps(json.loads(data), sort_keys=True).encode()):
                raise ValueError("proof changed")
            selected[t] = (prior, data, path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if not daily:
                raise
            if issues is not None:
                issues.append(f"{t} withheld: {exc}")
    contents, credits, values, starts = {}, [], [], {}
    for t, (prior, data, path) in sorted(selected.items()):
        start = prior["start"]
        try:
            proof = cert.certify(start, json.loads(data), prior["run"])
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
            if not daily:
                raise
            if issues is not None:
                issues.append(f"{t} withheld: {exc}")
            continue
        if path.name == "pending.json":
            atomic_json(path.parent / "certificate.json", proof)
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
        {
            "problem": "ihtc_b",
            "starts": starts,
            "day": cert.today(),
            "previous": {t: cert.sent_cost(t) for t in starts if cert.sent_cost(t) < float("inf")},
        },
        values,
        credits,
        command,
        False,
        False,
    )
    summary += "\nBoth validators reported zero violations and agreed on each total. Attach only sol_*.json in one email for the day. Recheck on the day you send.\n"
    contents.update({"SUMMARY.md": summary.encode(), "DRAFT.txt": message.encode()})
    manifest = dict(day=cert.today(), source=relative, files={k: digest(v) for k, v in contents.items()})
    key = digest(json.dumps(manifest, sort_keys=True).encode())[:24]
    out = _inside(cert.RUNS, "packages/" + key)
    return _stage(cert.RUNS, out, manifest, contents)


def verify_package(root, key, require_approval=True, *, read_only=False):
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
        if assemble(root, src, read_only=read_only) != folder:
            raise ValueError("no matching claim")
    return m


def _hospital_ready(root, withheld, *, read_only=False):
    from problems.ihtc_b import certificate as cert
    from publish import _inside
    from scripts.publish_draft import IHTP_CREDIT

    home = root / "runs/ihtc-b"
    paths = sorted((home / "packages").glob("*/manifest.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    found = []
    listing = None
    for path in paths:
        folder = path.parent
        rel = folder.relative_to(root).as_posix()
        try:
            manifest = json.loads(_inside(root, rel + "/manifest.json").read_bytes())
            if digest(json.dumps(manifest, sort_keys=True).encode())[:24] != folder.name:
                raise ValueError("manifest hash mismatch")
            files = manifest["files"]
            targets = sorted(k[4:-5] for k in files if k.startswith("sol_") and k.endswith(".json"))
            expected = {"DRAFT.txt", "SUMMARY.md"} | {
                prefix + t + ".json" for prefix in ["proof_", "sol_"] for t in targets
            }
            if (
                not targets
                or any(t not in cert.TABLE for t in targets)
                or set(files) != expected
                or {p.name for p in folder.iterdir()} != expected | {"manifest.json"}
            ):
                raise ValueError("unexpected package files")
            for k, h in files.items():
                if digest(_inside(root, rel + "/" + k).read_bytes()) != h:
                    raise ValueError("file hash mismatch")
            for t in targets:
                proof = json.loads((folder / f"proof_{t}.json").read_bytes())
                if proof["run"]["file_hash"] != files[f"sol_{t}.json"] or proof["start"]["target"] != t:
                    raise ValueError("proof hash mismatch")
                if proof["python"]["cost"] >= cert.sent_cost(t):
                    raise ValueError(f"{t} already sent")
                if manifest["day"] != cert.today():
                    raise ValueError("prior date, rebuild the daily package")
                if found:
                    raise ValueError("superseded by the latest verified package")
                if listing is None:
                    listing = cert.listing()
                current = cert.refresh(listing[t], cache=False) if read_only else cert.refresh(listing[t])
                if current["best"] != proof["reference"]["best"] or current["best"] <= proof["python"]["cost"]:
                    raise ValueError(f"{t} published best changed to {current['best']}")
                actual = cert.check(cert.instance(t), json.loads((folder / f"sol_{t}.json").read_bytes()))
                if actual["cost"] != proof["python"]["cost"]:
                    raise ValueError("schedule cost changed")
                cert.qualify(proof["start"], current, proof["python"], proof["official"], cert.today())
            draft = (folder / "DRAFT.txt").read_text(encoding="utf8").splitlines()
            if f"Subject: IHTP-UB - {IHTP_CREDIT}" not in draft or IHTP_CREDIT not in draft:
                raise ValueError("credit setting changed, rebuild package")
            found.append(dict(problem="ihtc_b", folder=rel, targets=targets))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, ValueError)
                else "could not verify package or reach current public reference"
            )
            withheld.append(dict(folder=rel, reason=reason))
    return found


def ready(root, withheld=None, *, read_only=False):
    rows = []
    for path in (Path(root) / "runs/deliveries").glob("*/manifest.json"):
        if path.parent.name == "SAMPLE":
            continue
        try:
            m = verify_package(root, path.parent.name, read_only=read_only)
            rows.append(dict(problem=m["problem"], folder=path.parent.relative_to(root).as_posix()))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError) as exc:
            if withheld is not None:
                withheld.append(dict(folder=path.parent.relative_to(root).as_posix(),
                                     reason=str(exc) if isinstance(exc, ValueError) else "Package verification failed"))
    rows.extend(_hospital_ready(Path(root).resolve(), withheld if withheld is not None else [], read_only=read_only))
    return rows
