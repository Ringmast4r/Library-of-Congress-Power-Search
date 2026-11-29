"""The Library of Congress JSON API (www.loc.gov ... ?fo=json), cached and kept inside its limits.

No key: loc.gov's own page says the API takes none. A search is one request for up to 1,000 results,
asking only for the parts the window shows (at=results,pagination,facets); the window then filters
and sorts what it has without asking again. Each format has its own endpoint (/photos/, /maps/...),
which answers in a second or two where the all-in-one /search/ can take half a minute.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlparse

from locsearch import __version__, store
from locsearch.governor import LOC, Blocked
from locsearch.log import write_log

BASE = "https://www.loc.gov"
USER_AGENT = f"LOC-Power-Search/{__version__} (desktop app; Net Works Lab LLC)"
SEARCH_TTL = 24 * 3600          # a search answer is reused for a day unless Refresh is pressed
ITEM_TTL = 30 * 24 * 3600       # an item record for a month
TIMEOUT = 90

# What the format menu offers. key = the endpoint path; fa = the facet that /search/ would need instead.
FORMATS = [
    {"key": "search", "label": "Everything", "fa": ""},
    {"key": "photos", "label": "Photos, Prints, Drawings", "fa": "original-format:photo, print, drawing"},
    {"key": "maps", "label": "Maps", "fa": "original-format:map"},
    {"key": "newspapers", "label": "Newspapers", "fa": "original-format:newspaper"},
    {"key": "manuscripts", "label": "Manuscripts / Mixed Material", "fa": "original-format:manuscript/mixed material"},
    {"key": "books", "label": "Books / Printed Material", "fa": "original-format:book"},
    {"key": "audio", "label": "Audio Recordings", "fa": "original-format:sound recording"},
    {"key": "film-and-videos", "label": "Films, Videos", "fa": "original-format:film, video"},
    {"key": "notated-music", "label": "Notated Music", "fa": "original-format:notated music"},
    {"key": "legislation", "label": "Legislation", "fa": "original-format:legislation"},
    {"key": "web-archives", "label": "Web Archives", "fa": "original-format:web archive"},
    {"key": "periodicals", "label": "Periodicals", "fa": "original-format:periodical"},
    {"key": "personal-narratives", "label": "Personal Narratives", "fa": "original-format:personal narrative"},
    {"key": "software", "label": "Software, E-Resources", "fa": "original-format:software, e-resource"},
    {"key": "3d-objects", "label": "3D Objects", "fa": "original-format:3d object"},
]
# Endpoints loc.gov answered as their own path (checked 2026-11-28; legislation, periodicals,
# personal-narratives, software and 3d-objects answered 404). The rest go through /search/ + fa.
OWN_ENDPOINT = {"search", "photos", "maps", "newspapers", "manuscripts", "books", "audio", "film-and-videos",
                "notated-music", "web-archives"}
ENDPOINT_OK = re.compile(r"^(search|collections/[a-z0-9\-]+|[a-z0-9\-]+)$")
# Parameters the engine sets itself; the page's copies are dropped.
OWN_PARAMS = {"fo", "c", "sp", "at", "api_key", "st"}
FACET_ORDER = ["digitized", "original-format", "online-format", "dates", "partof", "subject", "location",
               "contributor", "language", "access-restricted"]
FACET_LABEL = {
    "digitized": "Availability", "original-format": "Format", "online-format": "Online as", "dates": "Dates",
    "partof": "Part of", "subject": "Subject", "location": "Place", "contributor": "Contributor",
    "language": "Language", "access-restricted": "Access",
}


class LocError(Exception):
    pass


class NotFound(LocError):
    pass


# -- one request -----------------------------------------------------------------------------------

def cache_key(url: str) -> str:
    """The same question asked with its parameters in another order is the same answer."""
    u = urlparse(url)
    q = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != "api_key")
    return f"{u.netloc}{u.path}?{urlencode(q)}"


def _http_get(url: str, accept: str = "application/json") -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Encoding": "gzip",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read()
            if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                body = gzip.decompress(body)
            return r.status, r.headers.get("Content-Type") or "", body
    except urllib.error.HTTPError as e:
        body = e.read() or b""
        if (e.headers.get("Content-Encoding") or "").lower() == "gzip":
            try:
                body = gzip.decompress(body)
            except OSError:
                pass
        return e.code, e.headers.get("Content-Type") or "", body


def fetch_json(url: str, max_age: float | None, refresh: bool = False) -> tuple[dict, dict]:
    """(the answer, how it came): from the cache when it is fresh enough, else from loc.gov through the
    governor. A cached copy of any age is the fallback when loc.gov is blocking us or fails."""
    key = cache_key(url)
    if not refresh:
        hit = store.cache_get(key, max_age)
        if hit:
            return json.loads(hit[0]), {"cached": True, "age": round(hit[1]), "seconds": 0}
    try:
        LOC.take(wait=True, max_wait=180)
    except Blocked:
        stale = store.cache_get(key, None)
        if stale:
            return json.loads(stale[0]), {"cached": True, "age": round(stale[1]), "seconds": 0, "stale": True}
        raise
    t0 = time.time()
    try:
        status, ctype, body = _http_get(url)
    except Exception as e:
        stale = store.cache_get(key, None)
        if stale:
            write_log(f"loc.gov failed ({e}); showing the copy saved {round(stale[1] / 3600, 1)} h ago")
            return json.loads(stale[0]), {"cached": True, "age": round(stale[1]), "seconds": 0, "stale": True}
        raise LocError(f"loc.gov did not answer: {e}") from e
    took = round(time.time() - t0, 2)
    write_log(f"GET {key} -> {status} {len(body):,} bytes in {took}s")
    if status == 429:
        raise LOC.block("HTTP 429")
    looks_html = "html" in ctype.lower() or body[:200].lstrip().lower().startswith((b"<!doctype", b"<html"))
    if looks_html and b"captcha" in body.lower():
        raise LOC.block("a CAPTCHA page")
    if status == 404:
        raise NotFound("loc.gov has no such page.")
    if status >= 400:
        raise LocError(f"loc.gov answered {status}.")
    if looks_html:
        raise LocError("loc.gov answered with a web page instead of data. Try again in a minute.")
    try:
        data = json.loads(body)
    except ValueError as e:
        raise LocError("loc.gov's answer could not be read.") from e
    store.cache_put(key, body)
    return data, {"cached": False, "age": 0, "seconds": took}


# -- shaping what loc.gov says ---------------------------------------------------------------------

def _first(v, default=""):
    if isinstance(v, list):
        return v[0] if v else default
    return v if v is not None else default


def _list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _text(v) -> str:
    v = _first(v)
    return re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else ""


def web_url(u: str) -> str:
    u = str(u or "").strip()
    if u.startswith("//"):
        u = "https:" + u
    if u.startswith("http://"):
        u = "https://" + u[7:]
    return u


def _image(u: str) -> str:
    return web_url(str(u).split("#", 1)[0])


def _area(u: str) -> int:
    """loc.gov writes a picture's size after the '#' (…jpg#h=150&w=112); 0 when it does not."""
    m = re.search(r"#.*?h=(\d+).*?w=(\d+)", str(u)) or re.search(r"#.*?w=(\d+).*?h=(\d+)", str(u))
    return int(m.group(1)) * int(m.group(2)) if m else 0


def tile_picture(urls) -> str:
    """The sharpest picture a result lists that is still small (at most 700 px wide): a 420 px r.jpg
    rather than the 150 px thumbnail when loc.gov lists both. Same one request either way."""
    best, best_area = "", -1
    for u in [str(x) for x in _list(urls) if x]:
        m = re.search(r"#.*?w=(\d+)", u)
        w = int(m.group(1)) if m else 0
        a = _area(u)
        if 0 < w <= 700 and a > best_area and not _image(u).lower().endswith(".gif"):
            best, best_area = _image(u), a
    if best:
        return best
    small = _by_size(urls)
    return small[0] if small else ""


def _by_size(urls) -> list[str]:
    """Picture addresses, smallest first, without their size marks, each once."""
    seen, out = set(), []
    for u in sorted([str(x) for x in _list(urls) if x], key=_area):
        clean = _image(u)
        if clean and clean not in seen and not clean.lower().endswith(".gif"):
            seen.add(clean)
            out.append(clean)
    return out


PNP = re.compile(r"^(https://tile\.loc\.gov/storage-services/service/pnp/.+/)([0-9a-z]+?)(?:_150px\.jpg|t\.gif|r\.jpg|v\.jpg)$", re.I)
IIIF = re.compile(r"^(https://tile\.loc\.gov/image-services/iiif/[^/]+/full/)[^/]+(/0/default\.jpg)$", re.I)


def bigger(u: str) -> list[str]:
    """The larger sizes loc.gov keeps for a picture, largest first, ending with the address itself.
    Prints and Photographs keep v.jpg (about 1,024 px) and r.jpg (about 640 px) beside the 150 px
    thumbnail; the IIIF image server draws any size."""
    u = _image(u)
    m = PNP.match(u)
    if m:
        base = m.group(1) + m.group(2)
        cands = [base + "v.jpg", base + "r.jpg", u]
    else:
        m = IIIF.match(u)
        cands = [m.group(1) + "pct:50" + m.group(2), u] if m else [u]
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def item_url(rec_url: str, rec_id: str = "") -> str:
    """The loc.gov page for an item, from a result's url or id."""
    for cand in (rec_url, rec_id):
        u = web_url(cand)
        if "loc.gov/item/" in u or "loc.gov/resource/" in u:
            return u if u.endswith("/") else u + "/"
    for cand in (rec_id, rec_url):
        m = re.search(r"lccn\.loc\.gov/([A-Za-z0-9]+)", str(cand or ""))
        if m:
            return f"{BASE}/item/{m.group(1)}/"
    return web_url(rec_url or rec_id)


def slim(r: dict) -> dict:
    """One search result, cut to what the window shows."""
    url = web_url(r.get("url") or r.get("id") or "")
    images = _by_size(r.get("image_url"))
    desc = " ".join(_text(d) for d in _list(r.get("description"))[:2]).strip()
    return {
        "id": str(r.get("id") or url),
        "url": url,
        "item": item_url(url, str(r.get("id") or "")),
        "title": _text(r.get("title")) or "(untitled)",
        "date": _text(r.get("date")) or _text(r.get("dates")),
        "description": desc[:600],
        "images": images[:4],
        "thumb": tile_picture(r.get("image_url")),
        "formats": [str(x) for x in _list(r.get("original_format"))][:3],
        "online": [str(x) for x in _list(r.get("online_format"))][:4],
        "contributors": [str(x) for x in _list(r.get("contributor"))][:4],
        "subjects": [str(x) for x in _list(r.get("subject"))][:8],
        "places": [str(x) for x in _list(r.get("location"))][:4],
        "partof": [str(x) for x in _list(r.get("partof"))][:4],
        "languages": [str(x) for x in _list(r.get("language"))][:3],
        "digitized": bool(r.get("digitized")),
        "restricted": bool(r.get("access_restricted")),
        "shelf": _text(r.get("shelf_id")),
    }


def _params_of(url: str) -> tuple[str, dict]:
    """(endpoint, parameters) of a loc.gov search link, without the engine's own parameters."""
    u = urlparse(web_url(url))
    endpoint = u.path.strip("/") or "search"
    params: dict[str, list[str]] = {}
    for k, v in parse_qsl(u.query, keep_blank_values=True):
        if k in OWN_PARAMS:
            continue
        params.setdefault(k, []).append(v)
    return endpoint, params


def slim_facets(facets) -> list[dict]:
    groups = []
    for f in _list(facets):
        if not isinstance(f, dict):
            continue
        ftype = str(f.get("type") or f.get("title") or "").strip()
        filters = []
        for x in _list(f.get("filters")):
            if not isinstance(x, dict):
                continue
            on = x.get("on")
            off = x.get("off")
            item = {"title": _text(x.get("title")) or str(x.get("value") or ""), "count": x.get("count") or 0,
                    "selected": bool(off)}
            if on:
                item["on"] = dict(zip(("endpoint", "params"), _params_of(on)))
            if off:
                item["off"] = dict(zip(("endpoint", "params"), _params_of(off)))
            if x.get("not"):
                item["not"] = dict(zip(("endpoint", "params"), _params_of(x["not"])))
            filters.append(item)
        if filters:
            groups.append({"type": ftype, "label": FACET_LABEL.get(ftype, ftype.replace("-", " ").title()),
                           "filters": filters})
    order = {k: i for i, k in enumerate(FACET_ORDER)}
    groups.sort(key=lambda g: order.get(g["type"], 99))
    return groups


def clean_params(params) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for k, v in (params or {}).items():
        k = str(k).strip()
        if not k or k in OWN_PARAMS or not re.fullmatch(r"[A-Za-z_]{1,24}", k):
            continue
        vals = [str(x) for x in _list(v) if str(x).strip() != "" or k == "q"]
        if vals:
            out[k] = vals[:20]
    return out


def resolve_endpoint(endpoint: str, params: dict[str, list[str]]) -> tuple[str, dict[str, list[str]]]:
    """A format without its own endpoint goes through /search/ with its facet."""
    endpoint = (endpoint or "search").strip("/")
    if not ENDPOINT_OK.match(endpoint):
        raise LocError("Not a loc.gov search endpoint: " + endpoint)
    if endpoint in OWN_ENDPOINT or endpoint.startswith("collections/"):
        return endpoint, params
    fmt = next((f for f in FORMATS if f["key"] == endpoint), None)
    if fmt and fmt["fa"]:
        p = {k: list(v) for k, v in params.items()}
        if fmt["fa"] not in p.get("fa", []):
            p.setdefault("fa", []).append(fmt["fa"])
        return "search", p
    return endpoint, params


def search_url(endpoint: str, params: dict[str, list[str]], page: int = 1, per: int = 100) -> str:
    q = [(k, v) for k in sorted(params) for v in params[k]]
    q += [("fo", "json"), ("c", str(per)), ("sp", str(page)), ("at", "results,pagination,facets")]
    return f"{BASE}/{endpoint}/?{urlencode(q)}"


def website_url(endpoint: str, params: dict[str, list[str]]) -> str:
    q = [(k, v) for k in sorted(params) for v in params[k]]
    return f"{BASE}/{endpoint}/" + (f"?{urlencode(q)}" if q else "")


def signature(source: str, endpoint: str, params: dict) -> str:
    raw = json.dumps([source, endpoint, {k: sorted(v) for k, v in sorted(params.items())}], sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def label_for(endpoint: str, params: dict[str, list[str]]) -> str:
    q = " ".join(params.get("q", [])).strip()
    bits = [f'"{q}"' if q else "(everything)"]   # the format shows beside it in the list
    for fa in params.get("fa", []):
        bits.append(fa.split(":", 1)[-1])
    if params.get("dates"):
        bits.append(params["dates"][0])
    return " · ".join(bits)


def search(endpoint: str, params, page: int = 1, per: int = 100, refresh: bool = False) -> dict:
    page = max(1, min(int(page or 1), 100000))
    per = max(10, min(int(per or 100), 1000))
    asked_endpoint = (endpoint or "search").strip("/")
    params = clean_params(params)
    real_endpoint, real_params = resolve_endpoint(asked_endpoint, params)
    if (page - 1) * per >= 100000:
        raise LocError("loc.gov does not page past the 100,000th result. Narrow the search with a facet.")
    url = search_url(real_endpoint, real_params, page, per)
    data, how = fetch_json(url, SEARCH_TTL, refresh)
    pag = data.get("pagination") or {}
    results = [slim(r) for r in _list(data.get("results")) if isinstance(r, dict)]
    hits = pag.get("of")
    try:
        hits = int(hits)
    except (TypeError, ValueError):
        hits = len(results)
    out = {
        "source": "loc",
        "endpoint": asked_endpoint,
        "params": params,
        "page": page,
        "per": per,
        "pages": pag.get("total") or 1,
        "hits": hits,
        "results": results,
        "facets": slim_facets(data.get("facets")),
        "web": website_url(real_endpoint, real_params),
        "label": label_for(asked_endpoint, params),
        "sig": signature("loc", asked_endpoint, params),
        **how,
    }
    if page == 1:
        store.save_search(out["sig"], "loc", asked_endpoint, params, out["label"], hits)
    return out


# -- one item --------------------------------------------------------------------------------------

def _flat(value, depth: int = 0) -> list[str]:
    if value is None or value == "" or value == []:
        return []
    if isinstance(value, (str, int, float, bool)):
        return [re.sub(r"\s+", " ", str(value)).strip()]
    if isinstance(value, list):
        out: list[str] = []
        for v in value[:60]:
            out.extend(_flat(v, depth + 1))
        return out
    if isinstance(value, dict) and depth < 3:
        out = []
        for k, v in list(value.items())[:40]:
            for line in _flat(v, depth + 1):
                out.append(f"{k}: {line}" if not isinstance(v, dict) else line)
        return out
    return [str(value)[:500]]


SKIP_FIELDS = {"image_url", "resources", "id", "url", "index", "timestamp", "extract_timestamp", "site",
               "hassegments", "group", "aka", "campaigns", "segments", "shards", "related"}


def _best_images(item: dict, resources: list) -> tuple[list[str], list[list[str]]]:
    """(small pictures, one list of candidate addresses per picture, largest first) for an item.
    The item answer carries thumbnails only; bigger() names the larger sizes loc.gov keeps beside them."""
    small = _by_size(item.get("image_url"))
    pictures: list[str] = []
    for res in resources[:60]:
        if not isinstance(res, dict):
            continue
        best, best_w = "", -1
        flat = []
        for f in res.get("files") if isinstance(res.get("files"), list) else []:
            flat.extend(f if isinstance(f, list) else [f])
        for f in flat:
            if not isinstance(f, dict):
                continue
            mt = str(f.get("mimetype") or "")
            u = _image(f.get("url") or "")
            if not u or not mt.startswith("image/") or mt in ("image/tiff", "image/jp2"):
                continue
            w = int(f.get("width") or 0)
            if 0 < w <= 2000 and w > best_w:
                best, best_w = u, w
        if not best and res.get("image"):
            best = _image(res["image"])
        if best and best not in pictures:
            pictures.append(best)
    if not pictures and small:
        pictures = [small[-1]]
    return small, [bigger(u) for u in pictures]


def _files(resources: list) -> list[dict]:
    out = []
    for res in resources[:20]:
        if not isinstance(res, dict):
            continue
        if res.get("url"):
            out.append({"url": web_url(res["url"]), "type": "", "label": "Resource page" + (f" ({_text(res.get('caption'))})" if res.get("caption") else ""), "size": None})
        if res.get("pdf"):
            out.append({"url": web_url(res["pdf"]), "type": "application/pdf", "label": "PDF", "size": None})
        flat = []
        for f in res.get("files") if isinstance(res.get("files"), list) else []:
            flat.extend(f if isinstance(f, list) else [f])
        for f in flat[:60]:
            if not isinstance(f, dict) or not f.get("url"):
                continue
            mt = str(f.get("mimetype") or "")
            u = web_url(f["url"])
            size = f.get("size")
            label = mt or u.rsplit(".", 1)[-1]
            if f.get("width") and f.get("height"):
                label += f" {f['width']} x {f['height']}"
            out.append({"url": u, "type": mt, "label": label, "size": size})
        if len(out) >= 80:
            break
    seen, uniq = set(), []
    for f in out:
        if f["url"] not in seen:
            seen.add(f["url"])
            uniq.append(f)
    return uniq[:80]


def item(url: str, refresh: bool = False) -> dict:
    page = item_url(url)
    if "loc.gov/" not in page:
        raise LocError("Not a loc.gov item: " + str(url)[:200])
    api = page + ("&" if "?" in page else "?") + "fo=json&at=item,resources,cite_this"
    try:
        data, how = fetch_json(api, ITEM_TTL, refresh)
    except NotFound:
        return {"missing": True, "web": page, "url": url}
    it = data.get("item") or {}
    resources = [r for r in _list(data.get("resources")) if isinstance(r, dict)]
    small, large = _best_images(it, resources)
    fields = []
    for k, v in it.items():
        if k in SKIP_FIELDS:
            continue
        lines = _flat(v)
        if lines:
            fields.append({"key": k, "label": k.replace("_", " ").capitalize(), "values": lines[:60]})
    cite = data.get("cite_this") or {}
    return {
        "missing": False,
        "web": page,
        "id": str(it.get("id") or page),
        "title": _text(it.get("title")) or "(untitled)",
        "date": _text(it.get("date")) or _text(it.get("created_published")),
        "summary": " ".join(_text(s) for s in _list(it.get("summary") or it.get("description"))[:3]).strip(),
        "contributors": [str(x) for x in _list(it.get("contributor_names") or it.get("contributors"))][:20],
        "subjects": [str(x) for x in _list(it.get("subject_headings") or it.get("subjects"))][:40],
        "formats": [str(x) for x in _list(it.get("format") or it.get("original_format"))][:6],
        "rights": " ".join(_text(s) for s in _list(it.get("rights_advisory") or it.get("rights"))[:2]).strip(),
        "call_number": _text(it.get("call_number")),
        "images": small[:6],
        "large": large[:40],
        "files": _files(resources),
        "fields": fields,
        "cite": {k: _text(v) for k, v in cite.items() if isinstance(v, (str, list))} if isinstance(cite, dict) else {},
        **how,
    }
