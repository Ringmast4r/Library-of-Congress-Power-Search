"""Congress.gov (api.congress.gov/v3), the Library of Congress's legislation API, with the owner's key.

The key is built into the EXE from local\\congress_api_key.txt (not in git, not in a release). It goes
only to api.congress.gov, at request time: it is never part of a cache key, a log line or an error.

Congress.gov's API has no keyword search (a query parameter is ignored), so this source looks things
up directly: a bill citation (HR 815, S. 25 118th), a public law (PL 118-50), a member by name (over
the whole member list, fetched once and kept), or the newest bills filtered by their titles.
"""
from __future__ import annotations

import html
import json
import re
import time
from urllib.parse import parse_qsl, urlencode, urlparse

from locsearch import loc, paths, store
from locsearch.governor import CONGRESS, Blocked
from locsearch.log import write_log

API = "https://api.congress.gov/v3/"
BILL_TTL = 6 * 3600
LIST_TTL = 3600
MEMBERS_TTL = 7 * 24 * 3600

TYPE_LABEL = {"hr": "H.R.", "s": "S.", "hres": "H.Res.", "sres": "S.Res.", "hjres": "H.J.Res.", "sjres": "S.J.Res.",
              "hconres": "H.Con.Res.", "sconres": "S.Con.Res."}
_TYPE_RE = r"(h\.?\s*r\.?|s\.?|h\.?\s*res\.?|s\.?\s*res\.?|h\.?\s*j\.?\s*res\.?|s\.?\s*j\.?\s*res\.?|h\.?\s*con\.?\s*res\.?|s\.?\s*con\.?\s*res\.?)"
CITE = re.compile(r"^\s*(?:(\d{2,3})(?:st|nd|rd|th)?\s+(?:congress\s+)?)?" + _TYPE_RE +
                  r"\s*(\d{1,5})(?:\s*[,(]?\s*(\d{2,3})(?:st|nd|rd|th)?(?:\s+congress)?\s*\)?)?\s*$", re.I)
LAW = re.compile(r"^\s*(?:public\s+law|pub\.?\s*l\.?|p\.?\s*l\.?)\s*(?:no\.?\s*)?(\d{2,3})\s*[-–]\s*(\d{1,4})\s*$", re.I)


class CongressError(Exception):
    pass


def _key() -> str:
    try:
        return paths.KEY_FILE.read_text(encoding="ascii").strip()
    except OSError:
        return ""


def has_key() -> bool:
    return bool(_key())


def current_congress(year: int | None = None) -> int:
    year = year or time.localtime().tm_year
    return (year - 1789) // 2 + 1


def boot_info() -> dict:
    return {"key": has_key(), "congress": current_congress()}


# -- one request -----------------------------------------------------------------------------------

def _url(path: str, **params) -> str:
    q = {k: v for k, v in params.items() if v not in (None, "")}
    q["format"] = "json"
    return API + path.strip("/") + "?" + urlencode(sorted(q.items()))


def get(path_or_url: str, max_age: float, refresh: bool = False, **params) -> dict:
    url = path_or_url if path_or_url.startswith("https://") else _url(path_or_url, **params)
    u = urlparse(url)
    if u.hostname != "api.congress.gov":
        raise CongressError("Not a Congress.gov API address.")
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != "api_key"]
    if not any(k == "format" for k, _ in q):
        q.append(("format", "json"))
    clean = f"https://{u.hostname}{u.path}?{urlencode(sorted(q))}"
    key = loc.cache_key(clean)
    if not refresh:
        hit = store.cache_get(key, max_age)
        if hit:
            return json.loads(hit[0])
    k = _key()
    if not k:
        raise CongressError("No Congress.gov key is built into this copy of the app.")
    try:
        CONGRESS.take(wait=True, max_wait=120)
    except Blocked:
        stale = store.cache_get(key, None)
        if stale:
            return json.loads(stale[0])
        raise
    t0 = time.time()
    try:
        status, ctype, body = loc._http_get(clean + "&api_key=" + k)
    except Exception as e:
        stale = store.cache_get(key, None)
        if stale:
            return json.loads(stale[0])
        raise CongressError("Congress.gov did not answer: " + str(e).replace(k, "<key>")) from None
    write_log(f"GET {key} -> {status} {len(body):,} bytes in {round(time.time() - t0, 2)}s")
    if status == 429:
        raise CONGRESS.block("HTTP 429")
    if status == 403:
        raise CongressError("Congress.gov turned the key down (403).")
    if status == 404:
        raise CongressError("Congress.gov has no such record.")
    if status >= 400:
        raise CongressError(f"Congress.gov answered {status}.")
    try:
        data = json.loads(body)
    except ValueError:
        raise CongressError("Congress.gov's answer could not be read.") from None
    store.cache_put(key, body)
    return data


# -- shaping ---------------------------------------------------------------------------------------

def _text_of_html(s: str) -> list[str]:
    s = re.sub(r"(?i)</p>|<br\s*/?>|</li>|</h\d>", "\n", str(s or ""))
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return [re.sub(r"\s+", " ", p).strip() for p in s.split("\n") if p.strip()]


def _cite(congress: int | str, btype: str, number: int | str) -> str:
    return f"{TYPE_LABEL.get(str(btype).lower(), str(btype).upper())} {number} ({congress}th Congress)"


def _bill_row(b: dict) -> dict:
    btype = str(b.get("type") or "").lower()
    la = b.get("latestAction") or {}
    return {
        "kind": "bill",
        "congress": b.get("congress"),
        "type": btype,
        "number": str(b.get("number") or ""),
        "cite": _cite(b.get("congress"), btype, b.get("number")),
        "title": str(b.get("title") or "(no title)"),
        "latest": (la.get("actionDate") or "") + (" · " + la["text"] if la.get("text") else ""),
        "updated": str(b.get("updateDate") or "")[:10],
        "chamber": b.get("originChamber") or "",
    }


def bill(congress: int, btype: str, number: int, refresh: bool = False) -> dict:
    btype = re.sub(r"[^a-z]", "", str(btype).lower())
    if btype not in TYPE_LABEL:
        raise CongressError("Not a bill type: " + str(btype))
    base = f"bill/{int(congress)}/{btype}/{int(number)}"
    b = (get(base, BILL_TTL, refresh).get("bill") or {})
    if not b:
        raise CongressError("Congress.gov has no such bill.")
    out = _bill_row(b)
    sponsors = []
    for s in b.get("sponsors") or []:
        sponsors.append({"name": s.get("fullName") or "", "id": s.get("bioguideId") or "",
                         "party": s.get("party") or "", "state": s.get("state") or ""})
    out.update({
        "introduced": b.get("introducedDate") or "",
        "policy": (b.get("policyArea") or {}).get("name") or "",
        "sponsors": sponsors,
        "laws": [f"{'Public' if str(x.get('type','')).lower().startswith('pub') else 'Private'} Law {x.get('number')}"
                 for x in b.get("laws") or []],
        "web": b.get("legislationUrl") or f"https://www.congress.gov/bill/{congress}th-congress/",
        "counts": {k: (b.get(k) or {}).get("count") for k in ("actions", "cosponsors", "amendments", "committees",
                                                             "relatedBills", "summaries", "textVersions", "subjects")
                   if isinstance(b.get(k), dict)},
    })
    # the parts that live behind their own address: each one request, each cached
    def part(path: str, key: str | None = None, **params) -> dict:
        # key: the bill's own field that counts this part (textVersions lives at /text)
        info = b.get(key or path)
        if not isinstance(info, dict) or not (info.get("count") or 0):
            return {}
        try:
            return get(f"{base}/{path}", BILL_TTL, refresh, **params)
        except CongressError as e:
            write_log(f"{base}/{path}: {e}")
            return {}
    summaries = part("summaries").get("summaries") or []
    summaries.sort(key=lambda s: str(s.get("updateDate") or ""), reverse=True)
    out["summary"] = {"label": summaries[0].get("actionDesc") or "", "date": summaries[0].get("actionDate") or "",
                      "text": _text_of_html(summaries[0].get("text") or "")} if summaries else None
    acts = part("actions", limit=250).get("actions") or []
    out["actions"] = [{"date": a.get("actionDate") or "", "text": a.get("text") or "",
                       "chamber": (a.get("sourceSystem") or {}).get("name") or ""} for a in acts]
    texts = []
    for tv in part("text", "textVersions").get("textVersions") or []:
        for f in tv.get("formats") or []:
            texts.append({"version": tv.get("type") or "", "date": str(tv.get("date") or "")[:10],
                          "format": f.get("type") or "", "url": f.get("url") or ""})
    out["texts"] = texts
    subj = part("subjects").get("subjects") or {}
    out["subjects"] = [s.get("name") for s in (subj.get("legislativeSubjects") or []) if s.get("name")]
    related = []
    if (b.get("relatedBills") or {}).get("count"):
        try:
            for r in get(f"{base}/relatedbills", BILL_TTL, refresh, limit=100).get("relatedBills") or []:
                if r.get("type") and r.get("number"):
                    row = _bill_row(r)
                    row["relation"] = "; ".join(d.get("type") or "" for d in (r.get("relationshipDetails") or []) if d.get("type"))
                    related.append(row)
        except CongressError as e:
            write_log(f"{base}/relatedbills: {e}")
    out["related"] = related
    cos = part("cosponsors", limit=250).get("cosponsors") or []
    out["cosponsors"] = [{"name": c.get("fullName") or "", "id": c.get("bioguideId") or "",
                          "party": c.get("party") or "", "state": c.get("state") or "",
                          "date": c.get("sponsorshipDate") or ""} for c in cos]
    return out


def law(congress: int, number: int, refresh: bool = False) -> dict:
    data = get(f"law/{int(congress)}/pub/{int(number)}", BILL_TTL, refresh)
    b = data.get("bill") or {}
    if not b:
        raise CongressError(f"Congress.gov has no Public Law {congress}-{number}.")
    return bill(int(b.get("congress") or congress), str(b.get("type") or ""), int(b.get("number")), refresh)


def recent_bills(refresh: bool = False) -> list[dict]:
    """The 250 bills of the current Congress that Congress.gov updated last."""
    data = get(f"bill/{current_congress()}", LIST_TTL, refresh, limit=250, sort="updateDate+desc")
    return [_bill_row(b) for b in data.get("bills") or []]


def members(include_former: bool = False, refresh: bool = False) -> list[dict]:
    out: list[dict] = []
    offset = 0
    while True:
        params = {"limit": 250, "offset": offset}
        if not include_former:
            params["currentMember"] = "true"
        data = get("member", MEMBERS_TTL, refresh, **params)
        rows = data.get("members") or []
        for m in rows:
            terms = (m.get("terms") or {}).get("item") or []
            chambers = sorted({t.get("chamber", "") for t in terms if t.get("chamber")})
            years = [t.get("startYear") for t in terms if t.get("startYear")] + [t.get("endYear") for t in terms if t.get("endYear")]
            out.append({
                "kind": "member",
                "id": m.get("bioguideId") or "",
                "name": m.get("name") or "",
                "party": m.get("partyName") or "",
                "state": m.get("state") or "",
                "district": m.get("district"),
                "chambers": chambers,
                "years": f"{min(years)}-{max(years) if any(t.get('endYear') for t in terms) else 'now'}" if years else "",
                "image": ((m.get("depiction") or {}).get("imageUrl") or ""),
            })
        nxt = (data.get("pagination") or {}).get("next")
        offset += 250
        if not nxt or not rows or offset > 4000:
            break
    return out


def member(bioguide: str, refresh: bool = False) -> dict:
    bioguide = re.sub(r"[^A-Za-z0-9]", "", str(bioguide or ""))
    m = (get(f"member/{bioguide}", MEMBERS_TTL, refresh).get("member") or {})
    if not m:
        raise CongressError("Congress.gov has no such member.")
    terms = []
    for t in (m.get("terms") or [])[:60]:
        terms.append({"chamber": t.get("chamber") or "", "congress": t.get("congress"), "state": t.get("stateCode") or "",
                      "district": t.get("district"), "start": t.get("startYear"), "end": t.get("endYear")})
    try:
        spons = get(f"member/{bioguide}/sponsored-legislation", BILL_TTL, refresh, limit=100).get("sponsoredLegislation") or []
    except CongressError:
        spons = []
    bills = []
    for b in spons:
        if not b.get("type") or not b.get("number"):
            continue
        row = _bill_row(b)
        bills.append(row)
    return {
        "kind": "member",
        "id": bioguide,
        "name": m.get("directOrderName") or m.get("invertedOrderName") or "",
        "party": ((m.get("partyHistory") or [{}])[-1]).get("partyName") or "",
        "state": m.get("state") or "",
        "born": m.get("birthYear") or "",
        "died": m.get("deathYear") or "",
        "image": ((m.get("depiction") or {}).get("imageUrl") or ""),
        "website": m.get("officialWebsiteUrl") or "",
        "terms": terms,
        "sponsored": bills,
        "counts": {"sponsored": (m.get("sponsoredLegislation") or {}).get("count"),
                   "cosponsored": (m.get("cosponsoredLegislation") or {}).get("count")},
        "web": f"https://www.congress.gov/member/{re.sub(r'[^a-z0-9]+', '-', (m.get('directOrderName') or '').lower()).strip('-')}/{bioguide}",
    }


def search(q: str, include_former: bool = False, refresh: bool = False) -> dict:
    q = str(q or "").strip()
    m = CITE.match(q)
    if m:
        congress = int(m.group(1) or m.group(4) or current_congress())
        btype = re.sub(r"[^a-z]", "", m.group(2).lower())
        out = {"kind": "bill", "q": q, "bill": bill(congress, btype, int(m.group(3)), refresh)}
    else:
        m = LAW.match(q)
        if m:
            out = {"kind": "bill", "q": q, "bill": law(int(m.group(1)), int(m.group(2)), refresh)}
        else:
            words = [w for w in re.split(r"\s+", q.lower()) if w]
            bills = recent_bills(refresh)
            if words:
                bills = [b for b in bills if all(w in (b["title"] + " " + b["cite"]).lower() for w in words)]
                people = [p for p in members(include_former, refresh)
                          if all(w in (p["name"] + " " + p["state"] + " " + p["party"]).lower() for w in words)]
            else:
                people = []
            out = {"kind": "list", "q": q, "bills": bills, "members": people[:200], "former": include_former}
    label = q or "Newest bills"
    sig = loc.signature("congress", "congress", {"q": [q], "former": [str(include_former)]})
    hits = 1 if out["kind"] == "bill" else len(out["bills"]) + len(out["members"])
    store.save_search(sig, "congress", "congress", {"q": [q], "former": [str(include_former).lower()]}, label, hits)
    out["sig"] = sig
    out["label"] = label
    return out


def dispatch(sub: str, body: dict) -> dict:
    refresh = bool(body.get("refresh"))
    if sub == "search":
        return search(str(body.get("q") or ""), bool(body.get("former")), refresh)
    if sub == "bill":
        return {"kind": "bill", "bill": bill(int(body.get("congress")), str(body.get("type")), int(body.get("number")), refresh)}
    if sub == "member":
        return {"kind": "member", "member": member(str(body.get("id") or ""), refresh)}
    raise CongressError("No such Congress.gov call: " + sub)
