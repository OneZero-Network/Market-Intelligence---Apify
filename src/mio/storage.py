"""Durable storage between ephemeral runners: SQLite (gzip) held as a GitHub Release asset.
Not Git history, not expiring Actions artifacts. Uses the `gh` CLI (GH_TOKEN / GH_REPO from the workflow)."""
import datetime as dt
import gzip
import hashlib
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

TAG = "data-store"
ASSET = "mio.sqlite.gz"
SHA = "mio.sqlite.gz.sha256"
PREV = "mio.prev.sqlite.gz"
HARD_LIMIT_MB = 1900  # GitHub release assets max 2 GiB each


class StorageError(Exception):
    pass


def _gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise StorageError(f"gh {' '.join(args[:3])} failed: {r.stderr.strip()[:300]}")
    return r


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _integrity(db: Path):
    c = sqlite3.connect(str(db))
    try:
        r = c.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        c.close()
    if r != "ok":
        raise StorageError(f"integrity_check failed: {r}")


def release_exists() -> bool:
    return _gh("release", "view", TAG, check=False).returncode == 0


def restore(db: Path, allow_empty=False) -> str:
    """Download + verify. Returns 'restored' or 'empty'. Without allow_empty a missing store is a hard error,
    so a broken restore can never silently start a fresh history."""
    db.parent.mkdir(parents=True, exist_ok=True)
    if not release_exists():
        if allow_empty:
            return "empty"
        raise StorageError("no data-store release found; run marketplace_baseline first")
    with tempfile.TemporaryDirectory() as t:
        _gh("release", "download", TAG, "--pattern", ASSET, "--pattern", SHA, "--dir", t, "--clobber")
        gz, shaf = Path(t) / ASSET, Path(t) / SHA
        if not gz.exists() or not shaf.exists():
            raise StorageError("release is missing data asset or checksum")
        want = shaf.read_text().split()[0]
        if _sha(gz) != want:
            raise StorageError("checksum mismatch on downloaded database")
        shutil.copy(gz, db.parent / "restored.sqlite.gz")
        with gzip.open(gz, "rb") as fi, open(db, "wb") as fo:
            shutil.copyfileobj(fi, fo)
    _integrity(db)
    return "restored"


def persist(db: Path, snapshot_month: str | None = None) -> dict:
    c = sqlite3.connect(str(db))
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.close()
    _integrity(db)
    with tempfile.TemporaryDirectory() as t:
        gz = Path(t) / ASSET
        with open(db, "rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
            shutil.copyfileobj(fi, fo)
        mb = gz.stat().st_size / 1e6
        if mb > HARD_LIMIT_MB:
            raise StorageError(f"compressed DB {mb:.0f}MB exceeds release asset limit")
        digest = _sha(gz)
        (Path(t) / SHA).write_text(f"{digest}  {ASSET}\n")
        if not release_exists():
            _gh("release", "create", TAG, "--title", "Durable data store (do not delete)",
                "--notes", "Automated SQLite store. Managed by workflows.", "--prerelease")
        prev = db.parent / "restored.sqlite.gz"
        if prev.exists():  # keep one generation back
            shutil.copy(prev, Path(t) / PREV)
            _gh("release", "upload", TAG, str(Path(t) / PREV), "--clobber")
        _gh("release", "upload", TAG, str(gz), str(Path(t) / SHA), "--clobber")
        if snapshot_month:
            tag = f"snapshot-{snapshot_month}"
            if _gh("release", "view", tag, check=False).returncode != 0:
                _gh("release", "create", tag, "--title", f"Monthly snapshot {snapshot_month}", "--notes", "Immutable monthly archive.")
            _gh("release", "upload", tag, str(gz), "--clobber")
        # round-trip verification: re-download and compare checksum
        with tempfile.TemporaryDirectory() as t2:
            _gh("release", "download", TAG, "--pattern", ASSET, "--dir", t2, "--clobber")
            if _sha(Path(t2) / ASSET) != digest:
                raise StorageError("post-upload verification failed")
    return {"sha256": digest, "compressed_mb": round(mb, 2)}
