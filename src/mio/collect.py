import logging
import os
import subprocess
import uuid
import zlib

from . import db as dbm
from .http import ApifyHTTP, BudgetExceeded
from .normalize import (normalize_store_item, validate_store_item, content_hash, normalize_detail, detail_metrics, NORMALIZER_VERSION)
from .util import utcnow, canon, sha256, parse_ts

log = logging.getLogger("mio.collect")
import json
import time


def git_sha():
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return None


def new_run_id(kind):
    return f"{utcnow().replace(':', '').replace('-', '')}-{kind}-{uuid.uuid4().hex[:6]}"


def start_run(conn, kind, cfg, resume=True):
    """Resume the latest partial/running run of the same kind (<36h old) if allowed."""
    if resume:
        r = conn.execute("SELECT * FROM runs WHERE kind=? AND status IN ('partial','running') AND config_hash=? AND data_origin=? "
                         "ORDER BY started_at DESC LIMIT 1", (kind, cfg["_hash"], cfg.get("data_origin", "live"))).fetchone()
        if r:
            age = (parse_ts(utcnow()) - parse_ts(r["started_at"])).total_seconds() / 3600
            if age < 36:
                conn.execute("UPDATE runs SET status='running', resumed_from=COALESCE(resumed_from,run_id) "
                             "WHERE run_id=?", (r["run_id"],))
                conn.commit()
                log.info("resuming run %s", r["run_id"])
                return r["run_id"]
            conn.execute("UPDATE runs SET status='failed', notes='abandoned (stale partial)' WHERE run_id=?",
                         (r["run_id"],))
    rid = new_run_id(kind)
    conn.execute("INSERT INTO runs(run_id,kind,status,started_at,git_sha,config_hash,data_origin) VALUES(?,?,?,?,?,?,?)",
                 (rid, kind, "running", utcnow(), git_sha(), cfg["_hash"], cfg.get("data_origin", "live")))
    conn.commit()
    return rid


def _last_hashes(conn):
    return {r["actor_id"]: (r["content_hash"], r["snapshot_id"]) for r in conn.execute(
        "SELECT actor_id, content_hash, snapshot_id FROM actor_snapshots WHERE snapshot_id IN "
        "(SELECT MAX(snapshot_id) FROM actor_snapshots GROUP BY actor_id)")}


def _store_item(conn, run_id, item, last, cfg, now, source_url):
    aid = item["id"]
    norm = normalize_store_item(item)
    raw = canon(item)
    raw_hash = sha256(raw)
    h = content_hash(norm, raw_hash)
    prev = last.get(aid)
    if prev and prev[0] == h:
        sid = prev[1]
    else:
        raw = canon(item)
        blob = zlib.compress(raw.encode(), 6) if cfg["collection"]["store_raw_payload"] else None
        cur = conn.execute(
            f"INSERT OR IGNORE INTO actor_snapshots(actor_id,run_id,collected_at,source_url,content_hash,raw_zlib,"
            f"raw_sha256,normalizer_version,{','.join(norm)}) VALUES(?,?,?,?,?,?,?,?,{','.join('?' * len(norm))})",
            (aid, run_id, now, source_url, h, blob, raw_hash, NORMALIZER_VERSION, *norm.values()))
        if cur.rowcount:
            sid = cur.lastrowid
        else:  # same content seen earlier in history (e.g. reverted change): reuse that row
            sid = conn.execute("SELECT snapshot_id FROM actor_snapshots WHERE actor_id=? AND content_hash=?",
                               (aid, h)).fetchone()[0]
        last[aid] = (h, sid)
    conn.execute("INSERT INTO actor_seen(run_id,actor_id,snapshot_id,observed_at) VALUES(?,?,?,?) ON CONFLICT(run_id,actor_id) DO UPDATE SET snapshot_id=excluded.snapshot_id, observed_at=excluded.observed_at", (run_id, aid, sid, now))
    a = conn.execute("SELECT 1 FROM actors WHERE actor_id=?", (aid,)).fetchone()
    if a:
        conn.execute("UPDATE actors SET last_seen_run=?, last_seen_at=?, status='active', missing_since_run=NULL, missing_check=NULL "
                     "WHERE actor_id=?", (run_id, now, aid))
    else:
        conn.execute("INSERT INTO actors(actor_id,first_seen_run,first_seen_at,last_seen_run,last_seen_at) "
                     "VALUES(?,?,?,?,?)", (aid, run_id, now, run_id, now))


def collect_store(conn, http: ApifyHTTP, cfg, run_id, deadline):
    """Paginated store scan with checkpointing. Returns status: complete|partial."""
    page = cfg["api"]["page_size"]
    passes = [None] + list(cfg["collection"]["extra_sorts"])
    row = conn.execute("SELECT checkpoint FROM runs WHERE run_id=?", (run_id,)).fetchone()
    cp = json.loads(row["checkpoint"]) if row and row["checkpoint"] else {"pass": 0, "offset": 0, "totals": {}}
    last = _last_hashes(conn)
    status = "complete"
    initial_requests = http.requests_made
    initial_bytes = http.bytes
    prior = conn.execute("SELECT requests_made,bytes_received FROM runs WHERE run_id=?", (run_id,)).fetchone()
    base_requests, base_bytes = prior[0], prior[1]
    try:
        while cp["pass"] < len(passes):
            sort = passes[cp["pass"]]
            while True:
                if time.monotonic() > deadline or dbm.size_mb(conn) >= cfg["limits"]["max_db_mb"]:
                    status = "partial"
                    raise StopIteration
                params = {"limit": page, "offset": cp["offset"]}
                if sort:
                    params["sortBy"] = sort
                code, data, err = http.get("/store", params)
                src = f"{http.base}/store?" + "&".join(f"{k}={v}" for k, v in params.items())
                if err or not isinstance(data, dict) or not isinstance(data.get("data"), dict):
                    dbm.log_error(conn, run_id, f"store_page:{sort or 'default'}", src, code, err or "bad envelope")
                    if cp["offset"] == 0 and cp["pass"] == 0:
                        status = "failed"
                        raise StopIteration
                    status = "partial"
                    raise StopIteration  # retry same page on resume
                d = data["data"]
                items = d.get("items")
                if not isinstance(items, list):
                    status = "partial"
                    dbm.log_error(conn, run_id, "store_page", src, code, "invalid items array")
                    raise StopIteration
                total = d.get("total")
                if (not isinstance(total,int) or isinstance(total,bool) or total<0 or
                    d.get('offset',cp['offset']) != cp['offset'] or d.get('count',len(items)) != len(items)):
                    status = 'partial'
                    dbm.log_error(conn,run_id,'store_page',src,code,'invalid pagination metadata')
                    raise StopIteration
                if total is not None and sort is None:
                    conn.execute("UPDATE runs SET api_total_reported=? WHERE run_id=?", (total, run_id))
                if not items:
                    if total is None or cp["offset"] < total:
                        status = "partial"
                        dbm.log_error(conn, run_id, "store_page", src, code, "premature empty page or unknown total")
                        raise StopIteration
                    break
                now = utcnow()
                invalid = 0
                for it in items:
                    why = validate_store_item(it)
                    if why:
                        invalid += 1
                        dbm.log_error(conn, run_id, "validate_store_item", src, None, f"{why}: {str(it)[:120]}")
                        continue
                    _store_item(conn, run_id, it, last, cfg, now, src)
                cp["offset"] += len(items)
                conn.execute("UPDATE runs SET items_invalid=items_invalid+?, checkpoint=?, requests_made=?, "
                             "bytes_received=? WHERE run_id=?",
                             (invalid, json.dumps(cp), base_requests + http.requests_made - initial_requests, base_bytes + http.bytes - initial_bytes, run_id))
                conn.commit()
                if total is not None and cp["offset"] >= total:
                    break
            cp["pass"] += 1
            cp["offset"] = 0
            api_total = conn.execute("SELECT api_total_reported FROM runs WHERE run_id=?", (run_id,)).fetchone()[0]
            seen = conn.execute("SELECT COUNT(*) FROM actor_seen WHERE run_id=?", (run_id,)).fetchone()[0]
            if api_total and seen >= api_total:  # full coverage reached; skip extra sort passes
                cp["pass"] = len(passes)
    except StopIteration:
        pass
    except BudgetExceeded as e:
        dbm.log_error(conn, run_id, "budget", None, None, e)
        status = "partial"
    seen = conn.execute("SELECT COUNT(*) FROM actor_seen WHERE run_id=?", (run_id,)).fetchone()[0]
    conn.execute("UPDATE runs SET checkpoint=?, actors_discovered=?, actors_scanned=?, requests_made=?, "
                 "bytes_received=? WHERE run_id=?", (json.dumps(cp), seen, seen, base_requests + http.requests_made - initial_requests, base_bytes + http.bytes - initial_bytes, run_id))
    conn.commit()
    return finalize_status(conn, run_id, status)


def finalize_status(conn, run_id, status):
    r = conn.execute("SELECT api_total_reported,actors_scanned,items_invalid FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if status == "complete" and (r[0] is None or r[1] != r[0] or r[2]):
        return "partial"
    return status


def finalize_store_run(conn, cfg, run_id, status):
    status = finalize_status(conn, run_id, status)
    r = conn.execute("SELECT api_total_reported, actors_scanned FROM runs WHERE run_id=?", (run_id,)).fetchone()
    total, seen = r["api_total_reported"], r["actors_scanned"]
    cov = (seen / total) if total else None
    notes = f"coverage={'unknown' if cov is None else f'{cov:.4f}'}"
    if status == "complete" and cov is not None and cov >= cfg["collection"]["min_coverage_for_removal"]:
        now = utcnow()
        conn.execute("UPDATE actors SET status='missing', missing_since_run=? WHERE status='active' AND "
                     "actor_id NOT IN (SELECT actor_id FROM actor_seen WHERE run_id=?)", (run_id, run_id))
        notes += "; removal detection ON"
    else:
        notes += "; removal detection OFF (partial run or low coverage)"
    conn.execute("UPDATE runs SET status=?, finished_at=?, notes=? WHERE run_id=?", (status, utcnow(), notes, run_id))
    conn.commit()
    return status


def collect_detail(conn, http, cfg, run_id, actor_ids, deadline, stage="detail"):
    ok = 0
    for aid in actor_ids:
        if time.monotonic() > deadline or dbm.size_mb(conn) >= cfg["limits"]["max_db_mb"]:
            break
        url = f"{http.base}/acts/{aid}"
        try:
            code, data, err = http.get(f"/acts/{aid}")
            if err or not isinstance(data, dict) or not isinstance(data.get("data"), dict):
                dbm.log_error(conn, run_id, stage, url, code, err or "bad envelope")
                continue
            d = data["data"]
            if d.get("isPublic") is False:
                dbm.log_error(conn,run_id,stage,url,code,"nonpublic actor not collected")
                continue
            if d.get("id") != aid:
                dbm.log_error(conn, run_id, stage, url, code, "actor ID mismatch")
                continue
            schema = None
            bc, bd, be = (http.get(f"/acts/{aid}/builds/default") if cfg['collection'].get('fetch_build_schema',False) else (None,None,None))  # optional, live verification pending
            if not be and isinstance(bd, dict):
                bdat = bd.get("data") or {}
                sch = bdat.get("inputSchema")
                if isinstance(sch, str):
                    try:
                        sch = json.loads(sch)
                    except ValueError:
                        sch = None
                schema = sch if isinstance(sch, dict) else None
            elif be:
                dbm.log_error(conn, run_id, "detail_input_schema", f"{url}/builds/default", bc, be)
        except BudgetExceeded as e:
            dbm.log_error(conn, run_id, "budget", None, None, e)
            break
        now = utcnow()
        norm = normalize_detail(d, schema)
        metrics = detail_metrics(d, now)
        # Retain only public, allowlisted evidence. No actor source, env vars or example customer inputs.
        public = {k: d[k] for k in ("id", "name", "username", "title", "description", "createdAt", "modifiedAt",
                   "isPublic", "isDeprecated", "stats", "pricingInfos", "currentPricingInfo", "isDeveloperVerified", "isVerified", "notice") if k in d}
        raw = canon({"actor": public, "normalized_detail": norm, "metrics": metrics})
        h = content_hash(norm, sha256(raw))
        conn.execute(
            f"INSERT OR IGNORE INTO actor_details(actor_id,run_id,collected_at,source_url,content_hash,raw_zlib,"
            f"raw_sha256,{','.join(norm)}) VALUES(?,?,?,?,?,?,?,{','.join('?' * len(norm))})",
            (aid, run_id, now, url, h, zlib.compress(raw.encode(), 6), sha256(raw), *norm.values()))
        did = conn.execute("SELECT detail_id FROM actor_details WHERE actor_id=? AND content_hash=?", (aid,h)).fetchone()[0]
        conn.execute("INSERT OR REPLACE INTO detail_observations VALUES(?,?,?,?,?)", (run_id, aid, did, now, canon(metrics)))
        conn.commit()
        ok += 1
    return ok


def probe_missing(conn, http, cfg, run_id):
    """Directly probe actors flagged missing to tell 'unlisted/private (404)' from 'still exists'."""
    rows = conn.execute("SELECT actor_id FROM actors WHERE status='missing' AND missing_check IS NULL "
                        "LIMIT ?", (cfg["limits"]["missing_check_per_day"],)).fetchall()
    for r in rows:
        code, data, err = http.get(f"/acts/{r['actor_id']}")
        if code == 404:
            res = "404_not_found_or_private"
        elif code == 200 and isinstance(data, dict):
            dd = data.get("data") or {}
            res = "exists_deprecated" if dd.get("isDeprecated") else (
                "exists_unlisted" if dd.get("isPublic") is False else "exists_public_not_in_store_listing")
        else:
            res = None
            dbm.log_error(conn, run_id, "probe_missing", None, code, err)
        if res:
            conn.execute("UPDATE actors SET missing_check=? WHERE actor_id=?", (res, r["actor_id"]))
    conn.commit()
