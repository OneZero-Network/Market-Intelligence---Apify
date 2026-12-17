import os
import shutil
import sqlite3
import stat
from pathlib import Path
import pytest
from mio import storage, db as dbm
from conftest import make_item
from test_pipeline import scan


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    shim = bindir / "gh"
    shim.write_text(f"#!/bin/sh\nexec python3 {Path(__file__).parent / 'fake_gh.py'} \"$@\"\n")
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_DIR", str(tmp_path / "releases"))
    (tmp_path / "releases").mkdir()


def test_persist_restore_roundtrip(env, fake_gh, tmp_path):
    conn, rid, *_ = scan(env, [make_item(i) for i in range(15)])
    db = Path(os.environ["MIO_DATA_DIR"]) / "mio.sqlite"
    info = storage.persist(db, snapshot_month="2026-12")
    conn.close()
    db.unlink()
    for ext in ("-wal", "-shm"):
        Path(str(db) + ext).unlink(missing_ok=True)
    assert storage.restore(db) == "restored"
    c = sqlite3.connect(str(db))
    assert c.execute("SELECT COUNT(*) FROM actor_snapshots").fetchone()[0] == 15
    # second persist keeps previous generation
    storage.persist(db)
    assert (tmp_path / "releases" / "data-store" / "mio.prev.sqlite.gz").exists()
    assert (tmp_path / "releases" / "snapshot-2026-12" / "mio.sqlite.gz").exists()


def test_restore_missing_is_hard_error_unless_allowed(env, fake_gh, tmp_path):
    db = tmp_path / "x" / "mio.sqlite"
    with pytest.raises(storage.StorageError):
        storage.restore(db)
    assert storage.restore(db, allow_empty=True) == "empty"


def test_restore_detects_corruption(env, fake_gh, tmp_path):
    scan(env, [make_item(1)])
    db = Path(os.environ["MIO_DATA_DIR"]) / "mio.sqlite"
    storage.persist(db)
    asset = tmp_path / "releases" / "data-store" / "mio.sqlite.gz"
    asset.write_bytes(asset.read_bytes()[:-20] + b"corruptcorruptcorrupt")
    with pytest.raises(storage.StorageError):
        storage.restore(tmp_path / "y" / "mio.sqlite")


def test_previous_generation_checksum_and_explicit_recovery(env,fake_gh,tmp_path):
    conn,rid,*_=scan(env,[make_item(1)])
    path=Path(os.environ['MIO_DATA_DIR'])/'mio.sqlite'
    storage.persist(path)
    scan(env,[make_item(1),make_item(2)],conn=conn)
    storage.persist(path)
    assert (tmp_path/'releases/data-store/mio.prev.sqlite.gz.sha256').exists()
    target=tmp_path/'recovered/mio.sqlite'
    assert storage.restore(target,previous=True)=='restored'
    with sqlite3.connect(target) as c:
        assert c.execute('SELECT COUNT(*) FROM actors').fetchone()[0]==1
