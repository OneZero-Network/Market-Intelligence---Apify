# marketplace-opportunity-intelligence

Lightweight, automated **Apify Marketplace Intelligence System**: collects the public Apify Store via the official API,
keeps change-only historical snapshots, scores opportunity *indicators* transparently, and writes daily / weekly /
monthly reports plus an integrity audit. Scope: Apify only (the `marketplace` boundary is `collect.py` + `normalize.py`).

> **Status: built and unit-tested against a mocked API. NOT yet run against live Apify.** See `docs/DESIGN.md` §8.

## Quick start
1. Create a new GitHub repo `marketplace-opportunity-intelligence`, push this folder.
2. (Optional) add secret `APIFY_TOKEN` (public store endpoints should work without one). Settings > Actions > allow read/write permissions.
3. Run **Actions > marketplace_baseline** (manual). It creates the durable store (`data-store` release).
4. Daily/weekly/monthly/audit then run on cron; all can also be triggered manually.
5. Reports land in `reports/` (committed), `audit/latest_audit.md`, `exports/opportunity_scores_latest.csv`.

Local: `pip install -r requirements-dev.txt && python -m pytest -q`; `PYTHONPATH=src python -m mio daily`.

## Where things are
| Path | Purpose |
|---|---|
| `src/mio/collect.py` | paginated scan, checkpoint/resume, change-only snapshots, removal detection |
| `src/mio/http.py` | rate limit, retries/backoff, timeouts, request budget, token redaction |
| `src/mio/normalize.py` | raw -> columns; `NULL` = unavailable, `0` = genuine zero |
| `src/mio/scoring.py`, `opportunities.py` | configurable scoring; unknown stays unknown |
| `src/mio/audit.py` | integrity checks + 50-actor manual verification sample |
| `src/mio/storage.py` | durable SQLite store as GitHub Release asset (checksum, integrity, round-trip verify, prev generation) |
| `config/config.yml` | all limits/thresholds/weights; `config/manual_assessments.yml` human judgements |
| `.github/workflows/` | 5 required workflows + `_pipeline.yml` (shared) + `tests.yml` |
| `docs/` | DESIGN (approach, limits, cost, effort, compliance), DATA_DICTIONARY, API_FIELD_MAPPING |
| `samples/` | **synthetic** sample reports (format only) |

Principle: a green workflow is not proof of correct data. Read `audit/latest_audit.md`, not the Actions badge.
