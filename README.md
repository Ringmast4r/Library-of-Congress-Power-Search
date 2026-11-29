<div align="center">

<img src="docs/globe.gif" alt="The Net // Works globe turning beside the LOC // Power Search wordmark, recorded from the real window" width="420">

**LOC // Power Search** · the Library of Congress digital collections and Congress.gov, from a desktop window · 0.1.1

[![Windows](https://img.shields.io/badge/Windows-one--file_EXE-CC0000?style=for-the-badge&labelColor=000000&logo=windows&logoColor=white)](#install)
[![Limits](https://img.shields.io/badge/loc.gov-16_of_20_asks_a_minute-000000?style=for-the-badge&labelColor=000000)](#inside-locgovs-limits)
[![Saved](https://img.shields.io/badge/Every_answer-kept_on_disk-CC0000?style=for-the-badge&labelColor=000000)](#why-it-is-faster)
[![No port](https://img.shields.io/badge/Local-no_web_port-000000?style=for-the-badge&labelColor=000000)](#how-it-is-built)
[![Tests](https://img.shields.io/badge/Tests-28_passing-CC0000?style=for-the-badge&labelColor=000000&logo=pytest&logoColor=white)](./tests)

<img src="assets/globe-tile-256.png" alt="The Net // Works globe on a white tile: the shortcut and tray icon" width="120">

</div>

---

## `> what_is_this`

```bash
you@loc:~$ cat loc-power-search.txt

  PURPOSE:   search the Library of Congress digital collections without loc.gov's slow pages
  ONE ASK:   up to 1,000 results, then filter, sort and page through them here at once
  FACETS:    loc.gov's own (format, dates, collection, subject, place, contributor, language), with counts
  KEPT:      every answer and every picture saved on this computer; run it again, it opens at once
  LIMITS:    stays under loc.gov's 20 asks a minute; after a block it sends nothing for the hour
  CONGRESS:  bills, public laws and members from Congress.gov (needs your own api.data.gov key)
  NETWORK:   only loc.gov, tile.loc.gov and api.congress.gov. No web port, no telemetry
  STATUS:    [ 0.1.1 ]  Windows 10 and 11
```

> Not affiliated with or endorsed by the Library of Congress.

---

## Why it is faster

loc.gov is the slow part, not the browser. On 28 November 2026 the same search ("lighthouse") took
**12 to 40 seconds** through the all-in-one `/search/` endpoint and anywhere from **1.5 to 40 seconds**
through `/photos/`. Nothing on this side can make loc.gov answer sooner, so the app makes you wait for it
as rarely as possible:

| What | How |
|:--|:--|
| Ask once, use many times | Every answer is saved (SQLite). A search opens from the saved copy for a day, an item for a month; Refresh asks again. When loc.gov fails, the last copy opens. |
| Big pages | One ask brings up to 1,000 results. The filter box and Pictures only work on what is loaded, with no new ask. |
| The fast doors | Photos, Maps, Newspapers, Manuscripts, Books, Audio, Film and Video, Notated Music and Web Archives each have their own loc.gov endpoint, which usually answers sooner than `/search/`. |
| Ahead of you | When there is room under the limit, the next page is fetched while you look at this one. |
| Pictures once | Thumbnails and large pictures are fetched by the app, once, and kept on disk. |
| No frozen window | A live line shows the seconds and, when the app is waiting its turn, how long. |

## Inside loc.gov's limits

loc.gov's [published limits](https://www.loc.gov/apis/json-and-yaml/working-within-limits/): the JSON
API takes **20 requests a minute** and the picture servers **150**. Past that you get a 429 or a CAPTCHA
page and a **one-hour block**, and the hour starts again with every request made during it.

- The app's governor allows **16** a minute for the API and **110** for pictures. The count shows at the
  foot of the rail.
- After a 429 or a CAPTCHA page the app sends **nothing** to that service until the hour is up, and tells
  you when that is. Saved searches and items still open.
- The page never loads a picture from loc.gov itself. A gallery scrolled fast would ask for hundreds a
  minute; instead the window asks the engine for the pictures it is showing, newest first, and the engine
  keeps inside the limit.

## What it does

- **Search** the collections with a format, a date range, an order and a page size (25 to 1,000).
- **Facets**: loc.gov's own facets for the search, with counts. One click narrows; the filters that are on
  show as pills above the results, and a click takes one off.
- **Gallery or list**, a size slider for the gallery, the filter box, Pictures only, Load the next page.
- **An item**, in the window: the picture (the large size when loc.gov keeps one) and its other pictures,
  the summary, contributors and subjects (a click searches for one), every field, the resource pages and
  files, Cite this, Before and After through the results, Keep.
- **Recent searches** in the rail, **Kept** items, **Export CSV** of the results or the kept items.
- **Congress.gov**: a bill by citation (`HR 815`, `S 25 118th`, `H.Res. 5`) with its summary, actions, text
  versions, cosponsors, subjects and related bills; a public law (`PL 118-50`); a member by name, current
  or everyone since 1789, with their terms and sponsored bills; the current Congress's newest bills.
  Congress.gov's API has no word search, so these are lookups.

## Install

Windows 10 or 11 with the Edge WebView2 runtime (Windows 11 has it).

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest tests          # no build without a pass
.venv\Scripts\python scripts\make_icon.py     # icons from assets\
.venv\Scripts\python scripts\build_exe.py     # LOC-Power-Search.exe + shortcuts
```

`run.py` opens the window from the source; `run.py search lighthouse --format photos` and
`run.py congress "HR 815 118th"` answer in the terminal.

### The Congress.gov key

Congress.gov needs a free key from [api.data.gov](https://api.data.gov/signup/). Put it alone in
`local\congress_api_key.txt` before building; the build puts it inside the EXE. `local\` is in
`.gitignore`, and an EXE built with a key is for your own computer: do not share it. loc.gov itself needs
no key.

## How it is built

| Part | What |
|:--|:--|
| `src/locsearch/loc.py` | loc.gov: search, facets, items, the saved-copy fallback |
| `src/locsearch/congress.py` | Congress.gov lookups; the key goes only to api.congress.gov and never into a cache key, a log or an error |
| `src/locsearch/governor.py` | the per-service rate and the one-hour block, remembered across restarts |
| `src/locsearch/thumbs.py` | pictures fetched once inside the limit, kept on disk, handed to the page as `file:///` |
| `src/locsearch/store.py` | SQLite: saved answers, recent searches, kept items |
| `src/locsearch/server.py` | the engine's routes, reached through pywebview's `js_api` bridge (no web server, no port) |
| `public/` | the window: house `style.css` + `loc.css`, `app.js`, the live globe (`globe.js`) |
| `packager/`, `scripts/build_exe.py` | the one-file EXE (PyInstaller) with its version resource and shortcuts |
| `tests/` | pytest against saved answers; no test touches the network |

Data lives in `%LOCALAPPDATA%\LOCPowerSearch` (`data\loc.sqlite`, `data\thumbs\`). Settings can clear it.

## History

0.1.0 replaces the Electron app this repository held up to v1.2.0 (tag `v1.2.0`). See
[CHANGELOG.md](CHANGELOG.md).

---

<div align="center">

Built by Net Works Lab LLC · MIT License · Not affiliated with the Library of Congress

</div>
