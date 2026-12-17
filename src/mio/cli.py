import argparse
import logging
import sys
import time

from . import analyze, audit as auditm, collect, db as dbm, opportunities, reports, storage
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
    collect.finalize_store_run(conn, cfg, run_id, status)
    log.info("run %s -> %s", run_id, status)
    if status == "complete":
        new_ids = [r[0] for r in conn.execute(
            "SELECT actor_id FROM actors WHERE first_seen_run=? ORDER BY actor_id", (run_id,))][:cfg["limits"]["detail_scan_new_per_day"]]
        if kind != "baseline":
            collect.collect_detail(conn, http, cfg, run_id, new_ids, dl, "detail_new")
            collect.probe_missing(conn, http, cfg, run_id)
        prev = analyze.prev_complete_run(conn, run_id)
        diff = analyze.diff_runs(conn, cfg, prev, run_id)
        results = opportunities.compute(conn, cfg, run_id)
        p = reports.daily_report(conn, cfg, run_id, diff, prev, results)
        reports.export_csv(conn, run_id, results)
        log.info("report: %s", p)
    conn.execute("UPDATE runs SET requests_made=?, bytes_received=? WHERE run_id=?", (http.requests_made, http.bytes, run_id))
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
    wk = collect.start_run(conn, "weekly", cfg, resume=False)
    results = opportunities.compute(conn, cfg, run_id, store=False)
    top = [r["actor_id"] for r in results if r["snap"]["users_30d"] is not None][:cfg["limits"]["detail_scan_top_n"]]
    n = collect.collect_detail(conn, http, cfg, wk, top, dl, "detail_weekly")
    results = opportunities.compute(conn, cfg, run_id)  # re-score with detail
    short = opportunities.shortlist(results, cfg, 10)
    p = reports.weekly_report(conn, cfg, run_id, results, short)
    conn.execute("UPDATE runs SET status='complete', finished_at=?, actors_scanned=?, requests_made=?, bytes_received=?, notes=? WHERE run_id=?",
                 (utcnow(), n, http.requests_made, http.bytes, f"based_on={run_id}", wk))
    conn.commit()
    reports.export_csv(conn, run_id, results)
    log.info("weekly report %s (%d shortlisted)", p, len(short))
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
            print(storage.restore(db_path(), allow_empty=args.allow_empty))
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
    sub.add_parser("monthly")
    sub.add_parser("audit")
    s = sub.add_parser("storage")
    s.add_argument("action", choices=["restore", "persist"])
    s.add_argument("--allow-empty", action="store_true")
    s.add_argument("--snapshot-month")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    if args.cmd in ("baseline", "daily"):
        return cmd_scan(args, cfg, args.cmd)
    return {"weekly": cmd_weekly, "monthly": cmd_monthly, "audit": cmd_audit, "storage": cmd_storage}[args.cmd](args, cfg)


if __name__ == "__main__":
    sys.exit(main())
