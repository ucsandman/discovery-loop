"""Fetch the live Packomania csqv record table -> records.json {N: sum_of_radii}."""

from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
from pathlib import Path
import re
import tempfile
from http.client import HTTPException
import urllib.request

URL = "https://www.packomania.com/csqv/txt/sumradii.txt"
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "records.json")


# December snapshot has dense coverage through 5000 and a sparse tail. Allow additions.
REQUIRED = frozenset(range(1, 5001)) | frozenset(
    map(
        int,
        """
5016 5017 5041 5068 5082 5120 5121 5122 5123 5124 5125 5126 5127 5128 5129 5130 5132 5134 5136 5159
5160 5184 5185 5192 5214 5226 5256 5260 5264 5265 5266 5267 5268 5269 5270 5271 5272 5273 5275 5286
5329 5348 5349 5354 5364 5372 5380 5411 5412 5413 5414 5415 5416 5417 5418 5419 5420 5443 5444 5456
5476 5480 5485 5497 5501 5520 5531 5532 5545 5550 5556 5559 5560 5625 5776 5929 6084 6241 6400 6561
6723 6724 6725 6889 7056 7225 7396 7569 7744 7920 7921 7922 8100 8279 8280 8281 8282 8464 8649 8836
8837 8838 9025 9215 9216 9217 9409 9604 9801 9802 9803 10000
""".split(),
    )
)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate Packomania key {key}")
        result[key] = value
    return result


def _validate(table):
    rows = {}
    for key, value in table.items():
        if (
            not re.fullmatch(r"[1-9][0-9]*", key)
            or type(value) not in (float, int)
            or not math.isfinite(value)
            or value <= 0
        ):
            raise ValueError(f"Invalid Packomania row {key!r}")
        rows[int(key)] = value
    if not REQUIRED.issubset(rows):
        raise ValueError("Incomplete Packomania table")
    ordered = sorted(rows)
    violations = [(a, b) for a, b in zip(ordered, ordered[1:]) if rows[a] >= rows[b]]
    if violations:
        raise ValueError(f"{len(violations)} non-increasing Packomania pairs, first {violations[0]}")
    return {n: rows[n] for n in ordered}


def _parse(text):
    lines = text.splitlines()
    if lines[:3] == ["#", "# radii for csqv", "#"]:
        lines = lines[3:]
    for line in lines:
        if not line.strip():
            continue
        key, value = line.split()
        if not re.fullmatch(r"[0-9]+\.[0-9]{12}", value):
            raise ValueError("Malformed Packomania radius")
        yield key, float(value)


def fetch(path=None):
    path = Path(path or PATH)
    with urllib.request.urlopen(URL, timeout=30) as response:
        if getattr(response, "url", URL) != URL:
            raise ValueError("Unexpected Packomania source")
        rec = _validate(_unique(_parse(response.read().decode("ascii"))))
    meta = {"source": URL, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    tmp = tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False)
    try:
        with tmp:
            json.dump({"_meta": meta, **rec}, tmp, indent=0, allow_nan=False)
            tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    if os.name == "posix":
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return rec


def current(path=None, *, now=None):
    """Read-only gate for reports, draft creation, approvals and historical replay."""
    try:
        with open(path or PATH, encoding="utf-8") as source:
            table = json.load(source, object_pairs_hook=_unique)
        meta = table.pop("_meta")
        stamp = meta["checked_at"]
        if meta["source"] != URL or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)", stamp
        ):
            raise ValueError("invalid source or UTC timestamp")
        age = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if not timedelta(0) <= age <= timedelta(days=7):
            raise ValueError("stale or future timestamp")
        return {str(k): v for k, v in _validate(table).items()}
    except (OSError, KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        logging.getLogger(__name__).warning(
            "Packomania baseline stale or invalid (%s). Publish alerts suppressed.", exc
        )
        return {}


def load(path=None):
    """At run start refresh unusable snapshots once. Research may continue without a baseline."""
    table = current(path)
    if table:
        return {int(k): v for k, v in table.items()}
    try:
        return fetch(path)
    except (OSError, HTTPException, ValueError, OverflowError) as exc:
        logging.getLogger(__name__).warning("Packomania refresh failed (%s). Publish alerts suppressed.", exc)
        return {}


if __name__ == "__main__":
    print(f"fetched {len(fetch())} records")
