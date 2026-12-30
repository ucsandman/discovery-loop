"""Lane B only. Try earlier admissions, optional insertions and room/theater changes."""

import argparse
import json
import random
import time
from pathlib import Path
from verify import check

ap = argparse.ArgumentParser()
for k in ("target", "out", "seed", "time"):
    ap.add_argument("--" + k, required=True)
a = ap.parse_args()
end = time.monotonic() + float(a.time) * 0.93
rng = random.Random(int(a.seed))
i = json.loads(Path("instance.json").read_bytes())
s = json.loads(Path("start.json").read_bytes())
cost = check(i, s)["cost"]
patients = {p["id"]: p for p in i["patients"]}
while time.monotonic() < end:
    x = rng.choice(s["patients"])
    p = patients[x["id"]]
    saved = x.copy()
    x.update(
        admission_day=rng.randint(p["surgery_release_day"], p.get("surgery_due_day", i["days"] - 1)),
        room=rng.choice(i["rooms"])["id"],
        operating_theater=rng.choice(i["operating_theaters"])["id"],
    )
    try:
        new = check(i, s)["cost"]
    except ValueError:
        new = cost + 1
    if new <= cost:
        cost = new
    else:
        x.clear()
        x.update(saved)
Path(a.out).write_text(json.dumps({"solution": s}))
