"""Run application tests and each legacy plugin suite in a fresh interpreter."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="omit legacy benchmark downloads and Docker probes")
    args = parser.parse_args()
    suites = [
        ["tests", "test_loop.py"],
        ["problems/cvrp/test_cvrp.py"],
        ["problems/miplib_open/test_miplib_open.py"],
    ]
    for number, paths in enumerate(suites, 1):
        print(f"Verification suite {number}/{len(suites)}: {', '.join(paths)}", flush=True)
        options = ["-rs"] if args.offline else []
        if args.offline and number > 1:
            options += ["--deselect", f"{paths[0]}::test_verifier_ground_truth"]
        result = subprocess.run(
            [sys.executable, "-m", "pytest", *paths, "-q", "-p", "no:xonsh", *options],
            cwd=ROOT,
            env={**os.environ, "RUN_DOCKER_TESTS": "0"} if args.offline else None,
            timeout=300,
        )
        if result.returncode:
            return result.returncode
    sources = [path.name for path in ROOT.glob("*.py") if path.name != ".vulture_whitelist.py"]
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", *sources, "tests", "problems", "scripts"],
        cwd=ROOT,
        timeout=120,
    )
    if result.returncode:
        return result.returncode
    modules = list(ROOT.glob("*.py")) + list((ROOT / "problems").rglob("*.py")) + list((ROOT / "scripts").glob("*.py"))
    for path in modules:
        compile(path.read_bytes(), str(path.relative_to(ROOT)), "exec")
    print(f"Verified {len(suites)} test suites; lint passed; compiled {len(modules)} Python files", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
