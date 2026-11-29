"""Pictures, fetched once and kept on disk.

The window never loads a picture from loc.gov itself: a gallery scrolled fast would ask the picture
servers for hundreds a minute, and past 150 a minute they block the computer for an hour. The page asks
the engine for the pictures it is showing; the engine fetches the missing ones one at a time inside
the IMAGES governor, newest asks first, and hands back file:/// addresses of the copies on disk.
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

from locsearch import loc, paths
from locsearch.governor import IMAGES, Blocked
from locsearch.log import write_log

ALLOWED = (".loc.gov", ".congress.gov")   # loc.gov pictures, and the member portraits on congress.gov
EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}
MAX_BYTES = 12 * 1024 * 1024

_lock = threading.Lock()
_queue: deque[str] = deque()
_queued: set[str] = set()
_failed: dict[str, str] = {}
_worker: threading.Thread | None = None


def allowed(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host in ("loc.gov", "congress.gov") or host.endswith(ALLOWED))


def _base(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:24]


def on_disk(url: str) -> Path | None:
    base = _base(url)
    for ext in (".jpg", ".png", ".gif", ".webp"):
        p = paths.THUMBS / base[:2] / (base + ext)
        if p.is_file():
            return p
    return None


def lookup(urls: list[str]) -> dict:
    """{ready: {url: file uri}, waiting: n, failed: {url: why}}. Missing ones are queued."""
    ready: dict[str, str] = {}
    failed: dict[str, str] = {}
    waiting = 0
    fresh = []
    for u in [str(x) for x in (urls or [])][:400]:
        u = loc.web_url(u)
        if not allowed(u):
            failed[u] = "not a loc.gov picture"
            continue
        p = on_disk(u)
        if p:
            ready[u] = p.resolve().as_uri()
            continue
        with _lock:
            if u in _failed:
                failed[u] = _failed[u]
                continue
            waiting += 1
            if u not in _queued:
                fresh.append(u)
    if fresh:
        with _lock:
            for u in reversed(fresh):
                _queue.appendleft(u)      # the newest asks are what the window shows now
                _queued.add(u)
            # the window moved on: forget asks it no longer cares about
            while len(_queue) > 600:
                _queued.discard(_queue.pop())
        _ensure_worker()
    st = IMAGES.status()
    return {"ready": ready, "waiting": waiting, "failed": failed, "blocked_until": st["blocked_until"]}


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _worker is not None and _worker.is_alive():
            return
        _worker = threading.Thread(target=_run, name="thumbs", daemon=True)
        _worker.start()


def _run() -> None:
    idle_since = time.time()
    while True:
        with _lock:
            u = _queue.popleft() if _queue else None
        if u is None:
            if time.time() - idle_since > 30:
                return
            time.sleep(0.2)
            continue
        idle_since = time.time()
        try:
            fetch(u)
        except Blocked as e:
            with _lock:
                _queue.appendleft(u)
            write_log(str(e))
            time.sleep(5)
        except Exception as e:
            with _lock:
                _failed[u] = str(e)[:200]
        finally:
            with _lock:
                if u not in _queue:
                    _queued.discard(u)


def fetch(url: str) -> Path:
    p = on_disk(url)
    if p:
        return p
    IMAGES.take(wait=True, max_wait=600)
    status, ctype, body = loc._http_get(url, accept="image/*")
    if status == 429:
        raise IMAGES.block("HTTP 429")
    if status >= 400:
        raise loc.LocError(f"picture answered {status}")
    ctype = ctype.split(";")[0].strip().lower()
    if not ctype.startswith("image/"):
        if b"captcha" in body[:4000].lower():
            raise IMAGES.block("a CAPTCHA page")
        raise loc.LocError("not a picture: " + (ctype or "unknown type"))
    if len(body) > MAX_BYTES:
        raise loc.LocError("picture too large")
    base = _base(url)
    out = paths.THUMBS / base[:2] / (base + EXT.get(ctype, ".jpg"))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(out)
    return out


def queued() -> int:
    with _lock:
        return len(_queue)


def stats() -> dict:
    n = size = 0
    if paths.THUMBS.is_dir():
        for p in paths.THUMBS.rglob("*"):
            if p.is_file():
                n += 1
                size += p.stat().st_size
    with _lock:
        q = len(_queue)
    return {"pictures": n, "bytes": size, "queued": q}


def clear() -> int:
    n = 0
    if paths.THUMBS.is_dir():
        for p in paths.THUMBS.rglob("*"):
            if p.is_file():
                try:
                    p.unlink()
                    n += 1
                except OSError:
                    pass
    with _lock:
        _failed.clear()
    return n
