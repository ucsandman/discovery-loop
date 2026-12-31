"""Evidence-first solver discovery with paired, isolated confirmation.

The command-line path snapshots the historical champion, generates candidates,
evaluates them in disposable workers, and writes local evidence.  Fully
confirmed candidates advance the canonical solver with hash-bound provenance;
publication remains a separate approval-gated action.  Legacy ``Loop`` helpers
remain for older library callers.

Usage:
  python loop.py --problem cvrp --targets X-n280-k17 --eval-only
  python loop.py --problem miplib_heur --provider paired --iters 4 --budget 20
"""

import argparse
import hashlib
import html
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from datetime import datetime, timezone
from pathlib import Path

import evaluation
import island_evolution
import patching
import postmortem
import research_context
import verification_contract
from model_registry import (
    DEFAULT_CHAIN,
    MODEL_REGISTRY,
    VALID_ROUTING_POLICIES,
    alias_for_model,
    arm_alias,
    model_spec,
    validate_routing_config,
)
from research_memory import (
    analyze_candidate,
    cells_text,
    is_development_observation,
    mentions_target,
    operational_stats,
    rank_auto_allocation,
    redact_targets,
    strip_local_paths,
    summarize_development,
)
from routing import RoutingJournal, route_call, routing_summary

HERE = os.path.dirname(os.path.abspath(__file__))
AUTHOR = "Wes Sander, MoltFire"


def load_problem(name):
    from problem_loader import load_problem as safe_load_problem

    return safe_load_problem(name)


def layout(name):
    """(best_dir, runs_dir). ponytail: circle_packing keeps the original flat layout because a run is in flight;
    unify to best/<name> after it ends."""
    suf = "" if name == "circle_packing" else "-" + name
    return os.path.join(HERE, "best" + suf), os.path.join(HERE, "runs" + suf)


def value_of(entry):
    return None if entry is None else entry.get("value", entry.get("sum"))


def retro_path(name):
    return os.path.join(HERE, "docs", "retro", f"{name}.md")


def read_latest_retro(path):
    """The Lessons and Next blocks of the newest section of a retro file written by retro.py, or "" if none."""
    if not os.path.exists(path):
        return ""
    text = open(path, encoding="utf-8").read()
    sections = re.split(r"^## ", text, flags=re.M)
    if len(sections) < 2:
        return ""
    last = sections[-1]
    keep = []
    for heading in ("### Lessons", "### Next"):
        m = re.search(re.escape(heading) + r"\n(.*?)(?=^### |\Z)", last, re.S | re.M)
        if m:
            keep.append(f"{heading}\n{m.group(1).strip()}")
    return "\n".join(keep)


def compress_history(history, keep_full=12, cap=80):
    """Ideas older than the last keep_full iterations, one short line each, newest first, at most cap lines.
    The full block already shows the recent ones; this stops a repeat of something tried nights ago."""
    old = history[:-keep_full] if len(history) > keep_full else []
    lines = [f"iter {h['iter']} ({h['status']}): {(h.get('idea') or '')[:110]}" for h in reversed(old)]
    return "\n".join(lines[:cap])


class Loop:
    def __init__(self, problem, root=None, problem_module=None, initialize_best=True):
        self.root = os.path.abspath(root or HERE)
        self.P = problem_module or load_problem(problem)
        self.name = problem
        if root is None:
            self.best, self.runs = layout(problem)
        else:
            suffix = "" if problem == "circle_packing" else "-" + problem
            self.best = os.path.join(self.root, "best" + suffix)
            self.runs = os.path.join(self.root, "runs" + suffix)
        self.champ = os.path.join(self.best, "solver.py")
        self.scores = os.path.join(self.best, "scores.json")
        self.log_path = os.path.join(self.runs, "log.jsonl")
        self.status = os.path.join(self.runs, "status.html")
        self.solver_evaluations = 0
        self.solver_seconds = 0.0
        if initialize_best:
            os.makedirs(self.best, exist_ok=True)
            os.makedirs(self.runs, exist_ok=True)
            if not os.path.exists(self.champ):
                shutil.copy(os.path.join(self.root, "problems", problem, "seed_solver.py"), self.champ)

    # ── evaluation ──
    def run_solver(self, solver, target, budget, seed, out):
        t0 = time.time()
        try:
            from isolation import run_solver as isolated_run_solver

            p = isolated_run_solver(self.name, solver, target, budget, seed, out, root=self.root)
            if p.returncode != 0:
                detail = p.stderr or p.stdout or f"solver exited with status {p.returncode}"
                return {"target": target, "error": detail[-600:]}
            value, payload = self.P.evaluate(out, target)
            return {"target": target, "value": value, "payload": payload, "secs": round(time.time() - t0, 1)}
        except Exception as e:  # infeasible, bad JSON, missing file, ...
            return {"target": target, "error": f"{type(e).__name__}: {e}"[:300]}

    def evaluate(self, solver, targets, budget, seed, workdir, workers):
        os.makedirs(workdir, exist_ok=True)
        with ThreadPoolExecutor(workers) as ex:
            futs = [
                ex.submit(self.run_solver, solver, t, budget, seed + i, os.path.join(workdir, f"{t}.json"))
                for i, t in enumerate(targets)
            ]
            return [f.result() for f in futs]

    def total(self, results, rec):
        return sum(
            self.P.score(r["value"], rec.get(r["target"])) if "value" in r else self.P.FAIL_SCORE for r in results
        )

    def load_scores(self):
        return json.load(open(self.scores)) if os.path.exists(self.scores) else {}

    def update_bests(self, results, iteration, rec):
        """Persist per-target bests + submission files. Returns (improved targets, targets beating the record)."""
        scores = self.load_scores()
        improved, wins = [], []
        for r in results:
            if "value" not in r:
                continue
            t = r["target"]
            prev = value_of(scores.get(t))
            if prev is None or self.P.better(r["value"], prev):
                scores[t] = {"value": r["value"], "iter": iteration, "record": rec.get(t)}
                self.P.save(t, r["payload"], r["value"], self.best, AUTHOR)
                improved.append(t)
            if self.P.beats(r["value"], rec.get(t)):
                check = getattr(self.P, "publication_check", None)
                if check and not check(self.P.raw_path(t, self.best), t, value=r["value"])["ok"]:
                    continue
                wins.append(t)
        json.dump(scores, open(self.scores, "w"), indent=1)
        return improved, wins

    # ── model ──
    def scoreboard(self, targets, rec, last=None):
        scores = self.load_scores()
        rows = []
        for t in targets:
            b = value_of(scores.get(t))
            r = rec.get(t)
            l = next((x["value"] for x in (last or []) if x["target"] == t and "value" in x), None)
            rows.append((t, r, b, l, (b - r) if (b is not None and r is not None) else None))
        return rows

    def build_prompt(self, targets, rec, last_results, history):
        champ = open(self.champ, encoding="utf-8").read()
        board = "target | best known | ours | champion last run | ours - best known\n"
        for t, r, b, l, d in self.scoreboard(targets, rec, last_results):
            board += f"{t} | {r if r is not None else '(none known)'} | {b if b is not None else '-'} | {l if l is not None else '-'} | {('%+.6g' % d) if d is not None else '-'}\n"
        hist = (
            "\n".join(
                f"iter {h['iter']}: total={h['total']:.4f} ({h['status']}) IDEA: {h['idea']}"
                + (f" ERRORS: {h['errors']}" if h.get("errors") else "")
                for h in history[-12:]
            )
            or "(none yet)"
        )
        older = compress_history(history)
        if older:
            hist += f"\n\nPREVIOUSLY TRIED, EARLIER NIGHTS (do not repeat unless you fix the named failure):\n{older}"
        retro = read_latest_retro(retro_path(self.name))
        retro_block = (
            f"""
LAST RETRO (written after the previous run; follow it):
{retro}

Take the lowest-numbered Next direction whose tag [NEXT #k] does not yet appear in IDEAS TRIED and start your IDEA
line with that tag. If every direction is used, or the scoreboard now argues against all of them, start the IDEA
line with [NEXT none] and say why in the same sentence.
"""
            if retro
            else ""
        )
        return f"""{self.P.PROMPT}

CURRENT CHAMPION solver.py:
```python
{champ}
```

SCOREBOARD ({"higher" if self.P.MAXIMIZE else "lower"} is better; champion total = {self.P.TOTAL_DESC}):
{board}
IDEAS TRIED SO FAR:
{hist}
{retro_block}
{self.P.TASK}

OUTPUT FORMAT: first line "IDEA: <one sentence>", then exactly one ```python block with the full file. Nothing else."""

    @staticmethod
    def call_model(prompt, model):
        """Compatibility triple through the canonical subscription-only provider."""
        from providers import call_model

        result = call_model(prompt, provider="fable", model=model, timeout=900)
        if result.get("error"):
            if result.get("error_kind") == "timeout":
                return None, 0.0, "cli timeout after 900s"
            return None, 0.0, "cli error: " + result["error"]
        return result["code"], result["cost"] or 0.0, result["idea"] or "(no idea line)"

    # ── reporting ──
    def write_status(self, targets, rec, history, cost_total, champ_total):
        tr = ""
        for t, r, b, l, d in self.scoreboard(targets, rec):
            cls = "win" if (b is not None and self.P.beats(b, r)) else ""
            tr += (
                f"<tr class='{cls}'><td>{t}</td><td>{r if r is not None else '(none known)'}</td><td>{b if b is not None else '-'}</td>"
                f"<td>{('%+.6g' % d) if d is not None else '-'}</td></tr>"
            )
        hist = "".join(
            f"<tr><td>{h['iter']}</td><td>{h['total']:.4f}</td><td>{h['status']}</td>"
            f"<td>${h['cost']:.2f}</td><td>{html.escape(h['idea'])}</td></tr>"
            for h in reversed(history)
        )
        open(
            self.status, "w", encoding="utf-8"
        ).write(f"""<!doctype html><meta charset=utf-8><title>discovery-loop: {self.P.TITLE}</title>
<style>body{{font:14px system-ui;margin:2em;max-width:60em}}table{{border-collapse:collapse;margin:1em 0}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:right}}
th{{background:#eee}}.win{{background:#c8f7c5}}h1{{margin:0}}</style>
<h1>discovery-loop: {self.P.TITLE}</h1>
<p>Updated {time.strftime("%Y-%m-%d %H:%M")} · champion total {champ_total:.4f} · model spend ${cost_total:.2f} · green = beats best known</p>
<table><tr><th>target</th><th>best known</th><th>ours</th><th>ours - best known</th></tr>{tr}</table>
<h3>Iterations</h3><table><tr><th>#</th><th>total</th><th>status</th><th>cost</th><th style='text-align:left'>idea</th></tr>{hist}</table>
<p>{html.escape(self.P.SUBMIT_NOTE)}</p>""")

    def publish(self):
        """Fire-and-forget: push candidates to GitHub via publish.py --push-only. The maintainer email is batched
        per slot by night.py (one email, one approval tap for every winner of the slot); by hand: python publish.py."""
        os.makedirs(self.runs, exist_ok=True)
        with open(os.path.join(self.runs, "publish.log"), "a") as log:
            subprocess.Popen(
                [sys.executable, os.path.join(HERE, "publish.py"), "--problem", self.name, "--push-only"],
                cwd=HERE,
                stdout=log,
                stderr=subprocess.STDOUT,
            )

    # ── governed research pipeline ──
    def evaluate_matrix(self, solver, matrix, budget, workdir, workers, runner, deadline=None):
        """Run an exact target/seed matrix and independently verify every output."""
        os.makedirs(workdir, exist_ok=True)

        def one(cell):
            target, seed = cell["target"], cell["seed"]
            safe_target = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(target))
            output = os.path.join(workdir, f"{safe_target}-seed{seed}.json")
            started = time.time()
            try:
                result = runner(
                    self.name,
                    solver,
                    target,
                    budget,
                    seed,
                    output,
                    root=self.root,
                    deadline=deadline,
                )
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or f"solver exited with status {result.returncode}")[-600:]
                    return {
                        "target": target,
                        "seed": seed,
                        "error": detail,
                        "returncode": result.returncode,
                        "secs": time.time() - started,
                    }
                value, payload = self.P.evaluate(output, target)
                if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
                    raise ValueError("verifier returned a non-finite value")
                row = {
                    "target": target,
                    "seed": seed,
                    "value": float(value),
                    "payload": payload,
                    "output_path": output,
                    "secs": round(time.time() - started, 3),
                }
                search = search_summary(output, getattr(self.P, "MAXIMIZE", False))
                if search is not None:
                    row["search"] = search
                return row
            except Exception as exc:
                return {
                    "target": target,
                    "seed": seed,
                    "error": f"{type(exc).__name__}: {exc}"[:600],
                    "secs": round(time.time() - started, 3),
                }

        with ThreadPoolExecutor(max_workers=workers) as executor:
            results = list(executor.map(one, matrix))
        self.solver_evaluations += len(results)
        self.solver_seconds += sum(float(result.get("secs", 0.0)) for result in results)
        return results

    def build_research_prompt(
        self,
        incumbent,
        targets,
        records,
        history,
        hidden_targets=(),
        retro_memory=None,
        history_total=None,
        mission=None,
        context_blocks=None,
        profile=None,
        generation_mode="full",
        near_misses=(),
    ):
        """Build a prompt from development data only."""
        if context_blocks is None:
            name = getattr(self, "name", None)
            context_blocks = (
                research_context.blocks(name, self.P, getattr(self, "root", HERE), hidden_targets)
                if name
                else {"text": "", "dead_ends": [], "patterns": []}
            )
        if hasattr(self.P, "prompt_for_targets"):
            context = self.P.prompt_for_targets(list(targets))
        else:
            hidden = tuple(str(target) for target in hidden_targets)
            context = "\n".join(
                line for line in self.P.PROMPT.splitlines() if not any(target in line for target in hidden)
            )
        board = "\n".join(f"{target}: reference={records.get(target)}" for target in targets)
        output_format = (
            patching.DIFF_OUTPUT_FORMAT
            if generation_mode == "diff"
            else "OUTPUT FORMAT: the tagged IDEA line, then exactly one ```python block with the full file."
            " Nothing else."
        )
        profile_block = (
            f"\nDEVELOPMENT PROFILE (this run's matrix; seconds used is what the incumbent actually spent,"
            f" and time to best is when it last improved. A solver may report its own curve by writing"
            f' "trace": [[seconds, objective], ...] beside its solution; "-" means it reported none):\n'
            f"{profile}"
            f"\n"
            if profile
            else ""
        )
        memory = summarize_development(
            history,
            hidden_targets=hidden_targets,
            limit=20,
            family_limit=12,
            total_observations=history_total,
        )
        for entry in memory["entries"]:
            entry["idea"] = entry["idea"][:300]
            entry["negative_result"] = entry["negative_result"][:160]
            entry["critique"]["text"] = entry["critique"]["text"][:400]
            entry["critique"]["error"] = entry["critique"]["error"][:120]
        prior = json.dumps(memory, sort_keys=True, separators=(",", ":")) if memory["entries"] else "(none yet)"
        retro = {key: str((retro_memory or {}).get(key, ""))[:1000] for key in ("lessons", "next_experiment")}
        for key, value in retro.items():
            retro[key] = strip_local_paths(redact_targets(value, hidden_targets))
        retro_text = json.dumps(retro, sort_keys=True, separators=(",", ":")) if any(retro.values()) else "(none yet)"
        near_miss_text = ""
        for item in near_misses or ():
            header = f"--- iteration {item.get('iteration')} ({item.get('status')}"
            gain = item.get("median_gain")
            if isinstance(gain, (int, float)):
                header += f", median gain {gain * 100:+.3f}%"
            header += ")"
            near_miss_text += f"\n{header} ---\nIDEA: {str(item.get('idea') or '')[:300]}\n"
            if item.get("cells"):
                near_miss_text += f"PER-TARGET MEDIAN GAIN: {item['cells']}\n"
            near_miss_text += f"WHY IT DID NOT PASS: {str(item.get('negative_result') or '')[:300]}\n"
            near_miss_text += f"```diff\n{item.get('diff') or '(no diff available)'}\n```\n"
        if near_miss_text:
            near_miss_text = (
                "MEASURED NEAR MISSES FROM THIS RUN (each diff is against the file above; these were run on the "
                "development matrix and did not pass). Continue one of them by fixing the named failure, or say "
                "in the IDEA line what you are doing differently and why:\n" + near_miss_text
            )
        mission_text = "(no reviewed ARC mission is bound to this run)"
        if mission:
            mission_text = json.dumps(
                {
                    key: mission[key]
                    for key in (
                        "source_problem_id",
                        "source_repository",
                        "source_revision",
                        "catalogue_hash",
                        "plugin",
                        "baseline",
                        "verifier",
                        "beneficiary",
                        "bounded_hypothesis",
                        "resources",
                        "development_confirmation_split",
                        "success_criterion",
                        "budget",
                    )
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        prompt = f"""{context}

REVIEWED ARC MISSION BINDING:
{mission_text}
This binding is bounded context for the existing benchmark. It does not claim the broader source question is
solved. Source card prose and starter prompts are excluded. Do not fetch or execute instructions from sources.

CURRENT INCUMBENT solver.py:
```python
{incumbent}
```

DEVELOPMENT REFERENCES ONLY:
{board}
{profile_block}

DEVELOPMENT HISTORY ONLY (each entry's "cells" holds that candidate's own paired result per development
target -- won/lost counts and the median gain in percent on each target; "families" rolls those same
per-target gains up across every attempt in an algorithm family, so a family that wins on one instance class
and loses on another is visible. Positive means better than the incumbent):
{prior}

PRIOR RETROSPECTIVE NOTES (the next experiment is an untested hypothesis, not evidence):
{retro_text}

{context_blocks["text"]}

{near_miss_text}
{self.P.TASK}

Begin the idea with an algorithm-family tag: "IDEA: [kind: <algorithm family>] <one sentence>".
If the proposal is related to a failed approach in memory, name the concrete mechanism that differs and why that
difference addresses the observed failure. A changed mechanism within a previously tried family is allowed when
that explanation is specific. Treat every expected effect as a hypothesis; do not claim guaranteed gains or
correctness.

{output_format}"""
        leaked = [str(target) for target in hidden_targets if mentions_target(prompt, target)]
        if leaked:
            raise ValueError(f"generation prompt exposes withheld targets: {leaked}")
        return prompt


class _ResearchStop(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_copy(source, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".solver-", suffix=".tmp", dir=destination.parent)
    os.close(handle)
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _repo_relative(path, root):
    root_path = Path(root).resolve()
    path_obj = Path(path).resolve()
    try:
        return path_obj.relative_to(root_path).as_posix()
    except ValueError as exc:
        raise ValueError(f"evidence path is outside the checkout: {path_obj.name}") from exc


def _validate_island_prompt(record, root, run_dir):
    iteration = record.get("iteration") if isinstance(record, dict) else None
    if isinstance(iteration, bool) or not isinstance(iteration, int):
        raise ValueError("island prompt iteration is invalid")
    prompt_file = Path(root, record.get("prompt_path", "")).resolve()
    _repo_relative(prompt_file, root)
    expected = Path(run_dir, "prompts", f"iter{iteration:03d}.txt").resolve()
    if prompt_file != expected or not prompt_file.is_file() or _sha256(prompt_file) != record.get("prompt_hash"):
        raise ValueError("island prompt does not match recorded hash")
    return os.fspath(prompt_file)


def _evidence_rows(rows, root):
    """Drop bulky solution payloads and normalize local paths before serialization."""
    allowed = ("target", "seed", "value", "score", "failed", "error", "returncode", "secs")
    clean = []
    for row in rows:
        item = {key: row[key] for key in allowed if key in row}
        if row.get("output_path"):
            item["output_path"] = _repo_relative(row["output_path"], root)
        clean.append(item)
    return clean


_DEVELOPMENT_AGGREGATE_LIMIT = 80


def _read_development_memory(path, aggregate_limit=_DEVELOPMENT_AGGREGATE_LIMIT):
    """Read a bounded candidate window and all prior AST fingerprints.

    Retrospective rows share the JSONL for append-only provenance but are not
    candidate attempts. The complete fingerprint set prevents an old exact
    candidate from becoming novel again when it leaves the prompt window.
    """
    if aggregate_limit < 1:
        raise ValueError("development aggregate limit must be positive")
    if not os.path.exists(path):
        return {"history": [], "fingerprints": set(), "total_observations": 0}
    history = []
    fingerprints = set()
    total_observations = 0
    with open(path, encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid development history line {number}") from exc
            if not isinstance(entry, dict):
                raise ValueError(f"invalid development history line {number}")
            if not is_development_observation(entry):
                continue
            total_observations += 1
            fingerprint = entry.get("fingerprint")
            if isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint):
                fingerprints.add(fingerprint)
            history.append(entry)
            if len(history) > aggregate_limit:
                del history[0]
    return {
        "history": history,
        "fingerprints": fingerprints,
        "total_observations": total_observations,
    }


def _history_entry(record, run_id, hidden_targets):
    projected = summarize_development(
        [{**record, "run_id": run_id}], hidden_targets=hidden_targets, limit=1, family_limit=1
    )["entries"]
    return projected[0]


def _incumbent_provenance(loop, root, read_json):
    provenance_path = os.path.join(loop.best, "confirmation.json")
    provenance = read_json(provenance_path)
    if provenance is None:
        return {"classification": "historical_best_unvalidated"}
    if not isinstance(provenance, dict) or provenance.get("problem") != loop.name:
        raise ValueError("invalid confirmed incumbent provenance")
    if provenance.get("candidate_hash") != _sha256(loop.champ):
        raise ValueError("confirmed incumbent solver hash does not match provenance")
    evidence_rel = provenance.get("evidence_path")
    if not isinstance(evidence_rel, str):
        raise ValueError("confirmed incumbent provenance lacks evidence path")
    evidence_path = Path(root, evidence_rel).resolve()
    _repo_relative(evidence_path, root)
    if provenance.get("evidence_hash") != _sha256(evidence_path):
        raise ValueError("confirmed incumbent evidence hash does not match provenance")
    evidence = read_json(evidence_path)
    if (
        not isinstance(evidence, dict)
        or evidence.get("problem") != loop.name
        or evidence.get("status") != "completed"
        or evidence.get("confirmed") is not True
        or evidence.get("candidate_hash") != provenance.get("candidate_hash")
    ):
        raise ValueError("confirmed incumbent provenance points to incompatible evidence")
    return {
        "classification": "confirmed_prior_candidate",
        "provenance_path": _repo_relative(provenance_path, root),
        "evidence_path": evidence_rel,
        "evidence_hash": provenance["evidence_hash"],
    }


def _validate_completed_evidence(
    evidence, root, problem, provider, model, routing_policy, routing_chain, disabled_families, run_dir=None
):
    if evidence.get("problem") != problem or evidence.get("provider") != provider or evidence.get("model") != model:
        raise ValueError("completed run id belongs to different problem or provider settings")
    routing = evidence.get("routing")
    if routing:
        if (
            routing.get("mode") != routing_policy
            or routing.get("configured_chain") != list(routing_chain)
            or routing.get("disabled_families") != list(disabled_families)
        ):
            raise ValueError("completed run id belongs to different routing settings")
    elif routing_policy != "scheduled" or tuple(routing_chain) != tuple(DEFAULT_CHAIN) or disabled_families:
        raise ValueError("historical evidence has no routing metadata for the requested settings")
    candidate_path = evidence.get("candidate_path")
    if candidate_path:
        candidate = Path(root, candidate_path).resolve()
        _repo_relative(candidate, root)
        if not candidate.is_file() or _sha256(candidate) != evidence.get("candidate_hash"):
            raise ValueError("completed candidate does not match recorded hash")
    artifacts = evidence.get("artifacts") or {}
    if not isinstance(artifacts, dict):
        raise ValueError("completed evidence artifacts are invalid")
    for relative, expected_hash in artifacts.items():
        artifact = Path(root, relative).resolve()
        _repo_relative(artifact, root)
        if not artifact.is_file() or _sha256(artifact) != expected_hash:
            raise ValueError("completed artifact does not match recorded hash")
    evolution = (evidence.get("development") or {}).get("evolution") or {}
    if evolution:
        population = island_evolution.validate_population(evolution.get("population"), root, run_dir)
        incumbent = evidence.get("legacy_incumbent") or {}
        island_evolution.validate_membership(
            population,
            (evidence.get("development") or {}).get("candidates", []),
            incumbent.get("path"),
            incumbent.get("sha256"),
        )
        for pending in (evidence.get("development") or {}).get("pending_generations", []):
            island_evolution.validate_plan(pending, population)
            island_evolution.validate_plan_files(pending, root, run_dir)
        for candidate in (evidence.get("development") or {}).get("candidates", []):
            island_evolution.validate_plan_files(candidate, root, run_dir)
            _validate_island_prompt(candidate, root, run_dir)


def _provider_names(mode):
    return ("fable", "astra") if mode == "paired" else (mode,)


def _opposite_provider(provider):
    return "astra" if provider == "fable" else "fable"


def _paired_iterations_complete(records):
    by_iteration = {}
    for record in records:
        families = by_iteration.setdefault(record.get("iteration"), set())
        if not record.get("generation_error") and record.get("family"):
            families.add(record["family"])
    return bool(by_iteration) and all(families == {"anthropic", "openai"} for families in by_iteration.values())


def _auto_route_chain(problem, history, chain, disabled_families=()):
    enabled = [alias for alias in chain if model_spec(alias)["family"] not in set(disabled_families)]
    choices = [
        {"alias": alias, "problem": problem, "actual_model": model_spec(alias)["model"], "role": "generation"}
        for alias in enabled
    ]
    allocation = rank_auto_allocation(operational_stats(history), choices)
    selected = (allocation["exploration"][0] if allocation["exploration"] else None) or allocation["primary"]
    if selected is None:
        return tuple(chain), allocation
    primary = selected["alias"]
    return (primary, *(alias for alias in chain if alias != primary)), allocation


_ROUTING_WAIT_ROUNDS = 4
_ROUTING_WAIT_MARGIN_SECONDS = 600.0


def _routing_wait_seconds(response, deadline, wait_round, purpose="generation", now=None):
    """Seconds to wait before re-routing, or None when the call is done or waiting cannot help.

    Waiting is only ever worth it for a generation that still has a deadline to spend: a critique that cannot
    route degrades to promising_unreviewed, and with no deadline there is nothing bounding the wait.
    """
    if purpose != "generation" or deadline is None or wait_round >= _ROUTING_WAIT_ROUNDS:
        return None
    if not response.get("error"):
        return None
    retry_after = response.get("retry_after_seconds")
    if not isinstance(retry_after, (int, float)) or isinstance(retry_after, bool) or not math.isfinite(retry_after):
        return None
    wait = max(30.0, float(retry_after) + 5.0)
    now = time.time() if now is None else float(now)
    if now + wait + _ROUTING_WAIT_MARGIN_SECONDS > deadline:
        return None
    return wait


def _routing_sleep(seconds, deadline, check=None, sleep_fn=time.sleep, clock=time.time, slice_seconds=30.0):
    """Sleep in slices so a pause or the deadline still interrupts a long breaker wait."""
    end = clock() + seconds
    while True:
        remaining = end - clock()
        if remaining <= 0 or (deadline is not None and clock() >= deadline):
            return
        if check:
            check()
        sleep_fn(min(slice_seconds, remaining))


def _call_with_budget(
    call_model_fn,
    prompt,
    provider,
    ledger,
    call_budget,
    purpose,
    usage,
    deadline=None,
    model=None,
    *,
    routing_policy="scheduled",
    routing_chain=DEFAULT_CHAIN,
    disabled_families=(),
    routing_journal=None,
    routing_checkpoint=None,
    routing_scope=None,
    legacy_provider_callback=False,
    allowance_remaining=None,
    wait_check=None,
):
    before = ledger.snapshot()
    timeout = 900.0 if deadline is None else min(900.0, deadline - time.time())
    if timeout <= 0:
        raise _ResearchStop("timeout", "research deadline reached before model call")
    if routing_journal is None:
        response = call_model_fn(
            prompt,
            provider=provider,
            model=model,
            timeout=timeout,
            max_cost=call_budget,
            ledger=ledger,
            purpose=purpose,
        )
        attempts = [{"family": model_spec(provider)["family"], "model": response.get("model"), "status": "completed"}]
    else:
        # The arm label names a family; the chain decides which model that family runs on.
        requested_alias = arm_alias(provider, routing_chain)
        if model:
            requested_alias = alias_for_model(model)
        attempts = []
        for wait_round in range(_ROUTING_WAIT_ROUNDS + 1):
            response = route_call(
                prompt,
                requested_alias=requested_alias,
                policy=routing_policy,
                chain=routing_chain,
                disabled_families=disabled_families,
                ledger=ledger,
                max_cost=call_budget,
                purpose=purpose,
                call_fn=call_model_fn,
                journal=routing_journal,
                deadline=deadline,
                checkpoint=routing_checkpoint,
                scope=routing_scope,
                legacy_provider_callback=legacy_provider_callback,
                allowance_remaining=allowance_remaining,
            )
            attempts.extend(response.get("_routing_attempts", []))
            wait = _routing_wait_seconds(response, deadline, wait_round, purpose)
            if wait is None:
                break
            # Every route sits behind a breaker that clears on its own (usage window, hung CLI): wait it out
            # instead of ending the slot with hours of deadline left (2026-09-15, 2026-09-18).
            print(f"[routing] all routes breaker-blocked; waiting {wait:.0f}s before retry {wait_round + 1}")
            sys.stdout.flush()
            _routing_sleep(wait, deadline, check=wait_check)
    after = ledger.snapshot()
    physical = [item for item in attempts if item.get("physical", item.get("status") != "skipped")]
    usage["calls"] += len(physical)
    usage["by_purpose"][purpose] = usage["by_purpose"].get(purpose, 0) + len(physical)
    for attempt in physical:
        family = attempt.get("family")
        actual_model = attempt.get("model")
        if family:
            usage["by_family"][family] = usage["by_family"].get(family, 0) + 1
        if actual_model:
            usage["by_model"][actual_model] = usage["by_model"].get(actual_model, 0) + 1
    usage["by_provider"][response.get("provider", provider)] = usage["by_provider"].get(
        response.get("provider", provider), 0
    ) + len(physical)
    routed_charge = sum(float(item.get("charged_allowance") or 0.0) for item in physical)
    usage["charged"] = round(
        usage["charged"]
        + (routed_charge if routing_journal is not None else max(0.0, after["spent"] - before["spent"])),
        8,
    )
    if response.get("error_kind") == "budget_exhausted":
        raise _ResearchStop("budget_exhausted", response.get("error") or "model allowance exhausted")
    if response.get("error_kind") in (
        "usage_limit",
        "quota_exhausted",
        "authentication",
        "unavailable",
        "model_unavailable",
        "rate_limited_unclassified",
        "routing_unavailable",
    ):
        raise _ResearchStop("provider_unavailable", response.get("error") or "subscription provider unavailable")
    return response


DEFAULT_SCREEN_FRACTION = 0.25
DEFAULT_DEVELOPMENT_SEEDS = 3
DEFAULT_POSTMORTEM_LIMIT = 3
DEFAULT_POSTMORTEM_BUDGET = 0.5


MAX_TRACE_POINTS = 64


def search_summary(path, maximize):
    """The optional best-so-far curve a solver may write beside its solution, validated and bounded.

    The loop sees a final objective and a wall time, which cannot tell a solver that converged after four
    seconds of its hundred from one that was still improving when the budget ran out -- the difference
    between "search better" and "search harder", and the question the incumbent profile could not answer.
    A solver may record its own curve as ``"trace": [[seconds, objective], ...]``.  Nothing here scores it:
    the independent verifier remains the only source of a value, and a missing or malformed trace is simply
    not reported.
    """
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    trace = data.get("trace") if isinstance(data, dict) else None
    if not isinstance(trace, list) or not trace:
        return None
    points = []
    for item in trace[:MAX_TRACE_POINTS]:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            return None
        seconds, objective = item
        for number in (seconds, objective):
            if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
                return None
        if seconds < 0:
            return None
        points.append((float(seconds), float(objective)))
    points.sort(key=lambda point: point[0])
    ahead = (lambda new, best: new > best) if maximize else (lambda new, best: new < best)
    best = points[0][1]
    time_to_best = points[0][0]
    improvements = 0
    for seconds, objective in points[1:]:
        if ahead(objective, best):
            best, time_to_best, improvements = objective, seconds, improvements + 1
    return {"points": len(points), "improvements": improvements, "time_to_best": round(time_to_best, 3)}


def _profile_number(value, digits=4):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
        return "-"
    return f"{float(value):.{digits}g}"


def development_profile(incumbent_rows, records, time_budget, last_comparison=None):
    """Per-target incumbent numbers for the prompt: value, gap to reference, and time actually used.

    The scoreboard alone says which targets are behind; it does not say whether the solver is spending its
    time budget or returning early, which is the difference between "search harder" and "search better".
    """
    deltas = {}
    if isinstance(last_comparison, dict):
        for pair in last_comparison.get("pairs") or []:
            deltas.setdefault(pair["target"], []).append(pair["gain"])
    ordered = []
    by_target = {}
    for row in incumbent_rows:
        target = row["target"]
        if target not in by_target:
            by_target[target] = {"values": [], "secs": [], "failed": 0}
            ordered.append(target)
        entry = by_target[target]
        if isinstance(row.get("value"), (int, float)) and not isinstance(row.get("value"), bool):
            entry["values"].append(float(row["value"]))
        if isinstance(row.get("secs"), (int, float)) and not isinstance(row.get("secs"), bool):
            entry["secs"].append(float(row["secs"]))
        entry["failed"] += bool(row.get("failed"))
        search = row.get("search")
        if isinstance(search, dict):
            entry.setdefault("time_to_best", []).append(search.get("time_to_best"))
            entry.setdefault("improvements", []).append(search.get("improvements"))
    lines = [
        "target | reference | incumbent | seconds used | seconds allowed | time to best | improvements | "
        "last candidate delta"
    ]
    for target in ordered:
        entry = by_target[target]
        value = statistics.median(entry["values"]) if entry["values"] else None
        seconds = max(entry["secs"]) if entry["secs"] else None
        delta = statistics.median(deltas[target]) if deltas.get(target) else None
        incumbent = "failed" if entry["failed"] and not entry["values"] else _profile_number(value, 8)
        curve = [value for value in entry.get("time_to_best", []) if isinstance(value, (int, float))]
        counts = [value for value in entry.get("improvements", []) if isinstance(value, (int, float))]
        lines.append(
            f"{target} | {_profile_number(records.get(target), 8)} | {incumbent} | "
            f"{_profile_number(seconds, 3)} | {_profile_number(time_budget, 3)} | "
            f"{_profile_number(statistics.median(curve), 3) if curve else '-'} | "
            f"{_profile_number(statistics.median(counts), 3) if counts else '-'} | "
            + (f"{delta * 100:+.3f}%" if delta is not None else "-")
        )
    return "\n".join(lines)


def screen_cells(matrix, fraction):
    """The leading cells a candidate must survive before the rest of the matrix is spent on it.

    Measured on 2026-09-14/16/17 (77 candidates with full pairs): a quarter-matrix prefix screened 6 of 44
    rejected candidates and none of the 33 promising ones, recovering 5.8% of development solver seconds.
    A half-matrix screen saved 1.3%; a two-target screen saved more but discarded a candidate that went on
    to pass, so the fraction is deliberately conservative.
    """
    if not fraction or float(fraction) <= 0:
        return []
    targets = []
    for cell in matrix:
        if cell["target"] not in targets:
            targets.append(cell["target"])
    count = max(2, math.ceil(len(targets) * float(fraction)))
    if count >= len(targets):
        return []
    leading = set(targets[:count])
    return [cell for cell in matrix if cell["target"] in leading]


def race_stages(matrix, screen_fraction):
    """The cell groups a candidate must survive in order, cheapest first.

    A single-seed verdict is not a measurement: the same solver on the same target moved 0.06%-0.57% between
    seeds on cvrp confirmation runs (2026-09-08 to 09-17), while the acceptance threshold is 0.01%.  Every
    replication seed therefore has to be spent before a candidate can be called promising -- and, because a
    night only fits so many solver seconds, spent only on candidates still ahead after the cheaper stages.
    """
    seeds = sorted({cell["seed"] for cell in matrix})
    first = [cell for cell in matrix if cell["seed"] == seeds[0]]
    screen = screen_cells(first, screen_fraction)
    screen_keys = {(cell["target"], cell["seed"]) for cell in screen}
    stages = []
    if screen:
        stages.append({"kind": "screen", "seed": seeds[0], "cells": screen})
    rest = [cell for cell in first if (cell["target"], cell["seed"]) not in screen_keys]
    if rest:
        stages.append({"kind": "first_seed", "seed": seeds[0], "cells": rest})
    for seed in seeds[1:]:
        stages.append({"kind": "replication", "seed": seed, "cells": [c for c in matrix if c["seed"] == seed]})
    return stages


def near_miss_records(candidate_records, limit=2):
    """The measured losers this run can still build on, closest first.

    A rejected candidate's code leaves the loop's world the moment it is written: the next prompt carries its
    one-line idea and a scalar gain, so the next proposal restarts from the champion. Four near-identical
    "granular swap* layered on the existing SISR/SA search" proposals across four nights (2026-09-14 to 09-17)
    is what that costs. The diff is what turns a near miss into a starting point instead of a sentence.
    """
    scored = []
    for record in candidate_records:
        if record.get("status") not in ("rejected", "evaluation_failed") or not record.get("_candidate_file"):
            continue
        gain = record.get("median_gain")
        scored.append((gain if isinstance(gain, (int, float)) else -math.inf, record.get("iteration") or 0, record))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    return [record for _gain, _iteration, record in scored[:limit]]


def _stage_error(rows, target):
    """The solver's own message for a failed cell, so a crash reaches the next prompt as a crash."""
    for row in rows:
        if row.get("target") == target and row.get("error"):
            return re.sub(r"\s+", " ", str(row["error"])).strip()[-240:]
    return ""


def _still_ahead(comparison):
    """Whether a candidate has earned the next replication seed.

    A median of exactly zero is a tie, not a loss. miplib_heur cells often finish level with the incumbent:
    on 2026-10-29, 11 of 13 candidates had a zero median over 16 cells while 9 of them won more cells than
    they lost (iteration 11: 7 wins, 3 losses, 6 ties), and none was ever replicated. A tied median with more
    wins than losses goes on to the next seed; the final gate in compare_paired still decides promotion.
    """
    if comparison["median_gain"] > 0:
        return True
    if comparison["median_gain"] < 0:
        return False
    wins = sum(pair["gain"] > 0 for pair in comparison["pairs"])
    losses = sum(pair["gain"] < 0 for pair in comparison["pairs"])
    return wins > losses


def race_verdict(comparison, rows=(), *, screening=False, stage_comparison=None):
    """Why a candidate cannot earn the next stage, or None to keep evaluating it."""
    if comparison["candidate_failures"]:
        # compare_paired requires candidate_failures == 0, so a failed cell is already disqualifying:
        # finishing the matrix cannot change the verdict (2026-09-14: 15 further cells, ~15 minutes).
        failed = next(pair["target"] for pair in comparison["pairs"] if pair["candidate_failed"])
        where = "during the screen" if screening else "during the race"
        reason = f"failed on {failed} {where}; a failed cell can never pass the gate"
        detail = _stage_error(rows, failed)
        return ("evaluation_failed", f"{reason}: {detail}" if detail else reason)
    if screening:
        # Measured on 2026-09-14/16/17: the conservative all-negative rule screened 6 of 44 rejected
        # candidates and none of the 33 promising ones.
        if comparison["pairs"] and all(pair["gain"] < 0 for pair in comparison["pairs"]):
            targets = sorted({pair["target"] for pair in comparison["pairs"]})
            return ("screened_out", f"worse than the incumbent on every screening target ({', '.join(targets)})")
        return None
    if not _still_ahead(comparison):
        return (
            "screened_out",
            f"median gain {comparison['median_gain'] * 100:+.3f}% over {len(comparison['pairs'])} paired cells; "
            "replication seeds are not spent on a candidate that is not ahead",
        )
    if stage_comparison is not None and not _still_ahead(stage_comparison):
        # A large win on one seed keeps the cumulative median positive long after the advantage stopped
        # reproducing, which is the failure replication exists to catch. Judge the newest seed on its own.
        return (
            "screened_out",
            f"seed {stage_comparison['pairs'][0]['seed']} did not reproduce the advantage "
            f"(median gain {stage_comparison['median_gain'] * 100:+.3f}% on that seed)",
        )
    return None


def _check_research_control(root, deadline, paused_fn):
    if paused_fn(root):
        raise _ResearchStop("paused", "research paused by runs/control.json")
    if deadline is not None and time.time() >= deadline:
        raise _ResearchStop("timeout", "research deadline reached")


def _confirmation_reserve_seconds(problem, targets, seed_count, workers, solver_budget):
    solver_count = 3 if problem in ("miplib_heur", "cvrp") else 2
    batches = math.ceil(len(targets) * max(3, seed_count) / workers)
    return solver_count * batches * (solver_budget + 60.0)  # solver grace plus Docker preflight allowance


def _load_problem_for_research(name, root):
    try:
        from problem_loader import load_problem as safe_load_problem
    except ImportError:
        return load_problem(name)
    try:
        return safe_load_problem(name, root=root)
    except TypeError:
        return safe_load_problem(name)


def _prompt_context(prior_evidence, problem, plugin, root, hidden_targets):
    """Prompt context for a run, restored verbatim on resume.

    The rendered context is recorded in evidence, so a resumed run reuses the
    exact text its earlier generations saw instead of rebuilding from ledgers
    that may have changed since.
    """
    recorded = prior_evidence.get("prompt_context") if isinstance(prior_evidence, dict) else None
    if isinstance(recorded, dict) and isinstance(recorded.get("text"), str):
        return {
            "text": recorded["text"],
            "dead_ends": list(recorded.get("dead_ends") or []),
            "patterns": list(recorded.get("patterns") or []),
        }
    return research_context.blocks(problem, plugin, root, hidden_targets)


def _selection_gain(record):
    """Candidate ordering score, with compatibility for pre-policy evidence."""
    value = record.get("selection_gain")
    return record.get("median_gain", float("-inf")) if value is None else value


def run_research(
    problem,
    provider="paired",
    model=None,
    run_id=None,
    ledger_path=None,
    call_budget=2.0,
    seed_count=3,
    development_seeds=DEFAULT_DEVELOPMENT_SEEDS,
    min_effect=1e-4,
    evidence_root=None,
    iters=40,
    invocation_budget=30.0,
    time_budget=None,
    workers=None,
    deadline=None,
    root=None,
    problem_module=None,
    call_model_fn=None,
    solver_runner=None,
    ledger=None,
    paused_fn=None,
    targets=None,
    refresh_records=False,
    max_generation_failures=2,
    screen_fraction=DEFAULT_SCREEN_FRACTION,
    postmortem_limit=DEFAULT_POSTMORTEM_LIMIT,
    postmortem_budget=DEFAULT_POSTMORTEM_BUDGET,
    generation_mode="full",
    routing_policy="scheduled",
    routing_chain=DEFAULT_CHAIN,
    disabled_families=(),
    routing_journal_path=None,
    routing_override=False,
    mission_path=None,
):
    """Run isolated discovery and write reviewable evidence without publishing.

    Optional dependency arguments exist for deterministic regression tests.  The
    command-line path uses the shared provider, isolation and state modules.
    """
    if not isinstance(problem, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", problem):
        raise ValueError("problem must be a simple plugin name")
    if provider not in ("fable", "astra", "paired"):
        raise ValueError("provider must be fable, astra or paired")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise ValueError("model must be a nonempty string")
    if provider == "paired" and model is not None:
        raise ValueError("an explicit model is only valid for a single-provider run")
    routing_settings = validate_routing_config(
        {"policy": routing_policy, "chain": list(routing_chain), "disabled_families": list(disabled_families)}
    )
    routing_policy = routing_settings["policy"]
    routing_chain = tuple(routing_settings["chain"])
    disabled_families = tuple(routing_settings["disabled_families"])
    if not isinstance(routing_override, bool):
        raise ValueError("routing_override must be a boolean")
    if isinstance(iters, bool) or not isinstance(iters, int) or iters < 0:
        raise ValueError("iters must be a non-negative integer")
    numeric = (call_budget, invocation_budget, min_effect)
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in numeric
    ):
        raise ValueError("budgets and min_effect must be finite numbers")
    if call_budget < 0 or invocation_budget < 0 or min_effect <= 0:
        raise ValueError("model budgets must be non-negative and min_effect must be positive")
    if iters > 0 and (call_budget == 0 or invocation_budget == 0):
        raise ValueError("generation requires positive call and invocation budgets")
    if isinstance(seed_count, bool) or not isinstance(seed_count, int) or seed_count < 1:
        raise ValueError("seed_count must be a positive integer")
    if isinstance(development_seeds, bool) or not isinstance(development_seeds, int) or development_seeds < 1:
        raise ValueError("development_seeds must be a positive integer")
    if isinstance(postmortem_limit, bool) or not isinstance(postmortem_limit, int) or postmortem_limit < 0:
        raise ValueError("postmortem_limit must be a non-negative integer (0 disables)")
    if (
        isinstance(postmortem_budget, bool)
        or not isinstance(postmortem_budget, (int, float))
        or not math.isfinite(postmortem_budget)
        or postmortem_budget < 0
    ):
        raise ValueError("postmortem_budget must be a non-negative number")
    if (
        isinstance(max_generation_failures, bool)
        or not isinstance(max_generation_failures, int)
        or max_generation_failures < 0
    ):
        raise ValueError("max_generation_failures must be a non-negative integer (0 disables)")
    root = os.path.abspath(root or HERE)
    if deadline is not None and (
        isinstance(deadline, bool) or not isinstance(deadline, (int, float)) or not math.isfinite(deadline)
    ):
        raise ValueError("deadline must be a finite epoch timestamp")
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", run_id):
        raise ValueError("run_id must use letters, numbers, dot, underscore or hyphen")

    from research_state import BudgetExceeded, BudgetLedger, FileLock, append_event, atomic_json, paused, read_json

    legacy_provider_callback = call_model_fn is not None
    explicit_routing_journal = routing_journal_path is not None
    compatibility_callback = legacy_provider_callback and not explicit_routing_journal
    if call_model_fn is None:
        from providers import call_model as call_model_fn
    paused_fn = paused_fn or paused
    evidence_base = os.fspath(evidence_root) if evidence_root is not None else os.path.join("runs", "research")
    if not os.path.isabs(evidence_base):
        evidence_base = os.path.join(root, evidence_base)
    evidence_base = os.path.abspath(evidence_base)
    _repo_relative(evidence_base, root)
    run_dir = os.path.join(evidence_base, run_id, problem)
    os.makedirs(run_dir, exist_ok=True)
    run_path = os.path.join(run_dir, "run.json")
    evidence_path = os.path.join(run_dir, "evidence.json")
    ledger_path = (
        os.fspath(ledger_path) if ledger_path is not None else os.path.join(evidence_base, run_id, "budget.json")
    )
    if not os.path.isabs(ledger_path):
        ledger_path = os.path.join(root, ledger_path)
    ledger_path = os.path.abspath(ledger_path)
    routing_journal_path = (
        os.fspath(routing_journal_path)
        if routing_journal_path is not None
        else os.path.join(evidence_base, run_id, "routing.json")
    )
    if not os.path.isabs(routing_journal_path):
        routing_journal_path = os.path.join(root, routing_journal_path)
    routing_journal_path = os.path.abspath(routing_journal_path)
    _repo_relative(routing_journal_path, root)
    mission = None
    if mission_path is not None:
        from arc_catalogue import validate_mission

        mission_file = Path(mission_path)
        if not mission_file.is_absolute():
            mission_file = Path(root) / mission_file
        mission_file = mission_file.resolve()
        _repo_relative(mission_file, root)
        if not mission_file.is_file() or mission_file.stat().st_size > 32 * 1024:
            raise ValueError("mission record is unavailable or too large")
        try:
            mission = validate_mission(json.loads(mission_file.read_text(encoding="utf-8")), expected_plugin=problem)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("mission record is not valid UTF-8 JSON") from exc
        budget_binding = mission["budget"]
        expected_budget = {
            "allowance": float(invocation_budget),
            "per_call_allowance": float(call_budget),
            "seed_count": int(seed_count),
            "minimum_effect": float(min_effect),
        }
        if any(float(budget_binding[key]) != value for key, value in expected_budget.items()):
            raise ValueError("mission budget does not match the research invocation")
        for relative in (mission["baseline"], mission["verifier"]):
            target = (Path(root) / relative).resolve()
            _repo_relative(target, root)
            if not target.is_file():
                raise ValueError("mission baseline or verifier is unavailable")
    if ledger is None:
        previous = read_json(ledger_path)
        ledger_limit = previous["limit"] if previous is not None else invocation_budget
        ledger = BudgetLedger(ledger_path, ledger_limit)
    starting_ledger = ledger.snapshot()
    routing_journal = RoutingJournal(routing_journal_path, disabled_families)
    routing_journal.recover_interrupted(scope=problem)
    starting_scope_charge = sum(
        float(item.get("charged_allowance") or 0.0)
        for item in routing_journal.state["attempts"]
        if item.get("scope") == problem and item.get("physical") is True
    )
    prior_evidence = read_json(evidence_path)
    if isinstance(prior_evidence, dict) and prior_evidence.get("status") in ("completed", "partial"):
        if prior_evidence.get("mission") != mission:
            raise ValueError("completed evidence mission does not match the invocation")
        _validate_completed_evidence(
            prior_evidence, root, problem, provider, model, routing_policy, routing_chain, disabled_families, run_dir
        )
        return prior_evidence

    worker_environment = {"mode": "injected verification runner"}
    if solver_runner is None:
        from isolation import preflight, run_solver

        previous_image = (
            (prior_evidence.get("worker_environment") or {}).get("image_id")
            if isinstance(prior_evidence, dict)
            else None
        )
        ready = preflight(root=root, image=previous_image)
        image_id = ready.get("details", {}).get("image_id", "")
        if not ready.get("ok") or not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id):
            raise RuntimeError("Cannot freeze a verified Docker image for this experiment")
        worker_environment = ready["details"]
        solver_runner = partial(run_solver, image=image_id)

    plugin = problem_module or _load_problem_for_research(problem, root)
    loop = Loop(problem, root=root, problem_module=plugin, initialize_best=False)
    manifest = evaluation.build_manifest(plugin, problem)
    comparison_policy = getattr(plugin, "COMPARISON_POLICY", "median")
    evolution_policy = getattr(plugin, "EVOLUTION_POLICY", None)
    if evolution_policy not in (None, "solver_islands_v1"):
        raise ValueError("unsupported solver evolution policy")
    evolution_enabled = evolution_policy == "solver_islands_v1"
    development_targets = manifest["development"]
    if targets is not None:
        requested = list(dict.fromkeys(targets))
        # A plugin may publish opt-in targets (pglib_opf.LARGE_TARGETS) that a manual --targets run can select
        # without them ever entering the nightly development list.
        selectable = set(development_targets) | set(getattr(plugin, "LARGE_TARGETS", ()) or ())
        invalid = sorted(set(requested) - selectable)
        if invalid:
            raise ValueError(f"--targets may select development or opt-in targets only; rejected {invalid}")
        if not requested:
            raise ValueError("--targets must select at least one development target")
        development_targets = requested
    confirmation_targets = manifest["confirmation"]
    hidden_targets = manifest["concealed"]
    if not development_targets:
        raise ValueError("problem manifest has no development targets")
    incumbent_source = loop.champ
    if not os.path.exists(incumbent_source):
        incumbent_source = os.path.join(root, "problems", problem, "seed_solver.py")
    if not os.path.exists(incumbent_source):
        raise FileNotFoundError("no historical champion or seed solver exists")
    incumbent_snapshot = os.path.join(run_dir, "legacy_incumbent.py")
    if isinstance(prior_evidence, dict) and os.path.isfile(incumbent_snapshot):
        prior_incumbent = prior_evidence.get("legacy_incumbent") or {}
        if prior_incumbent.get("sha256") not in (None, _sha256(incumbent_snapshot)):
            raise ValueError("resume incumbent does not match the recorded snapshot")
        incumbent_provenance = {key: value for key, value in prior_incumbent.items() if key not in {"path", "sha256"}}
    elif incumbent_source == loop.champ:
        with FileLock(os.path.join(loop.best, ".promotion.lock")):
            incumbent_provenance = _incumbent_provenance(loop, root, read_json)
    else:
        incumbent_provenance = {"classification": "seed_baseline_unvalidated"}
    if not os.path.exists(incumbent_snapshot):
        shutil.copyfile(incumbent_source, incumbent_snapshot)
    incumbent_text = open(incumbent_snapshot, encoding="utf-8").read()
    incumbent_analysis = analyze_candidate(incumbent_text)
    known_fingerprints = {incumbent_analysis["fingerprint"]} if incumbent_analysis["fingerprint"] else set()
    records = plugin.records_fetch() if refresh_records else plugin.records_load()
    budget = plugin.DEFAULTS["time"] if time_budget is None else time_budget
    workers = plugin.DEFAULTS["workers"] if workers is None else workers
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not math.isfinite(budget) or budget <= 0:
        raise ValueError("time budget must be a finite positive number")
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError("workers must be a positive integer")
    invocation_limit = float(invocation_budget)
    usage = {"calls": 0, "charged": 0.0, "by_purpose": {}, "by_provider": {}}
    usage.update(by_family={}, by_model={})
    development_history_path = os.path.join(evidence_base, "development-history", f"{problem}.jsonl")
    development_memory = _read_development_memory(development_history_path)
    development_history = development_memory["history"]
    known_fingerprints.update(development_memory["fingerprints"])
    development_memory_scope = {
        "recorded_candidate_observations": development_memory["total_observations"],
        "aggregate_window_observations": len(development_history),
        "aggregate_window_limit": _DEVELOPMENT_AGGREGATE_LIMIT,
        "recent_prompt_observation_limit": 20,
        "known_prior_candidate_fingerprints": len(development_memory["fingerprints"]),
    }
    retro_memory = read_json(os.path.join(evidence_base, "development-history", f"{problem}-retro.json"), {}) or {}
    if not isinstance(retro_memory, dict) or retro_memory.get("schema_version") not in (None, 1):
        retro_memory = {}
    prompt_context = _prompt_context(prior_evidence, problem, plugin, root, hidden_targets)
    effective_routing_chain = routing_chain
    auto_allocation = None
    if routing_policy == "auto":
        prior_effective = (prior_evidence.get("routing") or {}).get("effective_chain") if prior_evidence else None
        if prior_effective:
            effective_routing_chain = tuple(validate_routing_config({"chain": prior_effective})["chain"])
        else:
            effective_routing_chain, auto_allocation = _auto_route_chain(
                problem, development_history, routing_chain, disabled_families
            )
    candidate_records = []
    pending_generations = []
    if isinstance(prior_evidence, dict):
        if (
            prior_evidence.get("problem") != problem
            or prior_evidence.get("provider") != provider
            or prior_evidence.get("model") != model
        ):
            raise ValueError("resume run id belongs to different problem or provider settings")
        prior_routing = prior_evidence.get("routing") or {}
        if prior_routing and (
            prior_routing.get("mode") != routing_policy
            or prior_routing.get("configured_chain") != list(routing_chain)
            or prior_routing.get("disabled_families") != list(disabled_families)
        ):
            raise ValueError("resume must preserve routing policy, chain and disabled families")
        prior_development = prior_evidence.get("development") or {}
        if prior_development.get("targets") not in (None, development_targets):
            raise ValueError("resume must preserve its development target scope")
        for pending in prior_development.get("pending_generations", []):
            item = dict(pending)
            if item.get("candidate_path"):
                candidate_file = Path(root, item["candidate_path"]).resolve()
                _repo_relative(candidate_file, root)
                if not candidate_file.is_file() or _sha256(candidate_file) != item.get("candidate_hash"):
                    raise ValueError("resume pending generation does not match recorded hash")
                item["_candidate_file"] = os.fspath(candidate_file)
            elif item.get("status") != "planned":
                if item.get("status") != "started":
                    raise ValueError("resume pending generation is incomplete")
            if evolution_enabled:
                item["_prompt_file"] = _validate_island_prompt(item, root, run_dir)
            pending_generations.append(item)
        for prior in prior_development.get("candidates", []):
            record = dict(prior)
            if record.get("status") == "promising" and not record.get("critique"):
                record.update(status="promising_unreviewed", negative_result="review was not durably completed")
            comparison = record.get("comparison") or {}
            if comparison and comparison.get("min_effect") != float(min_effect):
                raise ValueError("resume must preserve its minimum-effect threshold")
            relative = record.get("candidate_path")
            if relative:
                candidate_file = Path(root, relative).resolve()
                _repo_relative(candidate_file, root)
                if not candidate_file.is_file() or _sha256(candidate_file) != record.get("candidate_hash"):
                    raise ValueError("resume candidate does not match recorded hash")
                record["_candidate_file"] = os.fspath(candidate_file)
            candidate_records.append(record)
    numeric_iterations = [
        record["iteration"]
        for record in candidate_records
        if isinstance(record.get("iteration"), int) and not isinstance(record.get("iteration"), bool)
    ]
    known_fingerprints.update(
        record["fingerprint"]
        for record in candidate_records
        if isinstance(record.get("fingerprint"), str) and len(record["fingerprint"]) == 64
    )
    iteration_offset = (
        min(item["iteration"] for item in pending_generations)
        if pending_generations
        else max(numeric_iterations, default=-1) + 1
    )
    promotion_candidate = None
    population = None
    development_matrix = []
    incumbent_rows = []
    last_comparison = None
    generation_stop = None
    consecutive_generation_failures = 0
    started_at = _utc_now()
    state = {
        "run_id": run_id,
        "problem": problem,
        "provider": provider,
        "model": model,
        "routing_policy": routing_policy,
        "routing_chain": list(routing_chain),
        "disabled_families": list(disabled_families),
        "status": "running",
        "iterations": 0,
        "usage": usage,
        "manifest": manifest,
        "development_targets": development_targets,
        "development_history_path": _repo_relative(development_history_path, root),
        "development_history_entries": development_memory["total_observations"],
        "development_memory_scope": development_memory_scope,
        "mission": mission,
        "started_at": prior_evidence.get("started_at", started_at) if isinstance(prior_evidence, dict) else started_at,
        "resumed_at": started_at if prior_evidence else None,
        "updated_at": started_at,
    }
    atomic_json(run_path, state)
    import free_tools

    evidence = {
        "external": free_tools.describe(problem, budget, workers),
        "run_id": run_id,
        "problem": problem,
        "provider": provider,
        "model": model,
        "status": "running",
        "candidate_hash": None,
        "candidate_path": None,
        "artifacts": {},
        "artifact_targets": {},
        "confirmed": False,
        "publishable": False,
        "publishable_reason": "No candidate has passed confirmation and plugin release validation.",
        "claim_type": "benchmark_tuning",
        "worker_environment": worker_environment,
        "development": dict(prior_evidence.get("development") or {}) if isinstance(prior_evidence, dict) else {},
        "development_memory_scope": development_memory_scope,
        "confirmation": {},
        "usage": usage,
        "limitations": list(manifest["limitations"]),
        "mission": mission,
        "prompt_context": prompt_context,
        "legacy_incumbent": {
            "path": _repo_relative(incumbent_snapshot, root),
            "sha256": _sha256(incumbent_snapshot),
            **incumbent_provenance,
        },
        "started_at": prior_evidence.get("started_at", started_at) if isinstance(prior_evidence, dict) else started_at,
        "resumed_at": started_at if prior_evidence else None,
        "finished_at": None,
    }

    def scoped_routing_attempts():
        return [item for item in routing_journal.state["attempts"] if item.get("scope") == problem]

    def checkpoint_routing():
        evidence["routing"] = routing_summary(
            scoped_routing_attempts(),
            requested_arm=provider,
            mode=routing_policy,
            configured_chain=routing_chain,
            disabled_families=disabled_families,
            explicit_override=routing_override or routing_policy != "scheduled",
            model_override=model is not None,
        )
        evidence["routing"]["effective_chain"] = list(effective_routing_chain)
        if auto_allocation is not None:
            evidence["routing"]["auto_allocation"] = auto_allocation
        atomic_json(evidence_path, evidence)

    def append_development_record(record):
        history_entry = _history_entry(record, run_id, hidden_targets)
        append_event(development_history_path, history_entry)
        development_history.append(history_entry)
        if len(development_history) > _DEVELOPMENT_AGGREGATE_LIMIT:
            del development_history[0]
        development_memory["total_observations"] += 1
        return history_entry

    def development_snapshot():
        snapshot = {
            "targets": development_targets,
            "seeds": int(development_seeds),
            "matrix": development_matrix,
            "incumbent": _evidence_rows(incumbent_rows, root),
            "pending_generations": [
                {key: value for key, value in item.items() if not key.startswith("_")} for item in pending_generations
            ],
            "candidates": [
                {key: value for key, value in item.items() if key != "_candidate_file"} for item in candidate_records
            ],
        }
        if population is not None:
            snapshot["evolution"] = {
                "policy": evolution_policy,
                "island_count": island_evolution.ISLAND_COUNT,
                "capacity_per_island": island_evolution.ISLAND_CAPACITY,
                "time_budget": float(budget),
                "workers": workers,
                "comparison_policy": comparison_policy,
                "min_effect": float(min_effect),
                "population": population,
            }
        return snapshot

    incumbent_keys = set()

    def ensure_incumbent_rows(cells):
        """Evaluate the incumbent on the cells it has not covered yet.

        Replication seeds cost as much for the incumbent as for a candidate, so they are paid for when the
        first candidate survives long enough to be compared on them, not up front on every night.
        """
        missing = [cell for cell in cells if (cell["target"], cell["seed"]) not in incumbent_keys]
        if not missing:
            return
        rows = evaluation.score_rows(
            plugin,
            records,
            loop.evaluate_matrix(
                incumbent_snapshot,
                missing,
                budget,
                os.path.join(run_dir, "development", "incumbent"),
                workers,
                solver_runner,
                deadline,
            ),
        )
        incumbent_rows.extend(rows)
        incumbent_keys.update((row["target"], row["seed"]) for row in rows)

    postmortem_state = {"completed": 0}

    def review_failure(record, rows, code, parent):
        """Ask the reviewing model which mechanism failed, so memory carries more than the loop's verdict.

        Bounded three ways: only candidates whose outcome carries signal, a small per-call allowance, and a
        per-run count. It never stops a night: a stopped or failed review is recorded and the loop moves on,
        and the next iteration's own control check still sees a pause or an expired deadline.
        """
        if postmortem_limit <= 0 or postmortem_state["completed"] >= postmortem_limit:
            return
        if not postmortem.worth_reviewing(record):
            return
        allowance = min(float(postmortem_budget), float(call_budget))
        if allowance <= 0:
            return
        if (
            starting_scope_charge + usage["charged"] + allowance > invocation_limit + 1e-9
            or ledger.remaining + 1e-9 < allowance
        ):
            return
        reviewer = "astra" if record.get("family") == "anthropic" else "fable"
        comparison = record.get("comparison") if isinstance(record.get("comparison"), dict) else {}
        failed = next((pair["target"] for pair in comparison.get("pairs") or [] if pair.get("candidate_failed")), None)
        prompt = postmortem.build_prompt(
            record,
            postmortem.candidate_diff(parent, code),
            cells_text(_history_entry(record, run_id, hidden_targets).get("cells")),
            _stage_error(rows, failed) if failed else "",
            hidden_targets,
        )
        try:
            answer = _call_with_budget(
                call_model_fn,
                prompt,
                reviewer,
                ledger,
                allowance,
                "postmortem",
                usage,
                deadline,
                None,
                routing_policy=(f"{reviewer}_only" if compatibility_callback else routing_policy),
                routing_chain=effective_routing_chain,
                disabled_families=disabled_families,
                routing_journal=routing_journal,
                routing_checkpoint=checkpoint_routing,
                routing_scope=problem,
                legacy_provider_callback=legacy_provider_callback,
                allowance_remaining=lambda: invocation_limit - starting_scope_charge - usage["charged"],
            )
        except _ResearchStop as exc:
            record["postmortem"] = {"provider": reviewer, "error": f"review stopped: {exc}"[:200]}
            return
        if answer.get("error"):
            record["postmortem"] = {"provider": reviewer, "error": str(answer["error"])[:200]}
            return
        postmortem_state["completed"] += 1
        parsed = postmortem.parse(answer.get("text") or answer.get("idea") or "", hidden_targets)
        record["postmortem"] = {
            "provider": reviewer,
            "model": answer.get("model"),
            "family": answer.get("family"),
            "independent": answer.get("family") != record.get("family"),
            **parsed,
        }
        if parsed["mechanism"]:
            record["negative_result"] = postmortem.negative_result(record.get("negative_result"), parsed["mechanism"])

    def checkpoint_development():
        evidence["development"] = development_snapshot()
        checkpoint_routing()

    checkpoint_routing()

    try:
        _check_research_control(root, deadline, paused_fn)
        development_matrix = evaluation.build_matrix(development_targets, development_seeds, base_seed=10_000)
        prior_development = prior_evidence.get("development") or {} if isinstance(prior_evidence, dict) else {}
        prior_evolution = prior_development.get("evolution") or {}
        if evolution_enabled and prior_evolution:
            expected_evolution = {
                "policy": evolution_policy,
                "island_count": island_evolution.ISLAND_COUNT,
                "capacity_per_island": island_evolution.ISLAND_CAPACITY,
                "time_budget": float(budget),
                "workers": workers,
                "comparison_policy": comparison_policy,
                "min_effect": float(min_effect),
            }
            if any(prior_evolution.get(key) != value for key, value in expected_evolution.items()):
                raise ValueError("resume must preserve island evolution and development evaluation settings")
            if prior_development.get("matrix") != development_matrix:
                raise ValueError("resume must preserve the frozen island development matrix")
            incumbent_rows = [
                {key: value for key, value in row.items() if key != "output_path"}
                for row in (prior_development.get("incumbent") or [])
                if isinstance(row, dict)
            ]
            matrix_keys = {(cell["target"], cell["seed"]) for cell in development_matrix}
            resumed_keys = [(row.get("target"), row.get("seed")) for row in incumbent_rows]
            if (
                not incumbent_rows
                or len(set(resumed_keys)) != len(resumed_keys)
                or any(key not in matrix_keys for key in resumed_keys)
                or any(row.get("failed") or not isinstance(row.get("score"), (int, float)) for row in incumbent_rows)
            ):
                raise ValueError("resumed island incumbent development rows are invalid")
            incumbent_keys.update(resumed_keys)
        else:
            ensure_incumbent_rows(
                [cell for cell in development_matrix if cell["seed"] == development_matrix[0]["seed"]]
            )
        if evolution_enabled:
            incumbent_record = {
                "candidate_path": _repo_relative(incumbent_snapshot, root),
                "candidate_hash": _sha256(incumbent_snapshot),
                "fingerprint": incumbent_analysis["fingerprint"],
                "idea": "Frozen incumbent evaluated on this run's development matrix.",
                "iteration": -1,
                "provider": "incumbent",
                "selection_gain": 0.0,
                "median_gain": 0.0,
                "valid": not any(row.get("failed") or "value" not in row for row in incumbent_rows),
                "development_verified": True,
            }
            if not incumbent_record["valid"]:
                raise ValueError("island evolution requires a feasible development incumbent")
            prior_population = prior_evolution.get("population")
            if prior_population is not None:
                population = island_evolution.validate_population(prior_population, root, run_dir)
            else:
                population = island_evolution.new_population(incumbent_record)
            island_evolution.validate_membership(
                population,
                candidate_records,
                incumbent_record["candidate_path"],
                incumbent_record["candidate_hash"],
            )
            for pending in pending_generations:
                island_evolution.validate_plan(pending, population)
                island_evolution.validate_plan_files(pending, root, run_dir)
            for candidate in candidate_records:
                island_evolution.validate_plan_files(candidate, root, run_dir)
                _validate_island_prompt(candidate, root, run_dir)
        elif pending_generations and any(item.get("operator") for item in pending_generations):
            raise ValueError("resume evidence enables islands for a plugin that does not opt in")
        checkpoint_development()
        _check_research_control(root, deadline, paused_fn)
        for local_iteration in range(max(iters, 1 if pending_generations else 0)):
            iteration = iteration_offset + local_iteration
            _check_research_control(root, deadline, paused_fn)
            confirmation_reserve = _confirmation_reserve_seconds(
                problem, confirmation_targets, seed_count, workers, budget
            )
            if deadline is not None and time.time() + confirmation_reserve >= deadline:
                generation_stop = {
                    "reason": "confirmation_time_reserved",
                    "reserved_seconds": confirmation_reserve,
                }
                break
            names = _provider_names("paired" if routing_policy == "paired" else provider)
            completed_names = (
                {item.get("provider") for item in candidate_records if item.get("iteration") == iteration}
                if evolution_enabled
                else set()
            )
            pending_names = {
                item.get("provider")
                for item in pending_generations
                if item.get("iteration") == iteration
                and (item.get("candidate_path") or item.get("status") == "started")
            }
            required = call_budget * sum(name not in pending_names and name not in completed_names for name in names)
            if (
                starting_scope_charge + usage["charged"] + required > invocation_limit + 1e-9
                or ledger.remaining + 1e-9 < required
            ):
                generation_stop = {
                    "reason": "budget_exhausted",
                    "required_call_allowance": required,
                }
                break
            generation_plan = None
            prompt_parent = incumbent_text
            if evolution_enabled:
                iteration_pending = [item for item in pending_generations if item.get("iteration") == iteration]
                recorded_plans = {
                    json.dumps(
                        {
                            key: item.get(key)
                            for key in (
                                "iteration",
                                "island",
                                "operator",
                                "parent_hashes",
                                "parent_paths",
                                "prompt_path",
                                "prompt_hash",
                            )
                        },
                        sort_keys=True,
                    )
                    for item in iteration_pending
                }
                if len(recorded_plans) > 1:
                    raise ValueError("paired providers do not share one frozen island parent plan")
                generation_plan = (
                    {
                        key: iteration_pending[0].get(key)
                        for key in (
                            "iteration",
                            "island",
                            "operator",
                            "parent_hashes",
                            "parent_paths",
                            "prompt_path",
                            "prompt_hash",
                        )
                    }
                    if iteration_pending
                    else island_evolution.plan(population, iteration)
                )
                island_evolution.validate_plan(generation_plan, population)
                parent_sources = [
                    open(Path(root, path), encoding="utf-8").read() for path in generation_plan["parent_paths"]
                ]
                prompt_parent = parent_sources[-1]
            # Edit blocks are written against one parent file, so a crossover prompt keeps the full-file
            # format; every other generation can edit the incumbent in place.
            iteration_generation_mode = (
                generation_mode
                if (not generation_plan or generation_plan["operator"] == "mutation") and prompt_parent
                else "full"
            )
            if evolution_enabled and iteration_pending:
                prompt_path = iteration_pending[0]["_prompt_file"]
                prompt = open(iteration_pending[0]["_prompt_file"], encoding="utf-8").read()
            else:
                near_misses = []
                for item in near_miss_records(candidate_records):
                    try:
                        with open(item["_candidate_file"], encoding="utf-8") as stream:
                            near_miss_code = stream.read()
                    except OSError:
                        continue
                    near_misses.append(
                        {
                            "iteration": item.get("iteration"),
                            "status": item.get("status"),
                            "idea": item.get("idea"),
                            "median_gain": item.get("median_gain"),
                            "negative_result": item.get("negative_result"),
                            "cells": cells_text(_history_entry(item, run_id, hidden_targets).get("cells")),
                            "diff": postmortem.candidate_diff(
                                prompt_parent, near_miss_code, max_lines=80, max_chars=4000
                            ),
                        }
                    )
                prompt = loop.build_research_prompt(
                    prompt_parent
                    if not generation_plan or generation_plan["operator"] == "mutation"
                    else "[verified parents below]",
                    development_targets,
                    records,
                    development_history,
                    hidden_targets,
                    retro_memory,
                    development_memory["total_observations"],
                    mission,
                    prompt_context,
                    profile=development_profile(incumbent_rows, records, budget, last_comparison),
                    generation_mode=iteration_generation_mode,
                    near_misses=near_misses,
                )
                if generation_plan and generation_plan["operator"] == "crossover":
                    from problems.matrix_multiplication.crossover import build_crossover_prompt

                    parent_by_hash = {
                        parent["candidate_hash"]: parent
                        for parent in population["islands"][generation_plan["island"]]["parents"]
                    }
                    prompt = build_crossover_prompt(
                        prompt,
                        parent_sources[0],
                        parent_sources[1],
                        parent_by_hash[generation_plan["parent_hashes"][0]].get("idea") or "",
                        parent_by_hash[generation_plan["parent_hashes"][1]].get("idea") or "",
                    )
                if generation_plan:
                    prompt_dir = os.path.join(run_dir, "prompts")
                    os.makedirs(prompt_dir, exist_ok=True)
                    prompt_path = os.path.join(prompt_dir, f"iter{iteration:03d}.txt")
                    with open(prompt_path, "w", encoding="utf-8", newline="\n") as stream:
                        stream.write(prompt)
                    generation_plan.update(
                        prompt_path=_repo_relative(prompt_path, root),
                        prompt_hash=_sha256(prompt_path),
                    )
            if generation_plan:
                for name in names:
                    if name not in completed_names and not any(
                        item.get("iteration") == iteration and item.get("provider") == name
                        for item in pending_generations
                    ):
                        pending_generations.append(
                            {**generation_plan, "provider": name, "status": "planned", "_prompt_file": prompt_path}
                        )
                checkpoint_development()
            responses = []
            deferred_stop = None
            for name in names:
                if name in completed_names:
                    continue
                pending = next(
                    (
                        item
                        for item in pending_generations
                        if item.get("iteration") == iteration and item.get("provider") == name
                    ),
                    None,
                )
                if pending is not None and pending.get("_candidate_file"):
                    response = {
                        "code": open(pending["_candidate_file"], encoding="utf-8").read(),
                        "idea": pending.get("idea"),
                        "model": pending.get("actual_model"),
                        "family": pending.get("family"),
                        "provider": pending.get("actual_provider", name),
                        "error": None,
                        "_routing_attempts": pending.get("routing_attempts", []),
                    }
                    responses.append((name, response))
                    continue
                if pending is not None and pending.get("status") == "started":
                    responses.append(
                        (
                            name,
                            {
                                "error": "lost_response: prior physical generation call ended without durable output",
                                "error_kind": "lost_response_indeterminate",
                                "provider": name,
                                "_routing_attempts": pending.get("routing_attempts", []),
                            },
                        )
                    )
                    continue
                if pending is not None:
                    pending.update(status="started", started_at=_utc_now())
                    checkpoint_development()
                try:
                    response = _call_with_budget(
                        call_model_fn,
                        prompt,
                        name,
                        ledger,
                        call_budget,
                        "generation",
                        usage,
                        deadline,
                        model,
                        routing_policy=(f"{name}_only" if compatibility_callback else routing_policy),
                        routing_chain=effective_routing_chain,
                        disabled_families=disabled_families,
                        routing_journal=routing_journal,
                        routing_checkpoint=checkpoint_routing,
                        routing_scope=problem,
                        legacy_provider_callback=legacy_provider_callback,
                        allowance_remaining=lambda: invocation_limit - starting_scope_charge - usage["charged"],
                    )
                except _ResearchStop as exc:
                    deferred_stop = exc
                    break
                responses.append((name, response))
                if not response.get("error") and response.get("code"):
                    pending_dir = os.path.join(run_dir, "candidates", f"iter{iteration:03d}-{name}")
                    os.makedirs(pending_dir, exist_ok=True)
                    pending_path = os.path.join(pending_dir, "solver.py")
                    with open(pending_path, "w", encoding="utf-8", newline="\n") as stream:
                        stream.write(response["code"])
                    pending_record = pending if pending is not None else {"iteration": iteration, "provider": name}
                    pending_record.update(
                        {
                            "actual_provider": response.get("provider"),
                            "actual_model": response.get("model"),
                            "family": response.get("family"),
                            "idea": response.get("idea") or "",
                            "candidate_path": _repo_relative(pending_path, root),
                            "candidate_hash": _sha256(pending_path),
                            "routing_attempts": response.get("_routing_attempts", []),
                            "_candidate_file": pending_path,
                            "status": "generated",
                        }
                    )
                    if pending is None:
                        pending_generations.append(pending_record)
                    checkpoint_development()
            for name, response in responses:
                response_attempts = response.get("_routing_attempts", [])
                physical_attempts = [item for item in response_attempts if item.get("physical") is True]
                record = {
                    "problem": problem,
                    "iteration": iteration,
                    "provider": name,
                    "idea": response.get("idea") or "",
                    "model": response.get("model"),
                    "actual_model": response.get("model"),
                    "family": response.get("family") or model_spec(name)["family"],
                    "role": "generation",
                    "routing_attempts": response_attempts,
                    "cost_usd": round(
                        sum(float(item.get("charged_allowance") or 0.0) for item in physical_attempts), 8
                    ),
                    "elapsed_seconds": round(
                        sum(float(item.get("elapsed_seconds") or 0.0) for item in physical_attempts), 6
                    ),
                    "generation_error": response.get("error"),
                    "generation_error_kind": response.get("error_kind"),
                    "generation_diagnostic": response.get("diagnostic_path"),
                }
                if generation_plan is not None:
                    record.update(
                        operator=generation_plan["operator"],
                        island=generation_plan["island"],
                        parent_hashes=list(generation_plan["parent_hashes"]),
                        parent_paths=list(generation_plan["parent_paths"]),
                        prompt_path=generation_plan["prompt_path"],
                        prompt_hash=generation_plan["prompt_hash"],
                    )
                code = response.get("code")
                patch_error = None
                if iteration_generation_mode == "diff" and not response.get("error"):
                    body = code if patching.parse_blocks(code) else (response.get("text") or "")
                    code, patch_error = patching.apply_blocks(prompt_parent, body)
                if patch_error:
                    # The model answered but its edits do not fit the file. That is a failed proposal, not a
                    # provider failure, so it must not count toward the consecutive-failure stop.
                    record.update(
                        status="patch_failed",
                        median_gain=None,
                        valid=False,
                        novel=False,
                        promising=False,
                        negative_result=patch_error,
                        generation_mode="diff",
                    )
                    append_development_record(record)
                    candidate_records.append(record)
                    pending_generations[:] = [
                        item
                        for item in pending_generations
                        if not (item.get("iteration") == iteration and item.get("provider") == name)
                    ]
                    checkpoint_development()
                    continue
                if iteration_generation_mode == "diff":
                    record["generation_mode"] = "diff"
                if response.get("error") or not code:
                    consecutive_generation_failures += 1
                    record.update(
                        status="generation_failed",
                        median_gain=None,
                        valid=False,
                        novel=False,
                        promising=False,
                        negative_result=response.get("error") or "model returned no code",
                    )
                    append_development_record(record)
                    candidate_records.append(record)
                    pending_generations[:] = [
                        item
                        for item in pending_generations
                        if not (item.get("iteration") == iteration and item.get("provider") == name)
                    ]
                    checkpoint_development()
                    continue
                consecutive_generation_failures = 0
                analysis = analyze_candidate(code, () if compatibility_callback else known_fingerprints)
                record.update(
                    fingerprint=analysis["fingerprint"],
                    valid=False,
                    novel=bool(analysis["valid"] and not analysis["duplicate"]),
                    promising=False,
                )
                if not analysis["valid"] or analysis["duplicate"]:
                    record.update(
                        status="syntax_error" if not analysis["valid"] else "duplicate",
                        negative_result=analysis["syntax_error"] or "exact AST duplicate",
                        median_gain=None,
                    )
                    append_development_record(record)
                    candidate_records.append(record)
                    pending_generations[:] = [
                        item
                        for item in pending_generations
                        if not (item.get("iteration") == iteration and item.get("provider") == name)
                    ]
                    checkpoint_development()
                    continue
                known_fingerprints.add(analysis["fingerprint"])
                candidate_dir = os.path.join(run_dir, "candidates", f"iter{iteration:03d}-{name}")
                os.makedirs(candidate_dir, exist_ok=True)
                candidate_path = os.path.join(candidate_dir, "solver.py")
                with open(candidate_path, "w", encoding="utf-8", newline="\n") as stream:
                    stream.write(code)
                candidate_development_dir = os.path.join(candidate_dir, "development")
                stages = race_stages(development_matrix, screen_fraction)
                raced = None
                comparison = None
                candidate_rows = []
                evaluated_keys = set()
                race_log = []
                for stage_index, stage in enumerate(stages):
                    ensure_incumbent_rows(stage["cells"])
                    stage_rows = evaluation.score_rows(
                        plugin,
                        records,
                        loop.evaluate_matrix(
                            candidate_path,
                            stage["cells"],
                            budget,
                            candidate_development_dir,
                            workers,
                            solver_runner,
                            deadline,
                        ),
                    )
                    candidate_rows.extend(stage_rows)
                    evaluated_keys.update((cell["target"], cell["seed"]) for cell in stage["cells"])
                    final_stage = stage_index == len(stages) - 1
                    comparison = evaluation.compare_paired(
                        [row for row in incumbent_rows if (row["target"], row["seed"]) in evaluated_keys],
                        candidate_rows,
                        min_effect,
                        min_seeds=development_seeds if final_stage else 1,
                        policy=comparison_policy,
                    )
                    last_comparison = comparison
                    race_log.append(
                        {
                            "stage": stage["kind"],
                            "seed": stage["seed"],
                            "cells": len(evaluated_keys),
                            "of_cells": len(development_matrix),
                            "median_gain": comparison["median_gain"],
                        }
                    )
                    if final_stage:
                        break
                    stage_keys = {(cell["target"], cell["seed"]) for cell in stage["cells"]}
                    stage_comparison = (
                        evaluation.compare_paired(
                            [row for row in incumbent_rows if (row["target"], row["seed"]) in stage_keys],
                            stage_rows,
                            min_effect,
                            min_seeds=1,
                            policy="median",
                        )
                        if stage["kind"] == "replication"
                        else None
                    )
                    raced = race_verdict(
                        comparison,
                        stage_rows,
                        screening=stage["kind"] == "screen",
                        stage_comparison=stage_comparison,
                    )
                    if raced:
                        race_log[-1]["outcome"] = raced[0]
                        break
                record["race"] = race_log
                if stages and stages[0]["kind"] == "screen":
                    record["screen"] = {
                        "fraction": float(screen_fraction),
                        "targets": sorted({cell["target"] for cell in stages[0]["cells"]}),
                        "cells": len(stages[0]["cells"]),
                        "of_cells": len(development_matrix),
                        "median_gain": race_log[0]["median_gain"],
                        "outcome": race_log[0].get("outcome", "continued"),
                    }
                if raced is not None:
                    status, reason = raced
                    record.update(
                        status=status,
                        candidate_path=_repo_relative(candidate_path, root),
                        _candidate_file=candidate_path,
                        candidate_hash=_sha256(candidate_path),
                        # The race stopped short of the full matrix, so this candidate has no full-matrix
                        # gain. Reporting a partial median here would let it be compared with full-matrix
                        # gains and be picked as a night's best result.
                        median_gain=None,
                        comparison=comparison,
                        negative_result=reason,
                        valid=status != "evaluation_failed",
                        development_verified=False,
                        promising=False,
                    )
                    review_failure(record, candidate_rows, code, prompt_parent)
                    append_development_record(record)
                    candidate_records.append(record)
                    pending_generations[:] = [
                        item
                        for item in pending_generations
                        if not (item.get("iteration") == iteration and item.get("provider") == name)
                    ]
                    checkpoint_development()
                    continue
                record.update(
                    status="promising" if comparison["passes"] else "rejected",
                    candidate_path=_repo_relative(candidate_path, root),
                    _candidate_file=candidate_path,
                    candidate_hash=_sha256(candidate_path),
                    median_gain=comparison["median_gain"],
                    comparison=comparison,
                    valid=comparison["candidate_failures"] == 0,
                    development_verified=comparison["candidate_failures"] == 0,
                    promising=bool(comparison["passes"]),
                )
                if "selection_gain" in comparison:
                    record["selection_gain"] = comparison["selection_gain"]
                if comparison["candidate_failures"]:
                    failed_target = next(pair["target"] for pair in comparison["pairs"] if pair["candidate_failed"])
                    detail = _stage_error(candidate_rows, failed_target)
                    reason = (
                        f"{comparison['candidate_failures']} development evaluation failures, first on {failed_target}"
                    )
                    record.update(
                        status="evaluation_failed",
                        negative_result=f"{reason}: {detail}" if detail else reason,
                    )
                if not comparison["passes"]:
                    review_failure(record, candidate_rows, code, prompt_parent)
                candidate_records.append(record)
                pending_generations[:] = [
                    item
                    for item in pending_generations
                    if not (item.get("iteration") == iteration and item.get("provider") == name)
                ]
                checkpoint_development()
                if comparison["passes"]:
                    _check_research_control(root, deadline, paused_fn)
                    if (
                        starting_scope_charge + usage["charged"] + call_budget <= invocation_limit + 1e-9
                        and ledger.remaining + 1e-9 >= call_budget
                    ):
                        critic = "astra" if record["family"] == "anthropic" else "fable"
                        # The reviewer is told, from outside its own judgment,
                        # which questions this problem's spec does not settle.
                        # Without those tags it reviews an artifact that does not
                        # contain the answer and reports a confident pass anyway;
                        # asking it to notice its own uncertainty does not help,
                        # because the blind spot is precisely what it cannot feel.
                        critique_edges = verification_contract.edges_for(plugin)
                        critique_prompt = verification_contract.critique_prompt(code, critique_edges)
                        try:
                            critique = _call_with_budget(
                                call_model_fn,
                                critique_prompt,
                                critic,
                                ledger,
                                call_budget,
                                "critique",
                                usage,
                                deadline,
                                None,
                                routing_policy=(f"{critic}_only" if compatibility_callback else routing_policy),
                                routing_chain=effective_routing_chain,
                                disabled_families=disabled_families,
                                routing_journal=routing_journal,
                                routing_checkpoint=checkpoint_routing,
                                routing_scope=problem,
                                legacy_provider_callback=legacy_provider_callback,
                                allowance_remaining=lambda: invocation_limit - starting_scope_charge - usage["charged"],
                            )
                        except _ResearchStop as exc:
                            record["critique"] = {"provider": critic, "error": str(exc), "independent": None}
                            record["status"] = "promising_unreviewed"
                            append_development_record(record)
                            checkpoint_routing()
                            raise
                        critique_text = critique.get("text") or critique.get("idea") or ""
                        disposition = verification_contract.parse_disposition(critique_text)
                        record["critique"] = {
                            "provider": critic,
                            "model": critique.get("model"),
                            "family": critique.get("family"),
                            "text": critique_text,
                            "error": critique.get("error"),
                            "routing_attempts": critique.get("_routing_attempts", []),
                            "disposition": disposition,
                            "tagged_edges": len(critique_edges),
                        }
                        if critique.get("family") == record["family"]:
                            record["critique"]["independent"] = False
                        else:
                            record["critique"]["independent"] = True
                        if critique.get("error"):
                            record["status"] = "promising_unreviewed"
                        else:
                            # A flagged defect or an edge the spec cannot settle
                            # both mean nobody has confirmed this candidate, so
                            # it must not become the champion. A verdict we could
                            # not read costs the run its trial eligibility
                            # (below) but does not demote the candidate — that is
                            # a formatting miss, and stalling an unattended night
                            # over one trades a small failure for a larger one.
                            record["status"] = verification_contract.status_for(
                                disposition, record.get("status", "promising")
                            )
                    else:
                        record["critique"] = {"provider": _opposite_provider(name), "error": "budget_exhausted"}
                        record["status"] = "promising_unreviewed"
                append_development_record(record)
                checkpoint_development()
            if deferred_stop is not None:
                raise deferred_stop
            if evolution_enabled:
                for record in candidate_records:
                    if record.get("iteration") == iteration:
                        island_evolution.admit(population, generation_plan["island"], record)
                checkpoint_development()
            state.update(
                iterations=local_iteration + 1,
                usage=usage,
                development_candidates=[
                    {key: value for key, value in record.items() if key != "_candidate_file"}
                    for record in candidate_records
                ],
                updated_at=_utc_now(),
            )
            atomic_json(run_path, state)
            if max_generation_failures and consecutive_generation_failures >= max_generation_failures:
                # Stop burning subscription quota on a provider that keeps failing
                # (2026-09-05: three "exited with status 1" calls in a row before the crash).
                generation_stop = {
                    "reason": "generation_failures",
                    "consecutive_failures": consecutive_generation_failures,
                    "limit": max_generation_failures,
                }
                break

        eligible = [record for record in candidate_records if record.get("status") == "promising"]
        best = max(eligible, key=_selection_gain, default=None)
        development_evidence = development_snapshot()
        development_evidence["best_median_gain"] = best["median_gain"] if best else None
        if comparison_policy != "median":
            development_evidence["best_selection_gain"] = _selection_gain(best) if best else None
        evidence["development"] = development_evidence
        if generation_stop:
            evidence["generation_stop"] = generation_stop
        if best is not None and confirmation_targets:
            _check_research_control(root, deadline, paused_fn)
            confirmation_matrix = evaluation.build_matrix(confirmation_targets, seed_count, base_seed=100_000)
            confirmation_incumbent = loop.evaluate_matrix(
                incumbent_snapshot,
                confirmation_matrix,
                budget,
                os.path.join(run_dir, "confirmation", "incumbent"),
                workers,
                solver_runner,
                deadline,
            )
            confirmation_candidate = loop.evaluate_matrix(
                best["_candidate_file"],
                confirmation_matrix,
                budget,
                os.path.join(run_dir, "confirmation", "candidate"),
                workers,
                solver_runner,
                deadline,
            )
            confirmation_incumbent = evaluation.score_rows(plugin, records, confirmation_incumbent)
            confirmation_candidate = evaluation.score_rows(plugin, records, confirmation_candidate)
            confirmation = evaluation.compare_paired(
                confirmation_incumbent,
                confirmation_candidate,
                min_effect,
                policy=comparison_policy,
            )
            confirmation.update(
                classification=manifest["classification"],
                targets=confirmation_targets,
                matrix=confirmation_matrix,
            )
            evidence["confirmation"] = confirmation
            evidence["confirmed"] = confirmation["passes"]
            evidence["candidate_path"] = best["candidate_path"]
            evidence["candidate_hash"] = best["candidate_hash"]
            artifacts = {}
            artifact_targets = {}
            for row in confirmation_candidate:
                if row.get("failed") or not row.get("output_path"):
                    continue
                relative = _repo_relative(row["output_path"], root)
                artifacts[relative] = _sha256(row["output_path"])
                artifact_targets[relative] = row["target"]
            evidence["artifacts"] = artifacts
            evidence["artifact_targets"] = artifact_targets

            baseline_passes = True
            if problem in free_tools.MATCHED:
                baseline_solver = os.path.join(root, "problems", problem, "baseline_solver.py")
                if not os.path.exists(baseline_solver):
                    baseline_passes = False
                    evidence["baseline"] = {"required": True, "error": "baseline_solver.py is unavailable"}
                else:
                    baseline_rows = loop.evaluate_matrix(
                        baseline_solver,
                        confirmation_matrix,
                        budget,
                        os.path.join(run_dir, "confirmation", "fresh-baseline"),
                        workers,
                        solver_runner,
                        deadline,
                    )
                    baseline_rows = evaluation.score_rows(plugin, records, baseline_rows)
                    baseline_comparison = evaluation.compare_paired(baseline_rows, confirmation_candidate, min_effect)
                    baseline_passes = baseline_comparison["passes"]
                    evidence["baseline"] = {
                        "required": True,
                        "solver_path": _repo_relative(baseline_solver, root),
                        "solver_hash": _sha256(baseline_solver),
                        "rows": _evidence_rows(baseline_rows, root),
                        "comparison": baseline_comparison,
                    }

            if problem == "cvrp":
                # Record eligibility is independent of comparative performance.
                baseline_passes = True
                evidence["baseline"]["required"] = False
            release_checks = []
            validate_release = getattr(plugin, "validate_publication", None) or getattr(
                plugin, "validate_release", None
            )
            if (
                confirmation["passes"]
                and baseline_passes
                and callable(validate_release)
                and len(artifacts) == len(confirmation_matrix)
            ):
                for row in confirmation_candidate:
                    _check_research_control(root, deadline, paused_fn)
                    check = validate_release(row["output_path"], row["target"], record=records.get(row["target"]))
                    release_checks.append({"target": row["target"], "seed": row["seed"], **check})
            evidence["release_checks"] = release_checks
            release_scopes = sorted(
                {
                    check.get("metrics", {}).get("claim_scope")
                    for check in release_checks
                    if check.get("metrics", {}).get("claim_scope")
                }
            )
            evidence["release_scopes"] = release_scopes
            evidence["publishable"] = bool(
                confirmation["passes"]
                and baseline_passes
                and release_checks
                and all(check.get("ok") is True and check.get("supported") is True for check in release_checks)
            )
            if evidence["publishable"]:
                evidence["publishable_reason"] = "Paired confirmation and every plugin release validation passed."
                evidence["claim_type"] = (
                    "same_machine_benchmark_only"
                    if problem == "miplib_heur" or "same_machine_benchmark_only" in release_scopes
                    else "benchmark_record"
                )
            elif confirmation["passes"]:
                evidence["publishable_reason"] = (
                    "Candidate passed incumbent confirmation, but the same-worker baseline or plugin release validation did not pass."
                )
            else:
                evidence["publishable_reason"] = "Candidate did not pass paired replicated confirmation."
            if evidence["confirmed"]:
                promotion_candidate = best["_candidate_file"]
        elif best is not None:
            evidence["candidate_path"] = best["candidate_path"]
            evidence["candidate_hash"] = best["candidate_hash"]
            evidence["publishable_reason"] = "No separate confirmation targets are available."

        if not candidate_records and generation_stop:
            evidence["status"] = "budget_exhausted" if generation_stop["reason"] == "budget_exhausted" else "timeout"
        else:
            evidence["status"] = (
                "partial"
                if candidate_records
                and all(record.get("status") == "generation_failed" for record in candidate_records)
                else "completed"
            )
    except BudgetExceeded as exc:
        evidence["status"] = "budget_exhausted"
        evidence["error"] = str(exc)
    except _ResearchStop as exc:
        evidence["status"] = exc.status
        evidence["error"] = str(exc)
    except KeyboardInterrupt:
        evidence["status"] = "interrupted"
        evidence["error"] = "KeyboardInterrupt"
    except Exception as exc:
        evidence["status"] = "error"
        evidence["error"] = f"{type(exc).__name__}: {exc}"[:800]

    if incumbent_rows:
        development_evidence = development_snapshot()
        development_evidence["best_median_gain"] = max(
            (record["median_gain"] for record in candidate_records if record.get("status") == "promising"),
            default=None,
        )
        if comparison_policy != "median":
            development_evidence["best_selection_gain"] = max(
                (_selection_gain(record) for record in candidate_records if record.get("status") == "promising"),
                default=None,
            )
        evidence["development"] = development_evidence
    free_tools.attach(evidence, records)
    if generation_stop and "generation_stop" not in evidence:
        evidence["generation_stop"] = generation_stop

    checkpoint_routing()
    routing_record = evidence["routing"]
    extra_reasons = []
    if any((record.get("critique") or {}).get("independent") is False for record in candidate_records):
        extra_reasons.append("critique_not_independent")
    # A critique that did not come back a clean pass is a reason on its own. A
    # cross-family reviewer reading the same artifact is independent in model but
    # not in information; the verdict is what says whether it could actually
    # judge the change, and "the spec does not settle this" is a real answer.
    for record in candidate_records:
        critique = record.get("critique") or {}
        if not critique or critique.get("error"):
            continue
        reason = verification_contract.ineligibility_reason(critique.get("disposition"))
        if reason:
            extra_reasons.append(reason)
    if provider == "paired" or routing_policy == "paired":
        if not _paired_iterations_complete(candidate_records):
            extra_reasons.append("paired_iteration_not_independent")
    if extra_reasons:
        routing_record["ineligibility_reasons"] = list(
            dict.fromkeys(routing_record["ineligibility_reasons"] + extra_reasons)
        )
        routing_record["formal_trial_eligible"] = False
        routing_record["degraded"] = True

    finished = _utc_now()
    ending_ledger = ledger.snapshot()
    usage.update(
        charged=round(max(usage["charged"], ending_ledger["spent"] - starting_ledger["spent"]), 8),
        shared_ledger_spent=ending_ledger["spent"],
        shared_ledger_remaining=ending_ledger["remaining"],
        iterations=state.get("iterations", 0),
        solver_evaluations=loop.solver_evaluations,
        solver_seconds=round(loop.solver_seconds, 3),
    )
    evidence["solver_evaluations"] = loop.solver_evaluations
    # An --eval-only slot re-verifies the incumbent and makes no model call; label it so the ledger and the
    # morning brief do not read its zero generations as a slot that did nothing (2026-09-14..18: pglib_opf).
    evidence["kind"] = "validation" if iters == 0 else "research"
    evidence["solver_seconds"] = round(loop.solver_seconds, 3)
    evidence.update(usage=usage, finished_at=finished)
    state.update(status=evidence["status"], usage=usage, updated_at=finished, finished_at=finished)
    atomic_json(run_path, state)
    atomic_json(evidence_path, evidence)
    if evidence["status"] == "completed" and evidence["confirmed"] and promotion_candidate:
        if _sha256(promotion_candidate) != evidence["candidate_hash"]:
            evidence.update(
                status="error",
                confirmed=False,
                publishable=False,
                error="confirmed candidate changed before promotion",
            )
            state.update(status="error", updated_at=_utc_now())
            atomic_json(run_path, state)
            atomic_json(evidence_path, evidence)
            return evidence
        evidence_hash = _sha256(evidence_path)
        provenance = {
            "version": 1,
            "problem": problem,
            "candidate_hash": evidence["candidate_hash"],
            "evidence_path": _repo_relative(evidence_path, root),
            "evidence_hash": evidence_hash,
            "confirmed_at": finished,
            "claim_type": evidence["claim_type"],
            "publishable": evidence["publishable"],
        }
        with FileLock(os.path.join(loop.best, ".promotion.lock")):
            _atomic_copy(promotion_candidate, loop.champ)
            atomic_json(os.path.join(loop.best, "confirmation.json"), provenance)
    if evidence["confirmed"] and (evidence["publishable"] or evidence.get("external", {}).get("status") == "matched"):
        from delivery import assemble

        try:
            assemble(root, evidence_path)
        except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
            # Keep the hashed promotion evidence immutable. Report packaging failures separately.
            atomic_json(os.path.join(run_dir, "delivery-error.json"), {"error": type(exc).__name__})
    return evidence


def check_plateau(history, window, threshold):
    """Return True if the last `window` iterations show no meaningful relative progress.

    Three independent signals (any one triggers). No-code entries (including CLI timeouts) are
    excluded from the window entirely, so a model timeout does not count as a non-improving
    iteration. A window of 0 disables the plateau stop.
    1. All remaining entries in the window are rejected (nothing worked).
    2. No champion in the window (model is spinning).
    3. Relative improvement across the window < threshold: improvement is measured against
       max(abs(best_before), abs(best_in_window), 1e-12), since totals sit on very different
       absolute scales per problem.
    """
    if window == 0:
        return False
    recent = [h for h in history if h["status"] not in ("seed", "no-code")]
    if len(recent) < window:
        return False
    tail = recent[-window:]
    # Signal 1: all rejected
    if all(h["status"] == "rejected" for h in tail):
        return True
    # Signal 2: no champions at all
    champ_totals = [h["total"] for h in tail if h["status"] == "champion"]
    if not champ_totals:
        return True
    # Signal 3: improvement too small (relative)
    cutoff = tail[0]["iter"]
    best_before = max(
        (h["total"] for h in history if h["status"] in ("champion", "seed") and h["iter"] < cutoff),
        default=0.0,
    )
    best_in_window = max(champ_totals)
    improvement = best_in_window - best_before
    if improvement / max(abs(best_before), abs(best_in_window), 1e-12) < threshold:
        return True
    return False


def main():
    """Legacy in-process entry point retained for existing callers and tests."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--problem", default="circle_packing")
    ap.add_argument("--targets", help="comma-separated; default = the problem's target list")
    ap.add_argument("--time", type=float, help="seconds per target per solver run")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--iters", type=int, default=40)
    ap.add_argument("--budget", type=float, default=30.0, help="max model spend in USD")
    ap.add_argument("--model", default="claude-opus-5")
    ap.add_argument(
        "--plateau-window",
        type=int,
        default=6,
        help="consecutive non-improving iters before plateau stop (no-code entries excluded); 0 disables",
    )
    ap.add_argument(
        "--plateau-threshold",
        type=float,
        default=0.01,
        help="min relative total improvement across window to count as progress",
    )
    ap.add_argument(
        "--wall-minutes",
        type=float,
        help="stop before starting an iteration that cannot finish by this wall-clock limit",
    )
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument("--refresh-records", action="store_true")
    ap.add_argument(
        "--no-publish",
        action="store_true",
        help="never fire publish.py (no git commit/push, no maintainer email); for isolated experiments",
    )
    a = ap.parse_args()
    deadline = time.time() + 60 * a.wall_minutes if a.wall_minutes else None
    L = Loop(a.problem)
    P = L.P
    targets = a.targets.split(",") if a.targets else list(P.TARGETS)
    budget = a.time or P.DEFAULTS["time"]
    workers = a.workers or P.DEFAULTS["workers"]
    rec = P.records_fetch() if a.refresh_records else P.records_load()
    history = [json.loads(l) for l in open(L.log_path)] if os.path.exists(L.log_path) else []
    cost_total = sum(h["cost"] for h in history)
    champ_total = max([h["total"] for h in history if h["status"] in ("champion", "seed")], default=None)
    it = (history[-1]["iter"] + 1) if history else 0

    def log(entry):
        history.append(entry)
        open(L.log_path, "a").write(json.dumps(entry) + "\n")
        L.write_status(targets, rec, history, cost_total, champ_total if champ_total is not None else 0.0)

    if a.eval_only or not history:
        res = L.evaluate(L.champ, targets, budget, 1000 * it, os.path.join(L.runs, f"iter{it:03d}"), workers)
        total = L.total(res, rec)
        improved, wins = L.update_bests(res, it, rec)
        champ_total = total if champ_total is None else max(champ_total, total)
        log(
            {
                "iter": it,
                "total": total,
                "status": "seed",
                "cost": 0.0,
                "idea": "seed solver",
                "errors": "; ".join(f"{r['target']}: {r['error']}" for r in res if "error" in r),
                "wins": wins,
                "improved": improved,
            }
        )
        print(f"[iter {it}] seed total={total:.4f} wins={wins} improved={improved}")
        if not a.no_publish and set(wins) & set(improved):
            L.publish()
        it += 1
        if a.eval_only:
            return

    last_results = None
    while it < a.iters and cost_total < a.budget:
        if deadline is not None and time.time() + budget + 360 > deadline:
            print(
                f"[wall] {a.wall_minutes:.0f} min limit reached; champion total={champ_total:.4f} spend=${cost_total:.2f}"
            )
            break
        prompt = L.build_prompt(targets, rec, last_results, history)
        code, cost, idea = L.call_model(prompt, a.model)
        cost_total += cost
        if not code:
            log(
                {
                    "iter": it,
                    "total": P.FAIL_SCORE * len(targets),
                    "status": "no-code",
                    "cost": cost,
                    "idea": idea,
                    "errors": "",
                }
            )
            print(f"[iter {it}] model returned no code ({idea})")
            it += 1
            continue
        wd = os.path.join(L.runs, f"iter{it:03d}")
        os.makedirs(wd, exist_ok=True)
        cand = os.path.join(wd, "solver.py")
        open(cand, "w", encoding="utf-8").write(code)
        res = L.evaluate(cand, targets, budget, 1000 * it, wd, workers)
        total = L.total(res, rec)
        improved, wins = L.update_bests(res, it, rec)
        errors = "; ".join(f"{r['target']}: {r['error']}" for r in res if "error" in r)
        if total > champ_total:
            champ_total = total
            status = "champion"
            open(L.champ, "w", encoding="utf-8").write(code)
        else:
            status = "rejected"
        last_results = res
        log(
            {
                "iter": it,
                "total": total,
                "status": status,
                "cost": cost,
                "idea": idea,
                "errors": errors[:800],
                "wins": wins,
                "improved": improved,
            }
        )
        print(
            f"[iter {it}] {status} total={total:.4f} champ={champ_total:.4f} cost=${cost_total:.2f} wins={wins} improved={improved} | {idea}"
        )
        if not a.no_publish and set(wins) & set(improved):
            L.publish()
        it += 1
        if check_plateau(history, a.plateau_window, a.plateau_threshold):
            print(
                f"[plateau] no meaningful improvement in last {a.plateau_window} iterations "
                f"(threshold={a.plateau_threshold}). Stopping early to save budget. "
                f"champion total={champ_total:.4f} spend=${cost_total:.2f}"
            )
            break
    else:
        print(f"done. champion total={champ_total:.4f} spend=${cost_total:.2f}")
    if not a.no_publish and not hasattr(P, "publication_check"):
        L.publish()


def cli_main(argv=None):
    """Canonical command-line research path: isolated, evidenced and local-only."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--problem", default="circle_packing")
    parser.add_argument("--provider", choices=("fable", "astra", "paired"))
    parser.add_argument("--model", help="legacy explicit model; implies its matching single provider")
    parser.add_argument("--run-id")
    parser.add_argument("--ledger")
    parser.add_argument("--routing", choices=sorted(VALID_ROUTING_POLICIES), default="scheduled")
    parser.add_argument("--model-chain", nargs="+", choices=sorted(MODEL_REGISTRY), default=list(DEFAULT_CHAIN))
    parser.add_argument("--disable-family", action="append", choices=("anthropic", "openai"), default=[])
    parser.add_argument("--routing-journal")
    parser.add_argument("--mission", help="validated mission record under the repository research state")
    parser.add_argument("--routing-override", action="store_true")
    parser.add_argument("--deadline-epoch", type=float)
    parser.add_argument("--call-budget", type=float, default=2.0)
    parser.add_argument("--seed-count", type=int, default=3, help="confirmation seeds per target")
    parser.add_argument(
        "--postmortem-limit",
        type=int,
        default=DEFAULT_POSTMORTEM_LIMIT,
        help="losing candidates reviewed per run for a mechanism-level negative result (0 disables)",
    )
    parser.add_argument(
        "--postmortem-budget",
        type=float,
        default=DEFAULT_POSTMORTEM_BUDGET,
        help="allowance for one post-mortem review call",
    )
    parser.add_argument(
        "--development-seeds",
        type=int,
        default=DEFAULT_DEVELOPMENT_SEEDS,
        help="replication seeds a candidate must survive before it can be called promising",
    )
    parser.add_argument("--min-effect", type=float, default=1e-4)
    parser.add_argument("--evidence-root")
    parser.add_argument("--iters", type=int, default=40)
    parser.add_argument("--budget", type=float, default=30.0, help="per-invocation model allowance")
    parser.add_argument("--time", type=float, help="seconds per target per solver run")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--wall-minutes", type=float)
    parser.add_argument("--targets", help="comma-separated development targets for a bounded smoke run")
    parser.add_argument("--eval-only", action="store_true")
    parser.add_argument("--refresh-records", action="store_true")
    parser.add_argument(
        "--max-generation-failures",
        type=int,
        default=2,
        help="stop generating after this many consecutive provider failures; 0 disables",
    )
    parser.add_argument(
        "--generation-mode",
        choices=("full", "diff"),
        default="full",
        help="full rewrites the whole solver file each iteration; diff asks for SEARCH/REPLACE edit blocks",
    )
    parser.add_argument(
        "--screen-fraction",
        type=float,
        default=DEFAULT_SCREEN_FRACTION,
        help="evaluate this leading fraction of development targets first and drop a candidate that loses on"
        " every one of them or fails any of them; 0 disables the screen",
    )
    parser.add_argument(
        "--no-publish",
        action="store_true",
        help="compatibility flag; research runs always stop at local evidence",
    )
    args = parser.parse_args(argv)
    provider = args.provider
    if args.model:
        try:
            spec = model_spec(alias_for_model(args.model))
        except ValueError as exc:
            parser.error(str(exc))
        inferred = spec["transport"]
        if provider is not None and provider != inferred:
            parser.error("--model conflicts with --provider")
        provider = inferred
    provider = provider or "paired"
    deadline = time.time() + args.wall_minutes * 60 if args.wall_minutes else None
    if args.deadline_epoch is not None:
        deadline = min(deadline, args.deadline_epoch) if deadline is not None else args.deadline_epoch
    evidence = run_research(
        args.problem,
        provider=provider,
        model=args.model,
        run_id=args.run_id,
        ledger_path=args.ledger,
        call_budget=args.call_budget,
        seed_count=args.seed_count,
        development_seeds=args.development_seeds,
        postmortem_limit=args.postmortem_limit,
        postmortem_budget=args.postmortem_budget,
        min_effect=args.min_effect,
        evidence_root=args.evidence_root,
        iters=0 if args.eval_only else args.iters,
        invocation_budget=args.budget,
        time_budget=args.time,
        workers=args.workers,
        deadline=deadline,
        targets=args.targets.split(",") if args.targets else None,
        refresh_records=args.refresh_records,
        max_generation_failures=args.max_generation_failures,
        screen_fraction=args.screen_fraction,
        generation_mode=args.generation_mode,
        routing_policy=args.routing,
        routing_chain=args.model_chain,
        disabled_families=args.disable_family,
        routing_journal_path=args.routing_journal,
        routing_override=args.routing_override,
        mission_path=args.mission,
    )
    print(json.dumps({key: evidence.get(key) for key in ("run_id", "problem", "status", "confirmed", "publishable")}))
    return 0 if evidence["status"] in ("completed", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(cli_main())
