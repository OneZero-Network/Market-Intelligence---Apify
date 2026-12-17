"""Map raw Apify payloads -> flat columns. None == UNAVAILABLE; 0 == genuine zero."""
from .util import pick, to_int, to_float, canon, sha256

STORE_REQUIRED = ("id",)


def validate_store_item(item):
    if not isinstance(item, dict):
        return "not an object"
    if not isinstance(item.get("id"),str) or not item["id"] or not item["id"].isalnum():
        return "missing id"
    if not all(isinstance(item.get(k),str) and item[k] for k in ("name","username")):
        return "missing name/username"
    return None


def normalize_store_item(item: dict) -> dict:
    cp = item.get("currentPricingInfo") if isinstance(item.get("currentPricingInfo"), dict) else None
    model = cp.get("pricingModel") if cp else None
    price = to_float(cp.get("pricePerUnitUsd")) if cp else None
    if model == "FLAT_PRICE_PER_MONTH":
        price = to_float(pick(cp,"pricePerUnitUsd","pricePerMonthUsd"))
    if model == "PAY_PER_EVENT":
        price = None  # no scalar represents a multi-event/tier bill
    if model == "FREE" and price is None:
        price = 0.0  # the model itself states it is free: genuine zero
    cats = item.get("categories")
    text = f"{item.get('title') or ''} {item.get('description') or ''}".lower()
    if isinstance(cats, list) and any("MCP" in str(c).upper() for c in cats):
        mcp = "category"
    elif "mcp" in text.replace("-", " ").split() or "model context protocol" in text:
        mcp = "mentioned"
    else:
        mcp = None
    rs = pick(item, "stats.publicActorRunStats30Days")
    rs = rs if isinstance(rs, dict) else {}
    n = {
        "name": item.get("name"), "username": item.get("username"), "title": item.get("title"),
        "description": item.get("description"),
        "actor_url": f"https://apify.com/{item['username']}/{item['name']}",
        "categories_json": canon(cats) if cats is not None else None,
        "tags_json": canon(item["tags"]) if item.get("tags") is not None else None,
        "created_at": pick(item, "createdAt"), "modified_at": pick(item, "modifiedAt"),
        "total_users": to_int(pick(item, "stats.totalUsers")),
        "users_7d": to_int(pick(item, "stats.totalUsers7Days")),
        "users_30d": to_int(pick(item, "stats.totalUsers30Days")),
        "users_90d": to_int(pick(item, "stats.totalUsers90Days")),
        "total_runs": to_int(pick(item, "stats.totalRuns")),
        "total_builds": to_int(pick(item, "stats.totalBuilds")),
        "last_run_started_at": pick(item, "stats.lastRunStartedAt"),
        "runs_30d_total": to_int(rs.get("TOTAL")),
        "runs_30d_succeeded": to_int(rs.get("SUCCEEDED")),
        "runs_30d_failed": to_int(rs.get("FAILED")),
        "runs_30d_timed_out": to_int(rs.get("TIMED-OUT")),
        "runs_30d_aborted": to_int(rs.get("ABORTED")),
        "rating": to_float(pick(item, "stats.actorReviewRating", "actorReviewRating", "reviewRating", "rating")),
        "review_count": to_int(pick(item, "stats.actorReviewCount", "actorReviewCount", "reviewCount", "reviewsCount")),
        "bookmark_count": to_int(pick(item, "stats.bookmarkCount", "bookmarkCount")),
        "pricing_model": model, "price_usd": price,
        "price_unit": ("month" if model == "FLAT_PRICE_PER_MONTH" else cp.get("unitName") if cp else None),
        "pricing_json": canon(cp) if cp else None,
        "mcp_status": mcp,
    }
    return n


NORMALIZER_VERSION = 2


def content_hash(norm: dict, raw_hash=None) -> str:
    return sha256(canon({"version": NORMALIZER_VERSION, "normalized": norm, "raw_sha256": raw_hash}))


def pricing_events(cp):
    """Preserve individual billing events; do not equate event, result or monthly prices."""
    if not isinstance(cp, dict):
        return []
    events = pick(cp, "pricingPerEvent.actorChargeEvents")
    if not isinstance(events, dict):
        return []
    return [{"event": name, "title": ev.get("eventTitle"), "description": ev.get("eventDescription"),
             "price_usd": to_float(ev.get("eventPriceUsd")), "tiers": ev.get("eventTieredPricingUsd"),
             "one_time": ev.get("isOneTimeEvent"), "primary": ev.get("isPrimaryEvent"),
             "platform_usage_paid_by_user": cp.get("isPPEPlatformUsagePaidByUser"),
             "effective_at": cp.get("startedAt")} for name, ev in sorted(events.items()) if isinstance(ev, dict)]


def detail_metrics(d, observed_at):
    """Only allowlisted public metrics; avoid retaining actor source/env vars."""
    stub = dict(d, name=d.get("name") or "unknown", username=d.get("username") or "unknown")
    pricing = d.get("pricingInfos")
    if isinstance(pricing, list):
        from .util import parse_ts
        now = parse_ts(observed_at)
        active = [p for p in pricing if isinstance(p, dict) and parse_ts(p.get("startedAt")) is not None
                  and parse_ts(p["startedAt"]).tzinfo is not None and parse_ts(p["startedAt"]) <= now]
        if active:
            stub["currentPricingInfo"] = max(active, key=lambda p: parse_ts(p["startedAt"]))
    n = normalize_store_item(stub)
    fields = ("created_at", "modified_at", "total_users", "users_7d", "users_30d", "users_90d", "total_runs",
              "runs_30d_total", "runs_30d_succeeded", "runs_30d_failed", "runs_30d_timed_out", "runs_30d_aborted",
              "rating", "review_count", "bookmark_count", "pricing_model", "price_usd", "price_unit", "pricing_json")
    return {**{k: n[k] for k in fields}, "pricing_history": pricing if isinstance(pricing, list) else None,
            "developer_verified": pick(d,"isVerified","isDeveloperVerified"), "deprecated": d.get("isDeprecated"), "maintenance_notice": d.get("notice")}



def normalize_detail(d: dict, input_schema: dict | None) -> dict:
    versions = d.get("versions")
    props = None
    if isinstance(input_schema, dict) and isinstance(input_schema.get("properties"), dict):
        props = {k: (v.get("type") if isinstance(v, dict) else None) for k, v in input_schema["properties"].items()}
    desc = f"{d.get('title') or ''} {d.get('description') or ''} {d.get('seoDescription') or ''}".lower()
    ro = d.get("defaultRunOptions") if isinstance(d.get("defaultRunOptions"), dict) else {}
    return {
        "created_at": pick(d, "createdAt"), "modified_at": pick(d, "modifiedAt"),
        "is_public": None if d.get("isPublic") is None else int(bool(d["isPublic"])),
        "is_deprecated": None if d.get("isDeprecated") is None else int(bool(d["isDeprecated"])),
        "version_count": len(versions) if isinstance(versions, list) else None,
        "latest_version": (versions[-1].get("versionNumber") if isinstance(versions, list) and versions
                           and isinstance(versions[-1], dict) else None),
        "default_memory_mbytes": to_int(ro.get("memoryMbytes")),
        "default_timeout_secs": to_int(ro.get("timeoutSecs")),
        "input_schema_hash": sha256(canon(input_schema)) if input_schema is not None else None,
        "input_properties_json": canon(props) if props is not None else None,
        "input_fields_count": len(props) if props is not None else None,
        "mcp_mentioned": int("mcp" in desc.replace("-", " ").split() or "model context protocol" in desc),
    }
