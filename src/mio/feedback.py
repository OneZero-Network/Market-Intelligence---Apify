"""Import independently reviewed public complaint or feature request evidence."""
import csv
from urllib.parse import urlparse
from .util import parse_ts, sha256, canon

FIELDS = ('actor_id','source_url','observed_at','kind','excerpt','verified_by')


def import_csv(conn, path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    with conn:
        for row in rows:
            if not all((row.get(k) or '').strip() for k in FIELDS):
                raise ValueError('all public evidence columns are required')
            if not conn.execute('SELECT 1 FROM actors WHERE actor_id=?',(row['actor_id'],)).fetchone():
                raise ValueError('unknown Actor ID')
            url = urlparse(row['source_url'])
            if url.scheme != 'https' or not url.hostname or url.username or url.password:
                raise ValueError('valid public HTTPS source required')
            ts = parse_ts(row['observed_at'])
            if ts is None or ts.tzinfo is None or row['kind'] not in ('complaint','feature_request','maintenance_notice','positive_feedback'):
                raise ValueError('invalid evidence timestamp or kind')
            if len(row['excerpt']) > 500:
                raise ValueError('provide a short paraphrase, not a full review')
            values = [row[k].strip() for k in FIELDS]
            conn.execute('INSERT OR IGNORE INTO feedback_evidence VALUES(?,?,?,?,?,?,?)',(sha256(canon(values)),*values))
    return len(rows)
