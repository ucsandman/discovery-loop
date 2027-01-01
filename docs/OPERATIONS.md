# Operations

Follow the [README setup](../README.md#developer-setup), then use its activated virtual environment. The dashboard runs locally at http://localhost:8766; `dashboard.cmd` is the Windows launcher.

## Before a night

```powershell
python arc_catalogue.py refresh --source ..\arc-agi-n
python night.py --dry-run
```

The import reads only the sibling checkout's `data/atlas` JSON files and local Git metadata. It never pulls, executes upstream code, or fetches cited pages. A successful result reports `fresh`, the card count, revision and catalogue hash. `stale` means a failed refresh retained the last hash-validated snapshot; `unavailable` means no valid snapshot exists. Then inspect the selected missions, disabled slot IDs, trial modes, routing policy and unchanged limits in the dry run. Real execution performs provider and Docker preflight only for enabled route families. Both CLIs must already be authenticated through their subscriptions when their family is enabled. API-key and unknown authentication are rejected; there is no paid API fallback. Build the worker image after changing worker dependencies.

A missing Docker engine no longer ends the night on one probe (since 2026-09-20). Preflight starts Docker Desktop and polls it for three minutes, and the night re-probes a failed sandbox every five minutes for `night.preflight_retry_minutes` (default 30), writing `preflight_retry` status while it waits. A provider that is unreachable at the start is treated as an authentication problem and is never re-probed, so a logged-out CLI still fails immediately.

The default [schedule](../night.json) allows 540 minutes and 105 accounting units: two trial research slots receive 40 units each, with 5 units each for retrospectives, plus a matrix-multiplication research slot with 12 units and 3 for its retrospective. Power-grid validation uses no model allowance. The JSON retains legacy `_usd` field names; the numbers are accounting estimates, not additional subscription charges. Claude reports API-equivalent estimates; unavailable estimates consume the reserved allowance. Provider rate limits still apply and stop affected work.

## Iteration cost and screening

Each research slot passes `--screen-fraction` (default 0.25) to `loop.py`. The leading quarter of the
development targets, minimum two, is evaluated before the rest of the matrix. A candidate that fails any
screening cell stops there, because the comparison gate already requires zero candidate failures. A candidate
worse than the incumbent on every screening target is recorded `screened_out` with the targets it lost on.
Set `screen_fraction` on a slot, or `--screen-fraction 0` by hand, to evaluate every matrix cell as before.
`evidence.json` records a `screen` block per candidate: the fraction, the targets, cells run of cells in the
matrix, the median screening gain and the outcome.

`--generation-mode diff` asks a generation for SEARCH/REPLACE edit blocks against the current incumbent instead
of a rewritten file, which is where a large incumbent's allowance goes. Every block must match the file exactly
once; anything else is recorded `patch_failed` with the text it could not find, and the iteration continues.
Set `generation_mode` on a slot in `night.json` to enable it. The default is `full`.

## Run and review

```powershell
python night.py
python trial_report.py
```

The dashboard shows evidence, partial stages, usage and limitations. Pause requests are honored by the runner. Continue clears the pause flag; it does not launch a process. Settings apply to subsequent work. Mark for morning review saves a bookmark, not a model request. Approval records a decision about exact bytes without publishing them.

The ARC catalogue defaults to the two locally admitted missions. Disable skips that mission's matching research slot on the next night. Choose next moves the matching slot first, consumes the preference when the night checkpoint is created, and records a routing/order override so the result is excluded from the clean counterbalanced comparison. Unsupported or lab-dependent cards remain visible as `needs_setup`; the dashboard cannot admit them.

A confirmed candidate advances the incumbent with confirmation evidence. Development observations and sanitized lessons can inform later proposals. Reused confirmation targets remain disclosed; they are not a sealed test set.

Development memory is append-only under `runs/research/development-history/`. Proposal context includes the most recent 20 candidate observations plus family rollups over at most 80 candidate observations. Run evidence records both counts. Exact AST duplicate detection scans all recorded candidate fingerprints, including candidates older than those prompt windows. Retrospective rows are provenance records and do not count as candidate attempts or algorithm families. Historical rows without a run ID remain readable; every new candidate observation records its source run ID. Confirmation and release-holdout data remain excluded from proposal memory.

## Run ledger

```powershell
python scripts/research_ledger.py list
python scripts/research_ledger.py audit
python scripts/research_ledger.py retro --all-missing
```

Every research run leaves `runs/research/<run_id>/<problem>/evidence.json`, every candidate lands in the
append-only development history, and the retrospective distilled into `<problem>-retro.json` is what the
next generation prompt reads as prior notes. The nightly runner launches that retrospective itself; a run
started by hand does not get one. `list` prints every run with its status, candidate count, best measured
gain, charge, whether a retrospective exists and the next experiment it recorded. `audit` exits 1 and
prints the exact `retro.py` command for each finished run with candidates and no completed retrospective;
the `/prize` page shows the same gap as a notice. `retro` runs those commands (each is one analyst call
on the cross-model provider, charged against the run's ledger); nothing runs it automatically. Run
`audit` after any manual `loop.py` invocation.

## Routing and recovery

`night.json` stores `night.routing`: `policy`, `chain`, and `disabled_families`. The default is the `scheduled` policy with `opus, astra, sol`; Fable/Opus are Anthropic-family execution identities and Astra/Sol are OpenAI-family identities. Fable is registered but off the default chain (since 2026-09-17): Opus 5 costs half as much per token and Fable calls kept dying on the $2 per-call cap. Every Claude call passes `--effort xhigh`. An arm label (`fable`, `astra`, `paired`) names the subscription family; `arm_alias` picks the first same-family alias on the chain, so the Fable arm runs on Opus as its requested model, not as a fallback. Put `fable` back at the front of the chain to restore the old behaviour. Valid policies are `scheduled`, `ordered`, `auto`, `openai_only`, `anthropic_only`, `astra_only`, `fable_only`, and `paired`. `--routing`, `--model-chain`, and `--disable-family` provide a per-run override.

The assigned 14-night trial arm remains Fable, Astra, or paired. Routing chooses the actual execution identity. A single scheduled arm follows requested model, same-family fallback, then other-family fallback; a paired request retains independent Fable/Astra proposal roles. `ordered` follows the configured chain without role-based or history-based reordering and is operational rather than formal-trial eligible. `astra_only` and `fable_only` are intentionally single-model routes. Use `--routing ordered --model-chain astra sol opus` when every generation, critique, and retro call must try Astra, then Sol, then Opus, with no Fable route.

`runs/research/<run-id>/routing.json` is a process-safe journal shared by research, review and retro. It records every started, failed, completed, and breaker-skipped attempt with requested and actual model/family, reason, and charged allowance. Family breakers cover authentication and unavailable CLI errors. Model breakers cover quota, usage-limit, and model-unavailable errors. They survive resume; changing the configured route or disabled families on an existing checkpoint is rejected. A malformed candidate is evaluated as a candidate failure and does not trigger model switching.

Breakers expire by kind (since 2026-09-20). `usage_limit` and `quota_exhausted` reopen 60 minutes after they open, `timeout`, `capacity` and `rate_limited_unclassified` after 20 minutes; `authentication` and `model_unavailable` hold until the night ends, because they need a person. A refused call that reports no cost charges nothing. When every route in the chain sits behind an expiring breaker, a generation waits for the earliest reopen rather than ending the slot: at most four waits, only while the deadline still leaves ten minutes of margin, in 30 second slices so `night.py --pause` still interrupts it. The wait is printed as `[routing] all routes breaker-blocked; waiting Ns`. A critique never waits; it degrades to `promising_unreviewed`.

A CLI that stops itself at its per-call cap is classified `call_budget_exceeded`, not `infrastructure_error`, and is neither retried nor routed to another model: the same prompt under the same cap fails the same way. Raise `per_call_budget_usd` for that slot instead. Large prompts need real headroom; a 50 KB cvrp prompt exceeded a $0.75 cap at $0.78.

The dashboard and `trial_report.py` show historical rows without routing provenance separately from clean formal-trial rows and recorded-but-ineligible operational rows. A fallback, a routing/model override, a paired degradation, or an incomplete retro makes a run ineligible for formal trial comparison. Actual model counts, failed attempts, fallback reasons, and routing allowance remain visible for operations.

## Resume and diagnose

```powershell
python night.py --resume
```

Resume preserves the dated checkpoint, ledger, mission record, and routing journal, and skips completed stages. Do not remove a lock or reset accounting to bypass an active run. Inspect `runs/night-status.json`, the dated checkpoint, `runs/research/<run-id>/routing.json`, `runs/research/<run-id>/<problem>/mission.json`, and `runs/research/<run-id>/<problem>/run.json` when a stage is partial or failed. `evidence.json` records comparisons, mission provenance and the worker image identity. A zero-work result is not success.

Night lifecycle (since 2026-11-09). `night_lifecycle.py` is the one table for every status `night.py` writes. A night is `running`, `preflight_retry` (waiting for Docker), `paused`, `failed`, `partial` or `completed`. Only `completed` is terminal, and resuming it returns the checkpoint unchanged; `paused`, `failed` and `partial` move only back to `running`, on resume. A slot attempt starts `running`, or `skipped` when its mission is disabled, and ends `paused`, `completed`, `timed_out`, `budget_exhausted`, `partial` or `failed`. `completed` and `skipped` are terminal; any other outcome gets a new attempt on resume. Resume first closes every attempt still stored as `running` as `failed` with reason `orphaned_on_resume`, so a slot id never has two open attempts (the night lock is released when its process dies, so nothing owns such an attempt; a surviving `loop.py` child is not proven dead). A write outside the table is refused before it reaches disk: `night.py` exits 2 with `{"error": "illegal_transition", "current", "requested", "allowed", "message"}` on stderr, and the checkpoint keeps its last legal state. A schedule that repeats a slot id fails at load time. `/api/status` adds `night_lifecycle` (`state`, `known`, `display_state`, `label`, `tone`, `terminal`, `active`, `allowed_next`, `slots_finished`, `slots_total`); a stored `running` night with no write for 600 seconds has `display_state` `stalled` and reads Run stopped responding. `night.py` stdout and `morning.json` add `allowed_next`. Older checkpoints are read as stored and never rewritten: a `running` slot inside an at-rest night reads Interrupted in the morning brief.

Authentication, unavailable CLI, usage-limit and timeout errors have distinct provider classifications. Restore subscription access or worker availability before starting more research. Workers have no host execution fallback. A small `--targets` probe tests development behavior only and cannot establish a benchmark improvement.

## Windows scheduling

Preview without changing task registration:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-night-tasks.ps1
```

The installer exports existing task XML and prints rollback instructions. The operator installation applied the earlier 22:00 schedule with `-Apply` on 2026-09-05 after confirmation. The nine-hour schedule below is prepared in code and requires a separately approved task update on existing installations. Task registration is machine-local and is not installed by cloning, merging or pulling the repository. Until updated, a 22:00 installation still stops at 06:00 and cannot provide every slot its full configured time.

| Task | Behavior configured by the installer |
| --- | --- |
| `discovery-loop-night` | 21:00 research with `--scheduled`, bounded catch-up and a 9h15m scheduler limit |
| `NightlyMeditation` | 06:40, inject sanitized fresh research context into the existing runner |
| `FleetBriefing7am` | 06:57, require a current meditation artifact before the existing briefing |
| `discovery-loop-dashboard` | Start the localhost dashboard at logon |
| `discovery-loop-morning` | 07:00, open http://localhost:8766/morning in the default browser, starting the dashboard first if it is down (`scripts/install-morning-task.ps1 -Apply`) |

`--scheduled` accepts starts only between 20:50 and 06:00 local time. After midnight it uses the preceding night's date and caps execution at 06:00. Its canonical checkpoint ID is `<local-evening-date>-scheduled`, with the logical date recorded separately as `scheduled_run_id`; a completed manual `<date>` run cannot suppress it. Existing scheduled checkpoints resume automatically; completed scheduled nights return without new work. Slot durations are maxima sharing the same deadline: startup overhead and late catch-up reduce available work time, and daylight-saving transitions can change elapsed overnight hours.

### Reading the morning brief

`/morning` is a read-only snapshot. Reload for a new reading. The dashboard host's local date is the morning date. The newest checkpoint by start time supplies the run date, including the separate logical evening date for scheduled work. The last write is shown in UTC. An active heartbeat older than 600 seconds reads stalled. A missing or future heartbeat does not establish activity. No label establishes process ownership.

- Completed counts the latest checkpoint record per slot ID. A record without an ID stands alone. A completed slot can still have missing evidence. Expand the slot records to inspect every retry and stage. The cumulative per-problem evidence file is attached once. An unstarted plan is separate from a recorded skip.
- The 7- and 30-day windows use inclusive calendar dates through yesterday, or today when a run is dated today. Each run contributes its recorded API-equivalent usage once, including any reservations the ledger charged. This is subscription accounting, not a cash bill. Missing usage is marked. Slot attempts include retries and exclude skips. Interruptions include abandoned running attempts and orphans closed on resume. Stalled checkpoints are counted separately.
- Candidate counts include negative and failed proposals. A promising development result can fail confirmation. Confirmation requires recorded research completion and consistent paired evidence. Local publishability is an additional check. Neither a stored comparison, an approval file, a package nor a submission receipt establishes an external record or public benefit. Value levels 2–4 are operator attestations. Schedule certificates are separate from statistical confirmation.
- Needs attention includes the review bookmark, unreviewed candidates from the latest run, publication gaps, package checks, quarantine gates and pauses. A value-mode pause does not pause the trial runner. Hospital package checks may read the existing public reference. The page does not stage files, cache downloaded solutions, admit a draft or authorize a send or release.
- Search Run history by run ID, mission, state or idea. Expand a run for stages, candidates, limitations and direct JSON links. The loopback GET `/api/morning?source=…` accepts only checkpoint, evidence, mission, retrospective, score, control, gate and package manifest paths. Private value replies and draft code are excluded.

A restarted `discovery-loop-dashboard` task is required after upgrading dashboard code. The separate morning integration is unchanged.

`scripts/morning-research.py` creates `runs/research/morning.json`. Missing or partial research is reported explicitly. The integration preserves the existing briefing's external delivery behavior; activation is separate from running the local report. The meditation wrapper does not edit harness source files.

## Publication

Normal research never publishes. Use the dashboard to inspect evidence and approve exact evidence, candidate and artifact hashes. Then follow the [publication example](../README.md#evidence-and-publication).

An approved command prepares a local bundle by default. Explicit `--push-only` checks the exact committed files and blob hashes before pushing. Changed files invalidate approval. Fresh references and strict independent validation are required. An incumbent improvement is not automatically a world record.

Research email is disabled because the separate sender cannot bind approved immutable body and attachment bytes. `--send-email` fails before any external action.

## Verification

```powershell
python scripts/check.py
```

This runs three test suites in separate interpreters, Ruff and Python compilation. CI runs on Windows and Ubuntu. Optional real-worker tests require Docker and `RUN_DOCKER_TESTS=1` in the test process; see [contributing](../CONTRIBUTING.md). CI does not prove subscription availability or task activation on an operator's machine.

## Activation verification, 2026-09-05

All four task registrations were read back after installation. The next research trigger was 22:00 local, followed by meditation at 06:40 and briefing at 06:57 the next morning. The dashboard was restarted through its new task and served the then-current 90-unit, 480-minute configuration on loopback. This historical check does not verify activation of later schedule changes.

Both subscription authentication probes and the immutable Docker worker preflight passed. The actual transformed meditation script passed Bash syntax checking without executing it. The artifact freshness check accepted a fresh fixture and rejected a stale one. The local report correctly reported missing current-night evidence before the first scheduled run; activation is not proof of a completed overnight experiment.

Rollback exports and the applied plan are retained locally under `runs/task-backups/` and `runs/task-activation.txt`. Registration verification is recorded in `runs/task-activation-verified.json`. These machine-specific files are not published.
