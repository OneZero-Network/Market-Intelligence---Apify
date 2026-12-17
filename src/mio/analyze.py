"""Run-to-run change detection. Compares effective snapshots of two runs."""
import json


def prev_complete_run(conn, run_id):
    cur = conn.execute("SELECT rowid rid FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if not cur:
        return None
    r = conn.execute("SELECT run_id FROM runs WHERE kind IN ('baseline','daily') AND status='complete' "
                     "AND rowid<? ORDER BY rowid DESC LIMIT 1", (cur["rid"],)).fetchone()
    return r["run_id"] if r else None


def latest_complete_run(conn):
    r = conn.execute("SELECT run_id FROM runs WHERE kind IN ('baseline','daily') AND status IN ('complete') "
                     "ORDER BY rowid DESC LIMIT 1").fetchone()
    return r["run_id"] if r else None


def effective(conn, run_id):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(actor_snapshots)") if r[1] != "raw_zlib"]
    rows = conn.execute("SELECT "+", ".join("s."+c for c in cols)+", a.observed_at FROM actor_seen a JOIN actor_snapshots s ON s.snapshot_id=a.snapshot_id "
                        "WHERE a.run_id=?", (run_id,)).fetchall()
    return {r["actor_id"]: dict(r) for r in rows}


def _pct(a, b):
    if a is None or b is None or a == 0:
        return None
    return (b - a) / a


def diff_runs(conn, cfg, prev_id, cur_id):
    A = cfg["analysis"]
    out = {"new": [], "removed": [], "pricing": [], "usage": [], "rating": [], "reliability": [], "mcp_new": []}
    cur = effective(conn, cur_id)
    if not prev_id:
        out["note"] = "No previous complete run: nothing to compare (baseline)."
        return out
    prev = effective(conn, prev_id)
    for aid, c in cur.items():
        if aid not in prev:
            first = conn.execute("SELECT first_seen_run FROM actors WHERE actor_id=?", (aid,)).fetchone()
            kind = "new" if first and first["first_seen_run"] == cur_id else "reappeared_or_late_coverage"
            out["new"].append({**_brief(c), "kind": kind})
            continue
        p = prev[aid]
        if c["snapshot_id"] == p["snapshot_id"]:
            continue
        if (p["pricing_model"], p["price_usd"], p["pricing_json"]) != (c["pricing_model"], c["price_usd"], c["pricing_json"]):
            out["pricing"].append({**_brief(c), "before": [p["pricing_model"], p["price_usd"], p["price_unit"]],
                                   "after": [c["pricing_model"], c["price_usd"], c["price_unit"]]})
        u0, u1 = p["users_7d"], c["users_7d"]
        if u0 is not None and u1 is not None and abs(u1 - u0) >= A["usage_change_min_abs_users_7d"]:
            pc = _pct(u0, u1)
            if pc is not None and abs(pc) >= A["usage_change_pct"]:
                out["usage"].append({**_brief(c), "users_7d_before": u0, "users_7d_after": u1, "pct": round(pc, 3)})
        r0, r1 = p["rating"], c["rating"]
        if (r0 is not None and r1 is not None and abs(r1 - r0) >= A["rating_change_abs"]) or \
           (p["review_count"] is not None and c["review_count"] is not None and p["review_count"] != c["review_count"]):
            out["rating"].append({**_brief(c), "rating": [r0, r1], "reviews": [p["review_count"], c["review_count"]]})
        f0, f1 = failure_rate(p, A), failure_rate(c, A)
        if f0 is not None and f1 is not None and f1 - f0 >= 0.05:
            out["reliability"].append({**_brief(c), "failure_rate": [round(f0, 4), round(f1, 4)]})
        if p["mcp_status"] is None and c["mcp_status"] is not None:
            out["mcp_new"].append(_brief(c))
    out["removed"] = [dict(r) for r in conn.execute(
        "SELECT actor_id, missing_check FROM actors WHERE missing_since_run=?", (cur_id,))]
    for r in out["removed"]:
        p = prev.get(r["actor_id"])
        if p:
            r.update(_brief(p))
    out["usage"].sort(key=lambda x: -abs(x["users_7d_after"] - x["users_7d_before"]))
    return out


def _brief(s):
    return {"actor_id": s["actor_id"], "name": f'{s["username"]}/{s["name"]}', "url": s["actor_url"]}


def failure_rate(s, A):
    """(failed+timed-out)/total over 30d public runs; None if unavailable or too few runs."""
    t, f, to = s.get("runs_30d_total"), s.get("runs_30d_failed"), s.get("runs_30d_timed_out")
    if t is None or f is None or to is None or t < A["min_runs_for_failure_rate"] or min(f,to) < 0 or f+to > t:
        return None
    return (f + to) / t


def missing_field_report(conn, run_id):
    cols = ["description", "categories_json", "created_at", "modified_at", "total_users", "users_7d", "users_30d",
            "total_runs", "runs_30d_total", "rating", "review_count", "pricing_model", "price_usd", "mcp_status"]
    eff = effective(conn, run_id)
    n = len(eff) or 1
    return {c: round(sum(1 for s in eff.values() if s[c] is None) / n, 4) for c in cols}, len(eff)
