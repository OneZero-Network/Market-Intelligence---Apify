import argparse
import logging
import sys
import time

from . import analyze, audit as auditm, collect, db as dbm, opportunities, reports, storage, migrate, feedback, verify
from .config import load_config, db_path
from .http import ApifyHTTP
from .util import utcnow

log = logging.getLogger("mio")


def _deadline(cfg):
    return time.monotonic() + cfg["limits"]["max_runtime_minutes"] * 60


def cmd_scan(args, cfg, kind):
    conn = dbm.connect()
    http = ApifyHTTP(cfg)
    dl = _deadline(cfg)
    run_id = collect.start_run(conn, kind, cfg, resume=not args.fresh)
    status = collect.collect_store(conn, http, cfg, run_id, dl)
    status = collect.finalize_store_run(conn, cfg, run_id, status)
    log.info("run %s -> %s", run_id, status)
    if status == "complete":
        new_ids = [r[0] for r in conn.execute(
            "SELECT actor_id FROM actors WHERE first_seen_run=? ORDER BY actor_id", (run_id,))][:cfg["limits"]["detail_scan_new_per_day"]]

        prev = analyze.prev_complete_run(conn, run_id)
        diff = analyze.diff_runs(conn, cfg, prev, run_id)
        results = opportunities.compute(conn, cfg, run_id)
        p = reports.daily_report(conn, cfg, run_id, diff, prev, results)
        reports.export_csv(conn, run_id, results, cfg=cfg)
        log.info("report: %s", p)
        ok, _ = auditm.run_audit(conn, cfg)
        if not ok:
            return 1
    conn.commit()
    return 0 if status == "complete" else (3 if status == "partial" else 1)


def cmd_weekly(args, cfg):
    conn = dbm.connect()
    http = ApifyHTTP(cfg)
    dl = _deadline(cfg)
    run_id = analyze.latest_complete_run(conn)
    if not run_id:
        log.error("no complete store run to analyse")
        return 1
    kind = "targeted" if args.cmd == "targeted" else "weekly"
    wk = collect.start_run(conn, kind, cfg, resume=False)
    results = opportunities.compute(conn, cfg, run_id, store=False)
    # Bounded enrichment: rank by observed usage only, plus rotating smaller/new actors.
    import random
    cap = cfg['limits']['detail_scan_new_per_day'] if kind == 'targeted' else cfg['limits']['detail_scan_top_n']
    # Mix high usage and measured weaknesses; do not repeatedly enrich the same incumbents.
    high = [r['actor_id'] for r in sorted(results, key=lambda r: -(r['snap']['users_30d'] or 0))[:max(cap,1)*4]]
    signal = [r['actor_id'] for r,_,_ in reports.research_queue(results,cfg)]
    def last_seen(a):
        d=opportunities.latest_detail(conn,a)
        return d['observed_at'] if d else ''
    eligible = list(dict.fromkeys(signal+high))
    top = sorted(eligible,key=lambda a:(last_seen(a),a))[:int(cap*.8)]
    pool = sorted(set(analyze.effective(conn, run_id))-set(top))
    top += random.Random(wk).sample(pool, min(len(pool),cap-len(top)))
    n = collect.collect_detail(conn, http, cfg, wk, top, dl, "detail_weekly")
    results = opportunities.compute(conn, cfg, run_id)  # re-score with detail
    short = opportunities.shortlist(results, cfg, 10)
    p = reports.weekly_report(conn, cfg, run_id, results, short)
    reports.enrichment_report(conn,cfg,wk,run_id,top,n,results)
    status = 'complete' if n == len(top) else 'partial'
    conn.execute("UPDATE runs SET status=?, finished_at=?, actors_scanned=?, requests_made=?, bytes_received=?, notes=? WHERE run_id=?",
                 (status, utcnow(), n, http.requests_made, http.bytes, f"based_on={run_id}; attempted={len(top)}; complaints=unavailable", wk))
    conn.commit()
    reports.export_csv(conn, run_id, results, cfg=cfg)
    log.info("weekly report %s (%d shortlisted)", p, len(short))
    return 0 if status == 'complete' else 3


def cmd_reprocess(args, cfg):
    conn = dbm.connect()
    stats = migrate.reprocess(conn,cfg)
    log.info("migration: %s", stats)
    run_id = analyze.latest_complete_run(conn)
    if not run_id:
        return 1
    results = opportunities.compute(conn,cfg,run_id)
    reports.export_csv(conn,run_id,results,cfg=cfg)
    reports.daily_report(conn,cfg,run_id,analyze.diff_runs(conn,cfg,None,run_id),None,results)
    reports.weekly_report(conn,cfg,run_id,results,opportunities.shortlist(results,cfg))
    ok,_ = auditm.run_audit(conn,cfg)
    return 0 if ok and not stats['missing_raw'] and not stats['invalid_raw'] else 1


def cmd_verify(args,cfg):
    conn=dbm.connect()
    count, target=verify.recheck(conn,cfg,ApifyHTTP(cfg),_deadline(cfg))
    return 0 if count==target and target>0 else 1


def cmd_feedback(args,cfg):
    conn=dbm.connect()
    print('Reviewed evidence rows processed:',feedback.import_csv(conn,args.path))
    return 0


def cmd_monthly(args, cfg):
    conn = dbm.connect()
    ok, _ = auditm.run_audit(conn, cfg)
    p = reports.monthly_report(conn, cfg)
    log.info("monthly %s audit_ok=%s", p, ok)
    return 0 if ok else 1


def cmd_audit(args, cfg):
    conn = dbm.connect()
    ok, res = auditm.run_audit(conn, cfg)
    for c in res:
        if not c["ok"]:
            log.error("AUDIT %s [%s]: %s", c["check"], c["severity"], c["detail"])
    return 0 if ok else 1


def cmd_storage(args, cfg):
    try:
        if args.action == "restore":
            print(storage.restore(db_path(), allow_empty=args.allow_empty, previous=args.previous))
        else:
            print(storage.persist(db_path(), args.snapshot_month))
        return 0
    except storage.StorageError as e:
        log.error("storage: %s", e)
        return 2


def main(argv=None):
    ap = argparse.ArgumentParser("mio")
    ap.add_argument("--config")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("baseline", "daily"):
        p = sub.add_parser(n)
        p.add_argument("--fresh", action="store_true", help="do not resume a partial run")
    sub.add_parser("weekly")
    sub.add_parser("targeted")
    sub.add_parser("reprocess")
    sub.add_parser("monthly")
    sub.add_parser("audit")
    sub.add_parser("verify")
    f=sub.add_parser("feedback");f.add_argument("path")
    s = sub.add_parser("storage")
    s.add_argument("action", choices=["restore", "persist"])
    s.add_argument("--allow-empty", action="store_true")
    s.add_argument("--previous", action="store_true", help="explicit rollback; use a clean local data directory")
    s.add_argument("--snapshot-month")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    if args.cmd in ("baseline", "daily"):
        return cmd_scan(args, cfg, args.cmd)
    return {"targeted": cmd_weekly, "weekly": cmd_weekly, "monthly": cmd_monthly, "audit": cmd_audit, "storage": cmd_storage, "reprocess": cmd_reprocess, "verify": cmd_verify, "feedback": cmd_feedback}[args.cmd](args, cfg)


if __name__ == "__main__":
    sys.exit(main())
