"""Morning brief from recorded nights, mission evidence and local review queues.

The existing hospital draft verifier may check a public reference. The report never
starts work, writes receipts or sends a package.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import math
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from night_lifecycle import (
    ORPHAN_REASON,
    NIGHT_ACTIVE,
    NIGHT_AT_REST,
    STALE_AFTER_SECONDS,
    _age_seconds,
    latest_attempts,
    night_display,
    slot_label,
)
from research_state import read_json

IDEA_CHARS = 260
RETRO_CHARS = 900
# What each plugin's stored ``record`` is. Only a public table earns an external submission; a local
# baseline win is progress, not a claim (see each plugin's module docstring).
RECORD_SOURCE = {
    "circle_packing": ("public", "Packomania csqv best-known packings"),
    "cvrp": ("public", "CVRPLIB X best-known solutions"),
    "miplib": ("public", "MIPLIB 2017 published solutions (ZIB)"),
    "miplib_open": ("public", "MIPLIB 2017 open instances (ZIB)"),
    "matrix_multiplication": ("public", "published rank bounds"),
    "miplib_heur": ("baseline", "HiGHS default on this machine, 60 s"),
    "pglib_opf": ("baseline", "PowerModels.jl + IPOPT listed objective"),
}
VERDICT_RE = re.compile(r"\*\*Does the evidence support a real effect\?\*\*\s*(.+?)(?:\n\s*\n|\Z)", re.S)
PROMISING = {"promising", "promising_unreviewed", "confirmed"}


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return value if isinstance(value, list) else []


def _read(path: Path, default: Any) -> Any:
    try:
        value = read_json(path, default)
    except (OSError, ValueError, TypeError):
        return default
    return value if value is not None else default


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _value_of(entry: Any) -> float | None:
    """A stored score entry keeps its number under ``value`` or, for circle packing, ``sum``."""
    if not isinstance(entry, dict):
        return None
    return _number(entry.get("value", entry.get("sum")))


def _trim(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _mission(run_dir: Path, problem: str, evidence: dict) -> dict[str, Any]:
    mission = _read(run_dir / problem / "mission.json", evidence.get("mission"))
    if not isinstance(mission, dict):
        mission = {}
    return {
        "title": mission.get("source_title") or problem.replace("_", " "),
        "baseline": mission.get("baseline") or _mapping(evidence.get("legacy_incumbent")).get("path"),
        "hypothesis": mission.get("bounded_hypothesis"),
        "success_criterion": mission.get("success_criterion"),
        "beneficiary": mission.get("beneficiary"),
        "source_problem_id": mission.get("source_problem_id"),
    }


def _candidates(development: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in _rows(development.get("candidates")):
        if not isinstance(item, dict):
            continue
        comparison = item.get("comparison") if isinstance(item.get("comparison"), dict) else {}
        gain = _number(item.get("median_gain"))
        if gain is None:
            gain = _number(comparison.get("median_gain"))
        rows.append(
            {
                "iteration": item.get("iteration"),
                "arm": item.get("provider"),
                "model": item.get("actual_model") or item.get("model"),
                "idea": _trim(item.get("idea") or item.get("generation_error") or "", IDEA_CHARS),
                "median_gain": gain,
                # The development gate needs replication and a bound above zero, not a median alone, so the
                # review page shows both rather than a number a reader would take for a settled result.
                "median_lower_bound": _number(comparison.get("median_lower_bound")),
                "seeds": comparison.get("distinct_seeds")
                if isinstance(comparison.get("distinct_seeds"), int)
                else None,
                "status": item.get("status") or "unknown",
                "valid": item.get("valid"),
                "negative_result": item.get("negative_result") or item.get("generation_error"),
            }
        )
    return rows


def _confirmation(confirmation: Any) -> dict[str, Any] | None:
    pairs = confirmation.get("pairs") if isinstance(confirmation, dict) else None
    if not isinstance(pairs, list) or not pairs:
        return None
    gains = [_number(pair.get("gain")) for pair in pairs if isinstance(pair, dict)]
    gains = [gain for gain in gains if gain is not None]
    failures = sum(1 for pair in pairs if isinstance(pair, dict) and pair.get("candidate_failed") is True)
    return {
        "pairs": len(pairs),
        "wins": sum(1 for gain in gains if gain > 0),
        "losses": sum(1 for gain in gains if gain < 0),
        "candidate_failures": failures,
        "mean_gain": sum(gains) / len(gains) if gains else None,
        "median_gain": _number(confirmation.get("median_gain")),
    }


def _release_checks(checks: Any) -> dict[str, Any] | None:
    if not isinstance(checks, list) or not checks:
        return None
    passed = sum(1 for item in checks if isinstance(item, dict) and item.get("ok") is True)
    errors = [item.get("error") for item in checks if isinstance(item, dict) and item.get("ok") is not True]
    errors = [error for error in errors if isinstance(error, str)]
    return {"checked": len(checks), "passed": passed, "first_error": errors[0] if errors else None}


def _retro(run_dir: Path, problem: str) -> dict[str, Any] | None:
    retro = _read(run_dir / problem / "retro.json", None)
    if not isinstance(retro, dict):
        return None
    analysis = retro.get("analysis") if isinstance(retro.get("analysis"), str) else ""
    from retro import _retro_section

    match = VERDICT_RE.search(analysis)
    return {
        "status": retro.get("status"),
        "arm": retro.get("provider"),
        "model": retro.get("model"),
        "verdict": _trim(match.group(1) if match else _retro_section(analysis, "Evidence assessment"), 600),
        "next_experiment": _trim(_retro_section(analysis, "Next experiment"), 600),
        "path": (run_dir / problem / "retro.json").relative_to(run_dir.parents[2]).as_posix(),
        "excerpt": _trim(analysis, RETRO_CHARS) if analysis else None,
        "limitations": [item for item in _rows(retro.get("limitations")) if isinstance(item, str)],
    }


def publishable_now(root: Path, evidence_path: Path, evidence: dict[str, Any]) -> bool:
    """Stored approval eligibility can outlive the record snapshot used at confirmation."""
    if evidence.get("publishable") is not True:
        return False
    if "circle_packing" not in (evidence.get("problem"), evidence_path.parent.name):
        return True
    from problems.circle_packing import problem as circles

    artifacts = evidence.get("artifacts")
    targets = evidence.get("artifact_targets")
    table = circles.records.current(root / "problems/circle_packing/records.json")
    if not table or not (
        evidence.get("confirmed") is True and isinstance(artifacts, dict) and isinstance(targets, dict)
    ):
        return False
    for name, digest in artifacts.items():
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            return False
        path = root / name
        if not path.resolve().is_relative_to(evidence_path.parent.resolve()) or _digest(path) != digest:
            return False
        if not circles.publication_check(path, targets.get(name), table=table)["ok"]:
            return False
    return bool(artifacts)


def _slot(run_dir, root, slot, night_state, run_id, latest, owns_evidence):
    """The runner has one cumulative evidence file per problem, never a copy per attempt."""
    problem = str(slot.get("problem") or "")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", problem):
        problem = "unknown"
    evidence_path = run_dir / problem / "evidence.json"
    evidence = _mapping(_read(evidence_path, {})) if owns_evidence else {}
    status = slot.get("status") or "unknown"
    stages = _mapping(slot.get("stages"))
    research_stage = _mapping(stages.get("research"))
    confirmation = _mapping(evidence.get("confirmation"))
    issue = None
    mismatch = evidence.get("problem", problem) != problem or evidence.get("run_id", run_id) != run_id
    if owns_evidence:
        if not evidence:
            issue = "Missing or unreadable evidence"
        elif mismatch:
            issue = "Evidence belongs to a different run or problem"
        elif research_stage.get("work_count") == 0:
            issue = "No work recorded"
        elif status == "completed" and evidence.get("status") != "completed":
            issue = "Evidence status disagrees with completion"
        elif evidence.get("confirmed") is True and (
            confirmation.get("passes") is False
            or not _confirmation(confirmation)
            or not any((_number(_mapping(pair).get("gain")) or 0) > 0 for pair in confirmation["pairs"])
            or any(_mapping(pair).get("candidate_failed") for pair in confirmation.get("pairs", []))
        ):
            issue = "Confirmation missing or conflicting"
        elif (
            evidence.get("confirmed") is True and status != "completed" and research_stage.get("status") != "completed"
        ):
            issue = "Checkpoint does not confirm research completion"
        elif slot.get("kind") == "research" and not isinstance(evidence.get("confirmed"), bool):
            issue = "Confirmation status missing"
    if evidence.get("publishable") is True and not publishable_now(root, evidence_path, evidence):
        evidence["publishable"] = False
        evidence["publishable_reason"] = "A current, exactly verified Packomania win is required."
    usage = evidence.get("usage") if isinstance(evidence.get("usage"), dict) else {}
    development = evidence.get("development") if isinstance(evidence.get("development"), dict) else {}
    candidates = [] if mismatch else _candidates(development)
    if (
        status == "completed"
        and slot.get("kind") == "research"
        and not issue
        and not (candidates or confirmation.get("pairs") or research_stage.get("work_count") or usage.get("calls"))
    ):
        issue = "No measured research work"
    checks = _release_checks(evidence.get("release_checks"))
    blocked = checks and checks["passed"] != checks["checked"]
    scored = [row for row in candidates if row["median_gain"] is not None and row["valid"] is not False]
    best = max(scored, key=lambda row: row["median_gain"]) if scored else None
    label, tone = slot_label(night_state, status)
    state = status
    if status == "running":
        if not latest or night_state in NIGHT_AT_REST:
            state, label, tone = "interrupted", "Interrupted", "warn"
        elif night_state == "stalled":
            state, label, tone = "stalled", "Stalled", "warn"
        elif night_state != "running":
            state, label, tone = "unknown", "Activity unknown", "neutral"
        else:
            label, tone = "Active at last write", "neutral"
    elif issue and status == "completed":
        tone = "warn"
    eligible = (
        not issue
        and latest
        and slot.get("kind") == "research"
        and evidence.get("status") == "completed"
        and (status == "completed" or research_stage.get("status") == "completed")
    )
    confirmed = eligible and evidence.get("confirmed") is True
    return {
        "id": slot.get("id"),
        "latest": latest,
        "display_state": state,
        "stages": stages,
        "issue": issue,
        "evidence_status": evidence.get("status"),
        "evidence_time": evidence.get("finished_at") or evidence.get("updated_at"),
        "error": evidence.get("error"),
        "mission_path": (evidence_path.parent / "mission.json").relative_to(root).as_posix()
        if (evidence_path.parent / "mission.json").is_file()
        else None,
        "problem": problem,
        "kind": slot.get("kind"),
        "arm": slot.get("provider"),
        "status": status,
        "label": label,
        "tone": tone,
        "reason": slot.get("reason"),
        "started_at": slot.get("started_at"),
        "finished_at": slot.get("finished_at"),
        "work_count": research_stage.get("work_count"),
        "solver_seconds": _number(evidence.get("solver_seconds")),
        "certificates": _rows(evidence.get("certificates")),
        "package": evidence.get("package"),
        "mission": _mission(run_dir, problem, evidence),
        "iterations": usage.get("iterations"),
        "calls": usage.get("calls"),
        "charged": _number(usage.get("charged")),
        "by_model": usage.get("by_model") if isinstance(usage.get("by_model"), dict) else {},
        "candidates": candidates,
        "best": best,
        "promising": sum(1 for row in candidates if row["status"] in PROMISING and row["valid"] is not False),
        "confirmed": confirmed,
        "publishable": confirmed and evidence.get("publishable") is True and not blocked,
        "publishable_reason": evidence.get("publishable_reason"),
        "claim_type": evidence.get("claim_type"),
        "candidate_path": evidence.get("candidate_path"),
        "candidate_hash": evidence.get("candidate_hash"),
        "evidence_path": evidence_path.relative_to(root).as_posix() if evidence else None,
        "evidence_hash": _digest(evidence_path) if evidence else None,
        "confirmation": _confirmation(evidence.get("confirmation")),
        "release_checks": checks,
        "generation_stop": evidence.get("generation_stop"),
        "retro": _retro(run_dir, problem) if owns_evidence else None,
        "limitations": [item for item in _rows(evidence.get("limitations")) if isinstance(item, str)],
    }


def _night(run_dir: Path, root: Path, now: datetime) -> dict[str, Any] | None:
    night = _read(run_dir / "night.json", None)
    if not isinstance(night, dict):
        return None
    run_id = str(night.get("run_id") or run_dir.name)
    logical = night.get("scheduled_run_id") or run_id[:10]
    try:
        logical = date.fromisoformat(logical).isoformat()
    except (TypeError, ValueError):
        logical = "unknown"
    trial = _mapping(night.get("trial"))
    display = night_display(night, now=now)
    state = display["display_state"]
    age = _age_seconds(night.get("updated_at"), now)
    if state in NIGHT_ACTIVE:
        if age is None or age < 0:
            state = "unknown"
            display.update(label="Heartbeat time unknown", tone="warn")
        elif age > STALE_AFTER_SECONDS:
            state = "stalled"
            display.update(label="Run stopped responding", tone="warn")
        elif state == "running":
            display.update(label="Recent heartbeat", tone="neutral")

    records = [slot for slot in _rows(night.get("slots")) if isinstance(slot, dict)]
    latest_ids = {id(record) for record in latest_attempts(records)}
    owners = {str(r.get("problem")): r for r in records if r.get("status") != "skipped"}
    slots = [
        _slot(
            run_dir,
            root,
            record,
            state,
            run_id,
            id(record) in latest_ids,
            owners.get(str(record.get("problem"))) is record,
        )
        for record in records
    ]
    latest = [s for s in slots if s["latest"]]
    research = [s for s in latest if s["kind"] == "research" and s["status"] != "skipped"]
    if logical != "unknown" and logical < (now.date() - timedelta(days=1)).isoformat() and state == "completed":
        display.update(tone="neutral")
    arc = _mapping(night.get("arc"))
    disabled = _mapping(arc.get("resume_control")).get("disabled_slot_ids", arc.get("disabled_slot_ids"))
    recorded = {s["id"] for s in latest if isinstance(s["id"], str)}
    unstarted = [name for name in _rows(arc.get("execution_order")) if isinstance(name, str) and name not in recorded]
    if state == "completed" and (not latest or all(s["status"] == "skipped" for s in latest)):
        display.update(label="No work recorded", tone="neutral")
    elif state == "completed" and any(s["issue"] or s["status"] not in ("completed", "skipped") for s in latest):
        display.update(label="Completion needs review", tone="warn")
    return {
        "run_id": run_id,
        "date": logical,
        "status": night.get("status") or "unknown",
        "display_state": state,
        "age_seconds": int(age) if age is not None and age >= 0 else None,
        "updated_at": night.get("updated_at"),
        "path": (run_dir / "night.json").relative_to(root).as_posix(),
        "states": dict(Counter(s["display_state"] for s in latest)),
        "attempts": len(slots),
        "unstarted": unstarted,
        "disabled": _rows(disabled),
        "label": display["label"] if display["known"] else None,
        "tone": display["tone"] if display["known"] else None,
        "invocation": night.get("invocation_kind"),
        "started_at": night.get("started_at"),
        "finished_at": night.get("finished_at"),
        "budget_used": _number(night.get("budget_used_api_equivalent")),
        "budget_limit": _number(night.get("budget_limit_api_equivalent")),
        "trial_index": trial.get("index"),
        "trial_assignment": trial.get("assignment") if isinstance(trial.get("assignment"), dict) else None,
        "limitations": [item for item in _rows(night.get("limitations")) if isinstance(item, str)],
        "slots": slots,
        "totals": {
            "slots": len(latest),
            "completed": sum(1 for slot in latest if slot["status"] == "completed"),
            "candidates": sum(len(slot["candidates"]) for slot in research),
            "promising": sum(slot["promising"] for slot in research),
            "confirmed": sum(1 for slot in research if slot["confirmed"]),
            "publishable": sum(1 for slot in research if slot["publishable"]),
            "best_gain": max((slot["best"]["median_gain"] for slot in research if slot["best"]), default=None),
        },
    }


def nights(root: Path, *, now=None) -> list[dict[str, Any]]:
    research = root / "runs" / "research"
    if not research.is_dir():
        return []
    now = now or datetime.now(timezone.utc)
    found = [
        _night(item, root, now) for item in research.iterdir() if item.is_dir() and (item / "night.json").is_file()
    ]
    return sorted(
        (item for item in found if item),
        key=lambda item: (item["started_at"] or item["updated_at"] or item["date"], item["run_id"]),
        reverse=True,
    )


def _beats(problem: str, value: float | None, record: float | None) -> bool | None:
    """Ask the plugin whether a stored result clears its public record; None when the plugin cannot answer."""
    if value is None or record is None:
        return None
    try:
        from problem_loader import load_problem

        return bool(load_problem(problem).beats(value, record))
    except Exception:  # noqa: BLE001 - a broken or missing plugin must not take the brief down
        return None


def incumbents(root: Path) -> list[dict[str, Any]]:
    rows = []
    for directory in sorted(root.glob("best*")):
        if not directory.is_dir():
            continue
        problem = "circle_packing" if directory.name == "best" else directory.name.removeprefix("best-")
        scores = _read(directory / "scores.json", {})
        submitted = _read(directory / "submitted.json", {})
        provenance = _read(directory / "confirmation.json", None)
        submitted = submitted if isinstance(submitted, dict) else {}
        if problem == "circle_packing":
            from problems.circle_packing import problem as circles

            snapshot = root / "problems/circle_packing/records.json"
            table = circles.records.current(snapshot)
        targets = []
        for target, entry in scores.items() if isinstance(scores, dict) else []:
            value = _value_of(entry)
            record = _number(entry.get("record")) if isinstance(entry, dict) else None
            sent = submitted.get(str(target))
            sent_at = sent.get("sent_at") if isinstance(sent, dict) else None
            # Without a snapshot, keep already-submitted history visible, never queue a new claim.
            if problem == "circle_packing" and (table or not sent_at):
                record = table.get(str(target))
                beats_record = (
                    value is not None
                    and circles.beats(value, record)
                    and circles.publication_check(
                        circles.raw_path(target, directory), target, value=value, table=table
                    )["ok"]
                )
            else:
                beats_record = _beats(problem, value, record)
            targets.append(
                {
                    "target": str(target),
                    "value": value,
                    "record": record,
                    "beats_record": beats_record,
                    "submitted_at": sent_at,
                }
            )
        record_kind, record_source = RECORD_SOURCE.get(problem, ("unknown", "unregistered record source"))
        rows.append(
            {
                "problem": problem,
                "record_kind": record_kind,
                "record_source": record_source,
                "scores_path": (directory / "scores.json").relative_to(root).as_posix(),
                "solver_path": (directory / "solver.py").relative_to(root).as_posix(),
                "incumbent": {
                    "classification": "confirmed_prior_candidate"
                    if isinstance(provenance, dict)
                    else "historical_best_unvalidated",
                    "evidence_path": provenance.get("evidence_path") if isinstance(provenance, dict) else None,
                    "confirmed_at": provenance.get("confirmed_at") if isinstance(provenance, dict) else None,
                    "publishable": provenance.get("publishable") if isinstance(provenance, dict) else None,
                },
                "targets": targets,
                "beating_record": sum(1 for row in targets if row["beats_record"] is True),
                "unsubmitted_beats": sum(
                    1 for row in targets if row["beats_record"] is True and not row["submitted_at"]
                ),
            }
        )
    return rows


def _releases(root: Path, problem: str, candidate_hash: str | None) -> list[str]:
    if not isinstance(candidate_hash, str) or len(candidate_hash) < 12:
        return []
    release_root = root / "releases" / problem
    if not release_root.is_dir():
        return []
    return sorted(
        item.relative_to(root).as_posix()
        for item in release_root.iterdir()
        if item.is_dir() and item.name.startswith(candidate_hash[:12] + "-")
    )


def awaiting_publication(
    root: Path, night_rows: list[dict[str, Any]], incumbent_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Everything the history says is done but nobody has published: three checks, all local."""
    items = []
    approvals = root / "runs" / "research" / "approvals"
    for night in night_rows:
        for slot in night["slots"]:
            if not slot["publishable"] or not slot["latest"]:
                continue
            approval = (
                _read(approvals / f"{slot['candidate_hash']}.json", None)
                if re.fullmatch("[0-9a-f]{64}", str(slot["candidate_hash"]))
                else None
            )
            releases = _releases(root, slot["problem"], slot["candidate_hash"])
            if releases:
                continue
            items.append(
                {
                    "kind": "approved_not_released" if isinstance(approval, dict) else "publishable_unapproved",
                    "problem": slot["problem"],
                    "run_id": night["run_id"],
                    "date": night["date"],
                    "claim_type": slot["claim_type"],
                    "evidence_path": slot["evidence_path"],
                    "candidate_hash": slot["candidate_hash"],
                    "detail": slot["publishable_reason"] or "Local evidence lists a publishable candidate.",
                    "next_step": "Review the evidence and local approval record.",
                }
            )
    for row in incumbent_rows:
        if row["record_kind"] != "public":
            continue  # a local-baseline win is shown under incumbents, never queued for publication
        for target in row["targets"]:
            if target["beats_record"] is True and not target["submitted_at"]:
                items.append(
                    {
                        "kind": "record_beat_unsubmitted",
                        "problem": row["problem"],
                        "run_id": None,
                        "date": None,
                        "claim_type": "benchmark_record",
                        "evidence_path": row["scores_path"],
                        "candidate_hash": None,
                        "target": target["target"],
                        "value": target["value"],
                        "record": target["record"],
                        "detail": f"Stored incumbent result beats the stored {row['record_source']} value and no submission is logged.",
                        "next_step": "Compare with the current reference before considering a claim.",
                    }
                )
    return items


def legacy_runs(root: Path) -> list[dict[str, Any]]:
    """The pre-governance loops (runs*/log.jsonl): iterations, champions and record wins per problem."""
    rows = []
    for directory in sorted(root.glob("runs*")):
        log = directory / "log.jsonl"
        if not directory.is_dir() or not log.is_file():
            continue
        problem = "circle_packing" if directory.name == "runs" else directory.name.removeprefix("runs-")
        iterations = champions = 0
        wins: set[str] = set()
        last_idea = None
        best_total = None
        try:
            with log.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        row = json.loads(line)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if not isinstance(row, dict):
                        continue
                    iterations += 1
                    if row.get("status") == "champion":
                        champions += 1
                        last_idea = _trim(row.get("idea"), IDEA_CHARS)
                    total = _number(row.get("total"))
                    if total is not None and (best_total is None or total > best_total):
                        best_total = total
                    if isinstance(row.get("wins"), list):
                        wins.update(str(item) for item in row["wins"])
        except OSError:
            continue
        rows.append(
            {
                "problem": problem,
                "iterations": iterations,
                "champions": champions,
                "wins": sorted(wins, key=lambda item: (len(item), item)),
                "best_total": best_total,
                "last_champion_idea": last_idea,
                "classification": "historical_unvalidated",
            }
        )
    return rows


def build_brief(root: Path | str, *, now=None) -> dict[str, Any]:
    root = Path(root).resolve()
    night_rows = nights(root, now=now)
    incumbent_rows = incumbents(root)
    return {
        "last_night": night_rows[0] if night_rows else None,
        "nights": night_rows,
        "incumbents": incumbent_rows,
        "awaiting_publication": awaiting_publication(root, night_rows, incumbent_rows),
        "legacy": legacy_runs(root),
    }


def _trends(nights, today):
    # Scheduled runs use the local evening date, even across midnight. Include a same-day manual run.
    end = today if any(n["date"] == today.isoformat() for n in nights) else today - timedelta(days=1)
    windows = []
    for days in (7, 30):
        start = end - timedelta(days=days - 1)
        rows = [n for n in nights if start.isoformat() <= n["date"] <= end.isoformat()]
        usage = [n["budget_used"] for n in rows if n["budget_used"] is not None]
        attempts = [s for n in rows for s in n["slots"]]
        windows.append(
            dict(
                days=days,
                start=start.isoformat(),
                end=end.isoformat(),
                runs=len(rows),
                attempts=sum(s["status"] != "skipped" for s in attempts),
                candidates=sum(n["totals"]["candidates"] for n in rows),
                confirmed=sum(n["totals"]["confirmed"] for n in rows),
                interrupted=sum(s["display_state"] == "interrupted" or s["reason"] == ORPHAN_REASON for s in attempts),
                stalled=sum(n["display_state"] == "stalled" for n in rows),
                gaps=sum(bool(s["issue"]) for s in attempts if s["latest"]),
                allowance=round(sum(usage), 6) if usage else None,
                missing_allowance=len(rows) - len(usage),
            )
        )
    return windows


def _attention(root, brief, control):
    items = []

    def add(kind, problem, reason, path=None, **extra):
        items.append(dict(kind=kind, problem=problem, reason=reason, path=path, **extra))

    if control.get("paused") is True:
        add(
            "Pause requested", "Runner", control.get("reason") or "The operator requested a pause.", "runs/control.json"
        )
    review = _mapping(control.get("review_request"))
    path = review.get("evidence_path")
    if isinstance(path, str) and re.fullmatch(r"runs/research/[\w.-]+/[\w-]+/evidence\.json", path):
        add("Bookmarked", path.split("/")[-2], review.get("reason") or "Marked for morning review.", path)
    for slot in (brief["last_night"] or {}).get("slots", []):
        if slot["latest"]:
            for candidate in slot["candidates"]:
                if candidate["status"] == "promising_unreviewed":
                    add(
                        "Unreviewed candidate",
                        slot["problem"],
                        candidate["negative_result"] or "Promising development result without completed review.",
                        slot["evidence_path"],
                        iteration=candidate["iteration"],
                    )
    for row in brief["withheld_deliveries"]:
        add("Draft withheld", row["folder"].split("/")[-1], row["reason"], row["folder"] + "/manifest.json")
    for row in brief["deliveries"]:
        targets = ", ".join(row.get("targets", []))
        add(
            "Draft for review",
            row["problem"],
            "Package checks passed." + (f" Targets: {targets}" if targets else ""),
            row["folder"] + "/manifest.json",
        )
    for row in brief["awaiting_publication"]:
        labels = {
            "approved_not_released": "Approval file, no bundle",
            "publishable_unapproved": "Publishable, no approval",
            "record_beat_unsubmitted": "Stored record comparison",
        }
        detail = row["detail"]
        if row.get("target"):
            detail = f"{row['target']} · {row['value']} vs {row['record']}. {detail}"
        add(labels[row["kind"]], row["problem"], detail, row["evidence_path"])
    for name, row in brief["value"].items():
        if row["paused"]:
            add("Value mode paused", name, row["paused"], runs=row["recent_run_ids"])
    for path in sorted((root / "runs/quarantine").glob("*/*/gate.json")):
        gate = _mapping(_read(path, {}))
        folder = path.parent.relative_to(root).as_posix()
        ready = folder in brief["intake"]
        reasons = [gate.get("reason"), *_rows(gate.get("blocked"))]
        detail = " · ".join(str(r) for r in reasons if r)
        if ready:
            detail = "Gate and file hashes checked. Code review required before admission."
        elif gate.get("ready"):
            detail = "Draft files missing or hashes no longer match the gate."
        add(
            "Code review" if ready else "Quarantined",
            path.parent.parent.name,
            detail or "Missing or unreadable gate decision.",
            folder + "/gate.json",
        )
    return items


def _recommend(night, items):
    if night and night["display_state"] == "stalled":
        return "Check the last checkpoint and worker ownership before another run. A stale heartbeat cannot prove the worker exited."
    if any(item["kind"] == "Pause requested" for item in items):
        return "Review the operator pause before considering further work."
    if not night:
        return "Check for a dated night checkpoint before drawing conclusions."
    if night["display_state"] in NIGHT_ACTIVE:
        return "Wait for a fresh checkpoint before assessing the outcome."
    if night["display_state"] == "unknown":
        return "Check the last write and runner state before interpreting the results."
    if night["display_state"] in ("failed", "paused", "partial") or any(
        s["latest"] and s["display_state"] in ("interrupted", "failed", "timed_out", "budget_exhausted")
        for s in night["slots"]
    ):
        return "Inspect the stopped stages and their reasons before considering another run."
    if any(s["issue"] for s in night["slots"] if s["latest"]):
        return "Reconcile incomplete evidence against the checkpoint before relying on the totals."
    if items:
        if items[0]["kind"] == "Value mode paused":
            return (
                "Review the last five runs for a new hypothesis before spending more allowance on the paused mission."
            )
        return f"Review the first item under Needs attention ({items[0]['kind'].lower()})."
    if night["totals"]["confirmed"]:
        return "Examine the matched comparisons and their limitations before extending the claim."
    if night["states"].get("skipped") == night["totals"]["slots"]:
        return "Check the skip reasons. Repeating the same schedule may leave every mission idle."
    if any(_mapping(s["retro"]).get("next_experiment") for s in night["slots"] if s["latest"]):
        return "Review the proposed next test and its stop condition before committing more time."
    return "Look for a new, testable hypothesis before repeating the same work."


def daily_report(root: Path, *, now=None):
    """One time reference for heartbeat, local morning and calendar windows."""
    from delivery import ready
    from problem_intake import review_queue
    from value_ledger import ledger

    now = now or datetime.now().astimezone()
    brief = build_brief(root, now=now)
    withheld = []
    brief.update(
        generated_at=now.isoformat(timespec="seconds"),
        morning_date=now.date().isoformat(),
        value=ledger(root),
        intake=review_queue(root),
        deliveries=ready(root, withheld, read_only=True),
        withheld_deliveries=withheld,
        trends=_trends(brief["nights"], now.date()),
    )
    control = _mapping(_read(root / "runs/control.json", {}))
    brief["attention"] = _attention(root, brief, control)
    latest = brief["last_night"]
    brief["recommendation"] = _recommend(latest, brief["attention"])
    brief["older_run"] = bool(latest and latest["date"] < (now.date() - timedelta(days=1)).isoformat())
    if brief["older_run"] and latest["display_state"] == "completed" and not control.get("paused"):
        brief["recommendation"] = (
            "Check for a more recent checkpoint before treating these results as overnight progress."
        )
    return brief
