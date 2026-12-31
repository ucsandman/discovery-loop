# Synthetic CVRP coordination experiment

## Decision rule fixed before running the gate

Run D only, two blocks of 18 decisions, on the same four development instances.
Use distinct solver seeds per block. The starter is capacity-feasible nearest neighbor
with no route improvement. Each solver gets five seconds per instance. Score a program
by mean fractional distance reduction from the starter, with every instance feasible.
Lower route costs are better. No cherry-picking routes across programs.

Continue only when **all** of the following hold.

1. Both blocks finish 18 slots with at least 12 distinct valid candidates each, no
   interruption, no unsettled reservations and at most one unavailable call in 36.
2. Each block improves by at least 1 percentage point, with a strictly better valid
   program in the second half than the best of the first nine slots.
3. The two best gains differ by at least 0.001 (0.1 percentage point).
4. Both winners remain at least 2% above the mean normalized lower bound from the
   minimum spanning tree of the rounded distance graph. This is a weak ceiling check.
   The second-half and spread tests also reject early saturation.

A failing or incomplete gate stops the comparison. The gate never sees the final set.
A replay pass cannot authorize a subscription run. A passing live gate yields an estimate,
never an automatic launch.

## Planned analysis

C minus E on **final** mean fractional distance reduction is primary. E has the same
private histories, per-peer routing, global AST suppression and call allocation as C
but receives no messages. C minus A, B and D are secondary. A keeps global migration,
B isolates fingerprints too, D uses one peer. Each arm gets 18 decisions per block.
Use a seeded permutation in every block. Lock all development winners before creating
the separate final stream. Score each distinct frozen solver once per final case.
Any interruption after final scoring starts consumes that study. No adaptive rerun.

Plan for a 0.02 difference (two percentage points of starter cost), two-sided 5%
significance and 80% power. For planning only assume equal independent marginal
variances in C and E and estimate each from the two D winners. Use
ceil(((1.96 + 0.842) × sqrt(2) × sample SD / 0.02)^2), with a floor of 20 matched
blocks. Report sensitivity to doubling the estimated SD. Two observations give one
degree of freedom. This cannot establish the paired variance, model quota, or a
reliable power guarantee. Keep all attempted blocks and flag any lost or unequal work.
Report 2,000 paired block bootstrap resamples with fixed seed 731, not cell-level tests.


## Reproduce the screen

From the swarm worktree with the normal project dependencies, use PowerShell.

```powershell
python scripts/check.py --offline
python swarm_cvrp.py gate --run-id cvrp-replay-02
```

Exit 0 means the gate passed, 1 means it returned a stop decision and 2 means
execution failed. The dashboard at `/swarm` loads the saved comparison. The following
command is reserved for a **separately authorized subscription window**, with the
existing worker image already available. No gate starts a study.

```powershell
python swarm_cvrp.py gate --run-id cvrp-gate-01 --live
```

The limit is 36 single-attempt Astra calls and a three-hour research deadline,
including pauses across restarts. Each call has at most 240 seconds. The runner
stops starting calls or cells with 90 seconds left. Process teardown and OS stalls
can extend command return time. Up to 144 proposal cells plus eight starter cells
receive 760 nominal solver seconds in total. Startup and independent checking
take additional time. The gate reserves at most one accounting unit per call
against the configured slot and provider ceilings. This local ledger does not
coordinate with nightly spending. Never overlap an existing allocation. Count
actual tokens, reported units and reserved charges separately. Cash and remaining
subscription quota are unknown.

A study requires a passed gate in the same mode, current code and worker hashes,
reverified slot evidence and a separate exact call approval. Its CLI is
`python swarm_cvrp.py study --run-id STUDY-ID --gate GATE-ID --approved-calls N --live`
with lowercase run IDs and N equal to the gate estimate. Repeat the identical
command to resume before scoring. The gate binds to one study ID. Refuse a new
study or an assessment retry, including after a failed worker. Never discard an
unfavorable block. No service, champion write, confirmation or publication path
is involved.

## Inputs and separation

Generator seed 71390541 gives unique integer locations, a central depot, capacity
80, uniform demands 2 through 18 and alternating uniform and clustered layouts
with 75, 100, 125 and 150 customers. Development uses four cases per stage,
identical across blocks to make score spread interpretable. Gate and study have
different streams. Within a block, every program sees the same four solver seeds.
Arm permutations use seed 317209. Each block has eight additional fresh final
cases, matched across arms, generated only after **all** development selections
in the study have been checked and locked. Each solver hash, including the
starter, runs once on each of these cases. Workers receive one temporary file
named case.vrp, a local resolver and the existing CVRP verifier. The host checks
customer coverage, capacity and rounded route length from scratch. Only aggregate
final gains survive. No case content, per-case outcomes, paths or solver diagnostics
from assessment go to research memory, receipts, mail or the dashboard.

All arms clone a byte-identical cold snapshot. A follows the [existing migration
policy](swarm-experiment.md). B, C and E each have three private histories,
near misses, populations and routing ledgers with six turns apiece. B computes
overlap only after its peers finish. C and E suppress duplicate ASTs across peers.
Both consume the slot on a repeat. Only C receives mail. Every visit shows pending
mail immediately and supplies up to two recently delivered verified sources in
that very prompt. A reported adoption records the chosen hash. Source use is
self-reported and cannot establish causality. Claims, independent certificate
rechecks and compact unverified suggestions are optional. No extra model calls
are allocated for communication, review or retrospectives. Prompt bytes, checks,
actual calls, charges, solver time and evaluated cells remain visible. Unequal
realized usage precludes an equal-consumption claim.

## Offline receipt and feasibility

The replay uses trusted nearest-neighbor routes plus scripted reversal steps. It
never executes a generated solver. The variants are fixture IDs. The table checks
the independent verifier, decision rule and accounting only.

| D block | Slots | Valid evaluations | Development cells | Best mean gain | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 18 | 18 | 72 | 2.743% | 0 |
| 2 | 18 | 18 | 72 | 2.833% | 0 |

The 0.090 percentage point spread misses the 0.1 point rule, so the replay stops.
No study or final assessment followed. This gives no estimate of model variation.
Run receipts stay under `runs/swarm/<run-id>`. The manifest records versions,
seeds, order and hashes. The comparison includes the full decision and all attempted
slots. Hashes detect stale or changed files but cannot defeat wholesale replacement
by a trusted host.

Even at the 20-block floor the study uses 1,800 calls and budgets 11.44 solver
hours. At an illustrative 5,000 total tokens and 60 seconds per call that is
9 million tokens and about 41.4 serial hours before startup overhead. At a
three-point marginal SD the formula gives 36 blocks and 3,240 calls. The real gate
would scale measured elapsed time and reported tokens and show doubled-SD sensitivity.
Missing usage stays unknown. C may need more input tokens than D. Do not fund a
full study from the existing 40-unit slot. A smaller study would be exploratory.
