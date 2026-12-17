# P0 corrective release 0.2.0 — December 17, 2026

Based on the supplied repository and baseline reports. The production database, live API credentials and GitHub execution access were not supplied. No real Actor records were synthesized or substituted.

| Finding | Implemented change | Remaining validation / limitation |
|---|---|---|
| P0.1 stale synthetic audit | Fixture origin explicit, stale generated files removed, fresh selected-run audit, baseline run ID, commit, configuration hash, consistent SQLite backup SHA256, sample tied to run | Run against real Release DB; 50 independent human checks are still pending. Audit samples up to 200 retained records, not exhaustive. |
| P0.2 nested review stats | Nested rating, review count, bookmarks with fallback paths; versioned migration | Verify recovered live field coverage. |
| P0.3 pricing | Preserve full pricing JSON and event/tier data, select effective historical detail price, correct monthly units, suppress invalid scalar PPE/tier comparisons | No claim that all workload costs or free quotas are known. |
| P0.4 competition | Remove common-token cutoff; alias normalization, deterministic candidate edges and counts across full baseline | Similarity still incomplete; no verified functional equivalence, cross-market or free-tool substitute census. No competition-favourability score from heuristic. |
| P0.5 scores | 65% evidence floor; explicit AI/compliance/differentiation/retention and reviewed feedback gates; Hold scores hidden; separate research queue | Genuine paid demand remains unknown. Manual assessments cannot substitute for commercial validation. |
| P0.6 enrichment | Public Actor detail observations, stats consumed by scoring and exports, pricing history, notice, deprecated, verified identity where available | Field presence must be tested live. Build schema fetch optional and off by default; output schema not verified. |
| P0.7 public complaints | Human-reviewed source-linked CSV import and evidence gate | No verified official review-text endpoint identified; automatic text collection and independent review not completed. |
| P0.8 completeness and history | Exact reported count and valid pagination required; incomplete status; observation timestamps, raw hash in identity, old snapshots retained, status on reappearance reset | Mutable offset pagination is not atomic. Legacy observation timestamps remain unknown. Missing listing not proof of deletion. |
| P1 storage | Verify stage, canonical and previous pairs; independent checksum for previous; fail closed on bad restore; atomic local restore; preserve monthly archive | Release pair promotion itself is not fully atomic. Real GitHub round-trip and fault injection still required. |
| P1 cost/control | Daily targeted 50, weekly detail 300, weekly full scan; rotating exploration; schedules gated off; proactive DB size budget; no generated CSV Git commits; immutable Action commit pins | Actual GitHub cost, duration, data-store size and storage headroom must be measured. |

## Offline acceptance testing

31 tests were run in three batches: 27 pipeline/CLI/P0 regression tests, 3 storage tests and 1 explicit previous-generation recovery test. All passed in the local environment. The suite uses synthetic public metadata and a fake GitHub CLI filesystem; it does not certify Apify or GitHub production behaviour. The prior 13 tests remain in the suite. Local run output is recorded in `docs/LOCAL_TEST_RESULTS.txt`.

## Commercial interpretation

The research queue lists candidates with low ratings (minimum review count), elevated failed/timeout run proportions, or a maintenance notice. Failure counts do not prove the provider was at fault. Active user counts are not paid demand. No business is validated by this release. The actual customer problem and competitor substitutes require independent research, and commercial launch requires real willingness to pay and lawful data access.

## Design decisions

Recovery is a bounded additive migration (original raw rows and their mapping retained); recovered v2 snapshots may duplicate raw storage. The 900 MB database ceiling is unchanged; the process fails safely if exceeded rather than deleting evidence. Legacy v1 data origin is deliberately not promoted to verified live. Schedules remain opt-in. A targeted detail observation is distinct from a full-market listing observation; full-market trend calculations use only timestamped listing observations, not snapshot creation dates. Pricing changes or failure rates from mixed observation times are not equivalent to contemporaneous comparisons. `weekly_deep_scan` and daily targeted runs update the evidence associated with the latest baseline without claiming a new full scan. The current scoring table retains the latest assessment for a baseline; immutable historical assessment versions are not yet implemented. The source snapshot and detail observations are retained. Reports are downloadable artifacts with 14-day retention; SQLite remains the durable store. Save needed report artifacts yourself.
