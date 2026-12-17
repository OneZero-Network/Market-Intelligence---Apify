"""Cross-endpoint recheck of real stored IDs; does not pretend to be human verification."""
import csv
import random
import time
from . import analyze, collect, reports
from .config import ROOT
from .util import utcnow
from .http import BudgetExceeded
from .normalize import detail_metrics


def recheck(conn, cfg, http, deadline, n=50):
    base = analyze.latest_complete_run(conn)
    if not base:
        raise ValueError('no complete baseline')
    rows = analyze.effective(conn,base)
    ids = random.Random(base).sample(sorted(rows),min(n,len(rows)))
    path = ROOT/'audit'/'live_api_recheck.csv';path.parent.mkdir(exist_ok=True,parents=True)
    fields = ('rating','review_count','users_30d','pricing_model','price_usd','runs_30d_total','created_at','modified_at')
    count = 0
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['baseline_run','actor_id','source_url','checked_at','field','stored','live','comparison'])
        for aid in ids:
            if time.monotonic()>deadline: break
            try: code,data,err=http.get(f'/acts/{aid}')
            except BudgetExceeded: break
            now=utcnow();url=f'{http.base}/acts/{aid}'
            d=data.get('data') if isinstance(data,dict) else None
            if err or not isinstance(d,dict) or d.get('id')!=aid or d.get('isPublic') is False:
                w.writerow([base,aid,url,now,'','','',f'UNAVAILABLE HTTP {code}']);continue
            fresh=detail_metrics(d,now);count+=1
            for k in fields:
                a,b=rows[aid].get(k),fresh.get(k)
                status='UNKNOWN' if a is None or b is None else 'MATCH' if a==b else 'DIFFERENT (may have changed since baseline)'
                w.writerow([base,aid,url,now,k,a,b,status])
    (path.parent/'live_api_recheck.md').write_text(f'# Cross-endpoint sample check\n\nBaseline `{base}`. Checked {count}/{len(ids)} IDs from a deterministic sample; {n} requested.\n\nThis is an API-to-API recheck, not independent human certification. Differences may reflect real changes in metrics. See live_api_recheck.csv.\n')
    return count,len(ids)
