"""Build the strong image from pinned local upstream Git objects."""

import argparse
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
SOURCES = ROOT / "tmp" / "strong-src"
SDU = "7a3ed16d20dc1d07fa52dd70e3dd0d20dc662bba"
LAJCI = "efba9d0e05f5725ed4f894f329de377ed48fc15e"
LAJCI_SOLVER = "46e483c751bdad9ffd5fdb9e8b3797bb5fdf107e"


def run(*args):
    subprocess.run(args, check=True)


def archive(repo, revision, paths, destination, tar_path):
    destination.mkdir(parents=True, exist_ok=True)
    run(
        "git",
        "-c",
        "core.autocrlf=false",
        "-c",
        "core.eol=lf",
        "-C",
        str(repo),
        "archive",
        "--format=tar",
        f"--output={tar_path}",
        revision,
        *paths,
    )
    with tarfile.open(tar_path) as source:
        source.extractall(destination, filter="data")
    tar_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="store_true", help="also build the local strong candidate")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ihtc-strong-") as temp:
        temp = Path(temp)
        context = temp / "context"
        sdu = context / "sdu"
        lajci = context / "lajci"
        archive(SOURCES / "sdu", SDU, ["src", "Makefile", "LICENSE", "CITATION.cff"], sdu, temp / "sdu.tar")
        archive(
            SOURCES / "lajci",
            LAJCI,
            ["workspace_template/include/json.hpp", "LICENSE", "README.md", "sessions/g10/solver.bundle"],
            lajci,
            temp / "lajci.tar",
        )
        bundle = lajci / "sessions" / "g10" / "solver.bundle"
        bare = temp / "solver.git"
        run("git", "init", "--bare", str(bare))
        run("git", "-C", str(bare), "fetch", str(bundle), LAJCI_SOLVER)
        archive(bare, LAJCI_SOLVER, ["main.cpp"], lajci, temp / "solver.tar")
        shutil.rmtree(lajci / "sessions")
        license_text = (lajci / "LICENSE").read_text(encoding="utf-8")
        assert "Copyright (c) 2026 Uran Lajçi and Kadri Sylejmani" in license_text
        license_text = license_text.replace(
            "Copyright (c) 2026 Uran Lajçi and Kadri Sylejmani", "Copyright (c) 2013-2023 Niels Lohmann"
        )
        (lajci / "JSON-LICENSE").write_text(license_text, encoding="utf-8")
        shutil.copy2(HERE / "Dockerfile", context / "Dockerfile")
        candidate = context / "candidate"
        candidate.mkdir()
        (candidate / ".keep").touch()
        if args.candidate:
            for name in ("search.cpp", "warm_start.h", "recount.h"):
                shutil.copy2(HERE / name, candidate / name)
        patch = (HERE / "sdu-single-core.patch").read_bytes().replace(b"\r\n", b"\n")
        (context / "sdu-single-core.patch").write_bytes(patch)
        run(
            "docker",
            "build",
            "--network=none",
            "--build-arg",
            f"CANDIDATE={int(args.candidate)}",
            "--tag",
            "discovery-ihtc:strong",
            str(context),
        )


if __name__ == "__main__":
    main()
