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
PREV_SHA = PREV + ".sha256"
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
    r = _gh("release", "view", TAG, check=False)
    if r.returncode == 0:
        return True
    if '404' in r.stderr or 'not found' in r.stderr.lower():
        return False
    raise StorageError('Cannot establish release status; refusing to initialise or overwrite storage')


def restore(db: Path, allow_empty=False, previous=False) -> str:
    """Download + verify. Returns 'restored' or 'empty'. Without allow_empty a missing store is a hard error,
    so a broken restore can never silently start a fresh history."""
    db.parent.mkdir(parents=True, exist_ok=True)
    if not release_exists():
        if allow_empty and not previous:
            return "empty"
        raise StorageError("no data-store release found; run marketplace_baseline first")
    if db.exists():
        raise StorageError('restore refuses to overwrite an existing local database; use a clean directory')
    if any(Path(str(db)+ext).exists() for ext in ('-wal','-shm')):
        raise StorageError('restore refuses leftover SQLite WAL/SHM files; use a clean directory')
    asset, sha = (PREV,PREV_SHA) if previous else (ASSET,SHA)
    with tempfile.TemporaryDirectory() as t:
        _gh("release", "download", TAG, "--pattern", asset, "--pattern", sha, "--dir", t, "--clobber")
        gz, shaf = Path(t) / asset, Path(t) / sha
        if not gz.exists() or not shaf.exists():
            raise StorageError("release is missing data asset or checksum")
        want = shaf.read_text().split()[0]
        if _sha(gz) != want:
            raise StorageError("checksum mismatch on downloaded database")
        tempdb = db.with_suffix('.restore.tmp')
        try:
            with gzip.open(gz, "rb") as fi, open(tempdb, "wb") as fo:
                shutil.copyfileobj(fi, fo)
            _integrity(tempdb)
            tempdb.replace(db)
            shutil.copy(gz, db.parent / "restored.sqlite.gz")
        finally:
            tempdb.unlink(missing_ok=True)
    return "restored"


def persist(db: Path, snapshot_month: str | None = None) -> dict:
    if not db.is_file():
        raise StorageError("database missing; refusing to publish an empty store")
    c = sqlite3.connect(str(db))
    checkpoint = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    if checkpoint[0]:
        c.close()
        raise StorageError("WAL checkpoint busy")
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
            previous_digest = _sha(prev)
            (Path(t)/PREV_SHA).write_text(f"{previous_digest}  {PREV}\n")
            _gh("release", "upload", TAG, str(Path(t) / PREV), str(Path(t)/PREV_SHA), "--clobber")
            _verify_assets(PREV,PREV_SHA,previous_digest)  # verify recoverable previous before replacing current
        # Stage a separate candidate before changing the canonical pair. A failed promotion
        # leaves the verified previous pair; never auto-fallback to stale data.
        staged = 'mio.staged.sqlite.gz'
        shutil.copy(gz,Path(t)/staged)
        (Path(t)/(staged+'.sha256')).write_text(f"{digest}  {staged}\n")
        _gh('release','upload',TAG,str(Path(t)/staged),str(Path(t)/(staged+'.sha256')),'--clobber')
        _verify_assets(staged,staged+'.sha256',digest)
        _gh("release", "upload", TAG, str(gz), str(Path(t) / SHA), "--clobber")
        if snapshot_month:
            tag = f"snapshot-{snapshot_month}"
            if _gh("release", "view", tag, check=False).returncode != 0:
                _gh("release", "create", tag, "--title", f"Monthly snapshot {snapshot_month}", "--notes", "Immutable monthly archive.")
                _gh("release", "upload", tag, str(gz), str(Path(t)/SHA))  # do not overwrite existing month
        _verify_assets(ASSET,SHA,digest)
        shutil.copy(gz, db.parent/'restored.sqlite.gz')
    return {"sha256": digest, "compressed_mb": round(mb, 2)}


def _verify_assets(asset, sha, expected):
    with tempfile.TemporaryDirectory() as t:
        _gh('release','download',TAG,'--pattern',asset,'--pattern',sha,'--dir',t,'--clobber')
        a,b=Path(t)/asset,Path(t)/sha
        if not a.exists() or not b.exists() or _sha(a)!=expected or b.read_text().split()[0]!=expected:
            raise StorageError('post-upload verification failed: '+asset)
