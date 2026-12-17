# Design, limitations, cost, effort

## 1. Approach
Official API only (`GET /v2/store`, `GET /v2/acts/{id}`, default-build input schema). No browser scraping, no paid services.
Pipeline per run: restore store -> paginate `/store` (checkpointed) -> validate each item -> hash normalised content ->
insert snapshot **only if content changed**, always record presence in `actor_seen` -> finalize (removal detection only
if status=complete and coverage >= 98% of API `total`) -> diff vs previous complete run -> score -> report -> persist.

## 2. Durable storage
SQLite is gzip-compressed and stored as an asset on a GitHub Release (`data-store`), with SHA-256, `integrity_check`,
post-upload re-download verification and one previous generation (`mio.prev.sqlite.gz`). Monthly immutable copies:
`snapshot-YYYY-MM` releases. Git only receives small Markdown/CSV reports. Missing store = hard failure (except the
manual baseline) so a failed restore cannot silently restart history. Persist runs even after failure/timeout.
All workflows share one concurrency group (no concurrent writers). Note: GitHub keeps at most one *pending* run per group.

## 3. Data semantics
Unavailable = `NULL` (key absent/JSON null). Zero = `0`. `FREE` pricing model => price 0.0 (stated by source).
Nothing is estimated. Reviews table exists but is **not populated** (see limitations).

## 4. Scoring
15 dimensions, 0..1, higher = more favourable to building, weights in config. 8 are derivable from marketplace data;
7 (technical feasibility, infra, AI-replacement resistance, differentiation, retention, compliance, maintenance burden)
are **manual only** via `config/manual_assessments.yml` (each requires a source URL). Unknown dimensions are excluded and
the report shows the known-weight fraction. Decisions: `Reject` (demand below threshold/unfavourable manual input),
`Hold`, `Investigate` (= spend research effort; never "build"). Top 10 is one-per-competitor-cluster and may be empty.

## 5. Reverse-logic checklist (manual, per shortlisted opportunity)
Answer in the weekly report workflow notes / manual_assessments: (1) can ChatGPT/Claude/Gemini do it; (2) free OSS equivalent;
(3) # equivalent Actors; (4) cheaper/faster/better-established competitors; (5) needs external data/permissions/continuous run;
(6) accumulates original data; (7) reason to return; (8) platform obsolescence risk; (9) evidence of *paid* demand; (10) legality.
The system does not automate these; it refuses to score them without human input.

## 6. Estimated cost (assumptions, unverified until live run)
Store size unknown; assume <=30k actors => ~300 requests/scan (page size 100), +~900 if the 3 extra sort passes are needed.
Weekly detail: ~300 actors x 2 calls = 600 requests. Runner time ~10-40 min/daily scan (0.35 s spacing). Monthly ~ 15 scans + 4 weekly
~ 600-1,500 runner-minutes: **$0 on a public repo; may exhaust the 2,000 free minutes on a private repo - prefer public/free or set `min_interval` lower.**
Storage: change-only snapshots with compressed raw payload; growth depends on how often metrics change (popular actors change daily).
Measure in the first week; `limits.max_db_mb` audit alarm at 900 MB. No Hetzner, DB, dashboard or AI subscription. Monthly cash cost: **$0** expected.

## 7. Compliance considerations
Review Apify Terms of Use / API terms and robots policy before relying on this commercially; store only public listing
metadata; no personal data (developer usernames are public identifiers - minimise; do not enrich). Commercial reuse of
derived data and any future display of competitor text needs legal review (acceptance item 10 is **not** answered by this code).
Rate limits are conservative; we do not evade access controls.

## 8. Known limitations / honest status
- **Not run live.** The build sandbox could not reach `api.apify.com` (HTTP 000). Field names in `normalize.py` and sort values
  (`popularity|newest|lastUpdate`), `/builds/default`, `publicActorRunStats30Days`, rating/review keys are from documentation
  recall and are **UNVERIFIED**. First live run may show them as 100% missing in the audit "Missing information" table: fix mapping, don't trust blanks.
- **No customer review text / complaints / feature requests / unresolved issues**: no confirmed public API. Needs a decision:
  permitted HTML collection (terms check) or accept the gap. Rating-based dissatisfaction depends on whether the store payload exposes ratings.
- **No baseline dataset, no real sample reports, no 50-actor manual verification, no live acceptance test** were possible; `samples/` is synthetic.
  `audit/manual_verification_sample.csv` is generated for a human to complete.
- Competition clustering = title-token overlap heuristic; "similar" is not "equivalent". Verify manually.
- Per-actor `users_30d`-style stats are platform usage, not paying customers or revenue; no revenue estimates are produced.
- Actions are pinned to release tags, not commit SHAs (could not verify SHAs offline) - pin before production.
- Execution cost is request/minute count, not billing data.
- The `monthly` workflow runs the audit + historical report; deeper trend/category analysis is basic in v1.

## 9. Estimated remaining effort (one engineer)
Day 1: push, run baseline, fix field mapping against real payloads. Day 2: tune pagination/coverage, size/time. Day 3: review-source decision +
terms check. Day 4: 50-actor manual verification + failure drills in real Actions (interrupt, duplicate dispatch). Then 2-3 weeks of daily history
before growth/maintenance signals mean anything. ~1 working week + observation window.
