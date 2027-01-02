# From benchmark to recipient

Work on value-hospital-delivery. Keep trial mode unchanged. Never send.
Run python scripts/check.py before each commit. Record external failures separately.

1. Done. See problems/ihtc/README.md. 60 files, 480 components, 9 negatives. Run ihtc-value-01 screened out after 2 pairs, allowance 2/8.
2. Done. Fresh PyVRP and HiGHS comparisons on confirmation. Published-start costs are reference only. Unknowns display explicitly.
3. Done. Compare night.py --dry-run with --dry-run --preview-value. Value mode remains off. The morning page shows levels and pause reasons.
4. Done. Hospital gate 60 positive, 9 negative, mutation rejected. UHHC blocked on a documented recipient. Generic subscription draft path exercised with offline fixtures only.
5. Done. Local drafts on qualifying confirmation, hash approval before the morning send list. python publish.py --sample-package and --check-package SAMPLE verify the four-file example. No live send.

## Lane B screen | frozen before scoring, 2026-12-30

Scope is one published-start certificate. This follow-up authorizes pushing only the review branch and opening its draft PR. No submissions.

1. Reference and gate ready. [Ranking](ihtc-ranking.csv) uses descending (min(cell,file) - LB) / LB. All 60 files fetched today. Bounds from [Guericke et al., Table 5](https://arxiv.org/pdf/2511.04685). Instances credited to [IHTC 2024](https://ihtc2024.github.io/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). CSV includes each starting author's name and file hash.
2. Calibration only. Three damaged shifts and up to three changed theaters, 30s, one thread, seed 431. m04 recovered 231/233, m16 2410/2610 and m27 5782/6203. Repeat with the overloaded-room variant before scoring. Require >80% recovery on each.
3. Screen m27 m16 i07 m18 i12 m04 i17 i15 i27 m20 i21 i08 in that order. 600 seconds per instance including model construction for each subproblem, excluding Docker startup. One CP thread per instance, at most six simultaneously. Seeds 431 through 436, increment at each 100-second checkpoint. Resume only with identical solver, image and start. Stop each case at the first strict gain and certify immediately. Reject a stale reference, disagreement, violations, ties and calibration artifacts. Stop by 21:00 local, no daytime invocation before 06:00.
4. Once one certificate is secured finish the required screen, then stop. Otherwise follow only measured progress, at most six additional hours. Do not buy extra time for pure ties. Use a new neighborhood if the telemetry supports it. After each round request one change from the subscription route, with a shared total limit of 20. Stop on budget or safety cutoff. Never touch the default worker or scheduled tasks.

Calibration repeat damage02 passed before scoring. In 30s, m04 recovered 233/233 at 32.29 subproblems/s, m16 2305/2610 at 20.40/s and m27 5465/6203 at 5.17/s. The variant did not uniformly improve calibration. No solver superiority is inferred.

## Corrective screen | 2026-12-30

The original main01 measurements retain the day-index limitation in the roster-only neighborhood. All 12 used the same archived worker. See docs/ERRORS.md. The corrected roster passed the targeted final-day damage check. The broader damage03 repair recovered 100%, 93.68% and only 64.95% on m04, m16 and m27 respectively, so it did not qualify. Recalibrate with peak-overload selection (damage04) under the same 30-second, one-thread, seed 431 conditions and require >80% recovery on every case.

If calibration passes, replace the affected screen once as main02. Keep the original ranking and budget. Run m27 m16 i07 m18 i12 m04 i17 i15 i27 m20 i21 i08 with one thread, 600 seconds each, six concurrent cases, seeds 431 through 436. Exclude any already-certified case. The corrective run tests the repaired roster and two strict patient neighborhoods. Charge its entire wall time against the six-hour extension ceiling as a precaution. No further search on ties. Stop an instance on its first verified improvement, finish the required breadth and package any verified results. No later than 21:00 local. Do not change scheduled tasks or mode.

Damage04 passed the original threshold before main02. Recovery was 232/233 on m04, 2595/2610 on m16 and 6176/6203 on m27. The calibration review flagged 45 UNKNOWN outcomes in 54 ward calls. Keep the calibrated operator frozen for the corrective screen. A lower timeout rate alone would not establish a better result.

## Review handoff | 2026-12-30

1. Done. Draft PR 13 targets master. The trial configuration, normal evaluation gate and default Docker image remain unchanged by this follow-up.
2. Done. Lane B now uses a strict, two-validator certificate. Rescan the public sources and rebuild the local package with python -m problems.ihtc_b.certificate --package screen/main02 before submission.
3. Done. The separate hospital image and damage04 passed calibration. The search checks the incremental cost every ten attempts, after a gain and on exit. Host verification covers every saved chunk.
4. Done. Both screens completed 12 cases without worker failures. Both validators checked every endpoint. The precommitted stop rule ended the search. Six subscription reviews charged 12 of 20 units. Results and credits are local in runs/ihtc-b/screen/main02/endpoints.csv, neighborhoods.json and the per-instance proof files. The review suggested a smaller two-room exchange to reduce unresolved ward attempts. No further search in this session. No external submission or acceptance.
5. Done. Full 540-minute previews in both modes. See docs/DECISIONS.md. The opt-in preview separates CPU time from model units. The brief lists the historical confirmations and recent spending window separately. Value mode remains off.

## Steady hospital search | 2026-12-30

1. Done. Preserve the first certificate, continue to the time limit, compare fresh sources before extensions, and isolate stale evidence. Up to six single-core workers subject to the configured fraction and absolute deadline.
2. Done. One configurable credit name, Wes Sander by default. Keep each original author. Never repeat sent costs.
3. Done. Tested CVRP confirmation on the old image without PyVRP. The comparison remained uncredited. PR 13 describes the reserve, trial impact and rebuild command.
4. Done. Experiment frozen before scoring. Compare the eeaab5a worker and proposed adaptive two-room worker for i26, i23, i28, i17, m26 and m29. These large cases have recent public updates. Use the identical frozen public solution for both arms, 90 solver seconds, one thread, seeds 611, 612, 613. No early stopping for scoring. Retain the candidate only with positive summed paired cost reduction and more wins than losses, and require a majority of attempted two-room repairs to resolve. Targeted suite results cannot establish general superiority. Use a separate 540-second continuation for the privately supplied schedule. Then refresh all 60, scout each with roster and theater under equal budgets, and measure the fraction improving among publication dates zero to two calendar days old versus older ones. Use the accepted operator portfolio for further refinement. Respect the three-hour wall limit and 21:00 cutoff. All result data stay under ignored runs. No model calls for search.

The candidate passed the predeclared retention rule. For the daytime pass, use six or fewer one-core jobs, 30 solver seconds per scout, seed 901, roster and theater only. Start from the refreshed public file except for the operator-supplied continuation. Exclude the private continuation from the primary publication-age comparison. Give all cases published in the last three calendar dates and every improving scout another 90 seconds with all moves, seed 911, after refreshing each source. These follow-ups are excluded from the equal-time age comparison. Keep the lower of the current file and cell as the certificate threshold.


Completed all 18 pairs, all 60 scouts and 29 follow-ups. Both validators agreed at all 89 daytime endpoints. Age alone did not establish a reliable targeting rule. Keep the all-instance scout and prioritize measured gains. Local evidence is in runs/ihtc-b/paired-steady.csv, steady-moves.json, steady-60.csv and screen/steady-* under that same directory. Zero search allowance used. Six deliberately overdue workers were gone before the deadline. The morning page identifies one verified package and gives reasons for withholding older ones. Use python -m problems.ihtc_b.certificate --package daily before sending. Value mode stays off. The operator controls submissions and acceptance records.

## Strong search preregistration | 2027-01-01

Commit this plan before any scored comparison. Work in the sandbox only, from 06:00 to 20:30 Eastern, with at most six one-core workers.

1. Exploratory scratch: run SDU and the best general Lajci solver for 600 seconds per solver on i26 and m26, seed 701, without tuning. Use an independent checker and record the move rate. This is exploratory, not scored evidence.
2. Tune only on i12, i22, m13 and m22. Include an ablation of a small CP-SAT finishing share; retain it only if the tuning evidence shows improvement. Freeze the candidate before Test A.
3. Test A: compare old LNS and new search from the same frozen start per instance on i23, i26, i27, m26, i19, i29, m21 and m28. Each arm gets 600 seconds on one core for seeds 701, 702 and 703: 48 runs total. Use older source files with these filename prefixes and costs: i23 e7d4a79f9e43, 36479; i26 c0ba0c7bb87d, 60423; i27 24bdfd9df979, 47000; m26 345ff6a3312e, 67461. For the other four, freeze the current public start and record its cost, hash and author before scoring.
4. Test A passes only if the new search has a strictly lower median cost on at least six of eight instances, a higher median on none, and total gains across runs are both at least ten times the old search's total gains and at least 100 points. Both validators must agree on cost and report zero violations for every final solution. Report every run, including failures, with no exclusions.
5. Test B: from the same four older starts, run 60 minutes per instance for seeds 701 and 702. Report each fraction of the starting gap closed against the fixed January 1, 2027 leaders: i23 36457, i26 60208, i27 46865 and m26 67125. There is no Test B gate. Never use newer schedules for the solver or tuning.

If Test A fails, one optional revision may tune only on the four tuning instances, followed by one repeat of Test A using seeds 711, 712 and 713 with the same gate. Stop after a second failure. A Test A pass is required for integration; the integrated search remains off by default.

### Development comparison fixed before tuning

Use seed 701 and 120 solver seconds on each of i12, i22, m13 and m22. Compare the empty start at temperature 200, the published start at 5 and the same published start at 5 with 108 seconds of compiled search and 12 seconds of the existing CP-SAT repair. All use one core and cool to 0.5. Record all 12 outcomes. This tests two starting strategies together with their temperatures. It cannot separate the effects of temperature and starting state.

Keep the CP-SAT finish only if all four finished schedules validate, it yields a lower total cost than the full-time warm search, and no individual cost is higher. Otherwise omit it from the scored candidate. Use the independent Python and official checks for the comparison. Do not tune from correctness audits, profiling or throughput probes. Test A always uses the specified frozen starts, regardless of this pilot.
