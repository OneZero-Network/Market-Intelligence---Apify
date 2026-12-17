"""Bounded, read-only buyer-request research pilot. No paid APIs or external writes."""
from __future__ import annotations
import argparse
import csv
import hashlib
import html
import json
import math
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parents[2]
GH_URL = 'https://api.github.com/search/issues'
HN_URL = 'https://hn.algolia.com/api/v1/search_by_date'
QUERIES = {
    'github': ['"willing to pay"', '"bounty"', '"paid API"', '"currently paying"', '"looking for" "API"'],
    'hn': ['willing to pay', 'paying for', 'looking for API', 'alternative to', 'automate every day'],
}
# Heuristic classifications are proposals for review, not proof of a buyer or a purchase.
SELLER = re.compile(r'\b(?:i offer|we offer|hire me|available for hire|i built|we built|i launched|we launched|my new tool|our new product|use my service|looking for clients|looking for customers|show hn|for sale|affiliate link)\b', re.I)
NONCOMMERCIAL = re.compile(r'\b(?:salary|compensation package|fundraising|bug bounty program|security vulnerability|memory budget|token budget|time budget|compute budget|error budget|performance budget|carbon budget)\b', re.I)
NEED = re.compile(r'\b(?:i need|we need|i want|we want|looking for|need to|need a|want to|want a|is there|does anyone|anyone know|would like|feature request|please add|please support|can you add|request for|wish there|how (?:can|do) (?:i|we)|seeking|require[sd]?)\b', re.I)
INTENT = re.compile(r'\b(?:willing to pay|happy to pay|can pay|would pay|will pay|budget (?:is|of|for)|my budget|our budget|bounty|reward for|pay someone|offer(?:ing)? (?:a )?(?:bounty|reward))\b', re.I)
SPENDING = re.compile(r'\b(?:currently paying|already pay(?:ing)?|we pay|i pay|i spend|we spend|paying for|paid for|our subscription|my subscription)\b', re.I)
FAILURE = re.compile(r'\b(?:too expensive|not working|does not work|doesn.t work|missing|unreliable|fails|failed|alternative|cannot|can.t|limitation|incomplete|duplicate|overcharg\w*)\b', re.I)
RECURRING = re.compile(r'\b(?:every (?:day|week|month|hour)|daily|weekly|monthly|hourly|recurring|continuously|ongoing|each (?:day|week|month)|per (?:day|week|month))\b', re.I)
MONEY = re.compile(r'(?<!\w)(?:(USD|EUR|INR|GBP|CAD|AUD)\s*|([$€₹£])\s*)((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)(?!\d|[.,]\d|\s*[kKmM]\b)|(?<![\d.,])\b(\d[\d,]*(?:\.\d{1,2})?)\s*(USD|EUR|INR|GBP|CAD|AUD)\b', re.I)
TASKS = {
 'transaction_reconciliation': r'\b(?:reconcil\w*|match\w*)\b.{0,65}\b(?:invoice|transaction|payment|settlement|bank|accounting)\w*|\b(?:invoice|transaction|payment|settlement)\w*\b.{0,65}\breconcil\w*',
 'document_extraction': r'\b(?:pdf|invoice|receipt|document|ocr)\w*\b.{0,60}\b(?:extract\w*|pars\w*|ocr|structured)|\b(?:extract\w*|pars\w*|ocr)\b.{0,60}\b(?:pdf|invoice|receipt|document)\w*',
 'data_validation': r'\b(?:validat\w*|deduplicat\w*|dedup\w*|reconcil\w*)\b.{0,55}\b(?:csv|json|data|record|spreadsheet|schema)\w*|\b(?:csv|json|data|record|spreadsheet|schema)\w*\b.{0,55}\b(?:validat\w*|dedup\w*)',
 'monitoring_changes': r'\b(?:monitor\w*|track\w*|alert\w*)\b.{0,70}\b(?:change|price|availability|uptime|website|status|api|page)\w*|\b(?:price|website|uptime|change|availability)\w*\b.{0,50}\b(?:monitor\w*|track\w*|alert\w*)',
 'website_testing': r'\b(?:website|browser|web page|accessibility|lighthouse)\b.{0,65}\b(?:test\w*|audit\w*|validat\w*|performance)|\b(?:test\w*|audit\w*|validat\w*)\b.{0,65}\b(?:website|browser|accessibility)',
 'file_conversion': r'\b(?:convert\w*|conversion|transform\w*)\b.{0,60}\b(?:pdf|csv|json|file|image|excel|format)\w*|\b(?:pdf|csv|json|file|image|excel)\w*\b.{0,50}\b(?:convert\w*|conversion)',
 'external_data_extraction': r'\b(?:scrap\w*|crawl\w*|extract\w*)\b.{0,65}\b(?:data|web|page|website|product|review|social|search|listing)\w*|\b(?:data|website|review|product|search)\w*\b.{0,55}\b(?:scrap\w*|crawl\w*)',
 'integration_sync': r'\b(?:sync\w*|integrat\w*|webhook)\b.{0,65}\b(?:api|crm|data|record|workflow|system|app)\w*|\b(?:api|crm|workflow|system)\b.{0,55}\b(?:sync\w*|integrat\w*|webhook)',
 'reporting': r'\b(?:automat\w*|generat\w*|schedule\w*)\b.{0,55}\b(?:report\w*|dashboard\w*)|\b(?:report\w*|dashboard\w*)\b.{0,55}\bautomat\w*',
 'api_functionality_testing': r'\b(?:api|mcp|endpoint|tool)\b.{0,50}\b(?:test\w*|verif\w*|validat\w*)|\b(?:test\w*|verif\w*|validat\w*)\b.{0,50}\b(?:api|mcp|endpoint)',
}
TASKS = {k: re.compile(v,re.I|re.S) for k,v in TASKS.items()}
STOP = set('the a an to for of and or in on is it this that with from as be at by my our we i you can tool api actor need looking want please support feature request new'.split())
FIELDS = ['request_id','source','source_url','published_date','updated_date','status','retrieved_utc','query_hits','title','requirement_excerpt','excerpt_sha256','intent_class','budget_claims_json','recurrence_signal','failure_signal','task_cluster','duplicate_group','source_group','review_status','commercial_decision','reason']

def utc(): return datetime.now(timezone.utc)
def sha(b): return hashlib.sha256(b).hexdigest()
def clean(text):
    s = html.unescape(str(text or ''))
    s = re.sub(r'<[^>]{1,400}>',' ',s)
    s = re.sub(r'```[\s\S]*?```',' [code omitted] ',s)
    s = re.sub(r'\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b','[email omitted]',s,flags=re.I)
    s = re.sub(r'https?://[^\s<>]+','[link omitted]',s)
    s = re.sub(r'(?<!\w)@[\w-]+','[handle omitted]',s)
    s = re.sub(r'(?<![\w$€₹£])(?:\+?\d[ .()-]*){9,15}(?!\w)','[number omitted]',s)
    s = re.sub(r'\b(?:gh[pousr]_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]{12,}|AKIA[A-Z0-9]{16})\b','[token omitted]',s)
    s = re.sub(r'(?i)\b(?:api[_ -]?key|token|password|secret)\s*[:=]\s*[^\s,;]+','[credential omitted]',s)
    return re.sub(r'\s+',' ',s).strip()

def tokens(t): return set(re.findall(r'[a-z0-9]{3,}',t.lower())) - STOP

def task(t):
    hits=[k for k,p in TASKS.items() if p.search(t)]
    return hits[0] if len(hits)==1 else ('ambiguous' if hits else 'unclassified')

def money_claims(t):
    vals=[]
    for m in MONEY.finditer(t):
        # Keep amount only if a nearby explicit commercial phrase exists, not merely a currency mention.
        ctx=t[max(0,m.start()-75):min(len(t),m.end()+75)]
        if not (INTENT.search(ctx) or SPENDING.search(ctx)) or NONCOMMERCIAL.search(ctx): continue
        # $ is ambiguous between currencies; don't infer USD.
        cur=(m[1] or m[5] or {'$':'$ (currency unspecified)','€':'EUR','₹':'INR','£':'GBP'}.get(m[2],''))
        amount=(m[3] or m[4]).replace(',','')
        entry={'amount_text':amount,'currency':cur,'context':ctx,'status':'unverified_text_claim'}
        if entry not in vals: vals.append(entry)
        if len(vals)>=4: break
    return vals

def excerpt(t):
    # Store short necessary excerpts only; no user profile or full raw body.
    if len(t)<=600: return t
    matches=[m for p in (INTENT,SPENDING,NEED,RECURRING,FAILURE) if (m:=p.search(t))]
    if not matches: return t[:600]
    sections=[t[:180]]
    for m in matches:
        part=t[max(0,m.start()-65):min(len(t),m.end()+105)]
        if part not in sections: sections.append(part)
    return ' … '.join(sections)[:600]

def classify(title,body):
    t=(title+' '+body).strip()
    need=bool(NEED.search(t)); intent=bool(INTENT.search(t)); spending=bool(SPENDING.search(t))
    amounts=money_claims(t)
    if SELLER.search(t) or NONCOMMERCIAL.search(t): cls='exclude_seller_or_other'; reason='Seller/non-commercial signal; review if misclassified.'
    elif amounts and (need or intent): cls='budget_or_spend_claim'; reason='Explicit commercial amount near intent/spend phrase; unverified.'
    elif intent and need: cls='stated_payment_intent'; reason='Request and possible willingness to pay; not a commitment.'
    elif spending and (need or FAILURE.search(t)): cls='reported_existing_spend'; reason='Self-reported existing spend with need or failure; unverified.'
    elif need and RECURRING.search(t): cls='recurring_requirement'; reason='Request and recurrence language; budget unknown.'
    elif need: cls='feature_or_requirement'; reason='Request language; buyer and budget unknown.'
    else: cls='exclude_no_request'; reason='No clear request signal.'
    return cls,reason,amounts,bool(RECURRING.search(t)),bool(FAILURE.search(t))

def make_record(source, sid, url, published, updated, status, group, title, body, query, retrieved):
    title,body=clean(title)[:350],clean(body)[:24000]
    cls,why,amounts,rec,fail=classify(title,body)
    snippet=excerpt(body)
    label=task(title)
    if label=='unclassified': label=task(title+' '+snippet)
    return dict(request_id=f'{source}:{sid}',source=source,source_url=url,published_date=published or '',updated_date=updated or '',status=status,retrieved_utc=retrieved,query_hits=query,title=title,requirement_excerpt=snippet,excerpt_sha256=sha((title+'\n'+snippet).encode()),intent_class=cls,budget_claims_json=json.dumps(amounts,ensure_ascii=False),recurrence_signal=str(rec).lower(),failure_signal=str(fail).lower(),task_cluster=label,duplicate_group='',source_group=group,review_status='PENDING_HUMAN',commercial_decision='EXCLUDE_HEURISTIC' if cls.startswith('exclude') else 'HOLD_UNVERIFIED',reason=why)

def fetch(session,url,params,headers):
    r=session.get(url,params=params,headers=headers,timeout=(5,20),allow_redirects=False)
    if r.status_code!=200: raise RuntimeError(f'HTTP_{r.status_code}')
    data=r.json()
    if not isinstance(data,dict): raise ValueError('unexpected JSON envelope')
    return data

def collect(limit,days,session=None,now=None,sleep=time.sleep):
    session=session or requests.Session(); now=now or utc(); stamp=now.isoformat(); cutoff=now-timedelta(days=days)
    per=limit//10; out={}; logs=[]
    headers={'User-Agent':'MIO-buyer-pilot/0.3 (bounded public research)','Accept':'application/json'}
    # Anonymous public GitHub search only; no private issue access or user profile collection.
    for src,queries in QUERIES.items():
        for q in queries:
            start=time.monotonic(); log={'source':src,'query':q,'requested':per,'returned':0,'accepted_unique':0,'duplicate_hits':0,'invalid':0,'reported_total':None,'incomplete_results':None,'status':'error'}
            try:
                if src=='github':
                    params={'q':f'{q} is:issue is:open is:public in:title,body updated:>={cutoff.date().isoformat()}','sort':'updated','order':'desc','per_page':per,'page':1}
                    d=fetch(session,GH_URL,params,{**headers,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'})
                    items=d['items']; log['reported_total']=d.get('total_count'); log['incomplete_results']=d.get('incomplete_results')
                else:
                    params={'query':q,'tags':'ask_hn','numericFilters':f'created_at_i>={int(cutoff.timestamp())}','hitsPerPage':per,'page':0}
                    d=fetch(session,HN_URL,params,headers); items=d['hits']; log['reported_total']=d.get('nbHits'); log['incomplete_results']=d.get('exhaustiveNbHits') is False
                if not isinstance(items,list): raise ValueError('items not list')
                log['returned']=len(items)
                for x in items[:per]:
                    try:
                        if src=='github':
                            url=x['html_url']; m=re.fullmatch(r'https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/(\d+)',url)
                            if not m or x.get('pull_request') or x.get('state')!='open': raise ValueError('not open public issue')
                            sid=str(x['id']); group=m[1].lower(); pub=x['created_at']; upd=x['updated_at']; status='open_at_search'; title=x['title']; body=x.get('body') or ''
                            if datetime.fromisoformat(upd.replace('Z','+00:00')) < cutoff.replace(hour=0,minute=0,second=0,microsecond=0): raise ValueError('stale')
                        else:
                            sid=str(x['objectID']); assert sid.isdigit(); url=f'https://news.ycombinator.com/item?id={sid}'; group='HN_thread:'+sid; pub=x['created_at']; upd=''; status='unknown_discussion'; title=x.get('title') or ''; body=x.get('story_text') or ''
                            if datetime.fromisoformat(pub.replace('Z','+00:00')) < cutoff: raise ValueError('stale')
                        key=f'{src}:{sid}'
                        if key in out:
                            out[key]['query_hits']+=' | '+q; log['duplicate_hits']+=1; continue
                        out[key]=make_record(src,sid,url,pub,upd,status,group,title,body,q,stamp); log['accepted_unique']+=1
                    except (KeyError,TypeError,ValueError,AssertionError): log['invalid']+=1
                log['status']='partial' if log['incomplete_results'] or log['invalid'] or len(items)>per else 'ok'
            except (requests.RequestException,RuntimeError,ValueError,KeyError,TypeError) as e:
                log['error']=str(e) if isinstance(e,RuntimeError) and str(e).startswith('HTTP_') else type(e).__name__
            log['duration_ms']=round((time.monotonic()-start)*1000); logs.append(log)
            sleep(2)
    return list(out.values()),logs

def import_manual(path,remaining,days,now):
    rows=[]; errors=[]
    if not path.exists(): return rows,errors
    with path.open(encoding='utf-8-sig',newline='') as f:
        for i,r in enumerate(csv.DictReader(f),2):
            if len(rows)>=remaining: errors.append('manual rows exceed remaining cap'); break
            try:
                url=r['source_url'].strip(); p=urlsplit(url)
                if p.scheme!='https' or not p.hostname or p.username or p.password or p.fragment or len(url)>500: raise ValueError('invalid URL')
                # Manual import never fetches URLs; remove tracking query strings except HN item ID.
                if p.query and not (p.hostname=='news.ycombinator.com' and re.fullmatch(r'id=\d+',p.query)): raise ValueError('remove tracking/private query parameters')
                pub=datetime.fromisoformat(r['published_date'].replace('Z','+00:00')); pub=pub.replace(tzinfo=timezone.utc) if not pub.tzinfo else pub
                if pub < now-timedelta(days=days) or pub>now: raise ValueError('date outside lookback')
                if not r['title'] or not r['requirement_excerpt']: raise ValueError('missing evidence')
                # Imported status never becomes verified merely because the CSV says so.
                sid=sha(url.encode())[:20]; rows.append(make_record('manual',sid,url,r['published_date'],r.get('updated_date',''),'manual_unverified:'+clean(r.get('status',''))[:40],p.hostname,r['title'],r['requirement_excerpt'],'manual_import',now.isoformat()))
            except (KeyError,ValueError,TypeError,AttributeError) as e: errors.append(f'row {i}: invalid fields/date/URL')
    return rows,errors

def dedup(rows):
    seen_url={}; seen_text={}; groups=[]
    for r in rows:
        norm=' '.join(sorted(tokens(r['title']+' '+r['requirement_excerpt'])))
        key=sha(norm.encode()); prev=seen_url.get(r['source_url']) or (seen_text.get(key) if len(norm)>30 else None)
        if not prev:
            # Conservative probable cross-post flag: high title AND excerpt overlap.
            a=tokens(r['title']); b=tokens(r['requirement_excerpt'])
            for old,oa,ob in groups:
                if len(a)>=4 and len(b)>=8 and len(a&oa)/max(1,len(a|oa))>=.9 and len(b&ob)/max(1,len(b|ob))>=.9:
                    prev=old; break
        if prev:
            r['duplicate_group']=prev['request_id']; r['commercial_decision']='EXCLUDE_PROBABLE_DUPLICATE'; r['reason']='Exact URL/text or near-identical title and excerpt; manual cross-post check required.'
        else:
            seen_url[r['source_url']]=r; seen_text[key]=r; groups.append((r,tokens(r['title']),tokens(r['requirement_excerpt'])))
    return rows

def load_supply(path,provenance):
    meta=json.loads(provenance.read_text()); actual=sha(path.read_bytes())
    if actual!=meta['snapshot_sha256']: raise ValueError('supply snapshot checksum mismatch')
    with path.open(encoding='utf-8',newline='') as f: rows=list(csv.DictReader(f))
    if len(rows)!=meta['rows'] or len({r['actor_id'] for r in rows})!=len(rows): raise ValueError('supply row count/ID mismatch')
    return rows,meta

def supply_matches(request,supply):
    a=tokens(request['title']+' '+request['requirement_excerpt']); cluster=request['task_cluster']; hits=[]
    for s in supply:
        st=s['title']+' '+s['url'].split('/')[-1].replace('-',' '); b=tokens(st); overlap=len(a&b)
        same=cluster in TASKS and bool(TASKS[cluster].search(st))
        if overlap<2 and not same: continue
        score=overlap/max(1,len(b)) + (1 if same else 0)
        hits.append((score,s))
    hits.sort(key=lambda x:(-x[0],x[1]['actor_id']))
    return hits

def csv_write(path,rows,fields):
    # Spreadsheet formula injection protection for untrusted strings.
    def safe(v):
        if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')): return "'"+v
        return v
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows({k:safe(v) for k,v in row.items()} for row in rows)

def analyze(rows,supply,meta,logs,manual_errors,out,limit,days,now):
    out.mkdir(parents=True,exist_ok=True); dedup(rows)
    kept=[r for r in rows if r['commercial_decision']=='HOLD_UNVERIFIED']; rejected=[r for r in rows if r not in kept]
    groups=defaultdict(list); gap=[]
    for r in kept:
        groups[r['task_cluster']].append(r)
        hits=supply_matches(r,supply)
        if not hits: gap.append({'request_id':r['request_id'],'task_cluster':r['task_cluster'],'source_url':r['source_url'],'candidate_count':0,'match_status':'NO_LEXICAL_MATCH_NOT_PROOF_OF_GAP','actor_url':'','reason':'Snapshot incomplete; search external competitors manually.'})
        for score,s in hits[:5]: gap.append({'request_id':r['request_id'],'task_cluster':r['task_cluster'],'source_url':r['source_url'],'candidate_count':len(hits),'match_status':'UNVERIFIED_TITLE_CANDIDATE','actor_url':s['url'],'actor_title':s['title'],'users_30d':s['users_30d'],'rating':s['rating'],'pricing_model':s['pricing_model'],'price_usd':s['price_usd'],'price_unit':s['price_unit'],'pricing_events_json':s['pricing_events_json'],'match_score':round(score,3),'reason':'Title/slug heuristic; functional and price equivalence not verified.'})
    clusters=[]
    for k,g in groups.items():
        clusters.append({'task_cluster':k,'request_candidates':len(g),'source_groups':len({r['source_group'] for r in g}),'source_types':len({r['source'] for r in g}),'budget_or_spend_claims':sum(r['intent_class']=='budget_or_spend_claim' for r in g),'payment_intent_or_reported_spend':sum(r['intent_class'] in ('stated_payment_intent','reported_existing_spend') for r in g),'recurrence_signals':sum(r['recurrence_signal']=='true' for r in g),'failure_signals':sum(r['failure_signal']=='true' for r in g),'verified_payments':0,'decision':'HOLD_UNVERIFIED','request_ids':' | '.join(r['request_id'] for r in g)})
    clusters.sort(key=lambda r:(r['task_cluster'] in ('unclassified','ambiguous'),-r['budget_or_spend_claims'],-r['request_candidates'],r['task_cluster']))
    csv_write(out/'buyer_requirements.csv',kept,FIELDS); csv_write(out/'rejected_opportunities.csv',rejected,FIELDS)
    csv_write(out/'buyer_demand_clusters.csv',clusters,['task_cluster','request_candidates','source_groups','source_types','budget_or_spend_claims','payment_intent_or_reported_spend','recurrence_signals','failure_signals','verified_payments','decision','request_ids'])
    csv_write(out/'demand_supply_gap.csv',gap,['request_id','task_cluster','source_url','candidate_count','match_status','actor_url','actor_title','users_30d','rating','pricing_model','price_usd','price_unit','pricing_events_json','match_score','reason'])
    # Deterministic stratified sample includes rejected candidates to catch false negatives.
    buckets=defaultdict(list)
    for r in rows: buckets[r['intent_class']].append(r)
    sample=[]
    for v in buckets.values(): v.sort(key=lambda x:sha(x['request_id'].encode()))
    while len(sample)<min(30,len(rows)):
        for k in sorted(buckets):
            if buckets[k] and len(sample)<30: sample.append(buckets[k].pop(0))
    csv_write(out/'buyer_audit_sample.csv',sample,FIELDS+['human_is_buyer','human_budget_matches','human_recurrence_matches','human_still_open','human_duplicate','human_notes'])
    structural={'within_cap':len(rows)<=limit,'unique_request_ids':len({r['request_id'] for r in rows})==len(rows),'all_source_links':all(r['source_url'].startswith('https://') for r in rows),'excerpt_hashes':all(r['excerpt_sha256']==sha((r['title']+'\n'+r['requirement_excerpt']).encode()) for r in rows),'all_hold_or_excluded':all(r['commercial_decision'] in ('HOLD_UNVERIFIED','EXCLUDE_HEURISTIC','EXCLUDE_PROBABLE_DUPLICATE') for r in rows),'supply_checksum_verified':True}
    failed=sum(x['status']!='ok' for x in logs); status='NO_DATA' if not rows else ('PARTIAL' if failed or manual_errors else 'BOUNDED_SAMPLE_COMPLETE')
    manifest={'generated_utc':now.isoformat(),'github_run_id':os.getenv('GITHUB_RUN_ID','local'),'github_sha':os.getenv('GITHUB_SHA','unknown'),'limit':limit,'lookback_days':days,'status':status,'candidates':len(rows),'retained_unverified':len(kept),'excluded':len(rejected),'intent_counts':dict(Counter(r['intent_class'] for r in rows)),'queries':logs,'manual_import_errors':manual_errors,'supply_provenance':meta,'automated_structural_checks':structural,'human_verification':'NOT_PERFORMED','verified_payments':0,'approved_opportunities':0,'limits':['Search queries biased toward software/developer demand. No market-wide coverage.','No verified funding, buyer identity or purchase commitment.','Source groups are not distinct buyers.','Only short redacted evidence excerpts stored; re-open source to verify.','Title matching cannot establish competition or a market gap.']}
    (out/'buyer_run_manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    lines=['# Buyer demand pilot — evidence, not revenue','',f'- Run status: **{status}**',f'- Collected unique source records: {len(rows)} / cap {limit}',f'- Retained unverified request candidates: {len(kept)}',f'- Excluded: {len(rejected)}',f'- Queries with errors/partial results: {failed}/{len(logs)}',f'- Supply snapshot: {meta["rows"]} historical usage-filtered Actors (not full market)', '- Independently verified payments: 0 (not checked)', '- Approved opportunities: 0 (human validation required)','', '## Demand clusters (heuristic)', '', '| Task | Requests | Budget/spend claims | Recurrence signals | Decision |','|---|---:|---:|---:|---|']
    for c in clusters: lines.append(f'| {c["task_cluster"]} | {c["request_candidates"]} | {c["budget_or_spend_claims"]} | {c["recurrence_signals"]} | Hold |')
    lines+=['','## Review first','']
    priority={'budget_or_spend_claim':0,'stated_payment_intent':1,'reported_existing_spend':2,'recurring_requirement':3,'feature_or_requirement':4}
    for r in sorted(kept,key=lambda x:(priority.get(x['intent_class'],9),x['recurrence_signal']!='true',x['request_id']))[:20]:
        lines.append(f'- {r["intent_class"]} / {r["task_cluster"]} — {r["source_url"]}')
    lines+=['','## Reverse-logic gates','- Confirm requestor is a buyer; request is still open; budget is explicit and belongs to this work.','- Confirm recurrence and equivalent requirements across unrelated buyers.','- Compare functional alternatives including free code and native ChatGPT/Claude/Gemini tools.','- Confirm lawful external data access, costs, retention and distribution.','- Obtain an actual paid commitment before product development.','', '## Audit and limitations','- Structural checks do not validate claims. Complete buyer_audit_sample.csv by opening original sources.','- No independent human verification or actual paid commitment was performed.','- No estimated market size or revenue. Absence of lexical matches is not evidence of a market gap.','- Review buyer_run_manifest.json for query failures, missing coverage and snapshot provenance.','- This is a bounded search sample, not a census. No new Apify scan or live DB change was performed.']
    (out/'commercial_opportunities.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return manifest

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--limit',type=int,choices=(100,500),default=100); p.add_argument('--days',type=int,choices=(30,90),default=90); p.add_argument('--out',type=Path,default=Path('buyer_reports')); p.add_argument('--inputs',type=Path,default=ROOT/'buyer_inputs'); a=p.parse_args(argv)
    now=utc(); a.out.mkdir(parents=True,exist_ok=True)
    try: supply,meta=load_supply(a.inputs/'supply_snapshot.csv',a.inputs/'supply_provenance.json')
    except (OSError,ValueError,KeyError) as e:
        (a.out/'fatal_error.txt').write_text('Supply snapshot verification failed: '+type(e).__name__+'\n'); return 2
    rows,logs=collect(a.limit,a.days,now=now); manual,errs=import_manual(a.inputs/'manual_requests.csv',a.limit-len(rows),a.days,now)
    # avoid duplicate IDs from repeat manual inputs, while keeping a count in audit.
    ids={r['request_id'] for r in rows}
    for r in manual:
        if r['request_id'] in ids: errs.append('duplicate manual URL skipped'); continue
        rows.append(r); ids.add(r['request_id'])
    m=analyze(rows,supply,meta,logs,errs,a.out,a.limit,a.days,now)
    print(f"Buyer pilot: {m['status']}; {m['candidates']} source records; {m['retained_unverified']} retained; 0 commercial approvals.")
    return 0 if m['status']=='BOUNDED_SAMPLE_COMPLETE' and all(m['automated_structural_checks'].values()) else 3

if __name__=='__main__': raise SystemExit(main())
