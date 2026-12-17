import json
from . import analyze
from .config import load_manual
from .scoring import (score_actor, composite, decide, reasons, build_index, competitors)
from .util import utcnow


def history_point(conn, aid, days, as_of=None):
    # v1 observation timestamps were not persisted: leave them unknown, never substitute snapshot age.
    r = conn.execute("""SELECT s.users_30d, a.observed_at FROM actor_seen a
          JOIN actor_snapshots s ON s.snapshot_id=a.snapshot_id JOIN runs r ON r.run_id=a.run_id
          WHERE a.actor_id=? AND r.status='complete' AND a.observed_at IS NOT NULL
          AND julianday(?) - julianday(a.observed_at)>=? AND s.users_30d IS NOT NULL
          ORDER BY a.observed_at DESC LIMIT 1""", (aid, as_of or utcnow(), days)).fetchone()
    return {"users_30d": r[0], "at": r[1]} if r else None


def latest_detail(conn, aid):
    r = conn.execute("""SELECT d.*,o.metrics_json,o.observed_at FROM detail_observations o
          JOIN actor_details d ON d.detail_id=o.detail_id WHERE o.actor_id=? ORDER BY o.observed_at DESC,o.rowid DESC LIMIT 1""", (aid,)).fetchone()
    return dict(r) if r else None


def enriched(s, detail):
    s = dict(s)
    if detail:
        metrics = json.loads(detail['metrics_json'])
        # Preserve listing metrics unless detail is at least as recent. Unknown detail is not zero.
        if detail['observed_at'] >= (s.get('observed_at') or s['collected_at']):
            for k,v in metrics.items():
                if k in s and v is not None:
                    s[k] = v
            s['detail_observed_at'] = detail['observed_at']
            s['detail_source_url'] = detail['source_url']
            for k in ('pricing_history','developer_verified','deprecated','maintenance_notice'):
                s[k]=metrics.get(k)
            # PPE and tiered model scalar prices are deliberately unknown. Do not retain an old scalar price.
            if metrics.get('pricing_model') is not None:
                for k in ('pricing_model','price_usd','price_unit','pricing_json'):
                    s[k]=metrics.get(k)
    return s

def compute(conn, cfg, run_id, store=True):
    snaps = analyze.effective(conn, run_id)
    idx, toks = build_index(snaps)
    manual_all = load_manual()
    cand = [a for a, s in snaps.items() if (s["users_30d"] or 0) >= cfg["analysis"]["min_users_30d_candidate"]]
    results = []
    if store:
        conn.execute('DELETE FROM opportunity_scores WHERE run_id=?',(run_id,))
    for aid in cand:
        detail = latest_detail(conn, aid)
        s = enriched(snaps[aid], detail)
        comps = competitors(aid, idx, toks, cfg["analysis"]["competitor_similarity"])
        dims, why = score_actor(s, comps, snaps, history_point(conn, aid, 7, s.get("observed_at") or utcnow()), cfg, detail,
                                manual_all.get(aid))
        comp, frac = composite(dims, cfg["scoring"]["weights"])
        decision, dwhy = decide(dims, comp, frac, s, cfg)
        if frac < cfg['scoring']['min_known_weight_fraction'] or decision == 'Hold':
            comp = None  # don't publish attractive partial scores
        feedback = [dict(f) for f in conn.execute('SELECT * FROM feedback_evidence WHERE actor_id=? ORDER BY observed_at DESC LIMIT 5',(aid,))]
        if not feedback and decision == 'Investigate':
            decision, dwhy, comp = 'Hold', 'no independently reviewed customer feedback evidence', None
        pro, con = reasons(dims, why, s, len(comps))
        res = {"actor_id": aid, "snap": s, "dims": dims, "why": why, "composite": comp, "known_fraction": frac,
               "decision": decision, "decision_reason": dwhy, "pro": pro, "con": con,
               "competitors": [snaps[c] for c in sorted(comps, key=lambda c: -(snaps[c]["users_30d"] or 0))[:8]],
               "n_competitors": len(comps), "feedback": feedback, "all_competitor_ids": comps}
        results.append(res)
        if store:
            conn.execute("INSERT OR REPLACE INTO opportunity_scores VALUES(?,?,?,?,?,?,?,?,?)",
                         (run_id, aid, utcnow(), cfg["_hash"], comp, frac, decision,
                          json.dumps(dims, sort_keys=True), json.dumps({"why": why, "pro": pro, "con": con})))
    conn.commit()
    results.sort(key=lambda r: (r["composite"] is None, -(r["composite"] or 0), -(r["snap"]["users_30d"] or 0), r["actor_id"]))
    return results


def shortlist(results, cfg, k=10):
    """Top-k, one per competitor cluster, excluding Reject and insufficient-evidence entries."""
    chosen, covered = [], set()
    for r in results:
        if r["decision"] != "Investigate" or r["composite"] is None or r["known_fraction"] < cfg["scoring"]["min_known_weight_fraction"]:
            continue
        group = {r["actor_id"]} | set(r["all_competitor_ids"])
        if r["actor_id"] in covered:
            continue
        chosen.append(r)
        covered |= group
        if len(chosen) >= k:
            break
    return chosen
