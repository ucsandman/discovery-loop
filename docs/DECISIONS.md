# Research decisions

## 2026-09-20: Buy replication with racing, and require a bound the noise cannot fake

The development gate was measured against the instrument instead of being argued about. Across the 3-seed
confirmation runs of 09-08 to 09-17 the same solver on the same cvrp target moved 0.06%-0.57% between seeds,
while the gate accepted a median of 0.01% from a single seed. Three options were considered:

1. Raise `min_effect` to sit above the noise. Rejected: it is one number chosen for all targets and all
   budgets, it would have to be re-guessed whenever the solver budget or the target set changes, and it throws
   away real small improvements rather than measuring them.
2. Replicate every candidate on three seeds. Correct but unaffordable on its own: at 119 s per cell, 8 targets
   and 3 workers, it triples every candidate's cost and a 180-minute cvrp slot would fit about 6.
3. Replicate, but race. Adopted. Every candidate pays one stage; further seeds are spent only while it is still
   ahead and its newest seed reproduced the advantage, and the incumbent pays for a seed only when a candidate
   reaches it. Estimated 9-11 candidates per cvrp slot against 18 before.

The pass condition is the paired median over the full matrix clearing `min_effect` **and** a bootstrap
10th-percentile lower bound above zero, which is a property of the cells actually measured rather than a fixed
threshold. Replayed over the 179 historical candidates carrying paired rows it keeps 16 of 44 cvrp and 7 of 23
miplib_heur promotions and rescues no rejection: the cost is recall on a gate whose promotions were not
reaching confirmation, and the gain is that a promotion now means something. `per_target_pareto` bounds the
selected target's own gains instead, so matrix multiplication's "improve one target, regress none" is unchanged.

Accepted consequence: fewer candidates and fewer promotions per night. The morning brief shows each candidate's
bound and seed count beside its median, so a historical single-seed result is visibly a single-seed result.

## 2026-09-20: Screen candidates on a quarter of the matrix, and keep edit-block generation opt-in

Two ways to buy more candidates per night were measured against the recorded development comparisons of 09-14,
09-16 and 09-17 (77 candidates with complete pairs) rather than chosen by argument.

Early screening: evaluate a leading prefix of the development targets and abandon a candidate that loses on all
of them. At two targets the rule screened 27% of the rejected candidates but discarded one candidate that went
on to pass the full gate, so its own measurement rejected it. At a quarter of the matrix, minimum two targets,
it screened 6 of 44 rejects, kept all 33 promising candidates, and recovers 5.8% of development solver seconds.
That is the default. The separate abort on the first failed cell is lossless by construction, because the gate
already requires zero candidate failures, and is always on.

Edit-block generation: a generation may return SEARCH/REPLACE blocks instead of a whole file, which is where
the cvrp slot's allowance goes (the incumbent is 48 KB and each generation rewrites all of it). The mechanism is
proven on two real calls, one against a 4 KB incumbent and one against the 49,821 character cvrp incumbent
($0.20 and $0.88, three blocks, still compiles), but a block that no longer matches the file costs an iteration,
and that risk grows with file size. It therefore ships off by default and is enabled per slot in `night.json`.
The cvrp slot is the first to use it, because it is the slot the cost actually binds; the other research slots
stay on full-file generation so the next nights can be compared against the ones before them. A failed patch is recorded as `patch_failed`
with the text it could not find, never applied by approximate match.

## 2026-09-15: Keep solver-program evolution inside the governed run

Enable solver-program islands only through the `matrix_multiplication` plugin's explicit policy. The canonical research loop keeps three run-local islands with at most three distinct, development-verified programs each. It selects one parent for mutation and, on alternating iterations where two are available, two distinct parents for crossover. Admission and ranking use only the frozen development comparison; confirmation, release checks, promotion and publication outcomes are excluded. Other plugins retain the ordinary frozen-incumbent generation path.

Use the existing provider call path for both operators. The crossover module builds a prompt from sanitized canonical loop context and verified parent source, but it does not call a provider or write the loop's candidate. For paired work, choose the island, operator and parents once, persist the rendered prompt and hashes, then give both providers those exact bytes before admitting either peer. A started call with no durable response is recorded as indeterminate on resume and is not reissued.

The population is evidence metadata over solver files already stored in the run. Resume validates its bounds, file containment and hashes, restores the original incumbent development rows, and rejects changed parents or prompts. Deterministic elite sharing moves useful programs between islands without a second database or an extra model call. These islands evolve whole solver programs; internal solver worker processes remain controlled by the existing benchmark setting.

## 2026-09-14: One-use synthetic CVRP release evidence

Keep release evidence inside the existing local dashboard and Docker isolation path. Preparation accepts only server-issued candidate IDs, freezes the selected candidate and seed baseline bytes first, then creates a fixed six-case synthetic cohort under the ignored `runs/sealed-release/` tree. One OS-locked state transition consumes the cohort before any solver starts. A crash or partial result therefore remains consumed and cannot be adapted or retried; the same candidate hash cannot be resealed.

The cohort covers uniform and clustered EUC_2D instances at 50, 100 and 150 customers with capacity 50 and integer demand 1–10. Candidate and baseline receive two identical private seeds per case with two seconds per solver. Every call uses one immutable Docker image ID with networking disabled, and a trusted verifier reads an explicit sealed instance path. Results are descriptive matched objectives and failures only. They do not establish performance on unseen public benchmarks, a world record, operational benefit, publication approval or secrecy from a malicious host.

The trial report is a coverage report before it is a comparison. Its denominator is the configured 14-night, two-track schedule. Clean rows require terminal research, a completed and eligible retro, the scheduled requested arm, and a successful physical generation call routed as requested. Dated duplicates, operational extras, validation, zero-call work, critique-only work, mismatch and fallback stay visible outside clean summaries. No report ranks models or reallocates work automatically.

## 2026-09-14: Governed slot for the matmul frontier

Promote `matrix_multiplication` into `night.json` as a fixed-provider research slot outside the counterbalanced trial: it keeps its configured provider, is ordered by the information-gain heuristic after the trial pair, and runs before pglib validation. The nightly allowance rises from 90 to 105 accounting units and the deadline from 480 to 540 minutes to fund it; trial slot allowances are untouched so the 14-night comparison stays clean.

Confirmation semantics differ from the benchmark plugins: the solver is stochastic and the incumbent already emits verified decompositions for every target, so confirmation re-runs the same development targets under fresh seeds (`CONFIRMATION_ON_DEVELOPMENT`, classification `same_target_fresh_seed_replication`). That measures repeatability, not unseen generalization, and nothing is withheld from prompts; the exact tensor-identity verifier and the incumbent gate remain the primary evidence. Matrix multiplication uses an explicit per-target Pareto gate: at least one target must improve by the minimum effect, no matched target/seed evaluation may regress, candidate evaluations must all succeed, and the required fresh seeds must complete. This lets a real improvement on one open target advance the incumbent without allowing the proven-optimal n=2 calibration to deteriorate.

Incumbent advancement remains separate from publication. The current all-target release gate cannot mark a matrix-multiplication run publishable because n=2 is already proven optimal and therefore cannot beat its record. A confirmed solver can still advance local research, but publication of an individual record-breaking target needs a separately reviewed, target-scoped release path; this change does not broaden publication.

## 2026-09-07: Route execution separately from trial assignment

Keep the historical Fable/Astra/paired arm as the scheduled experiment identity, while recording the exact configured model and provider family that executed each physical call. The registry is Fable/Opus in Anthropic and Astra/Sol in OpenAI. The default route is Fable, Opus, Astra, Sol, with requested-model then same-family then other-family fallback. Policies may restrict the route or preserve the scheduled arm; disabled families are explicit.

The routing journal is run-scoped and shared by research, review, retro, and resume. It records attempts and allowance so unavailable paths never become invisible work. A fallback, explicit routing/model override, paired degradation, or incomplete retro makes a record operationally useful but ineligible for a clean formal-trial comparison. Historical evidence without routing records remains historical and unverified.

## 2026-09-07: Compact development memory before adaptive allocation

Use exact AST deduplication and bounded, sanitized development observations to reduce repeated work and make future operational allocation auditable. Retain docstrings and changed near-similar code. Do not feed confirmation, promotion, holdout results, candidate code, or paths into prompts or allocation. Prioritize every enabled under-sampled model-role until it has three attributable development attempts; only then choose a primary automatically. Do not introduce bandits or reward optimization until the data supports them.

## 2026-09-05: Independent proposals and evidence-based promotion

Extend the existing Python loop and problem interface. Both Fable and Astra can propose independently from the same incumbent; opposite-provider critique is advisory. Matched target/seed experiments and the independent verifier decide promotion. Previously exposed benchmark instances are never described as unseen holdouts.

## 2026-09-05: Separate accounting from billing

The shared ledger reserves allowance before a provider call. Claude's reported total_cost_usd is an API-equivalent accounting estimate, not a bill against the monthly subscription. Unavailable estimates consume the configured reservation. Token usage is not converted to a fabricated dollar price. A crashed call retains its reservation on resume. The default nightly allowance is 90 accounting units; both providers must pass subscription authentication checks before generation, and API-key authentication is rejected.

## 2026-09-05: Isolated experiments and explicit publication

Generated solvers run in restricted Docker workers without network or host credentials. There is no automatic host fallback. The local research pipeline produces evidence; the human dashboard approves exact evidence and code hashes. External publication is a separate action and must revalidate those hashes and current records.

Git publication checks the immutable committed tree against the approved manifest before pushing. Research email fails closed because the existing governed sender approves mutable paths. Restoring email requires a separate sender change that snapshots and binds the body and attachments before approval.

## 2026-09-05: Internal human surface

The dashboard is a localhost-only research control surface. It is deliberately not an indexable public website; external fonts, analytics, SEO pages and account systems would add no value to this workflow.

## 2026-09-17: Opus-first routing and a family-based arm

Every Claude call runs on Opus 5 at `--effort xhigh`; Fable stays in the registry but off the default chain (`opus, astra, sol`). Opus costs half as much per token, and on 2026-09-16 eleven of twenty-four Fable generation calls hit the $2 per-call cap and returned nothing. A trial arm label (`fable`, `astra`, `paired`) names the subscription family, not one model: `arm_alias` resolves it to the first same-family alias on the configured chain, and that alias is the requested model, so a night whose Anthropic arm ran on Opus stays a clean trial row. Restoring the old behaviour is a one-line chain edit, never a code change.

## 2026-09-17: Morning brief as a second page, not a rewrite

The morning brief lives at `/morning` on the same loopback dashboard, with its own module (`morning_brief.py`) and its own HTML/JS, so the review page and its approval flow stay untouched. It reads only files the runner already writes. "Awaiting publication" is derived from history (publishable evidence without approval, approvals without a release bundle, stored beats of a public record with no submission logged); local-baseline plugins (miplib_heur, pglib_opf) are listed under incumbents and never queued, because their stored record is not a public table. A daily 07:00 task opens the page; the dashboard task keeps serving it.

## 2026-09-17: Large PGLib cases are opt-in

`problems/pglib_opf.LARGE_TARGETS` holds the seven 2,000–2,746 bus TYP cases with `LARGE_DEFAULTS` of 600 s and 2 workers. They are deliberately outside `TARGETS`: the nightly validation slot runs `TARGETS` at 60 s per case, and one PIPS solve on 2,000 buses takes about 60 s. Manual runs pass them with `--targets`; the prompt gains a large-case note when any is present. A verified 1% win on one of these is the bar for external credit (handoff note 2026-09-04) and the proof artifact for the DOE SBIR pitch in `C:\Projects\solar`.

## 2026-09-20: Prize Hunt bindings in code, prize slots opt-in, truncated collisions as proxies

Keep the prize registry and the decision to run something strictly separate. `data/prizes.json` is operator-curated intake: amounts, deadlines and "still open" sentences copied from public pages, each with a dated evidence file, each entry stamped as an untrusted quoted source. It can never make work executable. The reviewed bindings that name a plugin, a baseline, an independent verifier, the development and holdout split and the budget ceilings live in `prize_registry.PRIZE_BINDINGS`, in Python, exactly as `arc_catalogue.ADMISSIONS` does, and `validate_snapshot` re-derives every admission from that dict. Editing the JSON changes what is displayed, never what is run. Scores are computed at view time rather than stored, so the file carries only categories, verified numbers and evidence, and a rewritten score cannot outlive the evidence it came from.

Prize research is opt-in everywhere it costs anything. A default `night.json` schedules exactly what it scheduled before; a prize slot exists only when the operator adds and enables the block, and `prize_scoring.allocate` returns a plan rather than spending. The network is touched by two commands a human types: one intake fetch of one URL, and a re-check of URLs already in the registry. Nothing in the loop or the night runner fetches anything, and no code path submits, emails or claims.

The two new ladders are proxies and are labelled as such in their docstrings, prompts, READMEs and every display string. `ecc_prize` solves generated prime-field curves at 24 to 48 bits; ECCp-131 is metadata for display and for the scaling extrapolation only. `hash_collision_prize` finds collisions on salted, truncated digests at 28 to 44 bits: truncated collisions measure search machinery only, they are not partial progress toward a full collision, and the funded bounty addresses are display-only facts that are never targets. Both plugins return `beats() == False` and report release validation as unsupported, because a generated instance has no public record, so no prize claim can travel through the win gate. The honest use of the scaling fit is to show the size of the remaining gap: at the measured exponent the real instances need a change of economics, not tuning.

## 2026-12-30 | IHTP

Separate plugin IDs isolate starts, histories, staging and claims. Lane A uses three official-generator draws after seed construction. They become exposed after use. Lane B freezes authors, files and costs separately. Keep third-party solutions out of Git. Generator and validator are research tools only.

## 2026-12-30 | Free comparisons

Use one comparator registry and the existing confirmation matrix. Reserve three solver passes for CVRP too. A public record and equal-compute superiority are separate claims. Published IHTP solutions have unknown compute. Lane A has no verified independent packaged comparator. A copy of the seed would not provide that evidence.

## 2026-12-30 | Value mode

Keep trial planning unchanged. Value mode reserves 54 minutes and 10 units for the least tried reviewed exploration lane. Rank other slots by beneficiary, route, observed shortfall, last five charged runs and evidence. Leave unused capacity idle. Pause after five charged runs without confirmation. Exclude this schedule from trial estimates and freeze the choice on resume. Only manual dashboard attestations can record levels 2–4.

## 2026-12-30 | Admission

The runner cannot load runs/quarantine. Use static independent reference data and fresh workers for each role. Only the reviewed change placing files in problems, registering staged inputs and adding the approved slot can enable a new mission. New reference fixtures stay outside the draft. UHHC data is CC BY 4.0 and its separate toolbox is Apache-2.0. No channel inviting schedule improvements was identified in either README. Require that evidence before offering review.

## 2026-12-30 | Delivery

Draft locally on a confirmed matched win or a release-eligible record. Retain existing approval and publication requirements. Show only approved, rechecked packages on the morning page. The hospital recipient requests raw JSON in one message, subject IHTP-UB - [NAME_TO_CREDIT]. Use Wes as the draft credit. Keep samples outside the approval queue.

## 2026-12-30 | A schedule certificate and daytime resource limits

A schedule is a witness for one instance. Leave statistical promotion unchanged. A separate Lane B path requires two independent feasibility checks and equal cost, lower than both the same-day table cell and the newly downloaded solution, and below the credited start. A stale, changed or missing source fails closed. Only the raw schedule is intended for the organizers. No clinical claim.

Use six concurrent single-CPU workers for breadth on this 16-physical-core machine. The dedicated hospital image pins CP-SAT and single-threaded numerical libraries. The existing worker tag is unchanged. The generator, verifier and search roles stay separate. No model is called by the optimizer. One 2-unit calibration review suggested focusing a neighborhood on rooms sharing an overloaded nurse. Test it beside uniform selection. Prioritize relative gap to the published lower bound. It measures uncertainty, not guaranteed savings.

## 2026-12-30 | Daytime screen and the value preview

The scheduling change supersedes the idle-time rule above. Leave the default trial and its rotation alone. In value mode, reserve 30 minutes for the existing validation and up to 54 minutes for exploration. Matrix multiplication lacks a documented destination or qualifying proof and can receive only that exploration share. Apply the five-run pause to it too. Allocate the rest by delivery route, measured gap, recent progress and recorded evidence, capped at 85% of the original night per problem. The hospital slot runs single-worker CP search with zero model calls. It can reclaim early finishes up to that ceiling. A slot with no measured work cannot succeed. Unspent allowance is independent of unused time.

The morning brief lists all confirmed run IDs separately from the last five resource-consuming runs. A hospital schedule certificate counts as progress for allocation, never as a statistical confirmation or evidence of adoption. One local draft groups the certified JSON schedules from a screen. Recheck the exact files, solver, audited binary and current references when rebuilding. Keep the frozen statistical workflow closed to Lane B publication, including legacy evidence.

The first six cases showed no changed admission dates after 400 seconds. The corrected search targets two bottlenecks directly. Select related delayed operations by surgeon or overlapping stays of the same gender by ward. These neighborhoods require strict improvement. Retain neutral steps elsewhere. The calibration review suggested longer roster windows. Include spans of five to eight shifts alongside short spans.

## 2026-12-30 | Draft evidence stays local

Keep the precise scored results, organizer draft, attachments and validator transcripts in the ignored runs tree until the operator submits them. The review branch is public. It contains the method, benchmark sources, calibration measurements and tests. The operator can regenerate the local package with the exact command in its summary. Use the requested IHTP-UB subject, name the starting author for each attached schedule and group the day's submissions. Only an external reply or a table entry can establish acceptance.

For the 2026-12-30 dry runs the default trial plans CVRP 210, MIPLIB 210, matrix 90 and PGLib validation 30, reserving 105 units. The opt-in preview plans matrix 54, published-start CPU work 456 and PGLib validation 30, reserving 15 units. Validate future previews against the current ledger, since the evidence changes over time.


## 2026-12-30 | Continue after a certificate and verify once more before handoff

This supersedes the earlier stop-at-first-gain and single-worker decisions. The first lower cost ends one isolated chunk so the host can check it immediately. Keep the first proof intact. Resume on the remaining solver budget, retaining the best checked schedule and rechecking the final file. A supplied continuation is distinct from a new search gain. Preserve its bytes on ties, the parent hash, original public author, and actual run settings. Rechecking an unchanged local certificate cannot reset the pause clock.

Refresh the full catalogue at night startup. Recheck individual references before extensions. A lower public start takes precedence over obsolete local certificates. A cheaper local certificate remains eligible for refinement. If a refresh fails, record the failure, recheck the last saved files by digest and cost, and keep any new candidate pending until an online comparison succeeds. No offline certificate or statistical promotion.

Run up to six one-CPU workers capped by the configured fraction and half the cores. The night supervisor supplies an absolute cutoff. The Docker CLI has a bounded wait, the isolated process has its own expiry, and the night retains its finalization margin. Use a cheap all-case roster and theater pass first. Give further time in descending order of measured gain per second. Within a worker, allocate by smoothed gain per second with a 2.5 percent floor per distinct move. Keep the joint patient and nurse moves. The old ward model reopened dates, deferred admissions and theater assignment at the same time. Its replacement exchanges patients in two occupied rooms with dates and theaters fixed and limited nursing choices. A proven absence of strict improvement resolves that subproblem. It earns zero gain.

One daily package selects the best eligible unsent schedule per target. Recheck both validators, public file and table before staging. Recheck the manifest, packaged bytes, public best and local receipts on the morning page. The subject and signature share the configured credit. Keep the solution evidence and recipient correspondence local. A sent receipt is never external acceptance.

The trial slot plan is unchanged. CVRP confirmation attempts a third solver even in trial mode. For two validation targets, three seeds, three workers and 180 seconds per batch including grace, the reserve rises from 12 to 18 minutes. A missing PyVRP on an old image leaves the comparison uncredited while confirmation can finish. Do not pool throughput across that change without marking it.

## 2027-01-01 | Strong search Step 1

Adapt MIT-licensed [Lajçi and Sylejmani g10-v11](https://github.com/uran-lajci/ihtp-llm-study), which had lower cost on both exploratory cases, includes ejection and descent, and already has `State::loadFrom`. It still needs a warm-start parser and hard-rule rechecks. The [SDU-IMADA solver](https://github.com/Arthod/ihtc2024-imada-submission) needs a new parser and reconstruction. Its evaluated-move counts were higher, but the counter scopes differ and cannot support a throughput comparison.

All four scratch runs used seed 701, a 600-second budget and one core per worker, with image `sha256:b9684b1faa9a456352c01746a729ad3141e5964490ad215c898db9539a397e7c`. SDU used seeded run2 with 530 seconds SA and 70 seconds ILS; g10-v11 used `NTH=1` and has an internal early reserve. Elapsed time includes runner overhead; rates below divide the recorded count by elapsed time.

| Solver | Instance | Cost | Elapsed seconds | Evaluated moves | Moves per elapsed second |
|---|---|---:|---:|---:|---:|
| SDU | i26 | 65258 | 602.765 | 1357834009 | 2252676 |
| SDU | m26 | 74058 | 602.906 | 1325433299 | 2198408 |
| g10-v11 | i26 | 62524 | 589.640 | 614295138 | 1041814 |
| g10-v11 | m26 | 69973 | 589.656 | 575933250 | 976728 |

SDU counts SA and ILS hard deltas excluding perturbation internals; g10-v11 counts seven search classes excluding descent. Both SDU search clocks reported 600.002 seconds. Independent official and Python checks agreed on all four costs with zero violations. These are exploratory scratch results, not Test A or evidence that warm starts win.

The study's separate published four-thread m26 results were 69472 for g08-v08 and 69798 for g10-v11; see the [Lajçi paper](https://www.researchsquare.com/article/rs-11911383/v1). Also reviewed [UGent assignment and graph neighborhoods](https://biblio.ugent.be/publication/01KKYN6158F1B9GCKZTNJ3PM4W) and [exact nurse optimization](https://arxiv.org/html/2610.00044), which closes 9 of 60 instances, none above 105 patients.

## 2027-01-01 | Strong search Step 2 development

Three candidate image cycles each ran 180-second warm-start audits at seed 701, temperature 5, with full move auditing. Counts below are i01 / i26 / m26, respectively. Their 60-second empty i26 probes used seed 701 and temperature 200; rates are evaluated moves per search second, not wall-clock throughput.

| Image SHA-256 prefix | Audited moves i01 / i26 / m26 | Empty i26 cost | Empty i26 moves/s |
|---|---|---:|---:|
| f86bfe524a23 | 20614152 / 1176034 / 932337 | 71095 | 803204 |
| b14f1a1b6ebc | 9008203 / 557816 / 431251 | 65986 | 715271 |
| f0effb7a9703 | 9457421 / 582851 / 452498 | 65660 | 883015 |

The final image was `sha256:f0effb7a9703413dd76aa9f3bff66e5c55031c7c770ffd7640aed86ebe5bb921`. Separately, Python and official validation agreed on the final image's three audit endpoints and throughput endpoint, with zero violations. These development probes do not establish a scored improvement.

A 20-second `-pg` gprof profile of empty i26 attributed 22.58% to remove, 12.43% to insert, 5.76% to JSON destruction, 4.11% to escaping and 3.31% to dump. It counted 5202218 moves; instrumentation overhead makes that count incomparable and no score was collected. The initial profile launch failed before the solver because of tmpfs output ownership. The subsequent optimization cached serialization.

## 2027-01-01 | Freeze the compiled candidate without CP-SAT

The [development comparison](VALUE-PLAN.md#development-comparison-fixed-before-tuning) ran all 12 trials on image `f0effb7a9703` with seed 701 and 120 seconds available per trial. The compiled search can finish early when descent reaches a local optimum. The full warm runs took about 108 seconds including launch and cleanup. The 108 + 12 runs took about 110 seconds.

| Instance | Published | Empty at 200 | Warm at 5 | Warm at 5, then CP-SAT | CP-SAT repairs |
|---|---:|---:|---:|---:|---:|
| i12 | 12183 | 12408 | 12183 | 12183 | 967 |
| i22 | 44542 | 49143 | 44542 | 44542 | 178 |
| m13 | 30970 | 31666 | 30970 | 30970 | 275 |
| m22 | 20279 | 21322 | 20279 | 20279 | 117 |
| Total | 107974 | 114539 | 107974 | 107974 | 1537 |

Python and the official validator agreed with zero violations on all 12 selected endpoints and the four raw CP-SAT outputs. Local receipts are under `runs/ihtc-b/strong-development/f6547b73b0074142a2fe991817a8dec5`. The published-start strategy preserved the four starts. Neither warm strategy improved any of them. The CP-SAT total tied, so it failed its retention rule and remains available only to reproduce the pilot. Freeze the compiled search at starting temperature 5, cooling to 0.5 with reheats, for the first Test A. Its short i26 throughput probe missed the million-move target. There is no equal-time result against LNS yet.
