# Integrated healthcare timetabling

Synthetic benchmark only. No clinical use. Lower weighted cost is better.

Credit [IHTC 2024](https://ihtc2024.github.io/), Ceschia, Rosati, Schaerf, Smet, Vanden Berghe and Zanazzo,
[The Integrated Healthcare Timetabling Competition 2024](https://doi.org/10.1016/j.ordal.2025.200481), sections 2.2–2.4.
Instances under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
[Generator, results and submission rules](https://ihtc2024.github.io/ihtp/index.html).
Original synthetic generator outputs are stored under instances. Published starts are cached locally only.
See [individual solution credits, source links and SHA-256](../ihtc_b/sources.json).

After the root Docker setup, run from the checkout in PowerShell.

    python scripts/ihtc_audit.py
    python loop.py --problem ihtc --eval-only --time 3 --workers 1
    python loop.py --problem ihtc_b --eval-only --time 3 --workers 1

The first command needs the internet, Docker and node:20-bookworm for g++. It checks all 60 files and
nine invalids plus a positive control. See audit.json. If a source changes, review authors and recompute
costs before updating the snapshot. A table number alone never overrides the file.

## Frozen run on 2026-12-30

    python loop.py --problem ihtc --provider astra --run-id ihtc-value-01 --iters 1 --budget 8 --call-budget 2 --workers 1 --time 3 --wall-minutes 15 --no-publish

Use a unique run ID for another experiment. Evidence is in runs/research/ihtc-value-01/ihtc/evidence.json.
One Astra generation, 2 allowance units reserved and charged, 111.88 seconds elapsed, 4 worker evaluations.
On seed 10000, incumbent vs candidate was 2139 vs 2022 on fresh1 and 2931 vs 4921 on fresh2.
Screened out. No further seeds or confirmation. No published costs exist for these draws.
Generator settings were -w 2 -p 28/32/36 -r 10 -t 3 -s 5 after freezing the constructive solver.
The first two are development, the third validation. All are now exposed.
An independent Docker smoke check at seed 42 and three seconds produced 2150, 2946, 1534.
The separate published-start lane tied i01 (3842, Venislav Varbanov) and m01
(3356, Uran Lajçi and Kadri Sylejmani) at that same budget. No new record.

## Lane B certificate search

After the existing worker and official audit, build the separate CP-SAT image and refresh the public starts. The refresh verifies instance hashes, recomputes all costs, stores the raw schedules under runs/ihtc-b/sources and ranks the 60 main cases by relative gap to [published bounds](https://arxiv.org/pdf/2511.04685). These gaps need not be achievable.

    docker build -t discovery-ihtc:local -f problems/ihtc_b/Dockerfile problems/ihtc_b
    python -m problems.ihtc_b.certificate
    python scripts/ihtc_search.py calibrate --targets m04 m16 m27 --seconds 30 --jobs 1 --run-id calibration-example
    python scripts/ihtc_review.py calibrate calibration-example --measure-only

Check recovery before spending more time. For this study each case must regain over 80% of the added cost. A scored example follows. The default targets are the first twelve ranked cases. Choose jobs at or below half the physical cores, capped at six. Each worker gets one CPU. The daytime runner refuses to start a chunk that could overlap the 21:00 cutoff. Repeat the same command with the same source, image and arguments to resume.

    python scripts/ihtc_search.py screen --seconds 600 --jobs 1 --seed 431 --run-id example
    python scripts/ihtc_review.py screen example --measure-only
    python -m problems.ihtc_b.certificate --package daily

The measurement command rechecks both validators, writes endpoints.csv and neighborhoods.json, and reports final assignment differences against the original. An accepted tie can be the identical assignment. INFEASIBLE for strict neighborhoods means no lower cost in that subproblem. UNKNOWN means CP-SAT did not settle it in the time slice. Omitting --measure-only from the review requests one subscription suggestion and reserves two units from the shared twenty-unit idea ledger.

The first strict gain returns to the host for immediate certification. The remaining time continues from that checkpoint, with another check on the final result. The host refreshes before extending a run. After an outage, verified cached schedules may still be searched. A pending schedule needs a fresh reference before it can qualify.

In an opted-in night, a 30-second roster and theater pass covers the catalogue first. Later passes prioritize measured points per second and can resume a better local certificate. They switch to the published start when it catches up. Docker workers are limited by night.cpu_fraction, half the cores and a ceiling of six one-core jobs. Host cancellation and an in-container timer share the slot deadline. The default trial does not schedule this work.

The daily package selects the cheapest eligible schedule per instance across scored runs. Set IHTP_CREDIT in scripts/publish_draft.py for both subject and signature. The default is Wes Sander. After sending, record each instance in runs/ihtc-b/submissions/ as a separate JSON receipt with instance, integer candidate cost and status sent. For example, `{"instance":"i01","candidate":1234,"status":"sent"}` is an illustrative receipt only. Costs at or above a sent cost are excluded. A receipt records submission, never acceptance.

A certificate requires agreement with the audited C++ binary, zero hard violations and a lower cost than the start and both fresh public values. The package command repeats these checks. If any reference or solver is unavailable, restore the audited assets before retrying. Keep only the latest valid draft for review. Attach just the raw sol_*.json files together once per day. The summary, signed-off decision to send and public acceptance are separate. Nothing is transmitted. This path cannot promote a solver or establish that it works on unseen instances.

## Strong search exploratory scratch

After the Lane B setup above, follow Step 1 of [the preregistration](../../docs/VALUE-PLAN.md). Prerequisites are Python 3.12, Git, Docker, the `node:20-bookworm` image, the existing `discovery-ihtc:local` image and audited inputs in `tmp/ihtc`. From the checkout in PowerShell, clone the upstream repositories into the ignored scratch directory, then build and run:

    git clone https://github.com/Arthod/ihtc2024-imada-submission.git tmp/strong-src/sdu
    git clone https://github.com/uran-lajci/ihtp-llm-study.git tmp/strong-src/lajci
    python problems/ihtc_b/strong/build.py
    python scripts/ihtc_scratch.py

The builder selects its pinned Git objects and builds `discovery-ihtc:strong` without build network access. The runner uses i26 and m26, seed 701, 600 solver seconds each, four concurrent one-core containers, and an independent Python checker. Run only 06:00–20:30 Eastern with at least 12 minutes remaining; the runner also enforces an absolute cutoff. The SDU search clock excludes initialization and final serialization. Outcomes, logs and receipts are stored under ignored `runs/ihtc-b/strong-scratch/`.

The local SDU patch uses one seeded search instead of four parallel searches, sets the duration, uses a steady clock with inner-loop deadline checks, and adds move counters. SDU counts SA and ILS hard-delta evaluations excluding perturbation internals; Lajçi counts evaluations in seven search classes excluding descent. The receipt divides each count by elapsed time. These counters have different scopes and are not directly comparable.

Credit Ahmad Mahir Othman and Marco Chiarandini for [SDU-IMADA](https://github.com/Arthod/ihtc2024-imada-submission), Apache-2.0; cite their [paper](https://doi.org/10.1016/j.ordal.2026.200513). Credit Uran Lajçi and Kadri Sylejmani for [the study and solver](https://github.com/uran-lajci/ihtp-llm-study), MIT. Its `json.hpp` is Niels Lohmann's JSON library, separately MIT licensed. The image carries the respective licenses and SDU citation metadata.

## Strong search development

With the same prerequisites and local sources, build the candidate and run development audits or tuning only within 06:00–20:30 Eastern:

    python problems/ihtc_b/strong/build.py --candidate
    python scripts/ihtc_strong.py --audit
    python scripts/ihtc_strong.py --tune

Audit and tuning outputs remain in ignored `runs/ihtc-b/strong-development/`. The [pilot](../../docs/DECISIONS.md#2027-01-01--freeze-the-compiled-candidate-without-cp-sat) ruled out the CP-SAT finish. The experiment has no night setting.

### Resume at Test A

Use the candidate image and keep the original content-addressed files in `runs/ihtc-b/sources`. The [manifest](../../docs/ihtc-strong-starts.json) pins their hashes and authors. A current download cannot replace an older start. The runner reserves 104 minutes for Test A with six workers, including verification and cleanup.

    python scripts/ihtc_compare.py --test A

Inspect all 48 results and `summary.json` in the printed `runs/ihtc-b/strong-comparisons` directory. Exit 1 means incomplete evidence. Exit 2 means a complete Test A missed the gate. Only after a failed first Test A and one revision using tuning cases alone may `--revision` select the second seed set. Stop on a second failure. The runner does not track prior attempts across directories.

    python scripts/ihtc_compare.py --test B

Test B reserves 126 minutes with six workers and reports each seed's fraction of the January 1 gap closed. Neither command promotes, packages or sends a schedule.
