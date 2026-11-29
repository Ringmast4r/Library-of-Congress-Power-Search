"""The app's one database (data/loc.sqlite): cached loc.gov answers, the search history, kept items.

Every answer loc.gov gives is kept, so a search or an item opened again costs no request at all and
still opens when loc.gov is slow, down, or has blocked us for the hour.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import zlib

from locsearch import paths

_LOCK = threading.RLock()
_CONN: sqlite3.Connection | None = None
_CONN_PATH = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS http_cache (
  key TEXT PRIMARY KEY,
  fetched REAL NOT NULL,
  body BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS searches (
  sig TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  endpoint TEXT NOT NULL,
  params TEXT NOT NULL,
  label TEXT NOT NULL,
  hits INTEGER,
  ran REAL NOT NULL,
  runs INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS kept (
  id TEXT PRIMARY KEY,
  rec TEXT NOT NULL,
  kept REAL NOT NULL
);
"""


def _conn() -> sqlite3.Connection:
    global _CONN, _CONN_PATH
    if _CONN is None or _CONN_PATH != paths.DB_PATH:
        paths.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CONN = sqlite3.connect(str(paths.DB_PATH), check_same_thread=False, timeout=30)
        _CONN.execute("PRAGMA journal_mode=WAL")
        _CONN.executescript(SCHEMA)
        _CONN_PATH = paths.DB_PATH
    return _CONN


def close() -> None:
    global _CONN
    with _LOCK:
        if _CONN is not None:
            _CONN.close()
            _CONN = None


# -- cached answers --------------------------------------------------------------------------------

def cache_get(key: str, max_age: float | None) -> tuple[bytes, float] | None:
    """(the answer's bytes, its age in seconds), or None when it is missing or older than max_age."""
    with _LOCK:
        row = _conn().execute("SELECT fetched, body FROM http_cache WHERE key=?", (key,)).fetchone()
    if not row:
        return None
    age = time.time() - row[0]
    if max_age is not None and age > max_age:
        return None
    try:
        return zlib.decompress(row[1]), age
    except zlib.error:
        return None


def cache_put(key: str, body: bytes) -> None:
    with _LOCK:
        c = _conn()
        c.execute("INSERT OR REPLACE INTO http_cache (key, fetched, body) VALUES (?, ?, ?)",
                  (key, time.time(), zlib.compress(body, 6)))
        c.commit()


def cache_stats() -> dict:
    with _LOCK:
        n, size = _conn().execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(body)), 0) FROM http_cache").fetchone()
    return {"answers": n, "bytes": size}


def cache_clear() -> int:
    with _LOCK:
        c = _conn()
        n = c.execute("SELECT COUNT(*) FROM http_cache").fetchone()[0]
        c.execute("DELETE FROM http_cache")
        c.commit()
        c.execute("VACUUM")
    return n


# -- the search history ----------------------------------------------------------------------------

def save_search(sig: str, source: str, endpoint: str, params: dict, label: str, hits: int | None) -> None:
    with _LOCK:
        c = _conn()
        c.execute(
            "INSERT INTO searches (sig, source, endpoint, params, label, hits, ran, runs) VALUES (?, ?, ?, ?, ?, ?, ?, 1) "
            "ON CONFLICT(sig) DO UPDATE SET hits=excluded.hits, ran=excluded.ran, label=excluded.label, runs=runs+1",
            (sig, source, endpoint, json.dumps(params, sort_keys=True), label, hits, time.time()),
        )
        c.commit()


def searches(limit: int = 200) -> list[dict]:
    with _LOCK:
        rows = _conn().execute(
            "SELECT sig, source, endpoint, params, label, hits, ran, runs FROM searches ORDER BY ran DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {"sig": r[0], "source": r[1], "endpoint": r[2], "params": json.loads(r[3]), "label": r[4], "hits": r[5],
         "ran": r[6], "runs": r[7]}
        for r in rows
    ]


def forget_search(sig: str) -> None:
    with _LOCK:
        c = _conn()
        c.execute("DELETE FROM searches WHERE sig=?", (sig,))
        c.commit()


def clear_searches() -> None:
    with _LOCK:
        c = _conn()
        c.execute("DELETE FROM searches")
        c.commit()


# -- kept items ------------------------------------------------------------------------------------

def keep(rec: dict) -> None:
    if not rec.get("id"):
        raise ValueError("An item to keep needs its id.")
    with _LOCK:
        c = _conn()
        c.execute("INSERT OR REPLACE INTO kept (id, rec, kept) VALUES (?, ?, ?)",
                  (rec["id"], json.dumps(rec), time.time()))
        c.commit()


def unkeep(item_id: str) -> None:
    with _LOCK:
        c = _conn()
        c.execute("DELETE FROM kept WHERE id=?", (item_id,))
        c.commit()


def kept() -> list[dict]:
    with _LOCK:
        rows = _conn().execute("SELECT rec, kept FROM kept ORDER BY kept DESC").fetchall()
    out = []
    for rec, when in rows:
        r = json.loads(rec)
        r["kept"] = when
        out.append(r)
    return out


def kept_ids() -> list[str]:
    with _LOCK:
        return [r[0] for r in _conn().execute("SELECT id FROM kept").fetchall()]
