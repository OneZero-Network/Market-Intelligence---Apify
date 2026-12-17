# Buyer-demand pilot v0.3.0

## Scope and lineage

A read-only, bounded addition to the original repository. No changes to the seller pipeline's storage, schema, source API or historic DB. Seller schedule triggers removed; manual entry points retained. Legacy repo-generated reports are omitted from the ZIP to avoid confusing stale reports with new evidence; copies already in Git can be archived separately. Existing 1,827-row recovered supply snapshot comes from the supplied reports-50040148212.zip. Source and extracted checksums in buyer_inputs/supply_provenance.json. Data rights and production certification are not established by inclusion. Keep data internal and verify source terms.

## Local use

```sh
python -m pip install -r requirements-dev.txt
PYTHONPATH=src python -m pytest -q tests/test_buyer_pilot.py
PYTHONPATH=src python -m mio.buyer --limit 100 --days 90 --out buyer_reports
```

Windows PowerShell: `$env:PYTHONPATH='src'` then run the commands without the `PYTHONPATH=src` prefix. Use fresh output directories for each local run. No live credentials are needed. Return codes: 0 bounded queries completed and structural checks passed; 3 partial/no-data/structural failure; 2 supply snapshot verification failed. Even exit 0 means no commercial approval.

## Sources and selection

GitHub: anonymous `/search/issues`, `is:issue is:open is:public`, `in:title,body`, recent update filter, descending updates. HN: Algolia `/api/v1/search_by_date`, `tags=ask_hn`, recent creation timestamp. Five queries per source with equal caps. HTTP timeouts and two-second spacing; no automated retry or bypass. Non-200 responses recorded with status. API totals are overlapping query totals, not market size. Result snippets and commercial signals are rule-based, not model-verified. Claims may describe third parties, already-completed purchases or noncommercial projects; seller detection may misclassify. Candidate caps are before filtering; exact unique result counts may be lower. HN discussions are not open purchase orders. GitHub open issue state does not establish a still-available budget.

Optional manual rows: `buyer_inputs/manual_requests.csv` header already included. Add only short, lawfully accessible public requirement excerpts with HTTPS URL (no credentials, tracking query or fragment), ISO publication date, optional updated date and stated status, title, excerpt. No profiles or private contact details. Source is marked manual and status unverified; rows only fill unused candidate capacity. For restricted sites, do not automate without permission. No rows prefilled. Never commit private or sensitive data. No automated retrieval of manual URLs.

## Data dictionary

- request_id: source + source ID, unique within run. manual IDs derive from source URL.
- source_url, published_date, updated_date, status: source identity and reported dates/state; no verification of current commercial availability.
- retrieved_utc, query_hits: collection observation time and matched search strings.
- title, requirement_excerpt, excerpt_sha256: minimized, best-effort redacted text and checksum of normalized title/newline/excerpt (before CSV spreadsheet escaping).
- intent_class: rule-based classification; budget_or_spend_claim does NOT distinguish funded or paid. budget_claims_json records explicitly mentioned amounts near spending language; currency symbol `$` is intentionally unspecified. Unsupported formats, including shorthand amounts, may be omitted. No conversion or totals. Context is not proof of scope or payment.
- recurrence_signal, failure_signal: keyword presence, not verified frequency or failure.
- task_cluster: heuristic taxonomy; ambiguous/unclassified intentionally retained for review.
- duplicate_group: probable duplicate based on URL/text/high overlap; not a confirmed same buyer. Excluded from cluster counts pending review.
- source_group: repo/thread or manual domain; NOT buyer ID. No author profiles collected.
- review_status, commercial_decision, reason: every retained row pending human review/HOLD; no scores or automatic GO.
- demand_supply_gap: candidate_count is lexical matches over the limited snapshot; top five only, price/event fields copied without assuming comparability. No-match is unknown. Not a comprehensive search of external alternatives.
- buyer_demand_clusters: grouped candidate counts, self-reported commercial language and recurrence signals. No estimated revenue.
- manifest: source queries, failures, checksum and structural checks. Structural integrity does not certify evidence or a live buyer. Human review sample is stratified by classifier label; no precision or recall claimed before manual review.

## Verification before decision

Review original URLs for all high-intent candidates and a representative sample of excluded rows. Mark actual buyer vs seller, budget vs technical budget, date, availability, recurrence, duplicate, and required output. Compare common task across unrelated requests. Look outside Apify for substitutes (free/open-source/native AI). Verify permission, processing costs, support burden, how users discover and pay, and a genuine paid commitment. Do not derive revenue from search hits, votes, active users or advertised budgets. Zero valid opportunities is an acceptable outcome.

## Privacy and constraints

No raw full-body archive, author/login collection, user accounts, credentials, outbound messages, private repos, bypasses, or paid API. Short excerpts may still contain unexpected personal/sensitive data or commercial secrets published by others; redact/remove before sharing; do not use to contact or profile individuals. Public access is not a license to republish. Never publish this dataset as a product without verifying terms. CSV formula escaping is applied to exported untrusted strings. No arbitrary URL requests from collected text. No external LLM calls. GitHub Actions quotas/storage limits still apply; no scheduled collection.

## Local tests / remaining limitations

At packaging: 14 buyer tests passed, 41 tests passed with legacy storage tests excluded. Tests exercise mocked API payloads, rate-limit reporting, 100/500 caps, classification, currency parsing, redaction, deduplication, checksum, import and outputs. They are not live API tests and do not prove classifier accuracy. Legacy storage test run timed out after three tests completed (fourth not certified). No attempt to repair unrelated storage layer. Live workflow must be run by repository owner. No buyers or payments confirmed. This is a one-off research pilot, not a new platform or commercially validated service.
