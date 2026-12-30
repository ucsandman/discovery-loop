"""Lane A. Construct from the instance alone, retrying randomized admission orders."""

import argparse
import json
import random
import time
from collections import defaultdict
from pathlib import Path


def construct(i, rng):
    beds = defaultdict(list)

    def place(p, r, d):
        for day in range(d, min(i["days"], d + p["length_of_stay"])):
            beds[r, day].append((p, d))

    for o in i["occupants"]:
        place(o, o["room_id"], 0)
    surgeons = {s["id"]: s["max_surgery_time"][:] for s in i["surgeons"]}
    ots = {t["id"]: t["availability"][:] for t in i["operating_theaters"]}
    result = []
    for p in sorted(
        i["patients"],
        key=lambda p: (
            not p["mandatory"],
            p.get("surgery_due_day", i["days"]) - p["surgery_release_day"] + rng.random() * 3,
        ),
    ):
        a = {"id": p["id"], "admission_day": "none"}
        result.append(a)
        u, w = surgeons[p["surgeon_id"]], p["surgery_duration"]
        options = []
        for d in range(p["surgery_release_day"], p.get("surgery_due_day", i["days"] - 1) + 1):
            if u[d] < w:
                continue
            t = min((t for t in ots if ots[t][d] >= w), key=lambda t: ots[t][d], default=None)
            if t is None:
                continue
            for room in i["rooms"]:
                r = room["id"]
                if r in p["incompatible_room_ids"]:
                    continue
                span = [beds[r, j] for j in range(d, min(i["days"], d + p["length_of_stay"]))]
                if all(len(b) < room["capacity"] and (not b or b[0][0]["gender"] == p["gender"]) for b in span):
                    options.append((d + rng.random() * 3, d, r, t))
        if not options:
            if p["mandatory"]:
                return None
            continue
        _, d, r, t = min(options)
        u[d] -= w
        ots[t][d] -= w
        place(p, r, d)
        a.update(admission_day=d, room=r, operating_theater=t)
    staff = defaultdict(list)
    nurses = []
    for n in i["nurses"]:
        assignments = []
        nurses.append({"id": n["id"], "assignments": assignments})
        for a in n["working_shifts"]:
            rooms = []
            assignments.append(dict(day=a["day"], shift=a["shift"], rooms=rooms))
            staff[a["day"], a["shift"]].append([a["max_load"], n["skill_level"], rooms])
    for (r, d), people in beds.items():
        if not people:
            continue
        for j, h in enumerate(i["shift_types"]):
            load = sum(p["workload_produced"][3 * (d - start) + j] for p, start in people)
            n = max(staff[d, h], key=lambda n: (min(0, n[0] - load), n[1], n[0]))
            n[0] -= load
            n[2].append(r)
    return dict(patients=result, nurses=nurses)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("target", "out", "seed", "time"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    end = time.monotonic() + float(a.time) * 0.94
    rng = random.Random(int(a.seed))
    i = json.loads(Path("instance.json").read_bytes())
    while time.monotonic() < end:
        s = construct(i, rng)
        if s:
            Path(a.out).write_text(json.dumps({"solution": s}))
            break
