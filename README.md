# Marketplace Opportunity Intelligence 0.3.0 — Buyer Demand Pilot

**Current direction:** manually triggered buyer-request pilot. Start with [START_HERE.md](START_HERE.md). The buyer workflow uses a supplied historical snapshot, not the live seller database; no seller scans or scheduled jobs are needed. See [docs/BUYER_PILOT.md](docs/BUYER_PILOT.md).

## Archived seller-pipeline instructions (v0.2.0)


Internal Apify marketplace research tool. This is a **P0 corrective release candidate**, not a commercially validated product. Start with [LEGACY_START_HERE.md](LEGACY_START_HERE.md), especially if you have already collected the December 17 baseline.

## What it does

- Collects public marketplace listings via the documented Apify API; retains versioned raw and normalized evidence and observation timestamps.
- Reprocesses retained v1 raw payloads without contacting Apify; keeps the original rows and migration mapping.
- Collects bounded public Actor detail statistics; separates observed usage, failure rates, pricing, and missing evidence from commercial judgment.
- Exports a research queue based on usage plus observed weakness; competitor retrieval is a heuristic, not a verified market map.
- Uses GitHub Actions and the existing `data-store` release; scheduled scans are disabled by default.

## Commands (local)

Python 3.11+; in the repository directory:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
# Set PYTHONPATH=src for the following commands, or use the GitHub workflows.
python -m mio storage restore
python -m mio reprocess
python -m mio verify
python -m mio targeted
python -m mio weekly
python -m mio audit
```

`baseline` performs a full Store scan; `targeted` fetches up to 50 Actor details; `weekly` fetches up to 300. `verify` performs a cross-endpoint recheck of up to 50 IDs from the latest baseline, NOT independent human review. `feedback config/feedback_template.csv` imports manually reviewed public evidence. `storage persist` publishes the local DB; use only after checking results. Do not run two writers concurrently. Use a clean `MIO_DATA_DIR` for restore. Full scans may be incomplete due to API changes or budgets; return code 3 means partial, 1 means failure.

## Data and billing

No paid AI service, server or browser scraping is required. The APIs expose usage, not paying-customer counts, and not all review text or competitive facts. GitHub minutes, API allowance and storage costs depend on the account. Keep the data-store release private where required by data-use terms; public marketplace access is not a blanket license to redistribute. Use only authorized public metadata. The original raw archive can contain metadata collected by v1; inspect data rights before redistribution.

See [docs/RELEASE_NOTES_0.2.md](docs/RELEASE_NOTES_0.2.md) for fixes, local tests and remaining limitations, and [docs/API_FIELD_MAPPING.md](docs/API_FIELD_MAPPING.md) for field paths.
