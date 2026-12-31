"""Independent feasibility and weighted costs, Ceschia et al. (2025), sections 2.2-2.4."""

from collections import Counter, defaultdict

KEYS = (
    "room_mixed_age",
    "room_nurse_skill",
    "continuity_of_care",
    "nurse_eccessive_workload",
    "open_operating_theater",
    "surgeon_transfer",
    "patient_delay",
    "unscheduled_optional",
)


def require(condition, rule):
    if not condition:
        raise ValueError(rule)


def index(items):
    out = {p["id"]: p for p in items}
    require(len(items) == len(out), "duplicate id")
    return out


def check(i, s):
    days, shifts = i["days"], i["shift_types"]
    rooms, patients, nurses = index(i["rooms"]), index(i["patients"]), index(i["nurses"])
    surgeons, ots = index(i["surgeons"]), index(i["operating_theaters"])
    beds = defaultdict(list)
    time, usage, theaters = Counter(), Counter(), defaultdict(set)
    delay = skipped = 0

    def stay(p, room, start):
        require(room in rooms, "room")
        for day in range(start, min(days, start + p["length_of_stay"])):
            beds[room, day].append((p, start))

    for o in i["occupants"]:
        stay(o, o["room_id"], 0)
    plan = index(s["patients"])
    require(plan.keys() <= patients.keys(), "unknown patient")
    for pid, p in patients.items():
        a = plan.get(pid, {"admission_day": "none"})
        d = a["admission_day"]
        if d == "none":
            require(not p["mandatory"], "H5")
            skipped += 1
            continue
        require(
            type(d) is int and p["surgery_release_day"] <= d < days and d <= p.get("surgery_due_day", days - 1), "H6"
        )
        r, t, u = a["room"], a["operating_theater"], p["surgeon_id"]
        require(r not in p["incompatible_room_ids"], "H2")
        require(t in ots, "theater")
        stay(p, r, d)
        delay += d - p["surgery_release_day"]
        time[u, d] += p["surgery_duration"]
        usage[t, d] += p["surgery_duration"]
        theaters[u, d].add(t)
    require(all(v <= surgeons[u]["max_surgery_time"][d] for (u, d), v in time.items()), "H3")
    require(all(v <= ots[t]["availability"][d] for (t, d), v in usage.items()), "H4")
    cap = {(n["id"], a["day"], a["shift"]): a["max_load"] for n in nurses.values() for a in n["working_shifts"]}
    assigned = {}
    for n, row in index(s["nurses"]).items():
        require(n in nurses, "unknown nurse")
        for a in row["assignments"]:
            d, h = a["day"], a["shift"]
            require(type(d) is int and 0 <= d < days and h in shifts, "shift")
            for r in a["rooms"]:
                require(r in rooms and (r, d, h) not in assigned, "duplicate or unknown room")
                require((n, d, h) in cap, "H8 duty")
                assigned[r, d, h] = n
    age = skill = 0
    care, loads = defaultdict(set), Counter()
    for (r, d), people in beds.items():
        require(len({p["gender"] for p, _ in people}) == 1, "H1")
        require(len(people) <= rooms[r]["capacity"], "H7")
        ages = [i["age_groups"].index(p["age_group"]) for p, _ in people]
        age += max(ages) - min(ages)
        for j, h in enumerate(shifts):
            require((r, d, h) in assigned, "H8 coverage")
            n = assigned[r, d, h]
            for p, start in people:
                offset = (d - start) * len(shifts) + j
                skill += max(0, p["skill_level_required"][offset] - nurses[n]["skill_level"])
                loads[n, d, h] += p["workload_produced"][offset]
                care[p["id"]].add(n)
    units = [
        age,
        skill,
        sum(map(len, care.values())),
        sum(max(0, v - cap[k]) for k, v in loads.items()),
        len(usage),
        sum(len(v) - 1 for v in theaters.values()),
        delay,
        skipped,
    ]
    costs = {k: v * i["weights"][k] for k, v in zip(KEYS, units)}
    return {"cost": sum(costs.values()), "components": costs}
