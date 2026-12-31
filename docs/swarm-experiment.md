# Can sharing improve a solver under the same allowance?

Protocol v1, fixed before replay. Development only. Never eligible for a claim, promotion or submission.
No scheduled task selects this mode. A fresh comparison is the unit of analysis.

## Hypothesis and design

The primary contrast is C minus A on the best qualifying development gain in each matched block.
Secondary comparisons against B and D distinguish voluntary exchange from independent search
and from simply giving one searcher more turns. Keep every planned block, including failures.
Do not extend a run based on intermediate results. A failed reference makes the block unusable.
Provider errors, interruptions and unequal realized work are reported, and bar an equal-use claim.
Do not replace missing slots. Report the paired mean and descriptive 95% percentile interval
from 2,000 seeded block resamples. A small pilot tests feasibility only. For inference, register
a fresh fixed sample size from pilot variance and a minimum effect before collecting new blocks.

| Arm | Search policy |
| --- | --- |
| A | Current three islands, including global elite migration after each valid admission |
| B | Same local selection, no migration or inter-island history |
| C | Three islands with optional asynchronous mailbox access, no automatic migration |
| D | One local population gets every decision, no migration |

In island_evolution.py, plan chooses island i modulo 3. Descending selection gain (median
fallback), then ascending file hash breaks ties. Mutate the first parent, except on odd i
with two available, when the weaker of the top two precedes the better in crossover.
admit keeps three distinct hashes per island and copies the **global** best to the
admitting island's clockwise neighbor, even if the admitted candidate missed the
improvement gate. In loop.py paired providers share a frozen plan before admission.
Here all arms use one pinned generator per decision, the same development-only history
projection and the same exact checker. A preserves the selection and migration policy.
This isolates a search-policy comparison from full nightly review and confirmation.

Freeze a cold evidence snapshot once (incumbent bytes, AST fingerprint, reference scores,
empty history and near misses). Copy it into every arm and replicate, including a private
copy per B and C peer. Never read ambient problem history, retrospectives or routing journals.
B partitions calls by turn in advance, with private breakers, fingerprints, near misses
and selection. Cross-peer repeats in B must be evaluated independently. Compute overlap
only after the block ends. C has private histories and routes, a host AST duplicate filter
and optional mail. A shares its own arm history and migration. D has one history.

Each block freezes one incumbent and one reference evaluation, three consecutive development
seeds per size (2, 3, 4), one model, image, time per cell, one solver worker and the same
decision and evaluation ceilings. Rotate execution order across blocks. No refill for a
duplicate, unavailable call or invalid program. Compare actual calls, input/output usage,
evaluated cells, wall time, solver seconds and communication bytes alongside the caps.
The reserve is an accounting unit, not a measurement of subscription quota or cash.
Review, retrospective and confirmation calls are zero for every arm. Verification requests
can recheck stored certificates only. Charge their time separately. No feedback from later gates.

Use evaluation.compare_paired with the plugin Pareto policy, minimum gain 0.0001,
three seeds, no failing or regressing cell and positive bootstrap lower bound. Report
the best qualifying candidate's median ranks by size, falling back to the incumbent at zero
gain, and time to first qualifying improvement (missing if none). Also report unique fully
valid programs, AST repeats and invalid attempts. Never splice winning sizes across candidates.
Replay is a scripted equipment check, never a test of the research hypothesis.

## Prior work and router choice

[Jha et al., s³ v2](https://arxiv.org/abs/2611.08615v2) and the
[project description](https://scalingswarms.com/) motivate letting peers choose when to
read, communicate and specialize. There is no reinforcement learning, training, claim of
reproduction or transfer of their effect sizes. Here the mail is asynchronous but model
dispatch is serialized to make resource allocation auditable.

Reviewed [Spool at 22f5e67](https://github.com/matt-quant-heads-io/spool/tree/22f5e670796963a731e568e285d861bd8c1c8166)
(MIT, copyright 2026 matt-quant-heads-io). The Rust protocol checks board versus recipient
lists, permissions, self sends, duplicates, fan-out and bounded reads. The router uses a
128-entry reply channel and inference permits. The Python harness binds sender and inbox
owner, drains stdin and matches replies to futures. swarm.yaml sets protocol choices,
channel access and limits. tests/test_harness.py and tests/test_protocol_config.py exercise
private reads and offline replay, including a real router in the configuration tests.
Those are useful patterns. At three peers and at most one send per decision, the local
checkpoint already serializes writes and needs to bind admissions, budget and ancestry
atomically. A second process would still require that work. No measured advantage justifies
the binary, service or inference stack. No Spool source or dependency is incorporated.

## Reproduce offline

From the repository root with the existing Python 3.12 development setup, run

```powershell
python swarm.py --strategy all --replicates 4 --calls 9 --seconds 5 --run-id matrix-replay-01
```

Use a new ID with `--strategy A`, `B`, `C` or `D` for a diagnostic. To stress isolation, run

```powershell
python swarm.py --strategy all --replicates 4 --calls 9 --seconds 5 --overlap-stress --run-id matrix-overlap-01
```

Start `python dashboard.py --port 8877` and open [Island comparison](http://127.0.0.1:8877/swarm).
Choose a saved experiment, strategy and block. Expand a slot for its ancestry, mail and receipt.
The dashboard can only replay the fixed offline fixture. Run `python scripts/check.py --offline`
for tests. The normal repository check can download public CVRP and MIPLIB fixtures on first use.

### Observed replay

The trusted plugin fixture pads the 3 × 3 starting certificate with three zero terms.
The schedule removes padding, repeats one AST and supplies an invalid tensor once per block.
Loop.evaluate_matrix and the exact integer checker evaluate each certificate. Proposal code
is inert. A donated parent changes the proposal while the scripted outcome stays fixed.

Across four blocks, 144 slots finished. Every arm went from 7 / 29 / 49 to 7 / 26 / 49,
first improving in slot 1. Each evaluated 288 candidate cells plus nine common reference
cells per block. Unique counts sum distinct valid programs within each block.

| Arm | Matrices | Unique valid | Skipped repeats | Invalid | Messages | Adoptions | Rechecks | Mean gate gain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 32 | 28 | 4 | 4 | 0 | 0 | 0 | 13.04% |
| B | 32 | 28 | 4 | 4 | 0 | 0 | 0 | 13.04% |
| C | 32 | 28 | 4 | 4 | 32 | 12 | 24 | 13.04% |
| D | 32 | 28 | 4 | 4 | 0 | 0 | 0 | 13.04% |

The score change is 3/23 against the plugin reference. All paired contrasts were zero,
giving [0, 0] descriptive intervals. This says nothing about uncertainty for a real model.
C used 55,113 coordination bytes (UTF-8 instructions, inbox views and parsed actions).
Prompt totals also include parent source. All arms used zero solver seconds, model calls,
subscription units and cash. Time to a real gain and gain per unit are undefined in replay.

In the stress fixture, slot 2 repeated the first peer's AST. B evaluated 32 matrices
versus 28 for each other arm. Four cross-peer overlaps were counted after B completed.
The output flags unequal work. Exclude this diagnostic from matched effect estimates.

### Receipts and recovery

Under `runs/swarm/<run-id>/`, manifest.json binds settings, matrices, model, source hashes
and image identity. snapshot.json binds the cold start. Each peer stores slot.json checkpoints,
candidate files, outputs and development.json hashes. final.json binds the population, mail,
cursors, leases, slot hashes and accounting. comparison.json holds the traces, usage and
matched deltas. These ignored directories have no champion or publication path.

Repeat the identical command to resume. A writer lock serializes reservations and claims.
Started slots remain consumed. Recovery reconstructs the board and population from accepted
slots, checking prompts, hashes and exact certificates. A lost reference or damaged evidence
stops the experiment. Retain the directory and disclose the failure. Checksums cannot protect
against a host that rewrites every receipt. One development replay stopped when failure
classification read the raw cells instead of scored rows. The table uses the full corrected run.

Mail retains 18 messages, at most one send per slot and the six newest readable entries per
visit. Peers opt in to read next visit. Only a delivered valid candidate can be checked or
adopted. Adoption adds a visiting parent for one proposal. Claims last through the owner's
next visit. Suggestions are unverified. Failed matrices expose only a development receipt,
direction and host-supplied category. No raw notes, logs or seeds enter mail. The adapter
refuses a changed or private matrix split.

## Pending subscription pilot

**Requires separate human authorization.** Use an approved compute window, existing worker
image and logged-in subscription CLI. There is no automatic Docker startup or image build.

```powershell
python swarm.py --subscription-pilot --strategy all --replicates 2 --calls 9 --seconds 5 --run-id matrix-pilot-01
```

Allow up to 72 single-attempt Astra generations, 648 candidate cells and 18 shared reference
cells at five solver seconds each. Worker overhead and model time are additional. The
experimental reservation is 0.15 units per attempt, 1.35 per arm per block and 10.8 total.
The runner checks the matrix slot and family ceilings. It does not debit a running nightly
job. The OpenAI CLI does not report a dollar cost here. This chosen accounting weight cannot
cap subscription quota. Compare observed tokens and failures separately. Live cash is unknown.
The route is pinned, but a CLI receipt cannot independently attest backend identity.

**Refine before adoption.** Shared throttling, prompt lengths, serial dispatch and the C
duplicate filter can confound comparisons. Separate duplicate suppression from communication,
randomize balanced order, preregister power and replicate on new tasks before a research claim.
For CVRP, use frozen development cases and the feasibility and distance checker without access
to sealed cohorts. Other plugins need their own scoring and validity contracts. For Practical
Systems, compare one offline scheduling or routing decision with its existing tool under human
review. A benchmark gain alone establishes no operational benefit.
