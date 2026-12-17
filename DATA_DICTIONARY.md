# Data dictionary (SQLite, `src/mio/db.py`)
Convention: `NULL` = unavailable at source; `0` = genuine zero. All timestamps UTC ISO-8601 `Z`.

| Table | Meaning |
|---|---|
| `runs` | one row per execution: run_id, kind (baseline/daily/weekly), status (running/partial/complete/failed), git_sha, config_hash, api_total_reported, counts, checkpoint JSON, notes (coverage, removal-detection on/off) |
| `run_errors` | every error with stage, URL (token never stored), HTTP status |
| `actors` | one row per Actor ID: first/last seen run+time, status active/missing, `missing_check` (direct probe result) |
| `actor_snapshots` | store-level facts, **one row per content change** (`UNIQUE(actor_id, content_hash)`); includes `source_url`, `collected_at`, `raw_zlib` (zlib of exact JSON item) + `raw_sha256` |
| `actor_seen` | presence of each Actor in each run -> effective snapshot (history without duplication) |
| `actor_details` | actor-get level facts (created/modified, versions, input schema properties, MCP mention), change-only |
| `reviews` | reserved; not populated in v1 |
| `opportunity_scores` | per run+actor: composite, known_weight_fraction, decision, dims_json, reasons_json, config_hash (reproducible) |

Key `actor_snapshots` columns: users_7d/30d/90d, total_users, total_runs, runs_30d_{total,succeeded,failed,timed_out,aborted},
rating, review_count, bookmark_count, pricing_model, price_usd, price_unit, pricing_json, mcp_status (`category`|`mentioned`|NULL),
categories_json, tags_json, created_at, modified_at.
Lineage: `content_hash` = sha256(canonical normalised row); `raw_sha256` = sha256(raw item JSON). The audit re-derives both.
