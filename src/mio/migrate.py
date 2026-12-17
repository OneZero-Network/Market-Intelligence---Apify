"""Offline, additive normalization recovery. Retain v1 rows and mapping to v2.

The raw payload is moved (not copied) to the v2 row, so it is stored only once."""
import json
import zlib
from .normalize import normalize_store_item, validate_store_item, content_hash, NORMALIZER_VERSION
from .util import sha256, utcnow
from .db import size_mb


def reprocess(conn, cfg):
    stats = {"migrated": 0, "missing_raw": 0, "invalid_raw": 0, "already_migrated": 0}
    # Batch by primary key; safe to restart after each committed batch.
    last = 0
    while True:
        rows = conn.execute("SELECT * FROM actor_snapshots WHERE normalizer_version=1 AND snapshot_id>? ORDER BY snapshot_id LIMIT 250", (last,)).fetchall()
        if not rows:
            break
        if size_mb(conn) >= cfg['limits']['max_db_mb']:
            raise RuntimeError(f"database budget reached ({size_mb(conn):.0f} MB, limit {cfg['limits']['max_db_mb']} MB, {stats['migrated']} rows migrated); "
                               'migration incomplete, do not discard original baseline')
        for r in rows:
            last = r['snapshot_id']
            if conn.execute('SELECT 1 FROM snapshot_migrations WHERE old_id=?', (last,)).fetchone():
                stats['already_migrated'] += 1
                continue
            if r['raw_zlib'] is None:
                stats['missing_raw'] += 1
                continue
            try:
                raw = zlib.decompress(r['raw_zlib']).decode()
                item = json.loads(raw)
                if sha256(raw) != r['raw_sha256'] or validate_store_item(item) or item['id'] != r['actor_id']:
                    raise ValueError('bad original evidence')
                norm = normalize_store_item(item)
            except (ValueError, TypeError, zlib.error, UnicodeError):
                stats['invalid_raw'] += 1
                continue
            h = content_hash(norm, r['raw_sha256'])
            conn.execute(f"INSERT OR IGNORE INTO actor_snapshots(actor_id,run_id,collected_at,source_url,content_hash,raw_zlib,raw_sha256,normalizer_version,{','.join(norm)}) VALUES(?,?,?,?,?,?,?,?,{','.join('?' * len(norm))})",
                         (r['actor_id'],r['run_id'],r['collected_at'],r['source_url'],h,r['raw_zlib'],r['raw_sha256'],NORMALIZER_VERSION,*norm.values()))
            new = conn.execute('SELECT snapshot_id FROM actor_snapshots WHERE actor_id=? AND content_hash=?', (r['actor_id'],h)).fetchone()[0]
            conn.execute('INSERT INTO snapshot_migrations VALUES(?,?,?)', (last,new,utcnow()))
            # Release the v1 copy only once the v2 row is confirmed to hold identical bytes.
            conn.execute('UPDATE actor_snapshots SET raw_zlib=NULL WHERE snapshot_id=? AND EXISTS('
                         'SELECT 1 FROM actor_snapshots n WHERE n.snapshot_id=? AND n.raw_zlib=actor_snapshots.raw_zlib)', (last,new))
            conn.execute('UPDATE actor_seen SET snapshot_id=? WHERE snapshot_id=?', (new,last))
            stats['migrated'] += 1
        conn.commit()
    conn.execute('VACUUM')  # reclaim the space left by the moved payloads
    return stats
