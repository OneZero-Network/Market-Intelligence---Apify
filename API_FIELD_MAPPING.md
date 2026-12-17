# API availability & field mapping  (STATUS: UNVERIFIED - no live access from build sandbox)
| Required field | Source (expected) | Status |
|---|---|---|
| Actor ID, name, username, URL | `/v2/store` item `id,name,username` (+ derived `apify.com/{username}/{name}`) | expected available |
| Category / tags / description | item `categories`, `tags`, `description`, `title` | verify `tags` |
| Created / modified | item `createdAt/modifiedAt` if present, else `/v2/acts/{id}` | verify |
| Total / 7d / 30d / 90d users | item `stats.totalUsers`, `totalUsers7Days`, `totalUsers30Days`, `totalUsers90Days` | expected available |
| Runs, 30d success/fail | `stats.totalRuns`, `stats.publicActorRunStats30Days{SUCCEEDED,FAILED,TIMED-OUT,ABORTED,TOTAL}` | verify |
| Ratings / review count | item `actorReviewRating` / `actorReviewCount` (fallback keys tried) | verify; may be absent |
| Review text, complaints, requests, unresolved issues | none confirmed in public API | **UNAVAILABLE in v1** |
| Pricing | item `currentPricingInfo{pricingModel,pricePerUnitUsd,unitName,pricingPerEvent}` (raw kept in `pricing_json`) | verify event pricing shape |
| Input parameters | `/v2/acts/{id}/builds/default` -> `inputSchema` | verify endpoint |
| Output structure | not collected (would require runs) | unavailable |
| Integrations / MCP | category contains MCP, or text mentions MCP; integrations not collected | partial |
| Listing status | presence in store listing + direct probe of missing actors | implemented |
Procedure for first live run: run baseline, open the "Missing information" table in the daily report, compare 5 raw payloads (`raw_zlib`) with `normalize.py`, correct mapping, re-run `--fresh`.
