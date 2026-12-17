import csv
import json
import time
import zlib
from pathlib import Path
import pytest
from mio import analyze, audit, collect, db, migrate, opportunities, storage, feedback, verify
from mio.normalize import normalize_store_item, pricing_events, detail_metrics, content_hash
from mio.scoring import build_index, competitors
from mio.util import canon, sha256
from mio.http import ApifyHTTP
from conftest import make_item, FakeSession, FakeResp
from test_pipeline import scan


def test_documented_nested_metrics_and_zero():
    a=make_item(1);a['stats'].update(actorReviewRating=4.2,actorReviewCount=0,bookmarkCount=7)
    s=normalize_store_item(a)
    assert (s['rating'],s['review_count'],s['bookmark_count'])==(4.2,0,7)


def test_flat_monthly_and_tiered_events():
    a=make_item(1,currentPricingInfo={'pricingModel':'FLAT_PRICE_PER_MONTH','pricePerUnitUsd':9,'trialMinutes':5})
    assert (normalize_store_item(a)['price_usd'],normalize_store_item(a)['price_unit'])==(9,'month')
    cp={'pricingModel':'PAY_PER_EVENT','isPPEPlatformUsagePaidByUser':True,'pricingPerEvent':{'actorChargeEvents':{'result':{'eventPriceUsd':0.01},'run':{'eventTieredPricingUsd':{'FREE':{'tieredEventPriceUsd':0.03}},'isOneTimeEvent':True}}}}
    a['currentPricingInfo']=cp
    s=normalize_store_item(a);e=pricing_events(cp)
    assert s['price_usd'] is None and len(e)==2 and e[1]['tiers']['FREE']['tieredEventPriceUsd']==.03
    assert e[0]['platform_usage_paid_by_user'] is True
    a['currentPricingInfo']={'pricingModel':'PRICE_PER_DATASET_ITEM','tieredPricing':{'FREE':{'tieredPricePerUnitUsd':.02}}}
    assert normalize_store_item(a)['price_usd'] is None


def test_saturated_category_no_blind_spot():
    snaps={str(i):{'name':'facebook-pages-scraper','title':'Facebook Pages Scraper'} for i in range(401)}
    idx,toks=build_index(snaps)
    assert len(competitors('0',idx,toks,.5))==400


def test_synonym_matching():
    snaps={'a':{'name':'facebook-pages-scraper','title':'Facebook Pages Scraper'},'b':{'name':'facebook-pages-crawler','title':'Facebook Pages Crawler'},'c':{'name':'excel-pdf','title':'Excel PDF'}}
    idx,toks=build_index(snaps)
    assert competitors('a',idx,toks,.5)==['b']


def test_insufficient_coverage_is_partial(env):
    conn,rid,status,_=scan(env,[make_item(i) for i in range(5)],total=20)
    assert status=='partial'
    assert conn.execute('SELECT status FROM runs WHERE run_id=?',(rid,)).fetchone()[0]=='partial'


def test_raw_only_change_preserved_and_reversion(env):
    a=make_item(1);conn,r1,*_=scan(env,[a]);a2=dict(a,notice='UNDER_MAINTENANCE')
    conn,r2,*_=scan(env,[a2],conn=conn);conn,r3,*_=scan(env,[a],conn=conn)
    s1=analyze.effective(conn,r1)['A0001'];s2=analyze.effective(conn,r2)['A0001'];s3=analyze.effective(conn,r3)['A0001']
    assert s1['snapshot_id']!=s2['snapshot_id'] and s1['snapshot_id']==s3['snapshot_id']
    assert all(s['observed_at'] for s in (s1,s2,s3))


def test_reprocess_legacy_preserves_raw_and_is_idempotent(env):
    a=make_item(1);a['stats']['actorReviewRating']=4.3
    conn,rid,*_=scan(env,[a]);old=conn.execute('SELECT snapshot_id,raw_sha256 FROM actor_snapshots').fetchone()
    conn.execute('UPDATE actor_snapshots SET normalizer_version=1,rating=NULL,content_hash=?',(sha256('legacy'),))
    conn.execute('UPDATE actor_seen SET observed_at=NULL');conn.commit()
    stats=migrate.reprocess(conn,env);assert stats['migrated']==1
    s=analyze.effective(conn,rid)['A0001'];assert s['rating']==4.3 and s['snapshot_id']!=old[0] and s['raw_sha256']==old[1]
    assert s['observed_at'] is None
    assert conn.execute('SELECT rating FROM actor_snapshots WHERE snapshot_id=?',(old[0],)).fetchone()[0] is None
    assert migrate.reprocess(conn,env)['already_migrated']==1
    assert conn.execute('SELECT COUNT(*) FROM actor_snapshots').fetchone()[0]==2


def test_observation_age_not_snapshot_age(env):
    conn,r1,*_=scan(env,[make_item(1)]);conn,r2,*_=scan(env,[make_item(1)],conn=conn)
    conn.execute("UPDATE actor_seen SET observed_at='2025-01-01T00:00:00Z' WHERE run_id=?",(r1,));conn.commit()
    assert opportunities.history_point(conn,'A0001',7,'2025-01-09T00:00:00Z')['at']=='2025-01-01T00:00:00Z'
    assert opportunities.history_point(conn,'A0001',7,'2025-01-02T00:00:00Z') is None


def test_unknown_competition_and_scores_suppressed(env):
    conn,rid,*_=scan(env,[make_item(1,users30=50000)])
    r=opportunities.compute(conn,env,rid)[0]
    assert r['composite'] is None and r['decision']=='Hold' and r['dims']['competition_favourability'] is None


def test_detail_pricing_effective_date_and_metrics():
    a=make_item(1);a['pricingInfos']=[{'pricingModel':'FREE','startedAt':'2025-01-01T00:00:00Z'},{'pricingModel':'PRICE_PER_DATASET_ITEM','pricePerUnitUsd':1,'startedAt':'2027-01-01T00:00:00Z'}]
    d=detail_metrics(a,'2026-01-01T00:00:00Z')
    assert d['price_usd']==0 and d['runs_30d_failed']==90


def test_detail_actually_enriches_scoring_and_no_secret_retention(env):
    a=make_item(1);a['stats'].pop('publicActorRunStats30Days')
    conn,rid,*_=scan(env,[a]);wk=collect.start_run(conn,'weekly',env,False)
    d=make_item(1);d['isPublic']=True;d['stats']['actorReviewRating']=2.5;d['stats']['actorReviewCount']=12;d['versions']=[{'envVars':[{'value':'NEVER_STORE_ME'}]}]
    sess=FakeSession([],fail={0:FakeResp(200,{'data':d})})
    assert collect.collect_detail(conn,ApifyHTTP(env,session=sess,sleep=lambda x:None),env,wk,['A0001'],time.monotonic()+100)==1
    r=opportunities.compute(conn,env,rid)[0]
    assert r['snap']['rating']==2.5 and r['dims']['reliability_weakness'] is not None
    raw=conn.execute('SELECT raw_zlib FROM actor_details').fetchone()[0]
    assert b'NEVER_STORE_ME' not in zlib.decompress(raw)


def test_failure_rate_unknown_timeout_and_invalid(env):
    assert analyze.failure_rate({'runs_30d_total':400,'runs_30d_failed':5},env['analysis']) is None
    assert analyze.failure_rate({'runs_30d_total':400,'runs_30d_failed':410,'runs_30d_timed_out':0},env['analysis']) is None


def test_fixture_audit_not_live_certification(env,tmp_path):
    conn,rid,*_=scan(env,[make_item(1)])
    ok,_=audit.run_audit(conn,env,tmp_path)
    t=(tmp_path/'latest_audit.md').read_text()
    assert ok and rid in t and 'NOT CERTIFIED' in t and 'origin: fixture' in t


def test_audit_detects_normalized_tampering(env,tmp_path):
    conn,rid,*_=scan(env,[make_item(1)])
    conn.execute('UPDATE actor_snapshots SET total_users=999999');conn.commit()
    ok,res=audit.run_audit(conn,env,tmp_path)
    assert not ok and any(x['check']=='raw_to_processed_lineage' and not x['ok'] for x in res)


def test_feedback_requires_source(env,tmp_path):
    conn,rid,*_=scan(env,[make_item(1)])
    p=tmp_path/'f.csv';p.write_text('actor_id,source_url,observed_at,kind,excerpt,verified_by\nA0001,,2026-01-01T00:00:00Z,complaint,example,reviewer\n')
    with pytest.raises(ValueError):feedback.import_csv(conn,p)
    assert conn.execute('SELECT COUNT(*) FROM feedback_evidence').fetchone()[0]==0


def test_database_budget_stops_before_requests(env):
    env['limits']['max_db_mb']=0
    conn,rid,status,sess=scan(env,[make_item(1)])
    assert status=='partial' and not sess.calls


def test_recheck_has_real_scope_not_human(env,tmp_path,monkeypatch):
    conn,rid,*_=scan(env,[make_item(1)])
    monkeypatch.setattr(verify,'ROOT',tmp_path)
    sess=FakeSession([])
    assert verify.recheck(conn,env,ApifyHTTP(env,session=sess,sleep=lambda x:None),time.monotonic()+30)==(1,1)
    assert rid in (tmp_path/'audit/live_api_recheck.csv').read_text()
    assert 'not independent human certification' in (tmp_path/'audit/live_api_recheck.md').read_text()


def test_reprocess_moves_raw_instead_of_duplicating(env):
    conn,*_=scan(env,[make_item(1)])
    raw=conn.execute('SELECT raw_zlib FROM actor_snapshots').fetchone()[0]
    conn.execute('UPDATE actor_snapshots SET normalizer_version=1,content_hash=?',(sha256('legacy'),));conn.commit()
    migrate.reprocess(conn,env)
    rows=conn.execute('SELECT raw_zlib FROM actor_snapshots ORDER BY snapshot_id').fetchall()
    assert [r[0] for r in rows]==[None,raw]
