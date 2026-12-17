"""Map raw Apify payloads -> flat columns. None == UNAVAILABLE; 0 == genuine zero."""
from .util import pick, to_int, to_float, canon, sha256

STORE_REQUIRED = ("id",)


def validate_store_item(item):
    if not isinstance(item, dict):
        return "not an object"
    if not item.get("id"):
        return "missing id"
    if not (item.get("name") and item.get("username")):
        return "missing name/username"
    return None


def normalize_store_item(item: dict) -> dict:
    cp = item.get("currentPricingInfo") if isinstance(item.get("currentPricingInfo"), dict) else None
    model = cp.get("pricingModel") if cp else None
    price = to_float(cp.get("pricePerUnitUsd")) if cp else None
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
        "rating": to_float(pick(item, "actorReviewRating", "reviewRating", "rating")),
        "review_count": to_int(pick(item, "actorReviewCount", "reviewCount", "reviewsCount")),
        "bookmark_count": to_int(pick(item, "bookmarkCount")),
        "pricing_model": model, "price_usd": price,
        "price_unit": cp.get("unitName") if cp else None,
        "pricing_json": canon(cp) if cp else None,
        "mcp_status": mcp,
    }
    return n


def content_hash(norm: dict) -> str:
    return sha256(canon(norm))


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
