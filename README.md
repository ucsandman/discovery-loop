<div align="center">

# Discovery Loop

**A local optimization research lab with subscription-only model routing.**

[![arXiv 2609.05093](https://img.shields.io/badge/arXiv-2609.05093-b31b1b?logo=arxiv&logoColor=white)](https://arxiv.org/abs/2609.05093)
[![Verify research pipeline](https://github.com/ucsandman/discovery-loop/actions/workflows/verify.yml/badge.svg)](https://github.com/ucsandman/discovery-loop/actions/workflows/verify.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Docker workers](https://img.shields.io/badge/Workers-Docker-2496ED?logo=docker&logoColor=white)
![Subscription CLI](https://img.shields.io/badge/Models-Subscription_CLI-526B4E)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

[Paper](https://arxiv.org/abs/2609.05093) · [Quick start](#developer-setup) · [How it works](#how-an-experiment-works) · [Results](#published-result-circle-packing) · [Claim Notary](#claim-notary) · [Nightly routine](#nightly-integration) · [Prize Hunt](#prize-hunt) · [Documentation](docs/README.md) · [Contributing](CONTRIBUTING.md)

</div>

> **Published result:** [*LLM-Guided Program Evolution for Circle Packing: Breaking 10 Packomania Records for $28*](https://arxiv.org/abs/2609.05093) (arXiv:2609.05093). Discovery Loop improved the best-known solutions for **10 values of N in the range 101–114** on the Packomania [csqv benchmark](https://www.packomania.com/csqv/csqv.html), by **2.4%–5.4%** over prior records, all within **15 iterations** and at a total LLM cost of **$27.72**. The results were independently reviewed and accepted by Packomania. See [Published result: circle packing](#published-result-circle-packing).

A local research lab for improving optimization solvers. A configured subscription route selects among Fable, Opus, Astra and Sol; isolated workers execute proposed programs; independent mathematical checks and matched-seed experiments decide what survives. Benchmark progress is kept separate from claims of real-world benefit.

![Discovery Loop dashboard showing nightly status, allowance controls and evidence for morning review](web/dashboard-proof.png)

*The local dashboard with real run data. Historical results are labeled unvalidated; the preview is not evidence of a confirmed discovery.*

| Capability | What it gives you |
| --- | --- |
| Independent proposals | The scheduled trial records Fable, Astra or paired requested arms; paired work starts from the same frozen development brief and cross-reviews promising candidates. Matrix multiplication also evolves verified solver programs across three bounded, run-local islands. |
| Reproducible comparisons | Matched targets and seeds, independent feasibility checks and a recorded immutable worker image. |
| Bounded overnight work | A shared allowance, checkpoints, pause controls and an explicit deadline. |
| Human review | Evidence inspection and approvals bound to exact files, with no automatic publication. |
| Prize bookkeeping | A curated registry of public challenges with dated evidence, scored against each other, plus measured scaling toward the real target sizes and what each research direction cost. Nothing is submitted or claimed. |

> **Release status:** The pipeline and dashboard are implemented. The operator installation activated the Windows research, morning-integration and dashboard tasks on 2026-09-05, with rollback backups. New installations still preview before applying task changes. The dashboard can prepare one fresh synthetic CVRP cohort for a one-use release check; it does not do so automatically, and the result is not a validated real-world impact claim.

## Published result: circle packing

The one problem that has cleared external review is circle packing. Discovery Loop evolved a solver for the Packomania **csqv** benchmark (variable-sized circles in a unit square, maximize the sum of radii) and improved the best-known solutions for **10 values of N**: 101, 102, 103, 105, 106, 107, 108, 109, 111 and 114. Gains ran **2.4%–5.4%** over the prior records, reached within **15 iterations**, at a total LLM cost of **$27.72**.

The solutions were submitted to and accepted by [Packomania](https://www.packomania.com/csqv/csqv.html), the long-running database of best-known circle packings. Packomania reference [14] credits *"Wes Sander, MoltFire, discovery-loop and private communication, September 2026."*

| Resource | Link |
| --- | --- |
| Paper | [arXiv:2609.05093](https://arxiv.org/abs/2609.05093) ([PDF](https://arxiv.org/pdf/2609.05093)) |
| Benchmark | [Packomania csqv](https://www.packomania.com/csqv/csqv.html) |
| Accepted solutions | [`best/`](best/) (Packomania `.pck` submission files) |

This is the only domain in the repository with an externally accepted, published result. The other problem plugins (`miplib_heur`, `miplib_open`, `pglib_opf`, `cvrp`) remain benchmark-only and are explicitly treated as unvalidated; see [Problems](#problems) and the [research portfolio](docs/RESEARCH-PORTFOLIO.md).

## Claim Notary

AI now produces optimization claims faster than anyone checks them. The [Claim Notary](docs/NOTARY.md) re-checks
other people's circle-packing claims with two verifiers that share no code (the plugin's float verifier and an exact
integer-arithmetic one), and publishes a receipt for each: what was claimed, every check, the exact file by hash,
and what the receipt does not show. Anyone can re-run a receipt with `python notary.py verify-receipt`, and every
receipt is re-derived on every push and every night.

The [registry](receipts/README.md) holds 45 receipts. Our own paper was checked first: all 10 rows of its results
table hold. Of 23 outside claims, 9 do not hold (8 of Hyra's records cross the square's edge by up to 7.7e-10 and
overlap, and one N=104 file misses by 2.1e-12 in squared distance), and 9 cannot be decided because no coordinates were published.
The pass/fail bars were [committed before the first check](docs/notary-prereg.md). To ask for a receipt, open a
[receipt request](https://github.com/ucsandman/discovery-loop/issues/new?template=claim-receipt.yml).

## Morning review

Open **dashboard.cmd** on Windows, or visit **http://localhost:8766** when the dashboard is running. **http://localhost:8766/morning** is the morning brief: what ran last night, every idea tried with its median gain, the analyst verdict, whether anything is publishable, the full run history, and an *awaiting publication* list built from that history. `scripts/install-morning-task.ps1 -Apply` registers `discovery-loop-morning`, which opens that page in the default browser every day at 07:00.

The dashboard shows completed work, incomplete stages, legacy observations, paired evidence, honest coverage of the 14-night model comparison, and a validated local snapshot of the [ARC-AGI-N](https://github.com/yorkeccak/arc-agi-n) problem atlas. Matrix-multiplication evidence also shows the three solver-program islands, their occupancy, and each candidate's mutation or crossover ancestry. Other plugins are labeled as having islands disabled. You can search the atlas, distinguish executable benchmark missions from questions that still need a plugin and verifier, enable or disable a mission, choose which admitted mission runs first next night, inspect evidence, and queue approval for an exact release. Continue clears a pause request; it does not start a new run. Approval is local and does not send messages or push results.

Historical scores remain visible as **unvalidated**. In particular, the earlier power-grid improvement depended on numerical tolerance and is not treated as a scientific discovery.

“Mark for morning review” saves a human review bookmark and includes the problem in the morning report. It does not launch an extra model call.

The release-evidence section can freeze the current CVRP incumbent or a validated CVRP candidate together with the seed baseline, then generate six private synthetic instances: uniform and clustered cases with 50, 100 and 150 customers. Evaluation runs each solver on two identical private seeds in the existing offline Docker worker, for 24 runs and 48 configured solver seconds. The cohort is consumed before the first solver starts, so a crash, partial result or closed browser cannot turn into an adaptive retry. The dashboard shows only hashes, matched objectives, outcomes, failures and completed volume; it never shows instance data, seeds or raw solver output.

This check is descriptive synthetic evidence. It is not unseen public-benchmark proof, a world record or publication approval. It does not feed prompts, retrospectives, population selection or automatic promotion.

## Developer setup

Clone this repository and open a terminal in its root. Requires Python 3.12, Docker with Linux containers, and the locally installed Claude and Codex CLIs authenticated through their subscriptions.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
docker build -f worker.Dockerfile -t discovery-loop-worker:local .
python dashboard.py --open
```

<details>
<summary>Linux / macOS setup</summary>

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
docker build -f worker.Dockerfile -t discovery-loop-worker:local .
python dashboard.py --open
```

Windows and Ubuntu run in CI. The macOS commands use the same Python environment; macOS is not in the CI matrix.

</details>

Use the activated virtual environment for the commands below. If PowerShell blocks activation, run `.venv\Scripts\python.exe` in place of `python`.

Runtime and worker dependencies are pinned. No API key is required. Provider preflight rejects API-key authentication and does not silently fall back to API billing. The registry maps Fable and Opus to the Anthropic subscription CLI, and Astra and Sol to the OpenAI subscription CLI; tools and external integrations are disabled for those calls.

The default nightly **research allowance is 105 accounting units**, shared across generation, reviews and retrospectives. This is not a cash budget. Claude's reported API-equivalent cost is an estimate of usage; Codex calls without a dollar estimate conservatively consume their reservation. Calls and token usage are retained. Subscription rate limits still apply.

## Running research

```powershell
python night.py --dry-run
python night.py
python night.py --resume
python loop.py --problem cvrp --provider paired --iters 1 --budget 8 --no-publish
python loop.py --problem cvrp --provider astra --eval-only --no-publish
python loop.py --problem cvrp --provider fable --routing auto --model-chain astra sol opus --disable-family anthropic --iters 1 --budget 8 --no-publish
python trial_report.py
python arc_catalogue.py refresh --source ..\arc-agi-n
```

All normal research runs stop at local evidence. `--no-publish` remains a compatibility flag and makes that intent explicit. Manual loop runs receive separate run identifiers; `--run-id` and `--ledger` connect scheduled work to a shared night. Per-invocation iteration and allowance limits do not count old runs. Resume preserves the existing night's ledger.

A small development-only probe can select `--targets`, lower `--time`, and set `--wall-minutes`. Such a probe is not a claim of performance at the standard benchmark budget. Confirmation requires at least three distinct matched seeds.

`matrix_multiplication` opts into bounded solver-program islands inside the same `run_research` command. A run keeps three islands with no more than three independently development-verified program files each. Mutation uses one verified parent; when two distinct parents are available, alternating iterations can use governed crossover. Parent choice and the full prompt are frozen before paired providers run, and resume validates their hashes. These are populations of complete `solver.py` programs, not the `--workers` processes a solver may use internally. The current incumbent emits rank 26 for n=3 while the plugin's reference rank is 23; island membership is research continuity, not a record claim.

### Optional solver coordination experiment

Run the scripted D gate, then compare sharing with duplicate suppression alone offline.

```powershell
python swarm_cvrp.py gate --run-id gate-ce-03
python swarm_cvrp.py pilot --blocks 10 --run-id pilot-ce-03 --gate gate-ce-03
```

Open **Compare island strategies** in the dashboard for the saved gate, development
review, allocations and ancestry. See the [synthetic CVRP protocol](docs/cvrp-swarm.md)
for thresholds, cost planning and the primary comparison of sharing versus identical
duplicate suppression. The [matrix replay](docs/swarm-experiment.md) checks equipment
only. Neither experiment runs on the nightly schedule or promotes a solver.

## Sourced mission intake

`arc_catalogue.py` reads `data/atlas/*.json` from a local ARC-AGI-N checkout. It does not pull Git, run upstream code, fetch source URLs, or copy card starter prompts into model requests. Each import validates file count, size, IDs, fields and public HTTPS source URLs, then writes a content-hashed snapshot under `runs/arc/`. The snapshot records the Git revision, whether the atlas has local changes, and a raw source-content hash. A failed refresh retains only a previously hash-validated snapshot and marks it stale; with no valid snapshot, the legacy benchmark schedule remains available.

### Optional sibling workbench

The companion checkout is optional. Place the repositories side by side so the default source path resolves predictably:

```text
workspace/
  discovery-loop/
  arc-agi-n/
```

Install and build ARC-AGI-N by following its [local setup](https://github.com/ucsandman/arc-agi-n#run-locally), then refresh Discovery Loop's local snapshot:

```powershell
Set-Location ..\arc-agi-n
pnpm install --frozen-lockfile
pnpm build
Set-Location ..\discovery-loop
python arc_catalogue.py refresh --source ..\arc-agi-n
```

`pnpm build` uses ARC-AGI-N's local configuration; keep its credentials in its ignored `.env.local` as that project documents. To keep both local servers available after sign-in, preview the Discovery Loop task changes with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-night-tasks.ps1`. The preview registers nothing. It reports whether the sibling checkout has the required production build and Node dependency before `-Apply` can register the loopback-only ARC task. See [ARC scheduled integration](docs/ARC-SCHEDULES.md) for task behavior and rollback.

A card is executable only through a reviewed static binding to an existing problem plugin, baseline, independent verifier, development/confirmation split, success criterion, resources and slot budget. The initial bindings are `cvrp-budgeted-routing` to `cvrp` and `mip-budgeted-primal-heuristics` to `miplib_heur`. Every other imported card is visible as **needs setup** and cannot create code, a plugin, a verifier, or a remote action. Disabling an admitted mission skips its matching research slot on the next night. Choosing one moves its slot first and records the night as an order override, outside the clean scheduled comparison.

ARC may link to the local dashboard with `http://127.0.0.1:8766/?arc_problem=<validated-id>`. The query contains only an ID; the dashboard resolves all displayed data from the validated local snapshot. Catalogue freshness and the source card's review date are shown separately from current literature status, which Discovery Loop does not claim to have independently checked.

## Model routing and trial identity

The model registry has four execution identities: Fable and Opus are Anthropic-family models; Astra and Sol are OpenAI-family models. A requested trial arm and the model that actually completed a call are separate fields. The 14-night schedule remains a historical Fable/Astra/paired experiment; it is not a four-model ranking.

The default `scheduled` policy preserves that assigned arm. For a single requested arm, it tries the requested model, then another configured model in that family, then configured models in the other family. The default configured chain is `opus, astra, sol`: every Claude call runs on Opus 5 at `--effort xhigh`, and Fable stays registered but off the chain because it costs twice as much per token and, on 2026-09-16, 11 of 24 Fable generation calls died on the $2 per-call cap. An arm label names a family; the chain decides which model that family runs on, so the Fable arm executes on Opus without counting as a fallback. The nonadaptive `ordered` policy follows its configured chain exactly for generation, critique, and retro, regardless of the requested arm. A `paired` request creates the two independent Fable/Astra proposal streams; other policies are `auto`, `openai_only`, `anthropic_only`, `astra_only`, and `fable_only`. The schedule and dashboard accept `policy`, `chain`, and `disabled_families`; CLI overrides are `--routing`, `--model-chain`, and `--disable-family`.

For a fixed operational run that must try Astra, then Sol, then Opus and never Fable, use `python night.py --run-id YYYY-MM-DD --routing ordered --model-chain astra sol opus`. This override is recorded and is not eligible for the scheduled formal-trial comparison.

Every physical attempt is recorded. Authentication or unavailable errors open a family breaker; quota, usage-limit, or model-unavailable errors open a model breaker. Breakers that describe a condition which clears on its own expire on a timer: usage and quota limits after an hour, timeouts and capacity errors after twenty minutes, while authentication and model-unavailable hold until a person intervenes. When every route sits behind an expiring breaker, a generation waits for the first one to reopen instead of ending the slot, and only while the deadline still leaves room. The per-run routing journal survives research, review, retro, and resume. A malformed or invalid candidate is a result for evaluation, not a reason to switch models. A CLI that stops itself at its per-call cap is reported as a budget stop, not a transport failure, and is not retried under the same cap. Started attempts reserve and settle allowance, including failed attempts; a call the provider refuses before it generates anything, and every skipped route, consume no allowance. If no enabled route is available, the stage stops with a routing failure rather than using an API key or an unrecorded fallback.

A clean formal-trial row requires completed research and retro stages, the configured assignment, eligible routing, and at least one recorded successful physical generation call that matches the requested arm. Zero-call slots, critique-only success, fallbacks, overrides, non-trial work and validation are descriptive operational evidence only. The report covers all 28 configured track-slots from the 14-night schedule, distinguishes attempts from successful physical calls, prefers the canonical `-scheduled` record when a dated duplicate exists, and labels the cycle partial until every slot is present and completed. Historical evidence without routing metadata remains `historical_unverified`. See [Operations](docs/OPERATIONS.md#routing-and-recovery) for recovery details.

## How an experiment works

```mermaid
flowchart TD
    N[Nightly plan and shared allowance] --> B[Frozen development brief]
    B --> F[Fable proposal]
    B --> A[Astra proposal]
    F --> W[Isolated Docker evaluation]
    A --> W
    W --> R[Cross-review]
    R --> C[Matched-seed confirmation]
    C --> E[Local evidence and lineage]
    E --> H[Human dashboard review]
    H --> P[Separate approved publication]
```

1. Freeze the incumbent, inputs, comparison scope and resource limits.
2. Give Fable and Astra the same development brief in paired mode. They do not see each other's initial proposals. The route records which configured model actually executed every call.
3. Run incumbent and candidates in identical restricted workers; recompute objectives and feasibility outside generated code. A candidate is raced: it must stay ahead on a cheap prefix, then on the first seed, then reproduce its advantage on each further development seed, and it is only called promising once its paired median gain clears the minimum effect with a 10th-percentile bootstrap bound above zero. A candidate that stops early costs the night one stage instead of the whole matrix, and the incumbent pays for a replication seed only when some candidate reaches it.
4. Cross-review promising candidates, and review losing ones: a crash or a near miss gets one bounded post-mortem call whose named mechanism becomes that candidate's negative result. Model opinions never override mathematical checks.
5. Confirm the best candidate on a separate target/seed matrix, requiring a minimum median effect, zero candidate failures, and no increased failure rate.
6. For general MIP heuristics, compare against a freshly executed HiGHS baseline in the same worker environment before making a baseline-superiority claim.
7. Preserve evidence and confirmed lineage for subsequent nights. Feed only development observations and sanitized lessons into future generation: each candidate's per-target outcome rather than one scalar, the same gains rolled up per algorithm family, the diffs of this run's measured near misses, and the incumbent's own search curve when a solver reports one.

Known benchmark targets remain labeled previously exposed. The existing MIP heuristic holdout is reusable confirmation data, not a sealed generalization test. Matrix multiplication confirms on the same development targets under fresh seeds, which measures solver repeatability rather than unseen generalization. The optional CVRP release cohort is generated only after its candidate and baseline are frozen, stays under the ignored `runs/sealed-release/` tree, and can be evaluated once. Because its six cases are synthetic rather than public benchmarks or operational data, it supports only the bounded descriptive comparison shown in the dashboard.

## Problems

| Plugin | Purpose | Scientific checks |
| --- | --- | --- |
| cvrp | Capacitated vehicle routing | Exact rounded distances, customer coverage and vehicle capacity |
| miplib_heur | General primal heuristics, 16 development and 10 reusable holdout instances | Original MPS feasibility, proven-optimum gap, fresh worker baseline comparison |
| miplib_open | Open mixed-integer programs | Original bounds, integrality, row activities and objective |
| miplib | Legacy open-instance experiments | Original MPS and uncertainty-aware record comparison |
| pglib_opf | AC power-flow validation; opt-in 2,000+ bus cases (`LARGE_TARGETS`) for manual `--targets` runs | Original-case residuals at 1e-8, baseline rounding uncertainty and reference polishing |
| matrix_multiplication | Exact bilinear rank search | Exact tensor-identity verification; a verified rank below the best known is a benchmark record |
| circle_packing | Geometric optimization | Finite values, containment, separation and an explicit improvement margin |
| ecc_prize | Elliptic-curve discrete logarithm ladder on generated 24–48 bit prime-field curves | Independent scalar multiplication recomputes `k·P` and compares it with `Q` |
| hash_collision_prize | Collision search on salted, truncated digests (28–44 bits) | Independent re-hashing of both messages, distinctness and length limits |

The default nightly trial focuses on routing and general optimization, with a validation-only power-grid stage. See [research portfolio](docs/RESEARCH-PORTFOLIO.md) for intended beneficiaries, success measures, and evidence needed before claiming practical benefit.

Problem helpers use isolated package namespaces. Legacy solvers can still import their documented local helpers inside workers.

## Prize Hunt

Prize Hunt is the bookkeeping layer that decides which public challenge, bounty or record table is worth research allowance, and what a result there would mean. `data/prizes.json` is an operator-curated registry: every amount, deadline and "still open" sentence is quoted from a public page with a dated evidence file beside it. `prize_scoring.py` compares entries on one axis, `prize_scaling.py` fits the measured ladder and extrapolates to the real target size, and `prize_economics.py` reports what each research direction cost and which ones to stop.

Nothing here submits, claims, emails or spends anything. Prize amounts are quoted wording, not expected income, and no result is ever described as won. Executable work comes only from the reviewed bindings in `prize_registry.PRIZE_BINDINGS`, in code: editing the JSON changes what is displayed, never what is run. Two plugins, `ecc_prize` and `hash_collision_prize`, give the two hardest categories a local authorized ladder to measure; the real challenge instances are metadata only, and a ladder result measures search machinery rather than progress toward them.

```powershell
python prize_registry.py refresh
python prize_registry.py list
python scripts/research_ledger.py audit
```

The prize board, the allocation queue and the per-direction economics are at **http://localhost:8766/prize** when the dashboard is running. The nightly `prizes` block in `night.json` ships disabled, so a default night schedules exactly what it scheduled before; `python night.py --dry-run` prints the prize summary either way.

`research_ledger.py audit` lists every finished run whose retrospective never ran and the command that closes the gap, so a hand-launched experiment still teaches the next one (`docs/OPERATIONS.md`, Run ledger). `refresh` re-validates the registry and writes the snapshot under `runs/prizes/`; `list` and `show <id>` read that snapshot. `check-sources` is the only registry command that uses the network, and it only re-checks URLs already in the file. `prize_intake.py add <url>` fetches one operator-typed page into a candidate file that an operator must approve by hand. See [Prize Hunt](docs/PRIZE-HUNT.md) for the schema, the scoring maps, the safety rules and the first-experiment command.

## Post-loop dashboard

Every `smart_loop.py` run (matrix multiplication, circle packing) automatically
emits a dashboard next to its `--out` file when it finishes:

| File | Contents |
| --- | --- |
| `loop_summary.json` | Facts the loop knows: target, seed, budget, status |
| `loop_report.json` | Tried / learned / recorded / next-loop / record-break / publish |
| `next_loop.json` | Suggestions the next run reads before planning |
| `dashboard.html` | Self-contained human-readable dashboard (no external assets) |

The publish section recommends outreach only when a record breaks **and** exact
verification passes **and** the breaker survives — and even then it only writes
DRAFT files under `<run_dir>/publish/` (submission payload + cover note, or a
paper skeleton). Nothing is ever sent automatically; outreach needs explicit
approval. Per-problem publishing bars, clearinghouses, and contacts live in
`problems/<problem>/contacts.json`.

Circle-packing alerts use the [Packomania sum-of-radii table](https://www.packomania.com/csqv/txt/sumradii.txt).
Run `python problems/circle_packing/records.py` to refresh the values and UTC check time together.
The dashboard ignores the old baseline saved in a run and rechecks the decimal coordinates with
the exact verifier. A missing, invalid or more than seven-day-old snapshot suppresses alerts and
logs a warning. The four false positives from December 2026 are preserved by size and score in
`problems/circle_packing/retired.json`. A better packing at the same size can still qualify.

Supporting scripts:

- `scripts/loop_report.py` — build the dashboard; `--dir` regenerates one for an old run
- `scripts/publish_draft.py` — draft generation for verified record breaks
- `scripts/dead_ends.py` — repo-wide ledger of failed approaches (`list`/`check`/`record`); matching entries are injected into every night's candidate prompt automatically
- `scripts/schedule_night.py` — scores problems by expected information gain; orders non-trial night slots and records the advisory allocation
- `scripts/detached.py` — `status` prints the dashboard path when one exists

## Nightly integration

`night.json` controls a nine-hour window, per-slot and per-call limits, a local ARC snapshot refresh, and a 14-night counterbalanced Fable/Astra/paired trial. The runner uses an exclusive lock, checkpoints, heartbeat, pause handling, process-tree timeouts and explicit zero-work/partial/failure statuses. Installed `--scheduled` runs use `<local-evening-date>-scheduled`; this prevents a completed manual date-named run from suppressing the scheduled night while retaining the logical date for trial assignment and morning reporting.

| Stage | Maximum time | Research allowance | Retrospective allowance |
| --- | ---: | ---: | ---: |
| Routing research | 180 min + 30 min retrospective | 40 | 5 |
| General MIP heuristic research | 180 min + 30 min retrospective | 40 | 5 |
| Matrix-multiplication rank search | 70 min + 20 min retrospective | 12 | 3 |
| Power-grid validation only | 30 min | 0 | 0 |
| **Night limit** | **540 min** | **105 units total across all calls** | **Included** |

Research order alternates. Each track receives five Fable, five Astra and four paired requested arms per cycle. The matrix-multiplication slot is not part of the counterbalanced trial: it keeps its configured paired provider and runs after the trial pair in information-gain order. Equal configured allowances do not imply equal tokens or equivalent subscription consumption; the trial is exploratory. A fallback or routing override is useful operational evidence but is excluded from clean formal-trial comparisons.

On Windows, preview the scheduled-task changes first:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-night-tasks.ps1
```

The installer exports existing XML before any change. Its `-Apply` switch configures research for 21:00–06:00 with a 9h15m scheduler limit, connects the 06:40 meditation and 06:57 briefing to fresh evidence, and installs the localhost dashboard at logon. Existing 22:00 installations need a separately approved task update to provide the full nine-hour window; merging or pulling code does not change Windows task registration. Rollback commands are printed with the backup paths. Scheduled catch-up is restricted to the overnight window. The original meditation runner is reused with sanitized research context injected in memory; no harness source file is modified.

A missing or partial research run is explicitly reported to meditation. The briefing requires a current meditation artifact rather than silently reusing yesterday's. The existing briefing's external delivery behavior is unchanged; installation does not send a message.

## Evidence and publication

Per-run files live under `runs/research/<run-id>/<problem>/`. `run.json` records progress; `evidence.json` binds the candidate, solution artifacts, paired comparisons and limitations. The shared ledger records reservations and usage. The morning report is numeric and sanitized.

Publication requires a dashboard approval bound to the exact evidence, solver and solution hashes. Changed files invalidate approval. Current reference retrieval and independent revalidation fail closed.

```powershell
# Replace these example paths with the evidence and approval shown by the dashboard.
python publish.py --problem cvrp --evidence "runs/research/RUN_ID/cvrp/evidence.json" --approval "runs/research/approvals/CANDIDATE_HASH.json" --dry-run
```

Without `--push-only`, an approved publication command prepares only a local bundle. `--push-only` explicitly commits and pushes the approved bundle after checking the exact committed file set and blob hashes. No research run invokes it automatically. A paired-incumbent improvement is not labeled a world record; record claims must beat the current reference.

Research email is unavailable: the existing governed sender approves file paths and reads their contents later, so it cannot guarantee that approved body and attachment bytes are the ones sent. `--send-email` stops before creating any external action. Restoring email requires immutable snapshots in that separate sender.

## Verification

```powershell
python scripts/check.py
python -m pytest tests/test_isolation.py -q -p no:xonsh
```

`scripts/check.py` runs application tests, each unchanged legacy plugin suite in its own interpreter, Ruff, and compilation. The legacy test modules use bare helper imports, so combining them in one pytest process is not the supported verification entry point. Production multi-plugin loading is covered by shared-process regression tests.

Optional real Docker tests are enabled by `RUN_DOCKER_TESTS=1` in the test process. They exercise resource restrictions, output limits, input/output path checks, network denial and timeout cleanup. Live CLI probes and browser interaction checks supplement unit tests; a mocked subprocess is not proof that a provider or worker works.

The dashboard is an internal localhost surface, not a public website. No external analytics or frontend dependencies are required.

## Documentation

| Guide | Contents |
| --- | --- |
| [Operations](docs/OPERATIONS.md) | Setup checks, nightly runs, recovery, task activation and release boundaries |
| [Architecture](docs/RESEARCH-IMPLEMENTATION.md) | Runtime components, data contracts and isolation |
| [ARC scheduled integration](docs/ARC-SCHEDULES.md) | Local ARC snapshot, optional loopback task and morning-report limits |
| [Integration deviations](docs/DEVIATIONS.md) | Where the ARC integration deliberately differs from a general problem runner |
| [Research portfolio](docs/RESEARCH-PORTFOLIO.md) | Beneficiaries, measurements and limits on claims |
| [Prize Hunt](docs/PRIZE-HUNT.md) | Prize registry, scoring, scaling, economics and the safety rules |
| [Decisions](docs/DECISIONS.md) | Why the system works this way |
| [Contributing](CONTRIBUTING.md) | Development workflow and verification |
| [Changelog](CHANGELOG.md) | Shipped changes |
| [Documentation index](docs/README.md) | Current guides and historical records |

Bug reports should include a sanitized reproduction, the problem and provider mode, and the failing verification output. Never attach credentials or private run inputs. See the [issue tracker](https://github.com/ucsandman/discovery-loop/issues).

## Citation

If you use Discovery Loop or its results, please cite the paper:

```bibtex
@misc{sander2026discoveryloop,
  title         = {LLM-Guided Program Evolution for Circle Packing: Breaking 10 Packomania Records for \$28},
  author        = {Sander, Wes},
  year          = {2026},
  eprint        = {2609.05093},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2609.05093}
}
```

GitHub's "Cite this repository" widget reads [`CITATION.cff`](CITATION.cff).

## License

Released under the [MIT License](LICENSE). The paper (arXiv:2609.05093) is separately licensed CC BY 4.0.

## Runtime observations from Claude Code Function Hooks (2026-09-16)

`runtime_ingest.py` screens the harness runtime logs (`~/.claude/mods/state/events/<session>.jsonl`, the classic-vs-Mod shadow rows, `subagents.jsonl`) into OBSERVATION rows only: classic/Mod disagreements, repeated retries, routing prediction errors, subagent estimate errors, context growth, tool thrashing, cache interventions, capability regressions. Pipeline: runtime.emit → observation ingest → screening → hypothesis → investigation → experiment → validation → explicit promotion. It never promotes, never changes policy, never modifies the harness; `--dry-run` writes nothing and every count carries the volume scanned.

    py -3.12 runtime_ingest.py --events <jsonl> [--shadow-dir ~/.claude/mods/state/shadow] [--subagents ~/.claude/mods/state/subagents.jsonl] --dry-run|--write

### FrontierOR offline practice

Run `python frontieror_practice.py` to exercise the existing research loop against
a six-city synthetic instance based on FrontierOR's
[orienteering schema](https://frontieror-challenge.com/problems/fischetti1998).
The normal evaluator compares a nearest-city baseline with a checked-in candidate
replay. The separate checker reconstructs route feasibility and prize rather
than trusting the solver's number. The output includes solver hashes, the local
runtime, and evidence that no live model call was made.

This is a single-instance smoke test, not an entrant algorithm, a submission, or
a contest result. The replay is not a live LLM generation. No login, Docker,
network requests, credentials, or submission are used by this command.
The local runner executes only the two bundled fixture programs; do not reuse it
with untrusted code. Official practice inputs and the official checker require
legitimate organizer access. Before entering, rerun with the official wrapper
and checker, respect [competition rules](https://frontieror-challenge.com/terms)
for agent-generated algorithms, and verify on both official practice sizes.

## Hospital benchmark

See [IHTP setup, credits and evidence](problems/ihtc/README.md).

## Comparisons

Rebuild the worker with the setup command above for PyVRP 0.14.1. Confirmation runs PyVRP on the staged CVRPLIB file with nearest-integer rounding or fresh HiGHS on MIPLIB heuristics, with matching budgets, seeds and a four CPU container limit. Select an evidence row to see Existing tools. Reference-only IHTP costs cannot earn level 1.

## Value mode (off)

Compare python night.py --dry-run and python night.py --dry-run --preview-value. The single persistent setting is night.mode = "value" inside night.json. Omission means trial. See /morning for evidence and pauses. Select an evidence row and open Record outside evidence for a public link or private saved reply. These stay under ignored runs/value. Automatic levels stop at 1.

## Problem intake

Run python problem_intake.py to list ARC and curated IDs. python problem_intake.py ihtc_b checks the hospital reference after the audit. Add --mutant for the expected refusal. python problem_intake.py uhhc records its route blocker. For a sourced ID, --generate uses one subscription draft call, never host execution. No untrusted prose is put in a prompt.

A new benchmark needs independent input in data/intake/ID.json with metadata (beneficiary, source, licence, alternative, route), an instance, valid examples and invalid pairs of [instance,solution], and separate trusted oracle and alternative_solver source strings. The oracle exposes check(instance,solution), returns a cost dictionary and raises ValueError on invalidity. Workers receive instance.json and the normal solver CLI. Drafts and hash receipts stay in runs/quarantine. Review from /morning. Admission is one reviewed code change copying the approved files, binding the worker inputs and registering the slot. There is no automatic importer.

## Recipient packages

Use python publish.py --sample-package then python publish.py --check-package SAMPLE to exercise the artificial example in runs/deliveries/SAMPLE. Real package directories use evidence hash prefixes. An approved result appears under Ready for you to send on /morning after all hashes and solutions recheck. SUMMARY.md contains the check command, limits and credits. DRAFT.txt is local only. IHTP uses the raw sol_*.json files together. Check the current public table before sending. No mail is sent.

### Published-start hospital search

The [Lane B instructions](problems/ihtc/README.md#lane-b-certificate-search) cover the separate Docker image, calibration, timed search, checkpoints and same-day verification. Use the value preview above to see model allowance separately from CPU minutes. A ready Lane B search can use up to 85% of the night with no model calls. It refreshes the published schedules, scouts all 60 cases with up to six isolated workers and keeps searching after saving the first win. Use `python -m problems.ihtc_b.certificate --package daily` to rebuild the combined draft. The morning page checks its files, credit and live comparisons and explains withheld drafts. Matrix multiplication is capped at the exploration share. The morning brief distinguishes recent charged runs from historical confirmations. These changes leave trial mode as the default.
