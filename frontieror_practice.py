"""Run Discovery Loop on one synthetic FrontierOR-shaped problem, without model calls."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from loop import run_research
from problems.frontieror_practice import problem

HERE = Path(__file__).resolve().parent / "problems" / problem.NAME


def practice():
    """Exercise the normal research loop using only two checked-in programs."""
    baseline = (HERE / "seed_solver.py").read_text(encoding="utf-8").encode("utf-8")
    candidate = (HERE / "replay_solver.py").read_text(encoding="utf-8").encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="discovery-frontieror-") as tmp:
        root = Path(tmp)
        seed = root / "problems" / problem.NAME / "seed_solver.py"
        seed.parent.mkdir(parents=True)
        seed.write_bytes(baseline)
        data = root / "instance.json"
        data.write_text(json.dumps(problem.instance()), encoding="utf-8")
        runs = {baseline: [], candidate: []}

        def replay(_prompt, **kwargs):
            if kwargs["purpose"] == "critique":
                # A deterministic test double is not an independent model assessment.
                return {"text": "Fixture replay only.\nVERDICT: PASS", "cost": 0.0}
            if kwargs["purpose"] != "generation":
                raise RuntimeError("Unexpected provider operation in offline practice")
            return {
                "code": candidate.decode(),
                "idea": "Enumerate feasible routes on the small synthetic fixture.",
                "provider": kwargs["provider"],
                "model": "local-replay-fixture",
                "cost": 0.0,
            }

        def run(_problem, solver, target, budget, _seed, out, **_kwargs):
            source = Path(solver).read_text(encoding="utf-8").encode("utf-8")
            if source not in runs or target not in problem.TARGETS:
                raise ValueError("Practice runner only executes its bundled synthetic fixtures")
            env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
            env["PYTHONIOENCODING"] = "utf-8"
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    solver,
                    "--problem",
                    "fischetti1998",
                    "--instance",
                    str(data),
                    "--time-limit",
                    str(budget),
                    "--output",
                    out,
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
                cwd=root,
                timeout=5,
            )
            if result.returncode == 0:
                prize, payload = problem.evaluate(out, target)
                runs[source].append({"prize": prize, "travel": problem.verify(payload)[1]})
            return result

        evidence = run_research(
            problem.NAME,
            provider="astra",
            root=root,
            problem_module=problem,
            iters=1,
            development_seeds=3,
            seed_count=3,
            postmortem_limit=0,
            call_model_fn=replay,
            solver_runner=run,
        )
        if evidence["status"] != "completed" or not runs[baseline] or not runs[candidate]:
            raise RuntimeError("Practice replay failed: " + str(evidence.get("error") or evidence["status"]))
        old, new = runs[baseline][0], runs[candidate][0]
        if not evidence["confirmed"] or evidence["publishable"]:
            raise RuntimeError("Synthetic confirmation or release guard failed")
        if new["prize"] <= old["prize"] or evidence["usage"]["charged"] != 0:
            raise RuntimeError("Expected a reproducible improvement without a model charge")
        return {
            "scope": "synthetic local replay only",
            "problem": "fischetti1998_schema_preview",
            "baseline": {**old, "sha256": hashlib.sha256(baseline).hexdigest()},
            "candidate": {**new, "sha256": hashlib.sha256(candidate).hexdigest()},
            "solver_evaluations": evidence["solver_evaluations"],
            "solver_seconds": evidence["solver_seconds"],
            "candidate_statuses": [c.get("status") for c in (evidence.get("development") or {}).get("candidates", [])],
            "live_model_calls": 0,
            "critique": "scripted fixture response, not an independent assessment",
            "release_eligible": evidence["publishable"],
            "confirmation_scope": evidence["confirmation"]["classification"],
            "official_checker_run": False,
            "contest_ready": False,
        }


def main():
    import argparse
    import contextlib

    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    with contextlib.redirect_stdout(sys.stderr):
        result = practice()
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
