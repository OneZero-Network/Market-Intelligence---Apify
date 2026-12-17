import sqlite3
import time
import requests
from conftest import make_item, FakeSession, FakeResp
from mio import analyze, audit, collect, db as dbm, opportunities, reports
from mio.http import ApifyHTTP
from mio.normalize import normalize_store_item, validate_store_item


def scan(cfg, items, kind="daily", fail=None, total=None, resume=True, deadline=None, conn=None):
    conn = conn or dbm.connect()
    sess = FakeSession(items, fail, total)
    http = ApifyHTTP(cfg, session=sess, sleep=lambda s: None)
    rid = collect.start_run(conn, kind, cfg, resume=resume)
    st = collect.collect_store(conn, http, cfg, rid, deadline or time.monotonic() + 600)
    collect.finalize_store_run(conn, cfg, rid, st)
    return conn, rid, st, sess


def test_zero_vs_unavailable():
    it = make_item(1)
    it["stats"]["totalUsers7Days"] = 0
    del it["stats"]["totalUsers90Days"]
    n = normalize_store_item(it)
    assert n["users_7d"] == 0 and n["users_90d"] is None
    assert n["rating"] is None and n["review_count"] is None
    free = make_item(2, currentPricingInfo={"pricingModel": "FREE"})
    assert normalize_store_item(free)["price_usd"] == 0.0
    assert normalize_store_item(make_item(3, currentPricingInfo=None))["price_usd"] is None


def test_pagination_full_and_idempotent(env):
    items = [make_item(i) for i in range(35)]
    conn, r1, st, sess = scan(env, items)
    assert st == "complete" and conn.execute("SELECT COUNT(*) FROM actor_seen WHERE run_id=?", (r1,)).fetchone()[0] == 35
    conn, r2, st, _ = scan(env, items, conn=conn)  # unchanged second run: no new snapshots
    assert conn.execute("SELECT COUNT(*) FROM actor_snapshots").fetchone()[0] == 35
    assert conn.execute("SELECT COUNT(*) FROM actor_seen").fetchone()[0] == 70
    ok, res = audit.run_audit(conn, env, out_dir=conn.execute('PRAGMA database_list').fetchone()[2].rsplit('/',1)[0] + '/audit')
    assert ok, [c for c in res if not c["ok"]]


def test_change_detection_new_removed_pricing_usage(env):
    items = [make_item(i) for i in range(30)]
    conn, r1, *_ = scan(env, items)
    items2 = [make_item(i) for i in range(1, 30)]  # actor 0 removed
    items2[0]["currentPricingInfo"]["pricePerUnitUsd"] = 0.01
    items2[1]["stats"]["totalUsers7Days"] = 300
    items2.append(make_item(99))
    conn, r2, st, _ = scan(env, items2, conn=conn)
    d = analyze.diff_runs(conn, env, analyze.prev_complete_run(conn, r2), r2)
    assert [x["actor_id"] for x in d["new"]] == ["A0099"]
    assert [x["actor_id"] for x in d["removed"]] == ["A0000"]
    assert len(d["pricing"]) == 1 and len(d["usage"]) == 1
    assert conn.execute("SELECT COUNT(*) FROM actor_snapshots WHERE actor_id='A0002'").fetchone()[0] == 2


def test_partial_run_no_removal_and_resume(env):
    items = [make_item(i) for i in range(40)]
    conn, r1, *_ = scan(env, items)
    # deadline already passed after first page -> simulate by budget: tiny request budget
    env["limits"]["max_requests_per_run"] = 2
    conn, r2, st, _ = scan(env, items[:], conn=conn)
    assert st == "partial"
    assert conn.execute("SELECT COUNT(*) FROM actors WHERE status='missing'").fetchone()[0] == 0  # no false removals
    env["limits"]["max_requests_per_run"] = 1000
    conn, r3, st, _ = scan(env, items, conn=conn, resume=True)
    assert r3 == r2 and st == "complete"  # resumed same run
    assert conn.execute("SELECT COUNT(*) FROM actor_seen WHERE run_id=?", (r2,)).fetchone()[0] == 40


def test_api_failures_retry_and_pagination_failure(env):
    items = [make_item(i) for i in range(25)]
    fail = {0: FakeResp(503), 1: FakeResp(429, headers={"Retry-After": "0"}), 2: requests.Timeout("t")}
    conn, rid, st, sess = scan(env, items, fail=fail)
    assert st == "complete" and len(sess.calls) >= 6
    # hard failure on page 2 -> pass abandoned, run still records error and coverage gating prevents removals
    env["api"]["max_retries"] = 1
    fail = {1: FakeResp(500), 2: FakeResp(500)}
    conn, r2, st, _ = scan(env, items, fail=fail, conn=conn, kind="daily", resume=False)
    assert conn.execute("SELECT COUNT(*) FROM run_errors WHERE run_id=?", (r2,)).fetchone()[0] >= 1
    assert "removal detection OFF" in conn.execute("SELECT notes FROM runs WHERE run_id=?", (r2,)).fetchone()[0]
    assert conn.execute("SELECT COUNT(*) FROM actors WHERE status='missing'").fetchone()[0] == 0


def test_invalid_items_logged_not_stored(env):
    items = [make_item(1), {"id": "X", "name": None}, "junk"]
    conn, rid, st, _ = scan(env, items)
    assert conn.execute("SELECT items_invalid FROM runs WHERE run_id=?", (rid,)).fetchone()[0] == 2
    assert validate_store_item({"id": "x"}) is not None


def test_token_never_logged(env, caplog):
    sess = FakeSession([make_item(1)], fail={0: requests.ConnectionError("boom SECRETTOKEN")})
    http = ApifyHTTP(env, token="SECRETTOKEN", session=sess, sleep=lambda s: None)
    http.get("/store", {"limit": 1, "offset": 0})
    assert "SECRETTOKEN" not in caplog.text
    assert "SECRETTOKEN" not in str(sess.calls)


def test_scoring_unknown_not_positive_and_reports(env, tmp_path):
    items = [make_item(i, users30=2000) for i in range(12)]
    conn, rid, *_ = scan(env, items)
    res = opportunities.compute(conn, env, rid)
    r = res[0]
    assert r["dims"]["customer_dissatisfaction"] is None and r["dims"]["demand_growth"] is None
    assert r["dims"]["ai_replacement_resistance"] is None
    assert r["decision"] != "Investigate"  # manual AI/legal dims unknown -> fraction gate
    short = opportunities.shortlist(res, env, 10)
    reports.weekly_report(conn, env, rid, res, short, out_dir=tmp_path)
    d = analyze.diff_runs(conn, env, None, rid)
    p = reports.daily_report(conn, env, rid, d, None, res, out_dir=tmp_path)
    txt = p.read_text()
    assert "Hypotheses (NOT findings" in txt and "NOT being performed" in txt


def test_audit_detects_tampering(env, tmp_path):
    conn, rid, *_ = scan(env, [make_item(i) for i in range(5)])
    conn.execute("UPDATE actor_snapshots SET raw_sha256='deadbeef' WHERE actor_id='A0001'")
    conn.commit()
    ok, res = audit.run_audit(conn, env, out_dir=tmp_path)
    assert not ok and any(c["check"] == "raw_payload_sha256" and not c["ok"] for c in res)
