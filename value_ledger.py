"""Derived machine evidence plus explicit, local operator attestations. Never used in prompts."""

import json
import math
from pathlib import Path
from urllib.parse import urlsplit
from research_state import atomic_json
from free_tools import MATCHED

# Only reviewed plugins are schedulable. Routes are public destinations, never executable.
PORTFOLIO = {
    "cvrp": ("CVRPLIB maintainers", "https://galgos.inf.puc-rio.br/cvrplib/"),
    "miplib_heur": ("HiGHS maintainers", "https://github.com/ERGO-Code/HiGHS/issues"),
    "matrix_multiplication": ("Matrix multiplication researchers", ""),
    "pglib_opf": ("PGLib-OPF maintainers", "https://github.com/power-grid-lib/pglib-opf/issues"),
    "circle_packing": ("Packomania", "https://www.packomania.com/csqv/csqv.html"),
    "ihtc": ("IHTP researchers", ""),
    "ihtc_b": ("Eugenia Zanazzo, IHTP", "https://ihtc2024.github.io/ihtp/index.html"),
    "miplib": ("MIPLIB maintainers", ""),
    "miplib_open": ("MIPLIB maintainers", ""),
}
EXPLORATION = ("ihtc", "ihtc_b")


def machine_level(e):
    c = e.get("confirmation") or {}
    if not (
        e.get("status") == "completed"
        and e.get("confirmed") is True
        and c.get("passes") is True
        and len({p["seed"] for p in c.get("pairs", [])}) >= 3
        and e.get("candidate_hash")
    ):
        return None
    ext = e.get("external") or {}
    b = e.get("baseline") or {}
    tool = MATCHED.get(e["problem"])
    rows = ext.get("rows", [])
    comp = b.get("comparison") or {}
    if not (
        tool
        and ext.get("tool") == tool
        and ext.get("status") == "matched"
        and b.get("solver_hash")
        and comp.get("passes") is True
        and ext.get("cpu_limit") == 4
        and ext.get("seconds_per_case", 0) > 0
        and (e.get("worker_environment") or {}).get("image_id")
        and len(rows) == len(c["pairs"]) == len(comp.get("pairs", []))
    ):
        return 0

    def cells(pairs, field):
        return {(p["target"], p["seed"]): p.get(field) for p in pairs}

    candidates = cells(rows, "candidate")
    if (
        len(candidates) == len(rows)
        and candidates == cells(c["pairs"], "candidate_value") == cells(comp["pairs"], "candidate_value")
        and cells(rows, "reference") == cells(comp["pairs"], "incumbent_value")
        and all(not p["candidate_failed"] and not p["incumbent_failed"] for p in comp["pairs"])
    ):
        return 1
    return 0


def validate_manual(entry):
    level = entry.get("level")
    if type(level) is not int or level not in (2, 3, 4):
        raise ValueError("Choose level 2, 3 or 4")
    proof = entry.get("proof", "")
    if (
        not isinstance(proof, str)
        or len(proof) > 4000
        or not (
            proof.startswith("https://")
            and urlsplit(proof).hostname
            or proof.startswith("Reply: ")
            and proof[7:].strip()
        )
    ):
        raise ValueError("Supply an HTTPS link or saved reply starting with Reply: ")
    for field in (["user", "use"] if level >= 3 else []) + (["metric"] if level == 4 else []):
        if not isinstance(entry.get(field), str) or not entry[field].strip():
            raise ValueError("Missing " + field)
    if level == 4:
        a, b = entry.get("before"), entry.get("after")
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (a, b)) or a == b:
            raise ValueError("Distinct before and after numbers required")
    return level


def attest(root, entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("problem"), str) or entry["problem"] not in PORTFOLIO:
        raise ValueError("Unknown problem")
    level = validate_manual(entry)
    path = Path(root) / "runs" / "value" / entry["problem"] / f"{level}.json"
    if path.exists():
        raise ValueError("This level already has a saved attestation")
    atomic_json(path, entry)
    return {"level": level}


def ledger(root):
    root = Path(root)
    result = {}
    for name, (person, route) in PORTFOLIO.items():
        proofs = {}
        history = []
        for path in (root / "runs/research").glob(f"*/{name}/evidence.json"):
            try:
                e = json.loads(path.read_bytes())
                if e["problem"] != name or e.get("status") == "running":
                    continue
                level = machine_level(e)
                if level is not None:
                    proofs[level] = path.relative_to(root).as_posix()
                if e["usage"]["charged"] > 0:
                    history.append((e.get("finished_at") or "", level is not None, e))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        for path in (root / "runs/value" / name).glob("*.json"):
            try:
                entry = json.loads(path.read_bytes())
                if entry["problem"] == name:
                    proofs[validate_manual(entry)] = path.relative_to(root).as_posix()
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        recent = sorted(history, key=lambda r: r[0], reverse=True)[:5]
        wins = sum(row[1] for row in recent)
        pause = "Five charged runs without a confirmed gain" if len(recent) == 5 and not wins else ""
        gap = any(
            r.get("score", 0) < 0 and not r.get("failed")
            for _, _, e in recent
            for r in (e.get("development") or {}).get("incumbent", [])
        )
        # Negative verified gap scores in these plugins mean a measured shortfall from a reference.
        gap = gap and name in ("cvrp", "miplib_heur", "matrix_multiplication", "ihtc_b")
        result[name] = dict(
            level=max(proofs, default=None),
            proofs=proofs,
            beneficiary=person,
            route=route,
            paused=pause,
            measured_gap=gap,
            recent_confirmations=wins,
            charged_runs=len(history),
            score=int(bool(person)) + 2 * bool(route) + 2 * gap + 3 * wins + max(proofs, default=0),
        )
    return result


def plan(config, root):
    table = ledger(root)
    cfg = config["night"]
    validation = [s.copy() for s in config["slots"] if s["kind"] == "validation"]
    minutes = cfg["deadline_minutes"] - sum(s["minutes"] for s in validation)
    allowance = cfg["budget_usd"]
    slots = []
    fresh = [
        n
        for n in EXPLORATION
        if not table[n]["paused"] and (n != "ihtc_b" or (Path(root) / "tmp/ihtc/audit.json").is_file())
    ]
    if fresh:
        n = min(fresh, key=lambda n: (table[n]["charged_runs"], -table[n]["score"]))
        slots.append(
            dict(
                id=n + "-explore",
                problem=n,
                provider="astra",
                kind="research",
                minutes=54,
                research_minutes=44,
                retro_minutes=10,
                slot_budget_usd=8,
                per_call_budget_usd=2,
                retro_budget_usd=2,
                iters=4,
                seed_count=3,
                development_seeds=3,
                min_effect=0.0001,
                time_per_target=10,
                workers=1,
            )
        )
        minutes -= 54
        allowance -= 10
    if minutes < 0 or allowance < 0:
        raise ValueError("Exploration does not fit the night")
    for slot in sorted(
        (s.copy() for s in config["slots"] if s["kind"] == "research"), key=lambda s: -table[s["problem"]]["score"]
    ):
        name = slot["problem"]
        if table[name]["paused"] or any(s["problem"] == name for s in slots):
            continue
        cost = slot["slot_budget_usd"] + slot["retro_budget_usd"]
        if cost > allowance or slot["minutes"] > minutes:
            continue
        minutes -= slot["minutes"]
        allowance -= cost
        slot["provider"] = slot.get("provider") or "paired"
        slots.append(slot)
    for s in slots:
        s["effective_slot_budget_usd"] = min(s["slot_budget_usd"], cfg["provider_caps_usd"][s["provider"]])
    return slots + validation, {
        "mode": "value",
        "ledger": table,
        "unassigned_minutes": minutes,
        "unassigned_allowance": allowance,
    }
