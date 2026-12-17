import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from mio import buyer as b

NOW=datetime(2026,12,17,12,tzinfo=timezone.utc)
STAMP=NOW.isoformat()

def rec(i=1,title='Need to reconcile invoices',body='We need to reconcile invoices every month. Our budget is USD 100.',source='github',url=None):
    return b.make_record(source,str(i),url or f'https://github.com/org/repo/issues/{i}',STAMP,STAMP,'open_at_search','org/repo',title,body,'test',STAMP)

def test_budget_and_recurrence_unverified():
    r=rec(); assert r['intent_class']=='budget_or_spend_claim'; assert r['recurrence_signal']=='true'; assert r['task_cluster']=='transaction_reconciliation'; assert json.loads(r['budget_claims_json'])[0]['currency']=='USD'; assert r['commercial_decision']=='HOLD_UNVERIFIED'

def test_seller_excluded_even_with_money():
    r=rec(body='I launched my new tool. We offer invoice reconciliation for $100. Looking for customers.'); assert r['intent_class']=='exclude_seller_or_other'

def test_technical_budget_not_purchase():
    r=rec(body='We need to reduce the memory budget to 100 MB.'); assert r['intent_class']=='exclude_seller_or_other'; assert not json.loads(r['budget_claims_json'])

def test_currency_not_inferred():
    assert b.money_claims('Our budget is $50')[0]['currency']=='$ (currency unspecified)'
    assert b.money_claims('Our budget is $5k')==[]
    assert b.money_claims('Price is $99')==[]
    assert b.money_claims('We already pay 30 EUR')[0]['amount_text']=='30'

def test_redaction_and_formula_injection(tmp_path):
    s=b.clean('mail a@example.com call +91 9876543210 @tester api_key=abcdef https://example.com/secret'); assert 'a@example.com' not in s and '9876543210' not in s and '@tester' not in s and 'abcdef' not in s and 'https://' not in s
    p=tmp_path/'a.csv'; b.csv_write(p,[{'a':'=SUM(1,2)'}],['a']); assert list(csv.DictReader(p.open(encoding='utf-8-sig')))[0]['a'].startswith("'=")

def test_duplicate_not_counted():
    a=rec(); c=rec(2,source='hn',url='https://news.ycombinator.com/item?id=2'); b.dedup([a,c]); assert c['commercial_decision']=='EXCLUDE_PROBABLE_DUPLICATE'; assert c['duplicate_group']==a['request_id']

class Resp:
    def __init__(self,data,status=200): self.data=data; self.status_code=status
    def json(self): return self.data

class Session:
    def __init__(self,fail=False): self.calls=[]; self.fail=fail
    def get(self,url,params,headers,timeout,allow_redirects):
        self.calls.append((url,params,headers)); n=len(self.calls)
        if self.fail and n==1: return Resp({},429)
        if url==b.GH_URL:
            return Resp({'total_count':20,'incomplete_results':False,'items':[{'id':n*100+i,'html_url':f'https://github.com/org/repo/issues/{n*100+i}','state':'open','created_at':STAMP,'updated_at':STAMP,'title':'Need to reconcile invoices','body':f'We need invoice matching every month. Our budget is USD {i+20}.'} for i in range(params['per_page'])]})
        return Resp({'nbHits':40,'hits':[{'objectID':str(n*100+i),'created_at':STAMP,'title':'Ask HN: Looking for an API','story_text':f'I need a service for CSV validation. I would pay USD {i+10}.'} for i in range(params['hitsPerPage'])]})

@pytest.mark.parametrize('limit',[100,500])
def test_bounded_collection(limit):
    s=Session(); rows,logs=b.collect(limit,90,s,NOW,sleep=lambda _:None); assert len(rows)==limit; assert len(logs)==len(s.calls)==10; assert all(x['status']=='ok' for x in logs)
    assert all('Authorization' not in c[2] for c in s.calls); assert all('is:public' in p['q'] for url,p,_ in s.calls if url==b.GH_URL)

def test_rate_limit_explicit():
    rows,logs=b.collect(100,90,Session(True),NOW,sleep=lambda _:None); assert len(rows)==90; assert logs[0]['error']=='HTTP_429'; assert logs[0]['status']=='error'

def test_snapshot_checksum():
    rows,m=b.load_supply(b.ROOT/'buyer_inputs/supply_snapshot.csv',b.ROOT/'buyer_inputs/supply_provenance.json'); assert len(rows)==m['rows']==1827

def test_snapshot_tampering(tmp_path):
    p=tmp_path/'s.csv';p.write_text('tampered');m=tmp_path/'p.json';m.write_text(json.dumps({'snapshot_sha256':'wrong'}));
    with pytest.raises(ValueError): b.load_supply(p,m)

def test_manual_import_no_network(tmp_path):
    p=tmp_path/'manual.csv'; p.write_text('source_url,published_date,updated_date,status,title,requirement_excerpt\nhttps://example.com/request,2026-12-16,,open,Need invoice reconciliation,We need invoice matching daily. Our budget is USD 50.\nhttps://example.com/old,2020-01-01,,open,Old,We need work\n'); rows,errs=b.import_manual(p,10,90,NOW); assert len(rows)==len(errs)==1; assert rows[0]['status']=='manual_unverified:open'

def test_reports_hold_and_manifest(tmp_path):
    rows=[rec(),rec(2,body='I launched a tool. We offer a service.')]; supply,meta=b.load_supply(b.ROOT/'buyer_inputs/supply_snapshot.csv',b.ROOT/'buyer_inputs/supply_provenance.json'); manifest=b.analyze(rows,supply,meta,[{'status':'error'}],[],tmp_path,100,90,NOW)
    assert manifest['status']=='PARTIAL'; assert manifest['approved_opportunities']==manifest['verified_payments']==0; assert all(manifest['automated_structural_checks'].values()); assert len(list(tmp_path.iterdir()))==7
    assert 'HOLD_UNVERIFIED' in (tmp_path/'buyer_requirements.csv').read_text(); assert 'EXCLUDE_HEURISTIC' in (tmp_path/'rejected_opportunities.csv').read_text()

def test_no_data_not_success(tmp_path):
    m=b.analyze([],[],{'rows':0},[{'status':'error'}],[],tmp_path,100,90,NOW); assert m['status']=='NO_DATA'
