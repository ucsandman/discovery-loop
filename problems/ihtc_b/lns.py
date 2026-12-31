"""Joint IHTP repair. Executed only in the separate, networkless hospital worker."""

import argparse
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

from ortools.sat.python import cp_model as cp
from verify import check


def index(rows):
    return {x["id"]: x for x in rows}


class Repair:
    """Build only changed terms. Anchor each term at its cost in the incumbent."""

    def __init__(self, i, s, rng):
        self.i = i
        self.rng = rng
        self.w = i["weights"]
        self.p = index(i["patients"])
        self.people = {**self.p, **index(i["occupants"])}
        self.rooms = index(i["rooms"])
        self.shifts = i["shift_types"]
        self.days = i["days"]
        self.times = {p["id"]: p["max_surgery_time"] for p in i["surgeons"]}
        self.available = {t["id"]: t["availability"] for t in i["operating_theaters"]}
        self.skill = {n["id"]: n["skill_level"] for n in i["nurses"]}
        self.staff = defaultdict(dict)
        for n in i["nurses"]:
            for a in n["working_shifts"]:
                self.staff[3 * a["day"] + self.shifts.index(a["shift"])][n["id"]] = a["max_load"]
        self.nurse = {
            (r, 3 * a["day"] + self.shifts.index(a["shift"])): n["id"]
            for n in s["nurses"]
            for a in n["assignments"]
            for r in a["rooms"]
        }
        self.adm = {p: None for p in self.p}
        for a in s["patients"]:
            if a["admission_day"] != "none":
                self.adm[a["id"]] = (a["admission_day"], a["room"], a["operating_theater"])
        self.age = {p: i["age_groups"].index(q["age_group"]) for p, q in self.people.items()}
        self.rebuild()

    def rebuild(self):
        self.occ = defaultdict(list)
        self.work = Counter()
        self.care = defaultdict(Counter)
        self.surg = defaultdict(list)
        stays = [(a["id"], 0, a["room_id"]) for a in self.i["occupants"]]
        for p, a in self.adm.items():
            if a:
                d, r, t = a
                stays.append((p, d, r))
                self.surg[d].append((p, t))
        for p, d, r in stays:
            q = self.people[p]
            for j in range(d, min(self.days, d + q["length_of_stay"])):
                self.occ[r, j].append((p, d))
                for h in range(3 * j, 3 * j + 3):
                    n = self.nurse[r, h]
                    self.work[h, n] += q["workload_produced"][h - 3 * d]
                    self.care[p][n] += 1

    def export(self):
        rows = []
        for p, a in self.adm.items():
            rows.append(
                dict(id=p, admission_day=a[0], room=a[1], operating_theater=a[2])
                if a
                else dict(id=p, admission_day="none")
            )
        roster = defaultdict(list)
        for (r, h), n in self.nurse.items():
            if self.occ.get((r, h // 3)):
                roster[n, h].append(r)
        nurses = defaultdict(list)
        for (n, h), rooms in roster.items():
            nurses[n].append(dict(day=h // 3, shift=self.shifts[h % 3], rooms=rooms))
        return dict(patients=rows, nurses=[dict(id=n, assignments=a) for n, a in nurses.items()])

    def flag(self, current):
        v = self.m.new_bool_var("")
        self.m.add_hint(v, int(current))
        return v

    def term(self, expr, old, weight):
        self.delta.append((expr - old) * self.w[weight])

    def used(self, choices):
        if len(choices) == 1:
            return choices[0]
        u = self.m.new_bool_var("")
        self.m.add_max_equality(u, choices)
        return u

    def theater(self, days, admit, repack):
        # Each movable surgery uses the same date as its patient and fixed surgeon.
        out = {}
        for d in days:
            candidates = {p: v for (p, j), v in admit.items() if j == d}
            for p, t in self.surg[d]:
                if p not in self.mobile and repack:
                    candidates[p] = 1
            fixed = Counter()
            surgeon = Counter()
            routes = defaultdict(list)
            for p, t in self.surg[d]:
                if p in self.mobile or p in candidates:
                    continue
                q = self.p[p]
                fixed[t] += q["surgery_duration"]
                surgeon[q["surgeon_id"]] += q["surgery_duration"]
                if t not in routes[q["surgeon_id"]]:
                    routes[q["surgeon_id"]].append(t)
            loads = defaultdict(list)
            capacity = defaultdict(list)
            transfers = defaultdict(list)
            for p, present in candidates.items():
                q = self.p[p]
                duration, u = q["surgery_duration"], q["surgeon_id"]
                capacity[u].append(duration * present)
                choices = {}
                for t, avail in self.available.items():
                    if fixed[t] + duration > avail[d]:
                        continue
                    old = self.adm[p]
                    v = self.flag(old is not None and old[0] == d and old[2] == t)
                    choices[t] = v
                    loads[t].append((duration, v))
                    transfers[u, t].append(v)
                self.m.add(sum(choices.values()) == present)
                out[p, d] = choices
            for u, parts in capacity.items():
                self.m.add(sum(parts) + surgeon[u] <= self.times[u][d])
            oldpairs = {(self.p[p]["surgeon_id"], t) for p, t in self.surg[d]}
            opened = []
            for t, parts in loads.items():
                self.m.add(sum(length * v for length, v in parts) + fixed[t] <= self.available[t][d])
                if not fixed[t]:
                    opened.append(self.used([v for _, v in parts]))
            self.term(sum(opened), len({t for _, t in oldpairs if not fixed[t]}), "open_operating_theater")
            for u in capacity:
                flags = [self.used(v) for (user, t), v in transfers.items() if user == u and t not in routes[u]]
                count = len(routes[u]) + sum(flags)
                burden = self.m.new_int_var(0, len(self.available), "")
                self.m.add_max_equality(burden, [count - 1, 0])
                self.term(burden, max(0, sum(usr == u for usr, t in oldpairs) - 1), "surgeon_transfer")
        return out

    def admissions(self, focus, radius):
        options = {}
        dates = defaultdict(list)
        changes = defaultdict(list)
        for p in self.mobile:
            old = self.adm[p]
            q = self.p[p]
            chosen = {}
            for d in range(q["surgery_release_day"], q.get("surgery_due_day", self.days - 1) + 1):
                if old and abs(d - old[0]) > radius:
                    continue
                if self.times[q["surgeon_id"]][d] < q["surgery_duration"]:
                    continue
                for r in focus:
                    if r in q["incompatible_room_ids"]:
                        continue
                    span = range(d, min(self.days, d + q["length_of_stay"]))
                    if any(
                        len(self.fixed[r, j]) >= self.rooms[r]["capacity"]
                        or any(self.people[z]["gender"] != q["gender"] for z, _ in self.fixed[r, j])
                        for j in span
                    ):
                        continue
                    v = self.flag(old is not None and old[:2] == (d, r))
                    chosen[d, r] = v
                    dates[p, d].append(v)
                    for j in span:
                        changes[r, j].append((p, d, v))
            total = sum(chosen.values())
            if q["mandatory"]:
                self.m.add(total == 1)
            else:
                self.m.add(total <= 1)
                self.term(1 - total, int(not old), "unscheduled_optional")
            release = q["surgery_release_day"]
            self.term(
                sum((d - release) * v for (d, r), v in chosen.items()), old[0] - release if old else 0, "patient_delay"
            )
            options[p] = chosen
        for (r, j), entries in changes.items():
            fixed = self.fixed[r, j]
            self.m.add(sum(v for _, _, v in entries) + len(fixed) <= self.rooms[r]["capacity"])
            if not fixed:
                gender = self.m.new_bool_var("")
                for p, _, v in entries:
                    self.m.add_implication(v, gender if self.p[p]["gender"] == "A" else gender.Not())
            ages = [self.age[p] for p, _ in self.occ[r, j]]
            terms = []
            for cut in range(1, len(self.i["age_groups"])):
                sides = []
                for side in (False, True):
                    if any((self.age[p] >= cut) == side for p, _ in fixed):
                        sides.append(1)
                    else:
                        sides.append(
                            self.used([v for p, _, v in entries if (self.age[p] >= cut) == side])
                            if any((self.age[p] >= cut) == side for p, _, _ in entries)
                            else 0
                        )
                # One unit per spanned age boundary, zero for an empty room.
                cross = self.m.new_bool_var("")
                self.m.add_min_equality(cross, sides)
                terms.append(cross)
            self.term(sum(terms), max(ages) - min(ages) if ages else 0, "room_mixed_age")
        return options, {k: sum(v) for k, v in dates.items()}, changes

    def nurses(self, changes, release, limit):
        # Subtract old contributions for affected room-shifts. Everything outside stays constant.
        previous = Counter()
        fixed_load = {}
        seen = {}
        old_skill = 0
        for r, h in release:
            for p, d in self.occ[r, h // 3]:
                n = self.nurse[r, h]
                q = self.people[p]
                previous[h, n] += q["workload_produced"][h - 3 * d]
                if p not in seen:
                    seen[p] = self.care[p].copy()
                seen[p][n] -= 1
                old_skill += max(0, q["skill_level_required"][h - 3 * d] - self.skill[n])
        assignments = {}
        loads = defaultdict(list)
        links = defaultdict(list)
        deficits = []
        for r, h in release:
            current = self.nurse.get((r, h))
            duty = list(self.staff[h])
            if limit and len(duty) > limit:
                self.rng.shuffle(duty)
                duty = sorted(duty, key=lambda n: (n != current, -self.staff[h][n] + self.work[h, n] - previous[h, n]))[
                    :limit
                ]
            if len(duty) == 1:
                choices = {duty[0]: 1}
            else:
                choices = {n: self.flag(n == current) for n in duty}
                self.m.add_exactly_one(choices.values())
            assignments[r, h] = choices
            for n, a in choices.items():
                entries = [(p, d, a) for p, d in self.fixed[r, h // 3]]
                for p, d, option in changes.get((r, h // 3), []):
                    if len(duty) == 1:
                        v = option
                    else:
                        v = self.m.new_bool_var("")
                        self.m.add(v <= option)
                        self.m.add(v <= a)
                        self.m.add(v >= option + a - 1)
                    entries.append((p, d, v))
                for p, d, v in entries:
                    q = self.people[p]
                    missing = q["skill_level_required"][h - 3 * d] - self.skill[n]
                    if missing > 0:
                        deficits.append(missing * v)
                    loads[h, n].append(q["workload_produced"][h - 3 * d] * v)
                    if not seen.get(p, self.care[p])[n]:
                        links[p, n].append(v)
        self.term(sum(deficits), old_skill, "room_nurse_skill")
        old_distinct = sum(sum(not count for count in counts.values()) for counts in seen.values())
        self.term(sum(self.used(v) for v in links.values()), old_distinct, "continuity_of_care")
        for h, n in previous.keys() | loads.keys():
            balance = self.work[h, n] - self.staff[h][n]
            fixed_load[h, n] = balance - previous[h, n]
            excess = self.m.new_int_var(0, 100000, "")
            self.m.add_max_equality(excess, [0, fixed_load[h, n] + sum(loads[h, n])])
            self.term(excess, max(0, balance), "nurse_eccessive_workload")
        return assignments

    def solve(self, kind, budget, deadline):
        self.m = cp.CpModel()
        self.delta = []
        self.mobile = []
        rng = self.rng
        options, changes, dates = {}, {}, {}
        release = []
        days = []
        self.fixed = self.occ
        if kind == "theater":
            days = [rng.randrange(self.days)]
        elif kind == "roster":
            h = rng.randrange(self.days * 3)
            span = rng.choice([1, 1, 1, 2, 2, 3, 4])
            # Repair severe excess first. Leave enough random windows for other cost components.
            excess, peak = max(((v - self.staff[j][n], j) for (j, n), v in self.work.items()), default=(0, h))
            if excess > 0 and rng.random() < (0.50 if excess > 10 else 0.12):
                h = peak
                span = 1 if excess > 10 else 3
            release = [
                (r, j) for j in range(h, min(3 * self.days, h + span)) for r in self.rooms if self.occ.get((r, j // 3))
            ]
        else:
            joint = kind in ("joint", "overload", "ward")
            anchor = rng.randrange(self.days)
            focus = rng.sample(
                list(self.rooms), min(len(self.rooms), rng.randint(2, 3) if joint else rng.randint(3, 7))
            )
            if kind == "overload":
                overloaded = [(h, n) for (h, n), load in self.work.items() if load > self.staff[h][n]]
                if overloaded:
                    h, n = rng.choice(overloaded)
                    anchor = h // 3
                    linked = [r for r in self.rooms if self.nurse.get((r, h)) == n and self.occ.get((r, anchor))]
                    rng.shuffle(linked)
                    focus = (linked + [r for r in focus if r not in linked])[: len(focus)]
            pivot = None
            if kind in ("surgeon", "ward"):
                # Pick a bottleneck first. Uniform rooms rarely share a movable surgery or compatible stay.
                eligible = [
                    p for p, a in self.adm.items() if a and (kind == "ward" or a[0] > self.p[p]["surgery_release_day"])
                ]
                if not eligible:
                    return "empty", 0
                pivot = rng.choice(eligible)
                start, room, _ = self.adm[pivot]
                anchor = start
                if kind == "ward":
                    anchor = min(self.days - 1, start + rng.randrange(self.p[pivot]["length_of_stay"]))
                    peers = [r for r in self.rooms if r != room and self.occ.get((r, anchor))]
                    if not peers:
                        return "empty", 0
                    focus = [room, rng.choice(peers)]
                else:
                    surgeon = self.p[pivot]["surgeon_id"]
                    peers = [
                        p
                        for p, a in self.adm.items()
                        if a and p != pivot and self.p[p]["surgeon_id"] == surgeon and abs(a[0] - start) <= 5
                    ]
                    rng.shuffle(peers)
                    focus = list(dict.fromkeys([room] + [self.adm[p][1] for p in peers[:5]] + focus))[:6]
            vicinity = [
                p
                for p, a in self.adm.items()
                if a and a[1] in focus and a[0] - 1 <= anchor < a[0] + self.p[p]["length_of_stay"] + 1
            ]
            rng.shuffle(vicinity)
            self.mobile = vicinity[: 4 if joint else 12]
            if kind == "surgeon":
                self.mobile = list(dict.fromkeys([pivot] + peers[:6] + vicinity))[:12]
            elif kind == "ward":
                # Keep dates, theaters and admissions fixed. Free both rooms across entire overlapping stays.
                self.mobile = [p for r in focus for p, _ in self.occ[r, anchor] if p in self.p]
            if not self.mobile:
                return "empty", 0
            if kind not in ("beds", "ward"):
                deferred = [p for p, a in self.adm.items() if not a and self.p[p]["surgery_release_day"] <= anchor]
                self.mobile += rng.sample(deferred, min(len(deferred), 1 if joint else 3))
            mobile_ids = frozenset(self.mobile)
            self.fixed = defaultdict(
                list, {k: [v for v in people if v[0] not in mobile_ids] for k, people in self.occ.items() if people}
            )
            radius = {"beds": 0, "surgeon": 5, "ward": 0}.get(kind, rng.choice([1, 2, 4]))
            options, dates, changes = self.admissions(focus, radius)
            release = [(r, h) for r, d in changes for h in range(3 * d, 3 * d + 3)]
            if kind == "ward":
                for opts in options.values():
                    self.m.add(sum(opts.values()) == 1)
                self.m.add(
                    sum(v for p, opts in options.items() for (_, room), v in opts.items() if self.adm[p][1] != room)
                    >= 1
                )
            else:
                days = sorted({d for p, d in dates})
        theaters = self.theater(days, dates, kind == "theater")
        assign = self.nurses(changes, release, {"roster": 0, "joint": 3, "ward": 2, "overload": 3}.get(kind, 1))
        if not self.delta:
            return "empty", 0
        expr = sum(self.delta)
        # Demand a strict gain in targeted neighborhoods. Other blocks can still walk across ties.
        self.m.add(expr <= (-1 if kind in ("ward", "surgeon") else 0))
        self.m.minimize(expr)
        solver = cp.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.random_seed = rng.randrange(1, 2**30)
        remaining = min(budget, deadline - time.monotonic())
        if remaining < 0.01:
            return "timeout", 0
        solver.parameters.max_time_in_seconds = remaining
        status = solver.solve(self.m)
        if status == cp.MODEL_INVALID:
            raise ValueError(solver.response_stats())
        if status not in (cp.FEASIBLE, cp.OPTIMAL):
            return solver.status_name(status), 0
        change = round(solver.objective_value)
        if change > 0:
            raise ValueError("nonmonotone move")
        if change == 0 and rng.random() < 0.5:
            return "tie", 0
        for p, opts in options.items():
            previous = self.adm[p]
            self.adm[p] = None
            for (d, r), v in opts.items():
                if solver.value(v):
                    self.adm[p] = (d, r, previous[2] if kind == "ward" else None)
        for (p, d), opts in theaters.items():
            for t, v in opts.items():
                if solver.value(v):
                    self.adm[p] = (d, self.adm[p][1], t)
        for k, opts in assign.items():
            self.nurse[k] = next(n for n, v in opts.items() if solver.value(v))
        self.rebuild()
        return "gain" if change < 0 else "accepted_tie", -change


def next_move(kinds, moves):
    """Target shares of solver time, not counts of unequally expensive subproblems."""
    for kind in kinds:
        if not moves[kind]["steps"]:
            return kind
    # A small starting preference for cheap roster and theater repair decays with observations.
    rates = {
        k: (moves[k]["gain_units"] + {"roster": 0.25, "theater": 0.025}.get(k, 0)) / (moves[k]["seconds"] + 15)
        for k in kinds
    }
    total = sum(rates.values())
    remaining = 1 - 0.025 * len(kinds)
    weights = {k: 0.025 + remaining * (v / total if total else 1 / len(kinds)) for k, v in rates.items()}
    return min(kinds, key=lambda k: moves[k]["seconds"] / weights[k])


def main():
    ap = argparse.ArgumentParser()
    for key in ("target", "out", "seed", "time"):
        ap.add_argument("--" + key, required=True)
    args = ap.parse_args()
    start = time.monotonic()
    end = start + float(args.time)
    i = json.loads(Path("instance.json").read_bytes())
    s = json.loads(Path("start.json").read_bytes())
    settings = json.loads(Path("repair.json").read_bytes())
    rng = random.Random(int(args.seed))
    state = Repair(i, s, rng)
    cost = check(i, s)["cost"]
    moves = defaultdict(Counter)
    checks = 0
    kinds = list(dict.fromkeys(settings["neighborhoods"]))
    n = 0
    while time.monotonic() < end - 0.12:
        kind = next_move(kinds, moves)
        before = time.monotonic()
        result, gain = state.solve(kind, settings["slice"], end - 0.05)
        cost -= gain
        moves[kind].update([result])
        moves[kind]["seconds"] += time.monotonic() - before
        moves[kind]["gain_units"] += gain
        moves[kind]["steps"] += 1
        n += 1
        if gain or n % 10 == 0:
            actual = check(i, state.export())["cost"]
            if cost != actual:
                raise ValueError(f"{kind} mismatch at {n}: {cost} vs {actual}")
            checks += 1
            if gain and cost < settings["stop_below"]:
                break
    final = state.export()
    actual = check(i, final)["cost"]
    if actual != cost:
        raise ValueError(f"final mismatch {actual} vs {cost}")
    seconds = time.monotonic() - start
    Path(args.out).write_text(
        json.dumps(
            dict(
                solution=final,
                cost=cost,
                elapsed=seconds,
                subproblems=n,
                checks=checks + 1,
                rate=n / seconds,
                moves=moves,
            )
        )
    )


if __name__ == "__main__":
    main()
