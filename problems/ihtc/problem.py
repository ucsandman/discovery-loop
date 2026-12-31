"""Lane A, constructed schedules. There is no public record for fresh cases."""

from pathlib import Path
import json
from .verify import check

TITLE = "IHTC 2024 • A • from scratch"
TARGETS = ["fresh1", "fresh2", "fresh3"]
DEVELOPMENT = TARGETS[:2]
VALIDATION = TARGETS[2:]
RELEASE_HOLDOUT = []
MAXIMIZE = False
FAIL_SCORE = -1.0
DEFAULTS = {"time": 10, "workers": 1}
INFO = {k: "Synthetic IHTP, 14 days" for k in TARGETS}
PROMPT = """Improve a from-scratch IHTP solver. Read instance.json in the working directory.
Keep the argument parser and output JSON format. Minimize weighted room age range, skill deficit,
distinct nurses per person, overload, open theaters, surgeon transfers, delay and optional deferrals.
Respect release and due dates, mandatory admissions, room gender, capacity and incompatibilities,
surgeon and theater time, and on-duty coverage. No external solutions. Benchmark only."""
TASK = "Return a complete Python program."
TOTAL_DESC = "weighted cost"
SUBMIT_NOTE = "Synthetic benchmark only."


def records_load():
    return {t: None for t in TARGETS}


records_fetch = records_load


def evaluate(path, t):
    if t not in TARGETS:
        raise ValueError("unknown target")
    s = json.loads(Path(path).read_bytes())["solution"]
    return check(json.loads((Path(__file__).parent / "instances" / (t + ".json")).read_bytes()), s)["cost"], s


def score(v, rec):
    return 1 / (1 + v / 10000)


def better(a, b):
    return a < b


def beats(v, rec):
    return False
