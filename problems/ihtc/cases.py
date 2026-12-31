"""Small artificial schedules isolating each hard rule, including both parts of H8."""

from copy import deepcopy
from .verify import KEYS


def cases():
    shifts = ["early", "late", "night"]
    patient = dict(
        mandatory=True,
        gender="A",
        age_group="adult",
        length_of_stay=1,
        surgery_release_day=0,
        surgery_due_day=0,
        surgery_duration=30,
        surgeon_id="s0",
        incompatible_room_ids=["r1"],
        workload_produced=[1] * 3,
        skill_level_required=[1] * 3,
    )
    i = dict(
        days=7,
        skill_levels=2,
        shift_types=shifts,
        age_groups=["adult", "elderly"],
        weights=dict.fromkeys(KEYS, 1),
        occupants=[],
        patients=[dict(patient, id="p0"), dict(patient, id="p1")],
        surgeons=[dict(id="s0", max_surgery_time=[90] * 7), dict(id="s1", max_surgery_time=[0] * 7)],
        operating_theaters=[dict(id="t0", availability=[90] * 7), dict(id="t1", availability=[0] * 7)],
        rooms=[dict(id="r0", capacity=2), dict(id="r1", capacity=2), dict(id="r2", capacity=1)],
        nurses=[
            dict(id=f"n{j}", skill_level=1, working_shifts=[dict(day=0, shift=h, max_load=4)])
            for j, h in enumerate(shifts)
        ],
    )
    s = dict(
        patients=[dict(id=p["id"], admission_day=0, room="r0", operating_theater="t0") for p in i["patients"]],
        nurses=[
            dict(id=f"n{j}", assignments=[dict(day=0, shift=h, rooms=["r0", "r1", "r2"])]) for j, h in enumerate(shifts)
        ],
    )
    yield "valid", i, s
    for key in ("H1", "H2", "H3", "H4", "H5", "H6", "H7", "H8 duty", "H8 coverage"):
        x, y = deepcopy((i, s))
        a, b = y["patients"]
        if key == "H1":
            x["patients"][0]["gender"] = "B"
        if key == "H2":
            a["room"] = "r1"
        if key == "H3":
            x["surgeons"][0]["max_surgery_time"][0] = 50
        if key == "H4":
            a["operating_theater"] = "t1"
        if key == "H5":
            a["admission_day"] = "none"
        if key == "H6":
            a["admission_day"] = 1
        if key == "H7":
            a["room"] = b["room"] = "r2"
        if key == "H8 duty":
            y["nurses"][1]["assignments"].append(y["nurses"][0]["assignments"].pop())
        if key == "H8 coverage":
            y["nurses"][0]["assignments"].clear()
        yield key, x, y
