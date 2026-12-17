import sqlite3
from .config import db_path

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS runs(
  run_id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,   -- running|partial|complete|failed
  started_at TEXT NOT NULL, finished_at TEXT, git_sha TEXT, config_hash TEXT,
  api_total_reported INTEGER, actors_discovered INTEGER DEFAULT 0, actors_scanned INTEGER DEFAULT 0,
  items_invalid INTEGER DEFAULT 0, requests_made INTEGER DEFAULT 0, bytes_received INTEGER DEFAULT 0,
  errors_count INTEGER DEFAULT 0, checkpoint TEXT, resumed_from TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS run_errors(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, ts TEXT NOT NULL,
  stage TEXT, url TEXT, http_status INTEGER, message TEXT);
CREATE TABLE IF NOT EXISTS actors(
  actor_id TEXT PRIMARY KEY, first_seen_run TEXT NOT NULL, first_seen_at TEXT NOT NULL,
  last_seen_run TEXT NOT NULL, last_seen_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',          -- active|missing
  missing_since_run TEXT, missing_check TEXT);    -- missing_check: result of direct actor-get probe
CREATE TABLE IF NOT EXISTS actor_snapshots(      -- store-listing level; one row per CHANGE (content hash)
  snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT NOT NULL, run_id TEXT NOT NULL,
  collected_at TEXT NOT NULL, source_url TEXT NOT NULL, content_hash TEXT NOT NULL,
  name TEXT, username TEXT, title TEXT, description TEXT, actor_url TEXT,
  categories_json TEXT, tags_json TEXT,
  created_at TEXT, modified_at TEXT,
  total_users INTEGER, users_7d INTEGER, users_30d INTEGER, users_90d INTEGER,
  total_runs INTEGER, total_builds INTEGER, last_run_started_at TEXT,
  runs_30d_total INTEGER, runs_30d_succeeded INTEGER, runs_30d_failed INTEGER,
  runs_30d_timed_out INTEGER, runs_30d_aborted INTEGER,
  rating REAL, review_count INTEGER, bookmark_count INTEGER,
  pricing_model TEXT, price_usd REAL, price_unit TEXT, pricing_json TEXT,
  mcp_status TEXT,                                 -- 'category' | 'mentioned' | NULL(unknown)
  raw_zlib BLOB, raw_sha256 TEXT,
  UNIQUE(actor_id, content_hash));
CREATE INDEX IF NOT EXISTS ix_snap_actor ON actor_snapshots(actor_id, snapshot_id);
CREATE TABLE IF NOT EXISTS actor_seen(            -- presence per run -> effective snapshot
  run_id TEXT NOT NULL, actor_id TEXT NOT NULL, snapshot_id INTEGER NOT NULL,
  PRIMARY KEY(run_id, actor_id));
CREATE TABLE IF NOT EXISTS actor_details(         -- actor-get level; one row per CHANGE
  detail_id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT NOT NULL, run_id TEXT NOT NULL,
  collected_at TEXT NOT NULL, source_url TEXT NOT NULL, content_hash TEXT NOT NULL,
  created_at TEXT, modified_at TEXT, is_public INTEGER, is_deprecated INTEGER,
  version_count INTEGER, latest_version TEXT, default_memory_mbytes INTEGER, default_timeout_secs INTEGER,
  input_schema_hash TEXT, input_properties_json TEXT, input_fields_count INTEGER,
  mcp_mentioned INTEGER, raw_zlib BLOB, raw_sha256 TEXT,
  UNIQUE(actor_id, content_hash));
CREATE TABLE IF NOT EXISTS reviews(               -- NOT populated in v1: no confirmed public review API
  review_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, review_date TEXT, rating REAL, text TEXT,
  source_url TEXT NOT NULL, collected_at TEXT NOT NULL, run_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS opportunity_scores(
  run_id TEXT NOT NULL, actor_id TEXT NOT NULL, computed_at TEXT NOT NULL, config_hash TEXT NOT NULL,
  composite REAL, known_weight_fraction REAL, decision TEXT, dims_json TEXT, reasons_json TEXT,
  PRIMARY KEY(run_id, actor_id));
"""


def connect(path=None):
    conn = sqlite3.connect(str(path or db_path()))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    # Additive migration; existing snapshots are not overwritten.
    def add(table, column, definition):
        if column not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    add("actor_seen", "observed_at", "TEXT")
    add("actor_snapshots", "normalizer_version", "INTEGER NOT NULL DEFAULT 1")
    add("runs", "data_origin", "TEXT NOT NULL DEFAULT 'legacy_unverified'")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS snapshot_migrations(old_id INTEGER PRIMARY KEY, new_id INTEGER NOT NULL, migrated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS detail_observations(run_id TEXT NOT NULL, actor_id TEXT NOT NULL, detail_id INTEGER NOT NULL,
      observed_at TEXT NOT NULL, metrics_json TEXT NOT NULL, PRIMARY KEY(run_id,actor_id));
    CREATE INDEX IF NOT EXISTS ix_detail_obs ON detail_observations(actor_id,observed_at);
    CREATE INDEX IF NOT EXISTS ix_seen_actor ON actor_seen(actor_id,observed_at);
    CREATE TABLE IF NOT EXISTS feedback_evidence(id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, source_url TEXT NOT NULL,
       observed_at TEXT NOT NULL, kind TEXT NOT NULL, excerpt TEXT NOT NULL, verified_by TEXT NOT NULL);
    """)
    conn.execute("INSERT OR REPLACE INTO schema_meta VALUES('schema_version',?)", (str(SCHEMA_VERSION),))
    conn.commit()
    return conn


def log_error(conn, run_id, stage, url, status, message):
    from .util import utcnow
    conn.execute("INSERT INTO run_errors(run_id,ts,stage,url,http_status,message) VALUES(?,?,?,?,?,?)",
                 (run_id, utcnow(), stage, url, status, str(message)[:500]))
    conn.execute("UPDATE runs SET errors_count=errors_count+1 WHERE run_id=?", (run_id,))
    conn.commit()


def size_mb(conn):
    # SQLite allocated pages (including pages represented in the WAL).
    return conn.execute("PRAGMA page_count").fetchone()[0] * conn.execute("PRAGMA page_size").fetchone()[0] / 1e6
