import datetime as dt
import hashlib
import json
import math


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_ts(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256(x) -> str:
    if isinstance(x, str):
        x = x.encode("utf-8")
    return hashlib.sha256(x).hexdigest()


def pick(d, *paths):
    """First present, non-null value among dotted paths. 0/False/'' are genuine values.
    Returns None ONLY when unavailable (key absent or JSON null)."""
    for p in paths:
        cur, ok = d, True
        for k in p.split("."):
            if isinstance(cur, dict) and k in cur:
                cur = cur[k]
            else:
                ok = False
                break
        if ok and cur is not None:
            return cur
    return None


def to_int(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        n = int(v)
        return n if n >= 0 and (not isinstance(v,float) or v == n) else None
    except (TypeError, ValueError, OverflowError):
        return None


def to_float(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(v)
        return n if math.isfinite(n) and n >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None
