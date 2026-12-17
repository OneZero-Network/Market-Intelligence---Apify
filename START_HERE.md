# Start here — v0.3.0 Buyer Demand Pilot

This is an update of the supplied `Market-Intelligence---Apify-main` repository (source ZIP commit `8e0921f055328f6f55110a84bd11b329321caafb`). It is an internal evidence-collection experiment, NOT a proven business.

## Run on GitHub (one workflow only)

1. Make a backup of your repository and existing `data-store` GitHub Release. **Do not delete the release or its database/checksums.** The buyer pilot does not restore, modify or publish that database.
2. Extract the replacement ZIP. Copy the contents of `Market-Intelligence---Apify-main/` into your existing local repository (not into a nested directory). Include hidden `.github/` and `.gitattributes`. Use Git/GitHub Desktop to commit and push to the default branch. Do not copy a new `.git` folder or delete the existing one.
3. Check that `.github/workflows/buyer_pilot.yml`, `src/mio/buyer.py`, `tests/test_buyer_pilot.py`, and `buyer_inputs/` are present on GitHub. The old seller collection cron triggers have been removed in this package; ensure the old versions of the YAML files really were replaced on the default branch. Cancel any already queued seller scans. The legacy tests are now manual, too.
4. GitHub > Actions > **Buyer Demand Pilot** > Run workflow. Select default branch, `limit=100`, `days=90`. Click Run workflow. No APIFY_TOKEN, PAT, paid API or Hetzner needed. GitHub Actions must be enabled and your free minutes/storage allowance must be available.
5. Open the completed run, scroll down to Artifacts, and download **buyer-reports-<run_id>** ZIP. Send that ZIP to the analyst. If the workflow is red, still download the artifact and send it with logs: partial/no-data runs deliberately exit nonzero. Artifacts expire after 14 days.
6. Do NOT run baseline_recovery, marketplace_baseline, weekly_market_discovery, or any old data-store workflow for this experiment. Do not run the 500 option until reviewing the 100 result.

## What the pilot actually collects

Five public issue searches on GitHub's REST Search API and five Ask HN searches on the documented Algolia HN Search API. Each requests 10 or 50 hits (one page). GitHub searches use open public issues updated within the lookback; HN uses story creation dates. Maximum 100 or 500 returned candidates before duplicates, validation and manual import. This is NOT complete coverage of buyer demand. Search results may contain many non-buyers. Some queries can return fewer or zero results, or be rate-limited. No pagination beyond first page; no retry loops or paid calls. The manifest records every query and errors. No credentials or profile endpoints, no contact list, no outreach, no raw full body saved. Short evidence excerpts are best-effort redacted; review before sharing. Keep the repository and artifacts private if needed.

Sources: https://docs.github.com/en/rest/search/search#search-issues-and-pull-requests ; https://docs.github.com/en/search-github/searching-on-github/searching-issues-and-pull-requests ; https://hn.algolia.com/api ; https://apify.com/ideas/how-it-works . Review applicable source terms and use only permitted public research. Apify Ideas, Upwork, Reddit, Algora, n8n and other sites are not automatically collected in this version. Optional manual public requests can be imported into `buyer_inputs/manual_requests.csv` (see docs/BUYER_PILOT.md).

## Why no new seller scan?

`buyer_inputs/supply_snapshot.csv` is a field-reduced copy of the actual 1,827-row opportunity export in `reports-50040148212.zip`, not the stale repository CSV and not the full 144,676-Actor baseline. The provenance JSON records the source and checksum. The snapshot's bytes are pinned; Git must not rewrite line endings. Title/slug matches are only research leads, not verified competitor equivalence. No-match is NOT a market gap. Existing usage counts are not paying-customer counts.

## Output artifact (send ALL seven files)

- `buyer_requirements.csv`: retained unverified candidates with URL, excerpt, claim, date and task labels.
- `buyer_demand_clusters.csv`: recurring task group counts, not independent buyers or paid demand.
- `demand_supply_gap.csv`: up to five indicative Apify matches per retained candidate; no-match explicitly uncertain.
- `rejected_opportunities.csv`: excluded and probable duplicate rows (for false-negative review).
- `commercial_opportunities.md`: summary and source-linked review priorities, not a build recommendation.
- `buyer_audit_sample.csv`: up to 30 stratified retained/excluded candidates, human fields blank.
- `buyer_run_manifest.json`: query results, failures, provenance, structural checks, run ID and commit.

If a fatal snapshot check fails, artifact may contain `fatal_error.txt` instead. No output is committed to Git or published to releases. Download artifacts for independent analysis.

## Decision gate

The code intentionally cannot approve any opportunity or verify a payment. A stated budget, bounty, feature request, low rating, repeated keyword or absence of an Apify listing cannot justify building. Independent analysis must reopen sources, verify buyer status, budget, recurrence, alternatives including native AI, access rights, delivery cost and real paid commitment. If no evidence supports a narrow reusable task, freeze the experiment.

## Test status at packaging

14 new buyer-pilot tests + 27 legacy non-storage tests passed (41 total). The legacy storage suite emitted three completed tests and timed out on its final test; complete storage certification is NOT claimed. This workflow does not use that storage subsystem. Live APIs and GitHub execution were not tested end-to-end here. See docs/BUYER_PILOT.md.
