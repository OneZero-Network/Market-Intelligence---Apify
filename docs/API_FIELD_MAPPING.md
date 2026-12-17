# API fields — documented shape and live verification status

Official source documentation checked for this release:
- https://docs.apify.com/api/v2/store-get
- https://docs.apify.com/api/v2/actor-get
- https://docs.apify.com/api/v2/actor-build-get

| Field | Mapping | Notes |
|---|---|---|
| Actor ID, name, title, username | Store item top-level fields | Validate ID and required identity fields |
| Active users | `stats.totalUsers7Days`, `totalUsers30Days`, `totalUsers90Days` | Usage, not paid demand |
| Lifetime usage | `stats.totalRuns`, `stats.totalUsers` | Owner inclusion may differ by metric |
| Review metrics | `stats.actorReviewRating`, `stats.actorReviewCount`, `stats.bookmarkCount` where returned | Missing is unknown, zero preserved |
| Recent public runs | Actor detail `stats.publicActorRunStats30Days` keys TOTAL, SUCCEEDED, FAILED, TIMED-OUT, ABORTED | Excludes owner runs according to docs; may not be available on Store listing |
| Lifecycle | Actor detail `createdAt`, `modifiedAt`, `isPublic`, `isDeprecated`, `notice` | Do not assume old timestamp means abandoned |
| Price model | Store `currentPricingInfo.pricingModel`; detail `pricingInfos` with effective `startedAt` | Historical and current records separate |
| Monthly / result | `pricePerUnitUsd`; monthly unit is month; per-result unit `unitName` | Tiered result model `tieredPricing` kept as JSON; not scalarized |
| Pay per event | `pricingPerEvent.actorChargeEvents.*.eventPriceUsd` or `eventTieredPricingUsd`; `isOneTimeEvent`, `isPrimaryEvent` | Events exported separately; preserve platform usage charge flag and effective dates |
| Developer identity | `isVerified` where returned | Verified identity not verified functionality |
| MCP | Category/text mention | Not proof of callable MCP endpoint |
| Input schema | Optional build endpoint (off by default); Store supports optional `includeInputSchema` | Actual endpoint and field presence pending pilot; no fake schema |
| Review text, actual paying users, exact revenues | No confirmed public API used | Unknown; manual reviewed evidence import supported |

These paths are documentation-checked, not live-verified against the user's database. Run `baseline_recovery`, then `live_sample_recheck`, then a targeted pilot. Export field coverage, raw evidence reference and comparison timestamps. Do not infer absence from missing fields.
