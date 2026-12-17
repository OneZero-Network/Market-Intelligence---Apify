#!/usr/bin/env python3
"""Minimal fake of `gh release view|create|upload|download` backed by a directory ($FAKE_GH_DIR)."""
import os, shutil, sys
from pathlib import Path
root = Path(os.environ["FAKE_GH_DIR"])
a = sys.argv[1:]
assert a[0] == "release"
cmd, tag = a[1], a[2]
d = root / tag
if cmd == "view":
    if not d.exists(): print("release not found (404)",file=sys.stderr)
    sys.exit(0 if d.exists() else 1)
if cmd == "create":
    d.mkdir(parents=True, exist_ok=True); sys.exit(0)
if cmd == "upload":
    files = [x for x in a[3:] if not x.startswith("--")]
    for f in files:
        shutil.copy(f, d / Path(f).name)
    sys.exit(0)
if cmd == "download":
    pats = [a[i + 1] for i, x in enumerate(a) if x == "--pattern"]
    out = Path(a[a.index("--dir") + 1])
    for p in pats:
        if (d / p).exists():
            shutil.copy(d / p, out / p)
    sys.exit(0)
sys.exit(2)
