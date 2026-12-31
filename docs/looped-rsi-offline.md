# Population consolidation: offline mechanics pilot

Inspired by [Looped-RSI (arXiv:2612.47265)](https://arxiv.org/abs/2612.47265),
not a reproduction of its self-improvement result. The transferable hypothesis
is that a separate synthesis step can exploit partial information across a
population, even when a complete candidate fails. The trusted discovery harness,
budget, verifier, promotion gate and release policy are **not** proposal artifacts.

## Reproduce the fixture

From a clean checkout using Python 3.10 or newer:

```sh
python -B population_consolidation.py
python -B -m unittest discover -s tests -p test_population_consolidation.py -v
```

This runs only built-in integer-factor data through the existing exact tensor
verifier and paired development gate. It makes zero model calls, executes no
generated solver, opens no network connection and writes no run or release state.

| Fixed input | n=2 | n=3 | n=4 | Complete feasible? |
|---|---:|---:|---:|---|
| Frozen verified parent | 7 | 27 | 64 | Yes |
| Rejected candidate A | 7 | 26 | infeasible | No |
| Rejected candidate B | 7 | infeasible | 49 | No |
| Control: retain parent | 7 | 27 | 64 | Yes |
| Treatment: target-local composition | 7 | 26 | 49 | Yes |

Both arms derive from the same snapshot and share 27 development cells (9 per
artifact, using three repeated deterministic cells per target). Each receives
one final independent assessment of 9 cells. Both rejected sources fail all
three cells for one target, making them ineligible for verified-parent status.
Only their independently verified, strictly improving lanes enter the synthesis
packet. The treatment's reverified output passes the unchanged per-target
Pareto gate; the control ties and does not pass. Neither arm beats the tracked
reference ranks of 7/23/49. These are known decompositions, not new discoveries.
Repeated deterministic seed labels establish only reproducibility of the fixture,
not statistical independence or robustness on unseen targets. The control is
scripted rather than an equally capable model baseline. The fixture does not
simulate peer messages, run an improver model or demonstrate recursive improvement.

The public repository at the time of this pilot contains 15 legacy tracked
`nightly/runs.jsonl` summaries, including scores and absolute historic paths,
but not a frozen content-addressed candidate/parent/paired-cell receipt for
each rejected population member. The two tracked MIPLIB candidate lists are
empty. The committed best solvers are not a substitute for the missing evidence.
No historical solver is executed or reconstructed; the replay is fixture-only.

## Bounded proposal/evidence contract

The packet contains one fully development-verified **data artifact** reference,
its hash, the frozen development matrix, reference-table hash, threshold,
bounded source outcomes and positive per-target receipts. A source receipt
binds candidate hash, factor hash, target, complete matched verified cell count,
gain and global failure count. A global rejection is never itself evidence of
validity; exact verification is recomputed. Rejected fully feasible candidates
are different from partially verified candidates and may still qualify under the
existing island policy. This fixture uses no executable parent path and never
calls population admission or mutates the real evolutionary population.

A production proposal would be a separate, schema-checked request to change
**only** solver artifacts, naming a verified parent plus explicit evidence and
proposed change; it could not change verification code, execution permissions,
resource limits, records, datasets, scheduler, holdouts or promotion rules.
Candidate output must be independently reverified and hash-bound; missing,
duplicate, stale or scope-mismatched evidence must fail closed. The fixture
packet is created and consumed in one trusted process, not an authenticated
wire format. Its digest detects accidental mutation, not a malicious host.
No raw factor payload, candidate executable path, prompt, transcript, or
confirmation/holdout results enter the packet. A future external synthesizer
would receive only individually authorized bounded development artifacts.

## Proposed future matched-budget ablation (not implemented here)

Reuse the isolation and precommitment principles of the **closed unmerged**
CVRP swarm protocols in [PR #14](https://github.com/ucsandman/discovery-loop/pull/14)
and [PR #15](https://github.com/ucsandman/discovery-loop/pull/15). Avoid reviving
or duplicating those branches: their C versus E contrast isolates peer
messaging with matched duplicate suppression, and their offline scripted replay
was a tie. This pilot isolates population consolidation; it does not test swarm
coordination or prove a gain from a larger agent fleet.

Before any live trial, prove replay provenance for real evidence, choose a
non-saturated task, fix clocks and total call/token/solver/verification budgets,
source/artifact caps and the exact number of matched blocks, and get a separate
authorization. Compare four arms from identical frozen initial state:

| Arm | Peer collaboration | Periodic bounded consolidation |
|---|---|---|
| A | No | No |
| B | Yes | No |
| C | No | Yes |
| D | Yes | Yes |

Keep isolated roots for all arms and blocks. A and C must isolate peer histories,
fingerprints, near-misses, routing, parent choice and eligibility signals;
observe duplicate work only after completion. C's synthesis receives only the
approved end-of-round population packet at the preannounced time; it must not
broadcast intermediate peer decisions. B and D use the same explicitly
authorized, bounded messaging protocol. Within each peer condition, match
duplicate policy, order, initial state, total time and total budget. A
consolidation call consumes an ordinary call slot: give the no-consolidation
arm the equivalent opportunity to search, and charge packet construction,
verification and failures. Never repair a missing or unequal arm by adding
replacement blocks, retrying after looking at final results or relaxing a cap.

Freeze the development winners, then evaluate unchanged, separately isolated
final cases once under the existing exact verifier and matched evaluation rules.
No final evidence enters generation. For tasks without a sealed final set,
label conclusions repeatability only. Primary comparisons: final verified
quality at matched total budget, C−A for consolidation without peer messaging,
D−B for consolidation with peer messaging, and B−A for messaging. Report
D−C and the interaction; use paired block uncertainty, not cell-level pseudo-
replication. Quantify verified descendant fraction, net quality gain including
invalid descendants, unique valid artifacts per budget, duplicate effort,
communication/packet overhead, and failure counts. Separately score the
synthesizer by verified **descendant** quality and validity, never its own
self-reported improvement. Stop on unmatched budgets or missing receipts; no
new production schedule, self-modifying harness, verifier edits, release
publication or autonomous deployment is part of this proposal.
