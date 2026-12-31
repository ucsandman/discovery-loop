"""Lane B only. Known-instance improvement from a credited published schedule."""

import json
import hashlib
from pathlib import Path
from problems.ihtc.verify import check
from problems.ihtc.problem import DEFAULTS, FAIL_SCORE, MAXIMIZE, TASK, TOTAL_DESC, better  # noqa: F401

TITLE = "IHTC 2024 • B • published start"
HERE = Path(__file__).parent
CACHE = HERE.parents[1] / "tmp" / "ihtc"
TABLE = json.loads((HERE / "sources.json").read_bytes())
TARGETS = list(TABLE)
DEVELOPMENT = ["i01", "m01"]
VALIDATION = ["i02", "m02"]
RELEASE_HOLDOUT = []
INFO = {k: "Published start by " + v["author"] for k, v in TABLE.items()}
PROMPT = """Improve a known IHTP solution from start.json for instance.json. Minimize weighted cost.
Keep the CLI and JSON contract. Try patient admission, room, theater and nurse changes.
The worker provides verify.check(instance, solution), returning cost and components or raising ValueError.
This is a published-start benchmark, never a generalization claim."""
SUBMIT_NOTE = "Credit original solution authors with every improvement."
RELEASE_VALIDATION_SUPPORTED = False


def records_load():
    return {k: v["cost"] for k, v in TABLE.items()}


records_fetch = records_load


def evaluate(path, t):
    row = TABLE[t]
    for key, name in (("instance_hash", t), ("solution_hash", "sol_" + t)):
        if hashlib.sha256((CACHE / (name + ".json")).read_bytes()).hexdigest() != row[key]:
            raise ValueError("frozen IHTP source mismatch")
    s = json.loads(Path(path).read_bytes())["solution"]
    return check(json.loads((CACHE / (t + ".json")).read_bytes()), s)["cost"], s


def score(v, rec):
    return (rec - v) / max(rec, 1)


def beats(v, rec):
    return rec is not None and v < rec


def validate_release(path, t, *, record=None):
    v, _ = evaluate(path, t)
    b = records_load()[t]
    if record is not None and record != b:
        raise ValueError("record differs from frozen solution")
    return {
        "ok": False,
        "supported": False,
        "metrics": {"obj": v, "record": b},
        "error": "A frozen score cannot authorize release. Use the Lane B schedule certificate.",
    }
