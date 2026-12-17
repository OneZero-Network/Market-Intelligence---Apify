import os
from pathlib import Path
import yaml
from .util import canon, sha256

ROOT = Path(__file__).resolve().parents[2]


def load_config(path=None) -> dict:
    p = Path(path or os.environ.get("MIO_CONFIG") or ROOT / "config" / "config.yml")
    with open(p, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_hash"] = sha256(canon({k: v for k, v in cfg.items() if k != "_hash"}))[:16]
    return cfg


def load_manual(path=None) -> dict:
    p = Path(path or ROOT / "config" / "manual_assessments.yml")
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def data_dir() -> Path:
    d = Path(os.environ.get("MIO_DATA_DIR") or ROOT / "data")
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "mio.sqlite"
