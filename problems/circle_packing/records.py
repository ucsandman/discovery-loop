"""Fetch the live Packomania csqv record table -> records.json {N: sum_of_radii}."""

from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
from pathlib import Path
import tempfile
import urllib.request

URL = "https://www.packomania.com/csqv/txt/sumradii.txt"
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "records.json")


def fetch(path=None):
    path = Path(path or PATH)
    with urllib.request.urlopen(URL, timeout=30) as response:
        txt = response.read().decode()
    rec = {}
    for line in txt.splitlines():
        p = line.split()
        if len(p) == 2 and p[0].isdigit():
            n, value = int(p[0]), float(p[1])
            if n in rec or not math.isfinite(value) or value <= 0:
                raise ValueError("Invalid Packomania row")
            rec[n] = value
    if not {26, 32, *range(101, 115)}.issubset(rec):
        raise ValueError("Incomplete Packomania table, keeping previous snapshot")
    meta = {"source": URL, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump({"_meta": meta, **rec}, tmp, indent=0, allow_nan=False)
        tmp.write("\n")
    os.replace(tmp.name, path)
    return rec


def load(path=None):
    path = path or PATH
    if not os.path.exists(path):
        return fetch(path)
    with open(path) as source:
        return {int(k): v for k, v in json.load(source).items() if k != "_meta"}


def current(path=None, *, now=None):
    """For alerts, read values and provenance together. Never fetch or trust an undated snapshot."""
    try:
        with open(path or PATH) as source:
            table = json.load(source)
        meta = table.pop("_meta")
        checked = datetime.fromisoformat(meta["checked_at"])
        age = (now or datetime.now(timezone.utc)) - checked
        if meta["source"] == URL and timedelta(0) <= age <= timedelta(days=7):
            return {
                k: v for k, v in table.items() if k.isdigit() and type(v) in (int, float) and math.isfinite(v) and v > 0
            }
    except (OSError, KeyError, ValueError, TypeError, AttributeError, OverflowError):
        pass
    logging.getLogger(__name__).warning("Packomania baseline stale or invalid. Publish alerts suppressed.")
    return {}


if __name__ == "__main__":
    print(f"fetched {len(fetch())} records")
