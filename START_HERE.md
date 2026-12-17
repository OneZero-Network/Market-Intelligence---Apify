# Start here — upgrade the existing GitHub repository

## Important: keep the December 17 baseline

Do **not** delete the existing repository, `data-store` release, tag, `mio.sqlite.gz` or `mio.sqlite.gz.sha256`. The uploaded source ZIP did not contain the live SQLite database; this update cannot reconstruct it from the report CSV. The new migration uses the database stored in your current GitHub Releases.

1. In your existing GitHub repository, open **Actions**. Cancel or let finish any old active scans. Disable any scheduled workflows while updating. In **Releases → data-store**, download `mio.sqlite.gz` and `mio.sqlite.gz.sha256` to your own computer as a separate backup. Do not upload that large database into the repository. Retain the original ZIP too.
2. Extract the new ZIP. It contains a folder named `marketplace-opportunity-intelligence`. Copy its **contents**, including the hidden `.github` folder, into a local clone of your existing repository. Use GitHub Desktop or Git CLI to commit the changed files to the default branch (usually `main`). Do not replace the `.git` folder. Remove old generated files `audit/latest_audit.md` and `audit/manual_verification_sample.csv` if they still exist; keep any separately completed human verification records in a safe location. Old committed reports are historical only; this package stops committing generated CSVs and reports. Do not copy or commit local `data/`, API tokens or secrets.
3. Go to **Actions → tests → Run workflow** (or check the push-triggered tests). Wait for the workflow to complete. If it fails, stop and inspect logs.
4. **Actions → baseline_recovery → Run workflow**. This is the first data workflow to run on the updated repository. It restores your existing database, adds schema v2 tables, reprocesses retained raw payloads, regenerates scores and reports, and creates an audit sample. It does not call Apify. A failed recovery is not promoted to the durable release. If the original retained database plus new snapshots exceeds the 900 MB configured limit, recovery stops rather than discarding data. Do not raise the limit blindly; preserve the original backup and review storage requirements.
5. Download the `reports-<run ID>` artifact. Inspect `audit/latest_audit.md` and `exports/research_queue.csv`. The original baseline will be labelled `legacy_unverified` because v1 did not persist origin metadata. Automated integrity PASS is not production acceptance. Look for an audited run ID and the real Actor count, not 35 Widget test records.
6. **Actions → live_sample_recheck → Run workflow**. This re-fetches up to 50 original IDs and reports per-field equality, differences or missing fields. It does not publish a changed DB. Differences may be genuine changes since the baseline; not automatically defects. The API recheck is not a human audit. Independently compare the 50 listings in `manual_verification_sample.csv`, record reviewer/time/source, and preserve your completed CSV. Do not mark unreviewed fields as verified.
7. **Actions → daily_market_scan → Run workflow**. Despite its legacy workflow name this now performs bounded targeted detail enrichment (50 Actors), not a full scan. Inspect `reports/enrichment/`, `exports/opportunity_scores_latest.csv`, `exports/research_queue.csv`, and `exports/competitor_candidates.csv`. `weekly_deep_scan` is a larger (300 Actor) enrichment; run only after the pilot succeeds.
8. Do not activate automatic scans until you have reviewed the outputs and costs. Scheduled jobs have a gate: only set the repository variable `MIO_ENABLE_SCHEDULES` to the exact string `true` in **Settings → Secrets and variables → Actions → Variables** when you approve. Do not use a secret for this variable. Manual dispatches remain available. If old workflows were disabled in the UI, re-enable only the ones you want after review.

## Workflow choices

| Workflow | Purpose | Initial operation |
|---|---|---|
| tests | Local fixture tests in CI, no release access | First |
| baseline_recovery | Offline migration from existing Release database | Second |
| live_sample_recheck | Read-only 50-ID live comparison | Third |
| daily_market_scan | Targeted enrichment up to 50 Actors | Fourth |
| weekly_deep_scan | Targeted enrichment up to 300 Actors | After pilot |
| weekly_market_discovery | Full-market discovery | After approval |
| marketplace_baseline | Full scan or first-time initialization | **Do not run first on existing data** |
| system_audit | Automated integrity, no database publication | On demand |
| monthly_market_audit | Monthly report and archive | After approval |

## Recovery and rollback

Keep your manually downloaded backup. Current and previous compressed database generations are checksum-verified. The release also keeps a separately staged pair. GitHub asset promotion is not atomic across two files: a failed promotion must be investigated, not silently accepted. Restore normally fails if current checksums disagree. A technical operator can restore the previous generation to a clean data directory with `python -m mio storage restore --previous` (with `PYTHONPATH=src`, authenticated `gh` and `GH_REPO` set). Inspect the DB before intentionally promoting it; it can be older than current data. Never use `--allow-empty` to bypass a broken restore. For rollback of code, revert the code commit and restore the **matching v1 database backup** if needed, rather than allowing v1 to write into the migrated data.

## Send back these files after the pilot

- The entire `reports-<run ID>.zip` artifact from baseline_recovery and daily_market_scan.
- The entire artifact from live_sample_recheck.
- Any failed workflow logs.

No need to buy Hetzner or add paid services. A research queue is not a product approval. If all candidates are Hold, that is an acceptable outcome until the evidence improves.
