import csv
import json
from pathlib import Path

from . import analyze
from .config import ROOT
from .util import utcnow

NA = "UNKNOWN"


def _fmt(v):
    return NA if v is None else v


def _table(rows, cols):
    if not rows:
        return "_None._\n"
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def daily_report(conn, cfg, run_id, diff, prev_id, results, out_dir=None):
    run = dict(conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone())
    miss, n = analyze.missing_field_report(conn, run_id)
    errs = conn.execute("SELECT stage, COUNT(*) c FROM run_errors WHERE run_id=? GROUP BY stage", (run_id,)).fetchall()
    dur = ""
    if run["finished_at"]:
        from .util import parse_ts
        dur = f"{(parse_ts(run['finished_at']) - parse_ts(run['started_at'])).total_seconds() / 60:.1f} min"
    L = [f"# Daily Market Report - {run['started_at'][:10]}", "",
         f"Run `{run_id}` | status **{run['status']}** | git `{(run['git_sha'] or 'n/a')[:10]}` | config `{run['config_hash']}`", "",
         "## Facts (observed in collected data)", "",
         f"- Actors reported by API (`total`): {_fmt(run['api_total_reported'])}",
         f"- Actors discovered this run: {run['actors_discovered']}",
         f"- Actors successfully scanned: {run['actors_scanned']}",
         f"- Items failing schema validation: {run['items_invalid']}",
         f"- Compared against run: `{prev_id or 'none (baseline)'}`",
         f"- New actors: {len(diff['new'])} | Removed/unavailable: {len(diff['removed'])} | Pricing changes: {len(diff['pricing'])}",
         f"- Run notes: {run['notes']}", "", "### New actors (first 25)", "",
         _table([(x["name"], x["kind"], x["url"]) for x in diff["new"][:25]], ["Actor", "Kind", "URL"]),
         "### Removed / unavailable (first 25)", "",
         _table([(x.get("name", x["actor_id"]), _fmt(x.get("missing_check")), x.get("url", NA)) for x in diff["removed"][:25]],
                ["Actor", "Probe result", "Last known URL"]),
         "### Pricing changes", "",
         _table([(x["name"], x["before"], x["after"], x["url"]) for x in diff["pricing"][:30]], ["Actor", "Before [model, USD, unit]", "After", "URL"]),
         "### Significant usage changes (users_7d)", "",
         _table([(x["name"], x["users_7d_before"], x["users_7d_after"], f'{x["pct"]:+.0%}', x["url"]) for x in diff["usage"][:20]],
                ["Actor", "Before", "After", "Change", "URL"]),
         "### Rating / review changes", "",
         _table([(x["name"], x["rating"], x["reviews"], x["url"]) for x in diff["rating"][:20]], ["Actor", "Rating [before, after]", "Reviews [before, after]", "URL"]),
         "### Reliability deterioration (30d failure rate)", "",
         _table([(x["name"], x["failure_rate"], x["url"]) for x in diff["reliability"][:20]], ["Actor", "Failure rate [before, after]", "URL"]),
         "### Customer complaints", "",
         "_Unavailable: no confirmed public review-text source is collected in v1. Complaint analysis is NOT being performed; "
         "this is a data gap, not an absence of complaints._", "",
         "## Collection problems", "",
         _table([(e["stage"], e["c"]) for e in errs], ["Stage", "Errors"]),
         "## Missing information (share of scanned actors with field UNAVAILABLE)", "",
         _table([(k, f"{v:.1%}") for k, v in miss.items()], ["Field", "Missing"]),
         f"(over {n} actors; unavailable != zero)", "",
         "## Execution cost", "",
         f"- API requests: {run['requests_made']} | bytes received: {run['bytes_received']:,} | wall time: {dur or NA}",
         "- Marginal cash cost: $0 (public repo free runner minutes, no paid services). Private repos consume free-tier minutes.", "",
         "## Hypotheses (NOT findings - require verification)", ""]
    top = [r for r in results if r["decision"] != "Reject" and r["composite"] is not None][:5]
    if top:
        L.append("Candidate signals (auto-scored, many dimensions unknown):")
        for r in top:
            L.append(f"- [{r['snap']['username']}/{r['snap']['name']}]({r['snap']['actor_url']}) composite={r['composite']:.2f}, "
                     f"known-weight={r['known_fraction']:.0%}, provisional={r['decision']}")
    else:
        L.append("No candidate currently has sufficient evidence.")
    return _write(out_dir, f"daily/{run['started_at'][:10]}.md", "\n".join(L) + "\n")


def weekly_report(conn, cfg, run_id, results, short, out_dir=None):
    L = [f"# Weekly Commercial Intelligence Report - {utcnow()[:10]}", "",
         f"Based on store run `{run_id}`. Candidates scored: {len(results)}. Shortlisted: {len(short)} (max 10; fewer is expected when evidence is thin).", "",
         "> Scores are opportunity *indicators*, not proof of viability. 'Investigate' means spend research effort, never 'build'.", ""]
    if not short:
        L += ["## Outcome", "", "**No opportunity currently meets the evidence threshold.** This is reported honestly; nothing is forced.", ""]
    for i, r in enumerate(short, 1):
        s = r["snap"]
        L += [f"## {i}. {s['title'] or s['name']} ({s['username']}/{s['name']})", "",
              f"- **Source:** {s['actor_url']}  (collected {s['collected_at']}, snapshot {s['snapshot_id']})",
              f"- **Opportunity (hypothesis):** an alternative/complement to this actor's function. Specific design: UNKNOWN until manual review.",
              f"- **Customer:** users of this Actor category ({s['categories_json'] or NA}); persona unverified.",
              f"- **Existing demand (observed):** total_users={_fmt(s['total_users'])}, users_30d={_fmt(s['users_30d'])}, users_7d={_fmt(s['users_7d'])}, runs_30d={_fmt(s['runs_30d_total'])}. Active users are not paying customers.",
              f"- **Competitors ({r['n_competitors']} by title-token heuristic):** " +
              (", ".join(f"[{c['username']}/{c['name']}]({c['actor_url']}) ({_fmt(c['users_30d'])} u30d, {_fmt(c['pricing_model'])})" for c in r['competitors'][:6]) or "none found"),
              f"- **Customer problems (documented):** review text unavailable in v1. Quantitative proxies: rating={_fmt(s['rating'])} ({_fmt(s['review_count'])} reviews), 30d failed={_fmt(s['runs_30d_failed'])}/{_fmt(s['runs_30d_total'])}.",
              f"- **Differentiation:** UNASSESSED (manual).",
              f"- **Pricing (observed):** {_fmt(s['pricing_model'])}, {_fmt(s['price_usd'])} USD per {_fmt(s['price_unit'])}.",
              f"- **Revenue mechanism:** hypothesis only - mirror the marketplace's pricing model; paid demand NOT evidenced.",
              f"- **Recurring demand:** " + r['why']['recurring_usage'],
              f"- **AI threat:** UNASSESSED - complete the 10-question checklist in docs/DESIGN.md section 5 (manual).",
              f"- **Technical requirements:** UNASSESSED (see latest actor_details input schema if collected).",
              f"- **Hetzner requirement:** Not justified by current evidence (default: none).",
              "- **Reverse logic (reasons not to build):**"]
        L += [f"  - {c}" for c in r["con"]]
        L += ["- **Reasons to build:**"] + ([f"  - {p}" for p in r["pro"]] or ["  - none evidenced"])
        L += [f"- **Evidence gaps:** " + "; ".join(k for k, v in r["dims"].items() if v is None),
              f"- **Score:** composite={r['composite']:.3f} over {r['known_fraction']:.0%} of weight (dimension values in `opportunity_scores.dims_json`)",
              f"- **Final decision (provisional, rule-based):** **{r['decision']}** - {r['decision_reason']}", ""]
    return _write(out_dir, f"weekly/{utcnow()[:10]}.md", "\n".join(L) + "\n")


def monthly_report(conn, cfg, out_dir=None):
    runs = conn.execute("SELECT run_id, kind, status, started_at, actors_scanned, api_total_reported FROM runs "
                        "WHERE julianday('now')-julianday(started_at)<=31 ORDER BY started_at").fetchall()
    cats = conn.execute("SELECT first_seen_at FROM actors WHERE julianday('now')-julianday(first_seen_at)<=30").fetchall()
    L = [f"# Monthly Market Audit - {utcnow()[:7]}", "",
         f"- Runs in last 31 days: {len(runs)} (complete: {sum(1 for r in runs if r['status']=='complete')}, "
         f"partial/failed: {sum(1 for r in runs if r['status']!='complete')})",
         f"- New actors first seen in last 30 days: {len(cats)}", "",
         "## Run history", "", _table([(r['started_at'], r['kind'], r['status'], r['actors_scanned'], _fmt(r['api_total_reported'])) for r in runs],
                                       ["Started", "Kind", "Status", "Scanned", "API total"]),
         "## Top movers over the month (users_30d, effective snapshots)", ""]
    movers = conn.execute("""
      SELECT s.actor_id, s.username||'/'||s.name n, s.actor_url u, s.users_30d now,
        (SELECT p.users_30d FROM actor_snapshots p WHERE p.actor_id=s.actor_id AND julianday('now')-julianday(p.collected_at)>=25
          AND p.users_30d IS NOT NULL ORDER BY p.snapshot_id DESC LIMIT 1) then_
      FROM actor_snapshots s WHERE s.snapshot_id IN (SELECT MAX(snapshot_id) FROM actor_snapshots GROUP BY actor_id)
      AND s.users_30d IS NOT NULL""").fetchall()
    mv = sorted([m for m in movers if m["then_"]], key=lambda m: -abs(m["now"] - m["then_"]))[:15]
    L.append(_table([(m["n"], m["then_"], m["now"], f'{(m["now"]-m["then_"])/m["then_"]:+.0%}', m["u"]) for m in mv],
                    ["Actor", "~30d ago", "Now", "Change", "URL"]) if mv else "_Insufficient history (needs snapshots >=25 days old)._\n")
    L += ["", "## Honest conclusion", "",
          "Complete the monthly human review: see weekly reports; no product should be started from scores alone.", ""]
    return _write(out_dir, f"monthly/{utcnow()[:7]}.md", "\n".join(L) + "\n")


def export_csv(conn, run_id, results, out_dir=None):
    d = Path(out_dir or ROOT / "exports")
    d.mkdir(parents=True, exist_ok=True)
    p = d / "opportunity_scores_latest.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["actor_id", "url", "composite", "known_weight_fraction", "decision", "dims_json"])
        for r in results:
            w.writerow([r["actor_id"], r["snap"]["actor_url"], r["composite"], round(r["known_fraction"], 4), r["decision"],
                        json.dumps(r["dims"], sort_keys=True)])
    return p


def _write(out_dir, rel, text):
    p = Path(out_dir or ROOT / "reports") / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p
