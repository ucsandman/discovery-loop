# Synthetic CVRP coordination experiment

## Protocol 3 amendment, 2026-12-30

We removed the 0.1 percentage point minimum spread **before any live gate or
pilot**. The prior scripted replay failed only this rule. Consistent improvements
are acceptable. Small variation in two single-agent outcomes cannot establish the
precision of the paired comparison. Retain the original evidence and use new IDs.
The pilot compares C and E only. A, B and D remain available for a separate study.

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
3. Both winners remain at least 2% above the mean normalized lower bound from the
   minimum spanning tree of the rounded distance graph. This is a weak ceiling check.
   The second-half rule also rejects early saturation. Ties between blocks are allowed.

A failing or incomplete gate stops the comparison. The gate never sees the final set.
A replay pass cannot authorize a subscription run. A passing live gate yields an estimate,
never an automatic launch.

## Planned analysis

The pilot hypothesis is that access to messages improves the expected final gain
by at least **two percentage points** over E. The unit is a matched block, never
an instance, proposal or message. Use one fixed design chosen before generation.
Ten blocks are exploratory only. Do not extend them after seeing outcomes.
For a separately authorized 20-block design, use a two-sided paired t interval
at 95% on C minus E and report all paired differences and a paired bootstrap
as sensitivity. Require the lower endpoint above zero and a mean of at least
two points to advance. An upper endpoint below two points rejects a worthwhile
effect. Otherwise report inconclusive. Do not interpret degenerate variance,
missing blocks, lost calls or unmatched work as evidence for an equal-use gain.
Stop on a failed gate, pause, deadline, broken evidence or unavailable assessment.
There is no substitute block, adaptive final retry or interim efficacy look.

C minus E on **final** mean fractional distance reduction is primary. E has the same
private histories, per-peer routing, global AST suppression and call allocation as C
but receives no messages. C minus A, B and D are secondary. A keeps global migration,
B isolates fingerprints too, D uses one peer. Each arm gets 18 decisions per block.
Use a seeded order in every block. Lock all development winners before creating
the separate final stream. Score each distinct frozen solver once per final case.
Any interruption after scoring starts consumes the study. No adaptive rerun.
Use 2,000 paired block bootstrap resamples with seed 731. Report all failed and
unequal blocks. The experiment never promotes a candidate or publishes a result.

## Cost and sensitivity

These are alternative C/E designs. The preflight D gate costs up to 36 calls and
760 solver seconds separately. Each block permits 36 proposals, 144 development
cells, four shared starter cells and up to 24 final cells. Cells get five seconds.
The clock also covers serial provider calls, sandbox startup and verification.

| Design | Calls | Solver hours at caps | Tokens at 5k/call | Serial hours at 60s/call plus solver caps | Detectable difference at 3 pp paired SD |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 exploratory blocks | 360 | 2.39 | 1.8M | 8.39 | 2.99 pp |
| 20 fixed blocks | 720 | 4.78 | 3.6M | 16.78 | 1.98 pp |

A percentage point (pp) is one point of starter-relative savings. The token and
latency columns are examples before startup overhead. No live rates or quota
balances have been measured. The clock limits are 15 and 30 hours respectively.
Neither option fits a single 40-unit CVRP allocation. Treat the ten-block option
as an estimate of dispersion and communication uptake only. Prefer stopping if
a separate allocation cannot be justified. A future five-arm study is separate,
90 calls per block, 1,800 calls and 11.44 nominal solver hours at 20 blocks.

For 80% power against zero at two-sided 5%, the detectable mean difference is
0.9960 times the paired SD for ten blocks or 0.6604 times for twenty. These are
paired t approximations assuming independent normal block differences. They
apply to detecting a nonzero effect. Clearing the additional two-point decision
threshold is a stricter requirement. A two-point signal needs paired SD at most
about 2.01 or 3.03 points respectively for the power calculation. To reproduce
the multipliers with a noncentral t distribution, solve for d such that the
probability outside the central t critical values ±t(.975, n−1) is 0.8, with
n−1 degrees of freedom and noncentrality d times sqrt(n).

A passed live D gate also prints rough sensitivity estimates assuming independent
arms with marginal SD equal to the two-run D estimate and twice that estimate.
Use ((1.96 + 0.842) × sqrt(2) × SD / 0.02)² rounded up to a complete ten-block
cycle, minimum 20. One degree of freedom cannot estimate C/E covariance or
guarantee power. The fixed pilot choices remain 10 or 20. A zero D spread
leaves the pilot effect forecast unknown. Model drift, serial throttling, fixed
development cases and greater message context in C limit generalization.

## Offline reproduction

From the swarm worktree with the normal dependencies, run in PowerShell.

```powershell
python scripts/check.py --offline
python swarm_cvrp.py gate --run-id gate-ce-03
python swarm_cvrp.py pilot --blocks 10 --run-id pilot-ce-03 --gate gate-ce-03
python swarm_cvrp.py gate --run-id gate-all-03
python swarm_cvrp.py study --run-id study-all-03 --gate gate-all-03
python swarm.py --strategy all --replicates 4 --calls 9 --seconds 5 --run-id matrix-equipment-03
```

The last three commands check the separate five-arm design and the matrix
equipment. Reuse the same ID to resume an interrupted search or retrieve a
completed report. A different build requires a new ID. A gate binds to one
downstream experiment. An unsuccessful screen exits 1 and blocks downstream
execution. An execution error exits 2. Start `python dashboard.py --port 8877`
and open [Island comparison](http://127.0.0.1:8877/swarm) to inspect receipts.

## Subscription commands reserved for human approval

No live gate or pilot has been authorized. The first command below is the entire
gate. The second is the smallest exploratory option, requiring a fresh decision
after the gate passes. Never run these together automatically.

```powershell
python swarm_cvrp.py gate --run-id cvrp-gate-03 --live
```

```powershell
python swarm_cvrp.py pilot --blocks 10 --run-id cvrp-ce-10 --gate cvrp-gate-03 --approved-calls 360 --live
```

For the 20-block alternative precommit 20 blocks, a different study ID and 720
calls before generating anything. A five-arm live study uses five times 18 calls
per planned block. No pilot can grow into a different design on the same gate.
All downstream commands require the original gate mode, current source and
image hashes and independently reverified development evidence.

The gate limits Astra to 36 single-attempt calls, at most 240 seconds each,
within a three-hour research deadline including pauses. Stop starting calls or
cells with 90 seconds left. Cleanup and OS stalls can extend return time.
The subscription route requires an available worker image. No automatic Docker
startup or image build is permitted. Every attempt reserves up to one accounting
unit. No local ledger coordinates with the nightly allowance. Do not overlap
a scheduled allocation. Tokens, accounting units, actual quota and cash are
different quantities. Missing provider usage stays unknown.

## Isolation and evidence

Generator seed 71390541 gives unique integer locations, a central depot, capacity
80, uniform demands 2 through 18 and alternating uniform and clustered layouts
of 75, 100, 125 and 150 customers. Development has four cases per stage,
identical across blocks. Gate, pilot and full study use different streams.
Every program in a block sees the same four solver seeds. Arm order seed 317209
randomizes CE/EC pairs. For five arms, randomly relabel the cyclic shifts of
0,1,4,2,3 and their reverses. Each arm gets each position twice per ten blocks.
Each directed within-block adjacent pair occurs twice. Partial blocks are never
replaced to rebalance outcomes.

Each block has eight fresh final cases matched across arms. A disjoint stream
depends on mode, the preregistered gate ID and block. Freeze IDs before running.
No final data is constructed until every development winner is locked. Each
distinct winner and the starter are scored once per case. A temporary worker
receives one neutral input, a single-case resolver and the existing verifier.
The host independently recomputes route feasibility and rounded distance.
Store only aggregate final gains and workload. No assessment cases, paths,
per-case results or raw diagnostics enter search or the saved report. Scoring
leaves markers in both the study and the gate. Never retry after a scoring failure.

Every arm clones the cold snapshot and block reference. A follows the
[existing migration policy](swarm-experiment.md). B, C and E have private
histories, near misses, populations and routing ledgers with six turns per peer.
Only B isolates duplicate checks too. Count B overlaps after completion.
C and E both consume a slot on a cross-peer AST repeat. That eligibility signal
is shared in both. Only C receives mail. Every visit supplies up to two newly
delivered verified sources that can be adopted immediately. Source use is
self-reported. Claims, certificate rechecks and unverified suggestions are
optional. No extra communication, review or retrospective calls are allocated.

Under `runs/swarm/<id>`, inspect `manifest.json`, `snapshot.json`, peer slot
files, `development.json`, arm `final.json` and `comparison.json`. The latter's
`research` object aggregates development outcomes by operator and direction,
lists improvements over the strongest input with evidence references, separates
reported adoptions from subsequent gains and records failed, invalid and
duplicate work. Check `unequal_blocks` for counts and charges, `realized_costs`
for per-arm token and runtime differences and `next_checks` for follow-up.
The comparison keeps final contrasts and assessment workload outside that
object. No proposal reads the report. Review locally after completion. Recheck
the trusted code and ledgers before accepting a result. Checksums detect stale
files but cannot prevent wholesale rewriting by the host.

## Windows offline checks

Trusted fixtures apply scripted route reversals. A code identifier represents
a scripted proposal. No generated solver or subscription model ran. The two D
improvements were 2.743% and 2.833%. Protocol 3 accepts this spread.

| Replay | Blocks | Decisions per arm across blocks | Candidate cells per arm | C messages / reported adoptions | Primary difference |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic C/E | 10 | 180 | 720 | 180 / 170 | 0 pp |
| Synthetic A–E | 10 | 180 | 720 | 180 / 170 | 0 pp |
| Matrix A–D | 4 | 36 | 288 | 32 / 12 | 0 pp (C versus A) |

Both routing replays used 240 final cells after identical solver hashes were
counted once per case. Scripted ties test the machinery. They cannot establish
whether collaboration improves a solver.
