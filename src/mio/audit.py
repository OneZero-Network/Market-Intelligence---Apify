"""Integrity audit. A green workflow is not a correct dataset: these checks inspect the data itself."""
import csv
import random
import zlib
from pathlib import Path

from . import analyze
from .config import ROOT, db_path
from .normalize import normalize_store_item, content_hash, validate_store_item
from .db import size_mb
from .util import sha256, utcnow
import json


def run_audit(conn, cfg, out_dir=None, sample_size=50):
    res = []

    def chk(name, ok, detail, severity="error"):
        res.append({"check": name, "ok": bool(ok), "detail": detail, "severity": severity})

    ver = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
    chk("schema_version", ver is not None and ver[0] == "2", f"version={ver[0] if ver else None}")
    chk("sqlite_integrity", conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "PRAGMA integrity_check")
    chk("foreign_key_orphans_seen", conn.execute(
        "SELECT COUNT(*) FROM actor_seen a LEFT JOIN actor_snapshots s ON s.snapshot_id=a.snapshot_id "
        "WHERE s.snapshot_id IS NULL OR a.actor_id<>s.actor_id").fetchone()[0] == 0, "actor_seen -> snapshot")
    chk("snapshot_actor_registered", conn.execute(
        "SELECT COUNT(*) FROM actor_snapshots s LEFT JOIN actors a ON a.actor_id=s.actor_id WHERE a.actor_id IS NULL"
    ).fetchone()[0] == 0, "every snapshot has an actors row")
    dup = conn.execute("SELECT COUNT(*) FROM (SELECT actor_id, content_hash FROM actor_snapshots GROUP BY 1,2 HAVING COUNT(*)>1)").fetchone()[0]
    chk("no_duplicate_snapshots", dup == 0, f"{dup} duplicate (actor_id, content_hash)")
    consec = conn.execute("""SELECT COUNT(*) FROM (SELECT content_hash, LAG(content_hash) OVER (PARTITION BY actor_id ORDER BY snapshot_id) p
        FROM actor_snapshots) WHERE content_hash=p""").fetchone()[0]
    chk("no_consecutive_identical_snapshots", consec == 0, f"{consec} consecutive identical hashes")
    # Audit the selected live baseline, not unrelated historical/synthetic rows.
    rid = analyze.latest_complete_run(conn)
    selected = conn.execute("SELECT * FROM runs WHERE run_id=?", (rid,)).fetchone() if rid else None
    ids = [r[0] for r in conn.execute("SELECT s.snapshot_id FROM actor_seen a JOIN actor_snapshots s ON s.snapshot_id=a.snapshot_id WHERE a.run_id=? AND s.raw_zlib IS NOT NULL ORDER BY s.snapshot_id", (rid,))] if rid else []
    rnd = random.Random(rid)
    rows = [conn.execute('SELECT * FROM actor_snapshots WHERE snapshot_id=?',(i,)).fetchone() for i in rnd.sample(ids,min(200,len(ids)))]
    bad_raw = bad_hash = bad_schema = 0
    for r in rows:
        try:
            raw = zlib.decompress(r["raw_zlib"]).decode()
            if sha256(raw) != r["raw_sha256"]:
                bad_raw += 1
            item = json.loads(raw)
            if validate_store_item(item) or item.get('id') != r['actor_id']:
                bad_schema += 1
                continue
            norm = normalize_store_item(item)
            if r['normalizer_version'] != 2 or content_hash(norm,r['raw_sha256']) != r['content_hash'] or any(r[k]!=v for k,v in norm.items()):
                bad_hash += 1
        except (ValueError, TypeError, zlib.error, UnicodeError):
            bad_raw += 1
    chk("raw_payload_sha256", bool(rows) and bad_raw == 0, f"{bad_raw}/{len(rows)} sampled mismatches")
    chk("raw_to_processed_lineage", bool(rows) and bad_hash == 0, f"{bad_hash}/{len(rows)} sampled normalization mismatches")
    chk("raw_schema_valid", bool(rows) and bad_schema == 0, f"{bad_schema}/{len(rows)} sampled invalid")
    missing_raw = conn.execute("SELECT COUNT(*) FROM actor_seen a JOIN actor_snapshots s ON s.snapshot_id=a.snapshot_id WHERE a.run_id=? AND (s.raw_zlib IS NULL OR s.normalizer_version<>2)", (rid,)).fetchone()[0]
    chk("raw_available_and_migrated", bool(selected) and missing_raw == 0, f"{missing_raw} unavailable or legacy snapshots")
    chk("run_provenance", bool(selected) and selected['data_origin'] in ('live','legacy_unverified','fixture'), f"origin={selected['data_origin'] if selected else 'none'}; fixture and legacy are not live-certified")
    # run-level checks
    runs = conn.execute("SELECT * FROM runs WHERE status='complete' AND kind IN ('baseline','daily') ORDER BY rowid DESC LIMIT 14").fetchall()
    for r in runs:
        seen = conn.execute("SELECT COUNT(*) FROM actor_seen WHERE run_id=?", (r["run_id"],)).fetchone()[0]
        if seen != r["actors_scanned"]:
            chk("run_count_consistency", False, f"{r['run_id']}: seen={seen} recorded={r['actors_scanned']}")
        if r["api_total_reported"]:
            cov = seen / r["api_total_reported"]
            chk(f"coverage:{r['run_id']}", cov == 1 and not r["items_invalid"],
                f"{cov:.3f} of API total; invalid={r['items_invalid']}", "error")
    if len(runs) >= 2:
        a, b = runs[0], runs[1]
        drop = (b["actors_scanned"] - a["actors_scanned"]) / max(b["actors_scanned"], 1)
        chk("historical_consistency_actor_count", drop < 0.10, f"latest vs previous scanned change {-drop:+.1%}", "warn")
    chk("any_complete_run", len(runs) > 0, f"{len(runs)} complete runs")
    stale = conn.execute("SELECT COUNT(*) FROM runs WHERE status='running' AND julianday('now')-julianday(started_at)>1").fetchone()[0]
    chk("no_stuck_runs", stale == 0, f"{stale} runs stuck in 'running' >24h", "warn")
    if selected:
        chk('latest_baseline_nonempty', selected['actors_scanned'] > 0, str(selected['actors_scanned']))
    if runs:
        last = runs[0]
        age_h = (analyze_age(last["started_at"]))
        chk("data_freshness", age_h < 8*24, f"last complete scan {age_h:.1f}h ago", "warn")
        dup_seen = conn.execute("SELECT COUNT(*) FROM (SELECT run_id, actor_id FROM actor_seen GROUP BY 1,2 HAVING COUNT(*)>1)").fetchone()[0]
        chk("no_duplicate_seen", dup_seen == 0, f"{dup_seen}")
    mb = size_mb(conn)
    chk("db_size_limit", mb <= cfg["limits"]["max_db_mb"], f"{mb:.1f} MB (limit {cfg['limits']['max_db_mb']})")
    ok = all(c["ok"] for c in res if c["severity"] == "error")
    out = Path(out_dir or ROOT / "audit")
    out.mkdir(parents=True, exist_ok=True)
    sample = _sample_csv(conn, runs[0]["run_id"] if runs else None, out, sample_size)
    db_digest = None
    # Hash a consistent logical SQLite backup, not a changing WAL-backed file.
    import sqlite3, tempfile, hashlib
    with tempfile.TemporaryDirectory() as tmp:
        bp = Path(tmp)/"audit.sqlite"
        with sqlite3.connect(bp) as dest:
            conn.backup(dest)
        with bp.open('rb') as f:
            db_digest = hashlib.file_digest(f, 'sha256').hexdigest()
    origin = selected['data_origin'] if selected else 'none'
    lines = [f"# System Audit - {utcnow()}", "", f"**Automated integrity: {'PASS' if ok else 'FAIL'}**",
             f"**Production acceptance: NOT CERTIFIED (origin: {origin}; human verification pending)**", "",
             f"Audited run: `{rid}` | count: {selected['actors_scanned'] if selected else 0}",
             f"Run commit: `{selected['git_sha'] if selected else None}` | config: `{selected['config_hash'] if selected else None}`",
             f"Audit config: `{cfg['_hash']}` | consistent backup SHA256: `{db_digest}`", "",
             "| Check | Result | Severity | Detail |", "|---|---|---|---|"]
    lines += [f"| {c['check']} | {'ok' if c['ok'] else 'FAIL'} | {c['severity']} | {c['detail']} |" for c in res]
    lines += ["", f"Manual verification sample (up to {sample_size} actors): `{sample}` - a human must compare each row with the live listing; "
              "this file is NOT evidence until the `verified_*` columns are filled in.", ""]
    (out / "latest_audit.md").write_text("\n".join(lines), encoding="utf-8")
    return ok, res


def analyze_age(ts):
    from .util import parse_ts
    return (parse_ts(utcnow()) - parse_ts(ts)).total_seconds() / 3600


def _sample_csv(conn, run_id, out, n):
    if not run_id:
        return None
    eff = analyze.effective(conn, run_id)
    rnd = random.Random(run_id)  # reproducible sample for this run
    ids = rnd.sample(sorted(eff), min(n, len(eff)))
    p = out / "manual_verification_sample.csv"
    # Preserve a previously filled sample for the same run, separately from the template.
    if p.exists():
        with p.open(newline='', encoding='utf-8') as old:
            existing = list(csv.DictReader(old))
        if existing and all(r.get('run_id') == run_id for r in existing) and any(r.get('verified_by') for r in existing):
            import shutil
            shutil.copyfile(p, out / f"manual_verified_{run_id}.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["run_id", "actor_id", "url", "stored_title", "stored_users_30d", "stored_total_users", "stored_rating",
                    "stored_review_count", "stored_pricing_model", "stored_price_usd",
                    "verified_title", "verified_users", "verified_rating", "verified_pricing", "verified_by", "verified_on", "match(Y/N)"])
        for a in ids:
            s = eff[a]
            w.writerow([run_id, a, s["actor_url"], s["title"], s["users_30d"], s["total_users"], s["rating"], s["review_count"],
                        s["pricing_model"], s["price_usd"], "", "", "", "", "", "", ""])
    return p
