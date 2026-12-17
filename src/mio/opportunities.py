import json
from . import analyze
from .config import load_manual
from .scoring import (score_actor, composite, decide, reasons, build_index, competitors)
from .util import utcnow


def history_point(conn, aid, days):
    r = conn.execute("SELECT users_30d, collected_at FROM actor_snapshots WHERE actor_id=? AND "
                     "julianday('now')-julianday(collected_at) >= ? AND users_30d IS NOT NULL "
                     "ORDER BY snapshot_id DESC LIMIT 1", (aid, days)).fetchone()
    return {"users_30d": r["users_30d"], "at": r["collected_at"]} if r else None


def latest_detail(conn, aid):
    r = conn.execute("SELECT * FROM actor_details WHERE actor_id=? ORDER BY detail_id DESC LIMIT 1", (aid,)).fetchone()
    return dict(r) if r else None


def compute(conn, cfg, run_id, store=True):
    snaps = analyze.effective(conn, run_id)
    idx, toks = build_index(snaps)
    manual_all = load_manual()
    cand = [a for a, s in snaps.items() if (s["users_30d"] or 0) >= cfg["analysis"]["min_users_30d_candidate"]]
    results = []
    for aid in cand:
        s = snaps[aid]
        comps = competitors(aid, idx, toks, cfg["analysis"]["competitor_similarity"])
        dims, why = score_actor(s, comps, snaps, history_point(conn, aid, 7), cfg, latest_detail(conn, aid),
                                manual_all.get(aid))
        comp, frac = composite(dims, cfg["scoring"]["weights"])
        decision, dwhy = decide(dims, comp, frac, s, cfg)
        pro, con = reasons(dims, why, s, len(comps))
        res = {"actor_id": aid, "snap": s, "dims": dims, "why": why, "composite": comp, "known_fraction": frac,
               "decision": decision, "decision_reason": dwhy, "pro": pro, "con": con,
               "competitors": [snaps[c] for c in sorted(comps, key=lambda c: -(snaps[c]["users_30d"] or 0))[:8]],
               "n_competitors": len(comps)}
        results.append(res)
        if store:
            conn.execute("INSERT OR REPLACE INTO opportunity_scores VALUES(?,?,?,?,?,?,?,?,?)",
                         (run_id, aid, utcnow(), cfg["_hash"], comp, frac, decision,
                          json.dumps(dims, sort_keys=True), json.dumps({"why": why, "pro": pro, "con": con})))
    conn.commit()
    results.sort(key=lambda r: -(r["composite"] or -1))
    return results


def shortlist(results, cfg, k=10):
    """Top-k, one per competitor cluster, excluding Reject and insufficient-evidence entries."""
    chosen, covered = [], set()
    for r in results:
        if r["decision"] == "Reject" or r["composite"] is None or r["known_fraction"] < cfg["scoring"]["min_known_weight_fraction"]:
            continue
        group = {r["actor_id"]} | {c["actor_id"] for c in r["competitors"]}
        if r["actor_id"] in covered:
            continue
        chosen.append(r)
        covered |= group
        if len(chosen) >= k:
            break
    return chosen
