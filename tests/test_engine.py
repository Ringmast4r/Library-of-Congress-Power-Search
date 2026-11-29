from __future__ import annotations

import json
import time

import pytest

from locsearch import congress, governor, loc, server, store, thumbs
from locsearch.governor import Blocked, Governor


# -- the governor ---------------------------------------------------------------------------------

def test_governor_stops_at_its_rate():
    g = Governor("test", 3)
    assert all(g.take(wait=False) for _ in range(3))
    assert g.take(wait=False) is False
    assert g.used() == 3 and g.room() == 0
    assert 0 < g.next_free_in() <= 60


def test_governor_block_is_remembered_and_refuses():
    g = Governor("test", 5, "block_until", block_seconds=600)
    err = g.block("HTTP 429")
    assert isinstance(err, Blocked) and g.blocked()
    with pytest.raises(Blocked):
        g.take(wait=False)
    # a second governor reading the same setting (the app opened again) is blocked too
    assert Governor("again", 5, "block_until").blocked()
    g.clear_block()
    assert g.take(wait=False)


def test_published_limits_keep_a_margin():
    assert governor.LOC.per_minute < 20       # loc.gov: 20 a minute
    assert governor.IMAGES.per_minute < 150   # picture servers: 150 a minute


# -- loc.gov shaping --------------------------------------------------------------------------------

def test_cache_key_ignores_order_and_the_key():
    a = loc.cache_key("https://www.loc.gov/photos/?q=x&fo=json&c=5")
    b = loc.cache_key("https://www.loc.gov/photos/?c=5&fo=json&q=x&api_key=SECRET")
    assert a == b and "SECRET" not in b


def test_clean_params_drops_the_engines_own():
    p = loc.clean_params({"q": "lighthouse", "fo": ["yaml"], "c": "9", "fa": ["subject:maine", ""], "bad key": "x"})
    assert p == {"q": ["lighthouse"], "fa": ["subject:maine"]}


def test_format_without_its_own_door_goes_through_search():
    ep, p = loc.resolve_endpoint("periodicals", {"q": ["x"]})
    assert ep == "search" and "original-format:periodical" in p["fa"]
    ep, p = loc.resolve_endpoint("photos", {"q": ["x"]})
    assert ep == "photos" and "fa" not in p
    with pytest.raises(loc.LocError):
        loc.resolve_endpoint("../etc", {})


def test_search_url_asks_only_for_what_the_window_shows():
    url = loc.search_url("maps", {"q": ["boston"]}, page=2, per=250)
    assert url.startswith("https://www.loc.gov/maps/?")
    assert "c=250" in url and "sp=2" in url and "fo=json" in url and "at=results%2Cpagination%2Cfacets" in url


def test_slim_result_and_item_url():
    r = loc.slim({
        "id": "http://www.loc.gov/item/2003557451/", "url": "//www.loc.gov/item/2003557451/",
        "title": ["  A   lighthouse "], "date": "1920-01-01", "image_url": ["https://tile.loc.gov/a.jpg#h=150&w=100"],
        "original_format": ["photo, print, drawing"], "subject": ["lighthouses"], "description": ["one", "two"],
    })
    assert r["title"] == "A lighthouse" and r["images"] == ["https://tile.loc.gov/a.jpg"]
    assert r["item"] == "https://www.loc.gov/item/2003557451/" and r["description"] == "one two"
    assert loc.item_url("//lccn.loc.gov/2003557451") == "https://www.loc.gov/item/2003557451/"


def test_facets_carry_their_on_and_off_searches():
    groups = loc.slim_facets([
        {"type": "subject", "filters": [
            {"title": "lighthouses", "count": 12, "on": "https://www.loc.gov/photos/?fa=subject:lighthouses&fo=json&q=x&c=5", "off": None},
            {"title": "maine", "count": 3, "on": None, "off": "https://www.loc.gov/photos/?fo=json&q=x"},
        ]},
        {"type": "original-format", "filters": [{"title": "map", "count": 1, "on": "https://www.loc.gov/search/?fa=original-format:map&q=x"}]},
    ])
    assert [g["type"] for g in groups] == ["original-format", "subject"]   # house order
    sub = groups[1]["filters"]
    assert sub[0]["on"] == {"endpoint": "photos", "params": {"fa": ["subject:lighthouses"], "q": ["x"]}}
    assert sub[1]["selected"] is True and sub[1]["off"]["params"] == {"q": ["x"]}


def test_search_uses_the_saved_answer(monkeypatch, no_network):
    body = {"pagination": {"of": 2, "total": 1}, "results": [{"id": "i1", "title": "One"}, {"id": "i2", "title": "Two"}],
            "facets": []}
    url = loc.search_url("photos", {"q": ["x"]}, 1, 100)
    store.cache_put(loc.cache_key(url), json.dumps(body).encode())
    out = loc.search("photos", {"q": ["x"]}, page=1, per=100)
    assert out["cached"] is True and out["hits"] == 2 and [r["title"] for r in out["results"]] == ["One", "Two"]
    assert store.searches()[0]["label"].startswith('"x"')


def test_blocked_falls_back_to_any_saved_copy(monkeypatch, no_network):
    url = loc.search_url("photos", {"q": ["y"]}, 1, 100)
    store.cache_put(loc.cache_key(url), json.dumps({"results": [], "pagination": {"of": 0}}).encode())
    monkeypatch.setattr(store, "cache_get", (lambda orig: (lambda k, age: None if age is not None else orig(k, None)))(store.cache_get))
    governor.LOC.block("test")
    try:
        out = loc.search("photos", {"q": ["y"]})
        assert out["stale"] is True
        with pytest.raises(Blocked):
            loc.search("photos", {"q": ["never asked"]})
    finally:
        governor.LOC.clear_block()


# -- Congress.gov -----------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expect", [
    ("HR 815", (None, "hr", "815", None)),
    ("H.R. 815 118th", (None, "h.r.", "815", "118")),
    ("118th s. 25", ("118", "s.", "25", None)),
    ("H.J.Res. 7", (None, "h.j.res.", "7", None)),
    ("hconres 14 (119th Congress)", (None, "hconres", "14", "119")),
])
def test_bill_citations(text, expect):
    m = congress.CITE.match(text)
    assert m and (m.group(1), m.group(2).lower().replace(" ", ""), m.group(3), m.group(4)) == expect


def test_public_law_and_names():
    assert congress.LAW.match("PL 118-50").groups() == ("118", "50")
    assert congress.LAW.match("Public Law 117-2").groups() == ("117", "2")
    assert congress.CITE.match("Pelosi") is None and congress.LAW.match("Pelosi") is None


def test_current_congress():
    assert congress.current_congress(2026) == 119 and congress.current_congress(2023) == 118


def test_congress_key_never_reaches_the_cache_or_errors(monkeypatch, tmp_path):
    keyfile = tmp_path / "k.txt"
    keyfile.write_text("SECRETKEY123\n")
    monkeypatch.setattr(congress.paths, "KEY_FILE", keyfile)
    seen = {}

    def fake_get(url, accept="application/json"):
        seen["url"] = url
        return 200, "application/json", b'{"bill": {"title": "t"}}'

    monkeypatch.setattr(loc, "_http_get", fake_get)
    congress.get("bill/119/hr/1", 60)
    assert "api_key=SECRETKEY123" in seen["url"]
    with store._LOCK:
        keys = [r[0] for r in store._conn().execute("SELECT key FROM http_cache")]
    assert keys and all("SECRETKEY123" not in k for k in keys)

    def boom(url, accept="application/json"):
        raise OSError("failed for " + url)

    monkeypatch.setattr(loc, "_http_get", boom)
    with pytest.raises(congress.CongressError) as e:
        congress.get("bill/119/hr/2", 60)
    assert "SECRETKEY123" not in str(e.value)


# -- the engine's doors -------------------------------------------------------------------------------

def test_health_and_unknown():
    code, body = server.dispatch("GET", "/api/health")
    assert code == 200 and body["ok"]
    assert server.dispatch("GET", "/api/nope")[0] == 404


def test_open_only_loc_and_congress(monkeypatch):
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", lambda u: opened.append(u))
    assert server.dispatch("POST", "/api/open", {"url": "https://www.loc.gov/item/1/"})[0] == 200
    assert server.dispatch("POST", "/api/open", {"url": "https://www.congress.gov/bill/1"})[0] == 200
    assert server.dispatch("POST", "/api/open", {"url": "https://evil.example/loc.gov"})[0] == 400
    assert server.dispatch("POST", "/api/open", {"url": "file:///C:/Windows"})[0] == 400
    assert opened == ["https://www.loc.gov/item/1/", "https://www.congress.gov/bill/1"]


def test_pictures_only_from_loc_and_congress():
    assert thumbs.allowed("https://tile.loc.gov/storage-services/a.jpg")
    assert thumbs.allowed("https://www.congress.gov/img/member/x.jpg")
    assert not thumbs.allowed("http://tile.loc.gov/a.jpg")
    assert not thumbs.allowed("https://loc.gov.evil.example/a.jpg")


def test_keep_and_history_round_trip():
    code, body = server.dispatch("POST", "/api/keep", {"rec": {"id": "x1", "title": "One", "images": []}})
    assert code == 200 and body["kept"][0]["id"] == "x1"
    assert server.dispatch("POST", "/api/unkeep", {"id": "x1"})[1]["kept"] == []
    store.save_search("s1", "loc", "photos", {"q": ["a"]}, "a", 3)
    store.save_search("s1", "loc", "photos", {"q": ["a"]}, "a", 4)
    h = store.searches()
    assert len(h) == 1 and h[0]["runs"] == 2 and h[0]["hits"] == 4
    assert server.dispatch("POST", "/api/forget", {"sig": "s1"})[1]["history"] == []


def test_blocked_is_a_plain_answer():
    governor.LOC.block("test")
    try:
        code, body = server.dispatch("POST", "/api/search", {"endpoint": "photos", "params": {"q": ["z"]}})
        assert code == 429 and body["blocked"] and "minute" in body["error"]
    finally:
        governor.LOC.clear_block()


# -- pictures: sizes ------------------------------------------------------------------------------------

def test_pictures_sorted_smallest_first_without_size_marks():
    urls = ["https://tile.loc.gov/storage-services/service/pnp/cph/3a30000/3a36000/3a36900/3a36925r.jpg#h=420&w=314",
            "https://tile.loc.gov/storage-services/service/pnp/cph/3a30000/3a36000/3a36900/3a36925_150px.jpg#h=150&w=112",
            "https://tile.loc.gov/storage-services/service/pnp/cph/3a30000/3a36000/3a36900/3a36925t.gif#h=150&w=112"]
    out = loc._by_size(urls)
    assert out[0].endswith("_150px.jpg") and out[-1].endswith("r.jpg") and not any(u.endswith(".gif") for u in out)


def test_bigger_names_the_large_sizes_first():
    u = "https://tile.loc.gov/storage-services/service/pnp/ppmsca/09000/09074_150px.jpg#h=121&w=150"
    assert loc.bigger(u) == [
        "https://tile.loc.gov/storage-services/service/pnp/ppmsca/09000/09074v.jpg",
        "https://tile.loc.gov/storage-services/service/pnp/ppmsca/09000/09074r.jpg",
        "https://tile.loc.gov/storage-services/service/pnp/ppmsca/09000/09074_150px.jpg",
    ]
    iiif = "https://tile.loc.gov/image-services/iiif/service:gmd:gmd3:g3700:ct000001/full/pct:12.5/0/default.jpg"
    assert loc.bigger(iiif)[0].endswith("/full/pct:50/0/default.jpg") and loc.bigger(iiif)[-1] == iiif
    assert loc.bigger("https://www.loc.gov/static/x.png") == ["https://www.loc.gov/static/x.png"]


def test_bill_text_versions_are_read(monkeypatch, tmp_path):
    keyfile = tmp_path / "k.txt"
    keyfile.write_text("K\n")
    monkeypatch.setattr(congress.paths, "KEY_FILE", keyfile)
    answers = {
        "/v3/bill/118/hr/815": {"bill": {"congress": 118, "type": "HR", "number": "815", "title": "T",
                                         "textVersions": {"count": 1}, "actions": {"count": 0}}},
        "/v3/bill/118/hr/815/text": {"textVersions": [{"type": "Enrolled Bill", "date": "2024-04-24T04:00:00Z",
                                                       "formats": [{"type": "PDF", "url": "https://www.congress.gov/x.pdf"}]}]},
    }

    def fake_get(url, accept="application/json"):
        from urllib.parse import urlparse
        return 200, "application/json", json.dumps(answers[urlparse(url).path]).encode()

    monkeypatch.setattr(loc, "_http_get", fake_get)
    b = congress.bill(118, "hr", 815)
    assert b["texts"] == [{"version": "Enrolled Bill", "date": "2024-04-24", "format": "PDF", "url": "https://www.congress.gov/x.pdf"}]


def test_tile_picture_prefers_the_sharper_small_one():
    base = "https://tile.loc.gov/storage-services/service/pnp/cph/3a30000/3a36000/3a36900/3a36925"
    urls = [base + "_150px.jpg#h=150&w=112", base + "t.gif#h=150&w=112", base + "r.jpg#h=420&w=314"]
    assert loc.tile_picture(urls) == base + "r.jpg"
    assert loc.tile_picture([base + "_150px.jpg"]) == base + "_150px.jpg"
    assert loc.tile_picture([]) == ""
