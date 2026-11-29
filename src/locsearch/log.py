from __future__ import annotations

import sys
import threading
import time
from collections import deque

from locsearch.paths import LOG_PATH

_LOCK = threading.Lock()
_SEQ = 0
_LINES: deque[dict] = deque(maxlen=3000)


def write_log(message: str) -> int:
    global _SEQ
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    text = str(message).replace("\n", " ").strip()
    with _LOCK:
        _SEQ += 1
        rec = {"n": _SEQ, "t": ts, "m": text}
        _LINES.append(rec)
        n = _SEQ
    line = f"{ts} {text}\n"
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
    return n


def read_logs(since: int = 0, limit: int = 300) -> dict:
    with _LOCK:
        items = [x for x in _LINES if x["n"] > since]
        head = _SEQ
    if len(items) > limit:
        items = items[-limit:]
    return {"lines": items, "head": head, "path": str(LOG_PATH)}


def tee_stdio() -> None:
    """When frozen, keep a file copy of print/traceback."""
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        stream = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    sys.stdout = _Tee(sys.stdout, stream)
    sys.stderr = _Tee(sys.stderr, stream)


class _Tee:
    def __init__(self, a, b):
        self.a = a
        self.b = b

    def write(self, data):
        for s in (self.a, self.b):
            if s is None:
                continue
            try:
                s.write(data)
                s.flush()
            except Exception:
                pass

    def flush(self):
        for s in (self.a, self.b):
            if s is None:
                continue
            try:
                s.flush()
            except Exception:
                pass
