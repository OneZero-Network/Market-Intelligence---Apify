# System Audit - 2026-12-17T07:43:30Z

**Overall: PASS**

| Check | Result | Severity | Detail |
|---|---|---|---|
| schema_version | ok | error | version=1 |
| sqlite_integrity | ok | error | PRAGMA integrity_check |
| foreign_key_orphans_seen | ok | error | actor_seen -> snapshot |
| snapshot_actor_registered | ok | error | every snapshot has an actors row |
| no_duplicate_snapshots | ok | error | 0 duplicate (actor_id, content_hash) |
| no_consecutive_identical_snapshots | ok | error | 0 consecutive identical hashes |
| raw_payload_sha256 | ok | error | 0/35 mismatches |
| raw_to_processed_lineage | ok | error | 0/35 reprocessed hashes differ (normalizer changed?) |
| raw_schema_valid | ok | error | 0/35 invalid |
| coverage:20261217T074330Z-daily-5d05af | ok | warn | 1.000 of API total |
| coverage:20261217T074330Z-daily-3fe53a | ok | warn | 1.000 of API total |
| historical_consistency_actor_count | ok | warn | latest vs previous scanned change -0.0% |
| any_complete_run | ok | warn | 2 complete runs |
| no_stuck_runs | ok | warn | 0 runs stuck in 'running' >24h |
| data_freshness | ok | warn | last complete scan 0.0h ago |
| no_duplicate_seen | ok | error | 0 |
| db_size_limit | ok | error | 0.0 MB (limit 900) |

Manual verification sample (50 actors): `/home/claude/marketplace-opportunity-intelligence/audit/manual_verification_sample.csv` - a human must compare each row with the live listing; this file is NOT evidence until the `verified_*` columns are filled in.
