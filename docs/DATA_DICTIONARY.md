# Data dictionary — schema v2

All timestamps are UTC when collected by v2. `NULL` is unknown/unavailable, not zero.

| Table | Meaning |
|---|---|
| runs | Execution kind, state, start/end, source origin, commit/config and scan statistics |
| run_errors | Collection errors tied to run |
| actors | Stable Actor identity and last observed listing state; missing not necessarily deleted |
| actor_snapshots | Original v1 and v2 raw/normalized Store snapshots, unique by actor/content identity; v2 includes raw hash and normalizer version |
| actor_seen | Run/Actor to effective snapshot; `observed_at` is the actual observation time in v2, NULL for legacy unknown |
| snapshot_migrations | Original v1 snapshot ID to recovered v2 ID; records preserved |
| actor_details | Versioned public Actor detail evidence (allowlisted public metrics for v2) |
| detail_observations | Per-run Actor detail observations, actual time and public metrics/pricing history JSON |
| reviews | Legacy reserved table; no automatic review text collection |
| feedback_evidence | Reviewed public source URL, Actor ID, observation time, kind, short paraphrase and reviewer |
| opportunity_scores | Latest calculated evidence for an Actor and listing run, not an immutable historical assessment archive |

Raw hashes represent retained bytes, not proof that external claims were true. Data-origin values: `live` (normal CLI collection), `fixture` (test configuration), `legacy_unverified` (pre-v2 data). Human audit remains separate.
