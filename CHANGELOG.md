# Changelog

## 0.1.1 (2026-11-28)

- The shortcut and tray icon is the Net // Works globe on a white tile (the owner's pick), in place of Thoth.
  The tile keeps the dark globe visible on a black desktop and a dark taskbar.
- Repository history re-authored to GitHub's private noreply address (every commit's files unchanged).

## 0.1.0 (2026-11-28)

Rebuilt from the ground up as a house desktop tool. The version starts again at 0.1.0 (VERSIONING-MEMORANDUM,
section 5A: never in a store); the Electron app it replaces was 1.2.0 and had no updater, so nothing
compares the two numbers.

- **One-file Windows EXE** (17.7 MB, was a 254 MB Electron folder). Python engine, Edge WebView2 window,
  no local web port: the page talks to the engine through pywebview's bridge.
- **House UI.** The rail on the left with the spinning Net // Works globe, light and dark, the rail hides,
  Log and Settings at its foot, red only for errors and blocks. Thoth (icon-demos) on the shortcut and tray
  (replaced by the globe in 0.1.1).
- **Built for loc.gov's limits** (20 asks a minute, an hour's block past that). A governor keeps the app
  at 16 a minute and shows its count; after a 429 or a CAPTCHA page it sends nothing until the hour is up
  and opens saved copies instead.
- **Every answer kept on disk** (SQLite). A search or an item opened again costs no ask: searches for a
  day, items for a month, Refresh asks again. When loc.gov fails, the last saved copy opens.
- **Pictures through the engine**, fetched once inside the picture servers' limit and kept on disk; the
  item view tries the large (v.jpg, about 1,024 px) and medium sizes before the thumbnail.
- **Faster formats.** Photos, Maps, Newspapers, Manuscripts, Books, Audio, Film and Video, Notated Music and
  Web Archives use their own loc.gov endpoints; the rest go through the all-in-one search with a facet.
- **Facets** from loc.gov's own answer (format, availability, dates, collection, subject, place,
  contributor, language) with counts, one click to narrow or widen; the filters on show as pills.
- **Up to 1,000 results an ask**, then an instant filter box and Pictures only over what is loaded,
  gallery (size slider) or list, Load the next page, the next page fetched ahead when there is room.
- **Item view** in the window: the picture and its pages, summary, contributors and subjects (click to
  search), every field, the resource pages and files, Cite this, Before / After, Keep.
- **Recent searches** in the rail, **Kept** items, **Export CSV** of the results or the kept items.
- **Congress.gov** with the owner's key built in (local file, never in git or a release): a bill by
  citation (HR 815, S 25 118th) with its summary, actions, text versions, cosponsors, subjects and related
  bills; a public law (PL 118-50); members by name (current, or everyone since 1789) with their terms and
  sponsored bills; the current Congress's newest bills.
- The PPOC catalog source of the old app is gone: Prints and Photographs are searched through /photos/.
