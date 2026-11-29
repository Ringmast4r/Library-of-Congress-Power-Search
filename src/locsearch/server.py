"""The engine the window talks to.

There is no web server and no port: the page is loaded straight from its files and every call goes
through pywebview's bridge to dispatch() in this process.
"""

from __future__ import annotations

import csv
import json
import secrets as _secrets
import threading
import time
import traceback
import webbrowser
from urllib.parse import parse_qs, unquote, urlparse

from locsearch import __app_name__, __version__, congress, loc, paths, store, thumbs
from locsearch.config import load_config, set_setting, setting
from locsearch.governor import CONGRESS, IMAGES, LOC, Blocked
from locsearch.log import read_logs, write_log
from locsearch.paths import DATA, LOG_PATH, PUBLIC, ROOT

QUIT_HOOK = None      # set by the window: closes the app through the tray's Exit path
WINDOW = None         # set by the window: used for the Save dialog
OPEN_HOSTS = (".loc.gov", "loc.gov", ".congress.gov", "congress.gov", ".govinfo.gov", "govinfo.gov")


# -- one call from the page ------------------------------------------------------------------------

def dispatch(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    """(status, JSON-ready answer) for one call from the window's bridge."""
    method = (method or "GET").upper()
    parsed = urlparse(str(path or ""))
    route = unquote(parsed.path)
    query = parse_qs(parsed.query)
    body = body if isinstance(body, dict) else {}
    try:
        if method == "GET":
            return _get(route, query)
        if method == "POST":
            return _post(route, body)
        return 405, {"error": "Only GET and POST."}
    except Blocked as e:
        return 429, {"error": str(e), "blocked": True, "service": e.service, "until": e.until}
    except (loc.LocError, congress.CongressError, ValueError) as e:
        return 502, {"error": str(e)}
    except Exception:
        write_log("call failed: " + route + "\n" + traceback.format_exc())
        return 500, {"error": traceback.format_exc().splitlines()[-1][:300]}


def _status() -> dict:
    return {
        "loc": LOC.status(),
        "images": IMAGES.status(),
        "congress": CONGRESS.status(),
        "congress_key": congress.has_key(),
        "now": time.time(),
        "thumbs_queued": thumbs.queued(),
    }


def _get(path: str, query: dict) -> tuple[int, dict]:
    if path == "/api/health":
        return 200, {"ok": True, "name": __app_name__, "version": __version__, "root": str(ROOT), "data": str(DATA),
                     "log": str(LOG_PATH), "mode": "app"}
    if path == "/api/logs":
        return 200, read_logs(int((query.get("since") or ["0"])[0] or 0))
    if path == "/api/theme":
        return 200, {"theme": "dark" if load_config().get("theme") == "dark" else "light"}
    if path == "/api/close":
        return 200, {"close": "quit" if load_config().get("close") == "quit" else "tray"}
    if path == "/api/boot":
        return 200, {
            "version": __version__,
            "formats": loc.FORMATS,
            "per": int(setting("per") or 100),
            "history": store.searches(),
            "kept": store.kept(),
            "status": _status(),
            "congress": congress.boot_info(),
        }
    if path == "/api/status":
        return 200, _status()
    if path == "/api/history":
        return 200, {"history": store.searches()}
    if path == "/api/kept":
        return 200, {"kept": store.kept()}
    if path == "/api/storage":
        return 200, {"cache": store.cache_stats(), "pictures": thumbs.stats(), "data": str(DATA)}
    return 404, {"error": "No such endpoint."}


def _prefetch(endpoint: str, params: dict, page: int, per: int) -> None:
    """The next page, fetched while the window shows this one, when loc.gov has room to spare."""
    if LOC.room() < 10 or LOC.blocked():
        return

    def run():
        try:
            loc.search(endpoint, params, page=page, per=per)
            write_log(f"prefetched page {page}")
        except Exception as e:
            write_log(f"prefetch page {page} skipped: {e}")

    threading.Thread(target=run, name="prefetch", daemon=True).start()


def _post(path: str, body: dict) -> tuple[int, dict]:
    if path == "/api/theme":
        choice = "dark" if body.get("theme") == "dark" else "light"
        set_setting("theme", choice)
        return 200, {"theme": choice}
    if path == "/api/close":
        choice = "quit" if body.get("close") == "quit" else "tray"
        set_setting("close", choice)
        return 200, {"close": choice}
    if path == "/api/per":
        per = max(10, min(int(body.get("per") or 100), 1000))
        set_setting("per", per)
        return 200, {"per": per}
    if path == "/api/quit":
        if QUIT_HOOK is None:
            return 409, {"error": "No window to close."}
        write_log("quit requested by the page")
        threading.Timer(0.2, QUIT_HOOK).start()
        return 200, {"quitting": True}

    if path == "/api/search":
        page = int(body.get("page") or 1)
        per = int(body.get("per") or setting("per") or 100)
        out = loc.search(str(body.get("endpoint") or "search"), body.get("params") or {}, page=page, per=per,
                         refresh=bool(body.get("refresh")))
        out["kept_ids"] = store.kept_ids()
        if not out.get("cached") and page < int(out.get("pages") or 1) and per <= 250:
            _prefetch(out["endpoint"], out["params"], page + 1, per)
        return 200, out
    if path == "/api/item":
        out = loc.item(str(body.get("url") or ""), refresh=bool(body.get("refresh")))
        out["kept"] = out.get("id") in set(store.kept_ids()) or str(body.get("id") or "") in set(store.kept_ids())
        return 200, out
    if path == "/api/thumbs":
        return 200, thumbs.lookup(body.get("urls") or [])

    if path == "/api/keep":
        rec = body.get("rec") or {}
        if not isinstance(rec, dict) or not rec.get("id"):
            return 400, {"error": "Nothing to keep."}
        keep = {k: rec.get(k) for k in ("id", "url", "item", "title", "date", "description", "images", "thumb", "formats",
                                         "contributors", "subjects", "source", "kind")}
        store.keep(keep)
        return 200, {"kept": store.kept()}
    if path == "/api/unkeep":
        store.unkeep(str(body.get("id") or ""))
        return 200, {"kept": store.kept()}
    if path == "/api/forget":
        store.forget_search(str(body.get("sig") or ""))
        return 200, {"history": store.searches()}
    if path == "/api/clear-history":
        store.clear_searches()
        return 200, {"history": []}
    if path == "/api/clear-cache":
        n = store.cache_clear()
        m = thumbs.clear()
        write_log(f"cleared {n} saved answer(s) and {m} picture(s)")
        return 200, {"answers": n, "pictures": m, "cache": store.cache_stats(), "storage": thumbs.stats()}

    if path == "/api/open":
        url = loc.web_url(str(body.get("url") or ""))
        host = (urlparse(url).hostname or "").lower()
        if not url.startswith("https://") or not any(host == h.lstrip(".") or host.endswith(h) for h in OPEN_HOSTS):
            return 400, {"error": "Only loc.gov and congress.gov links open from here."}
        webbrowser.open(url)
        return 200, {"opened": url}
    if path == "/api/export":
        return _export(body)

    if path.startswith("/api/congress/"):
        return 200, congress.dispatch(path[len("/api/congress/"):], body)
    return 404, {"error": "No such endpoint."}


EXPORT_COLUMNS = ["title", "date", "formats", "contributors", "subjects", "places", "partof", "languages",
                  "description", "item", "images"]


def _export(body: dict) -> tuple[int, dict]:
    rows = body.get("rows") or []
    if not isinstance(rows, list) or not rows:
        return 400, {"error": "Nothing to export."}
    name = "".join(c for c in str(body.get("name") or "loc-results") if c.isalnum() or c in " -_.")[:80].strip()
    name = (name or "loc-results") + ".csv"
    if WINDOW is None:
        return 409, {"error": "No window for the Save dialog."}
    import webview

    try:
        kind = webview.FileDialog.SAVE  # pywebview 6
    except AttributeError:
        kind = webview.SAVE_DIALOG
    picked = WINDOW.create_file_dialog(kind, save_filename=name, file_types=("CSV file (*.csv)",))
    if not picked:
        return 200, {"saved": False}
    target = picked[0] if isinstance(picked, (list, tuple)) else picked
    cols = body.get("columns") if isinstance(body.get("columns"), list) else EXPORT_COLUMNS
    with open(target, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            if not isinstance(r, dict):
                continue
            w.writerow(["; ".join(map(str, r.get(c))) if isinstance(r.get(c), list) else ("" if r.get(c) is None else str(r.get(c)))
                        for c in cols])
    write_log(f"exported {len(rows)} row(s) to {target}")
    return 200, {"saved": True, "path": str(target), "rows": len(rows)}


# -- the window's bridge: no port, no web server -----------------------------------------------------

PART = 400_000   # characters of JSON handed to the page in one piece


class Bridge:
    """The one thing the page can reach: window.pywebview.api.call(method, path, body). pywebview runs
    each call on its own thread. A large answer is cut into parts the page asks for in turn
    (part(token, i)) and joins before parsing."""

    def __init__(self) -> None:
        self._parts: dict[str, list[str]] = {}
        self._lock = threading.Lock()

    def call(self, method: str, path: str, body=None):
        code, payload = dispatch(method, path, body)
        text = json.dumps(payload, ensure_ascii=False)
        if len(text) <= PART:
            return {"code": code, "data": payload}
        token = _secrets.token_hex(8)
        pieces = [text[i:i + PART] for i in range(0, len(text), PART)]
        with self._lock:
            while len(self._parts) >= 6:   # a page that never came back for its parts
                self._parts.pop(next(iter(self._parts)))
            self._parts[token] = pieces
        return {"code": code, "token": token, "parts": len(pieces)}

    def part(self, token: str, index: int):
        with self._lock:
            pieces = self._parts.get(str(token))
            if not pieces or not (0 <= int(index) < len(pieces)):
                return ""
            piece = pieces[int(index)]
            if int(index) == len(pieces) - 1:
                self._parts.pop(str(token), None)
        return piece


def boot() -> None:
    """Before the window shows: the data folder and the page files."""
    DATA.mkdir(parents=True, exist_ok=True)
    paths.THUMBS.mkdir(parents=True, exist_ok=True)
    if not PUBLIC.is_dir():
        raise FileNotFoundError("UI files missing from the exe bundle: " + str(PUBLIC))
    st = store.cache_stats()
    write_log(f"data {DATA}: {st['answers']} saved answer(s); Congress.gov key "
              + ("built in" if congress.has_key() else "MISSING"))


def page_url() -> str:
    """The page as a file:/// address: pywebview starts its own local web server for a plain path,
    never for this. After the "#" (pywebview escapes a "?" into the file name) ride the mark that tells
    the page it is inside the app, and the saved theme, so a dark window opens dark."""
    url = (PUBLIC / "index.html").resolve().as_uri()
    return url + "#app" + ("&theme=dark" if load_config().get("theme") == "dark" else "")
