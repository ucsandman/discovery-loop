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
