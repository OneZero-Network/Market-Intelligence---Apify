"""Transparent, configurable opportunity scoring. Every dimension is 0..1 where HIGHER = MORE FAVOURABLE
to building, or None = UNKNOWN (excluded from the composite, never scored positive)."""
import math
import re
from collections import defaultdict

from .analyze import failure_rate
from .util import parse_ts, utcnow

AUTO_DIMS = ["demand_evidence", "demand_growth", "recurring_usage", "customer_dissatisfaction",
             "reliability_weakness", "maintenance_weakness", "competition_favourability", "pricing_attractiveness"]
MANUAL_DIMS = ["technical_feasibility", "infrastructure_requirements", "ai_replacement_resistance",
               "differentiation", "retention_potential", "compliance_favourability", "maintenance_burden"]
STOP = set("the a an and or of for to in on with by from your you apify actor scraper api tool tools "
           "data extractor crawler fast easy best pro lite free all any new".split())


def tokens(s):
    return {t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if t not in STOP and len(t) > 2}


def build_index(snaps):
    # Retrieve title/name matches without dropping popular tokens; use task aliases and
    # description only as supplementary evidence. This is retrieval, not exhaustive market proof.
    idx = defaultdict(set)
    toks = {}
    for aid, s in snaps.items():
        title = f'{s.get("title") or ""} {s.get("name") or ""}'.lower()
        title = re.sub(r"\b(?:extract(?:or|ion)?|crawl(?:er|ing)?|scrap(?:er|ing|e))\b", "scrape", title)
        title = re.sub(r"\b(?:twitter|x\.com)\b", "twitter", title)
        t = tokens(title)
        # Drop numeric version suffixes, not platform names.
        t = {x for x in t if not x.isdigit()}
        toks[aid] = t
        for x in t:
            idx[x].add(aid)
    return idx, toks


def competitors(aid, idx, toks, thr):
    t = toks[aid]
    if not t:
        return []
    cand = set().union(*(idx[x] for x in t))
    cand.discard(aid)
    return sorted(c for c in cand if len(t & toks[c]) / len(t | toks[c]) >= thr)

def _clip(x):
    return max(0.0, min(1.0, x))


def score_actor(s, comps, snaps, history, cfg, detail, manual):
    A, S = cfg["analysis"], cfg["scoring"]
    d, why = {}, {}
    u30 = s["users_30d"]
    d["demand_evidence"] = None if u30 is None else _clip(math.log10(1 + u30) / math.log10(1 + S["demand_users_30d_full_score"]))
    why["demand_evidence"] = f"users_30d={u30}"
    # growth: needs history (>=7d old snapshot); otherwise short-term momentum proxy is NOT used -> unknown
    g = None
    if history and history.get("users_30d") not in (None, 0) and u30 is not None:
        g = _clip(0.5 + (u30 / history["users_30d"] - 1) / 2)  # -> 0.5 flat, 1.0 doubled, 0 halved
        why["demand_growth"] = f"users_30d {history['users_30d']} -> {u30} since {history['at']}"
    else:
        why["demand_growth"] = "unknown: insufficient history"
    d["demand_growth"] = g
    r, u = s["runs_30d_total"], u30
    d["recurring_usage"] = None if (r is None or not u) else _clip((r / u) / S["recurring_runs_per_user_full_score"])
    why["recurring_usage"] = f"runs_30d/users_30d={None if (r is None or not u) else round(r / u, 2)} (proxy, not proof of recurrence)"
    if s["rating"] is not None and s["review_count"] is not None and s["review_count"] >= A["min_reviews_for_rating"]:
        d["customer_dissatisfaction"] = _clip((5 - s["rating"]) / 2.5)
    else:
        d["customer_dissatisfaction"] = None
    why["customer_dissatisfaction"] = f"rating={s['rating']} reviews={s['review_count']}"
    fr = failure_rate(s, A)
    d["reliability_weakness"] = None if fr is None else _clip(fr / (2 * A["failure_rate_high"]))
    why["reliability_weakness"] = f"failure+timeout rate 30d={None if fr is None else round(fr, 4)}"
    mod = (detail or {}).get("modified_at") or s["modified_at"]
    mt = parse_ts(mod)
    if mt:
        age = (parse_ts(utcnow()) - mt).days
        d["maintenance_weakness"] = _clip(age / (2 * A["stale_days"]))
        why["maintenance_weakness"] = f"last modified {mod} ({age}d ago)"
    else:
        d["maintenance_weakness"] = None
        why["maintenance_weakness"] = "unknown: modifiedAt unavailable"
    n = len(comps)
    d["competition_favourability"] = None  # title similarity cannot prove market favourability
    why["competition_favourability"] = f"{n} similar title/task candidates (not exhaustive; zero is not absence of competition)"
    d["pricing_attractiveness"] = None
    why["pricing_attractiveness"] = "unknown: comparable full workload cost and willingness to pay require verification"
    for k in MANUAL_DIMS:
        m = (manual or {}).get(k)
        if isinstance(m, dict) and isinstance(m.get("value"),(int,float)) and not isinstance(m["value"],bool) and 0 <= m["value"] <= 1 and m.get("source") and m.get("note"):
            d[k] = _clip(float(m["value"]))
            why[k] = f"manual: {m.get('note', '')} [{m['source']}]"
        else:
            d[k] = None
            why[k] = "unknown: requires manual assessment"
    return d, why


def composite(dims, weights):
    tot = sum(weights.values())
    known = {k: w for k, w in weights.items() if dims.get(k) is not None}
    if not known:
        return None, 0.0
    return sum(dims[k] * w for k, w in known.items()) / sum(known.values()), sum(known.values()) / tot


def decide(dims, comp, frac, s, cfg):
    S = cfg["scoring"]
    if comp is None or frac < S["min_known_weight_fraction"]:
        return "Hold", "insufficient known evidence"
    dem = dims.get("demand_evidence")
    if dem is None or dem < S["min_demand_for_investigate"]:
        return "Reject", "demand evidence below threshold (or unknown)"
    if dims.get("compliance_favourability") is not None and dims["compliance_favourability"] < 0.3:
        return "Reject", "manual compliance assessment unfavourable"
    if dims.get("ai_replacement_resistance") is not None and dims["ai_replacement_resistance"] < 0.3:
        return "Reject", "manual AI-replacement assessment unfavourable"
    if any(dims.get(k) is None for k in ("ai_replacement_resistance", "compliance_favourability", "differentiation", "retention_potential")):
        return "Hold", "manual AI, compliance, differentiation and retention evidence required"
    if comp >= S["investigate_threshold"]:
        return "Investigate", "score above threshold; manual AI/legal/competition review still required before any build"
    return "Hold", "score below investigate threshold"


def reasons(dims, why, s, comps_n):
    pro, con = [], []
    if (dims.get("demand_evidence") or 0) >= 0.6:
        pro.append(f"Strong marketplace usage ({why['demand_evidence']}) - usage, not proof of paying customers")
    if (dims.get("customer_dissatisfaction") or 0) >= 0.4:
        pro.append(f"Weak ratings ({why['customer_dissatisfaction']})")
    if (dims.get("reliability_weakness") or 0) >= 0.4:
        pro.append(f"Reliability weakness ({why['reliability_weakness']})")
    if (dims.get("maintenance_weakness") or 0) >= 0.6:
        pro.append(f"Possibly poorly maintained ({why['maintenance_weakness']})")
    if (dims.get("demand_growth") or 0) >= 0.65:
        pro.append(f"Growing usage ({why['demand_growth']})")
    if (dims.get("recurring_usage") or 0) >= 0.5:
        pro.append(f"High runs per user ({why['recurring_usage']})")
    if comps_n >= 10:
        con.append(f"{comps_n} similar competing actors")
    if s["rating"] is not None and s["rating"] >= 4.5 and (s["review_count"] or 0) >= 10:
        con.append(f"Incumbent is well rated ({s['rating']} from {s['review_count']} reviews)")
    for k in AUTO_DIMS:
        if dims[k] is None:
            con.append(f"Unknown: {k} ({why[k]})")
    con.append("No evidence of paid demand: active users are not paying customers")
    for k in MANUAL_DIMS:
        if dims[k] is None:
            con.append(f"Unassessed: {k}")
    return pro, con
