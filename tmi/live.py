"""Read-only access to the public JSON endpoints that tabuladesk.com's own pages call. Used only for verification."""
import json
import urllib.parse
from pathlib import Path

from .data import http_get

BASE = "https://tabuladesk.com"


def get(path, **params):
    qs = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    url = "%s%s%s" % (BASE, path, ("?" + qs) if qs else "")
    return json.loads(http_get(url, timeout=180, headers={"User-Agent": "Mozilla/5.0"}))


def pct(n, d):
    return None if not d else round(100.0 * n / d, 2)


SNAP_DIR = Path(__file__).resolve().parent.parent / "local" / "snapshots"


def save_snapshot(name, payload):
    """Keep a local, gitignored copy of a live payload so later runs can compare against the same close."""
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    (SNAP_DIR / ("%s.json" % name)).write_text(json.dumps(payload))


def snapshot(prefix, as_of):
    f = SNAP_DIR / ("%s_%s.json" % (prefix, as_of))
    return json.loads(f.read_text()) if f.exists() else None


class NotComparable(Exception):
    """Raised by verify() when the live page has moved to a session the replica does not use (for example the intraday session)."""
