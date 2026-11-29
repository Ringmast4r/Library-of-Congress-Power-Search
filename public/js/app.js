/* LOC // Power Search: the window. Every call goes to the engine (js/engine.js); the engine asks
 * loc.gov and Congress.gov inside their limits and keeps every answer and picture on disk. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = document.documentElement;
  const live = !!(window.Engine && Engine.inApp);

  const S = {
    src: "loc",
    formats: [],
    per: 100,
    query: null,          // {endpoint, params}
    info: null,           // the last page loc.gov answered (facets, hits, pages, web, label)
    results: [],          // every result loaded for this search
    shown: [],            // after the filter box and "Pictures only"
    page: 1,
    view: "gallery",
    picsOnly: false,
    keptIds: new Set(),
    kept: [],
    history: [],
    itemIndex: -1,
    itemRec: null,
    item: null,
    itemPage: 0,
    seq: 0,
    busySince: 0,
    status: null,
    cstack: [],           // Congress.gov views, for Back
    cview: null,
    congressNow: 119,
    hasKey: false,
    screen: "welcome",
  };

  /* ---- small helpers ------------------------------------------------------------ */
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  function recall(k, d) { try { const v = localStorage.getItem("lps." + k); return v === null ? d : v; } catch (e) { return d; } }
  function keep(k, v) { try { localStorage.setItem("lps." + k, v); } catch (e) { /* this visit only */ } }
  const fmtN = (n) => (Number(n) || 0).toLocaleString("en-US");
  function clock(epoch) {
    return new Date(epoch * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  }
  function when(epoch) {
    const d = new Date(epoch * 1000), now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    return sameDay ? clock(epoch) : d.toLocaleDateString("en-US", { month: "short", day: "numeric" }) + ", " + clock(epoch);
  }
  function cleanDate(s) { return String(s || "").replace(/-01-01$/, "").replace(/T.*$/, ""); }
  function bytes(n) {
    n = Number(n) || 0;
    if (n < 1024 * 1024) return Math.max(1, Math.round(n / 1024)) + " KB";
    if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " MB";
    return (n / 1024 / 1024 / 1024).toFixed(2) + " GB";
  }
  function plural(n, one, many) { return fmtN(n) + " " + (Number(n) === 1 ? one : many); }
  function formatLabel(key) { const f = S.formats.find((x) => x.key === key); return f ? f.label : key; }
  function openExternal(url) {
    if (!url) return;
    Engine.post("/api/open", { url: url }).catch((e) => flash(e.message));
  }
  function extLink(text, url) {
    const b = el("button", "ext", text);
    b.type = "button";
    b.title = url;
    b.addEventListener("click", () => openExternal(url));
    return b;
  }
  function flash(msg) { $("settings-note").textContent = msg; }

  /* ---- light / dark, the rail ----------------------------------------------------- */
  if (live) Engine.get("/api/theme").then((t) => { root.dataset.theme = t.theme === "dark" ? "dark" : "light"; }).catch(() => {});
  $("theme").addEventListener("click", () => {
    const theme = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = theme;
    if (live) Engine.post("/api/theme", { theme: theme }).catch(() => {});
  });
  function setRail(hidden) {
    document.querySelector(".app").classList.toggle("rail-collapsed", hidden);
    $("btn-show-rail").classList.toggle("hidden", !hidden);
    keep("rail", hidden ? "hidden" : "shown");
  }
  $("btn-hide-rail").addEventListener("click", () => setRail(true));
  $("btn-show-rail").addEventListener("click", () => setRail(false));
  setRail(recall("rail", "shown") === "hidden");

  /* ---- screens ---------------------------------------------------------------------- */
  const SCREENS = ["welcome", "results", "item", "kept", "congress"];
  function screen(name) {
    S.screen = name;
    SCREENS.forEach((s) => $("v-" + s).classList.toggle("hidden", s !== name));
    window.scrollTo(0, 0);
  }

  /* ---- busy: the bar, the seconds ------------------------------------------------- */
  let busyTimer = null;
  function liveLine(section) {
    let line = section.querySelector(".live-line");
    if (!line) {
      line = el("div", "live-line hidden");
      const head = section.querySelector(".dossier-head");
      head.parentNode.insertBefore(line, head.nextSibling);
    }
    return line;
  }
  function busy(on, section, what) {
    clearInterval(busyTimer);
    document.querySelectorAll(".live-line").forEach((l) => l.classList.add("hidden"));
    $("go").disabled = !!on;
    if (!on) {
      $("progress").classList.add("done");
      $("progress-bar").style.width = "0";
      return;
    }
    S.busySince = Date.now();
    $("progress").classList.remove("done");
    const line = liveLine(section);
    line.classList.remove("hidden");
    const tick = () => {
      const s = Math.round((Date.now() - S.busySince) / 1000);
      $("progress-bar").style.width = (90 * (1 - Math.exp(-s / 14))).toFixed(1) + "%";
      let text = what + " · " + s + " s";
      const st = S.status;
      const gov = st && (S.src === "congress" ? st.congress : st.loc);
      if (gov && gov.waiting > 0) text += " · waiting " + Math.ceil(gov.free_in) + " s for a free turn (" + gov.used + " of " + gov.per_minute + " asks this minute)";
      else if (s >= 8 && S.src === "loc") text += " · loc.gov is slow right now; the answer is kept once it comes";
      line.textContent = text;
    };
    tick();
    busyTimer = setInterval(tick, 500);
  }
  function notice(box, msg) {
    box.textContent = "";
    box.classList.toggle("hidden", !msg);
    if (msg) box.appendChild(el("div", "finding", msg));
  }

  /* ---- pictures: asked of the engine, never of loc.gov directly --------------------- */
  const Pics = (function () {
    const ready = {}, failed = {};
    let holders = {}, visible = new Set(), timer = null;
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        const u = e.target.dataset.pic;
        if (!u) return;
        if (e.isIntersecting) visible.add(u); else visible.delete(u);
      });
      kick();
    }, { rootMargin: "500px 0px" });
    function put(box, uri) {
      box.textContent = "";
      const img = new Image();
      img.alt = "";
      img.decoding = "async";
      img.src = uri;
      box.appendChild(img);
      delete box.dataset.pic;
      io.unobserve(box);
    }
    function none(box, why) { box.textContent = ""; box.appendChild(el("span", "ph", why || "No picture")); }
    function attach(box, url) {
      if (!url) { none(box); return; }
      if (ready[url]) { put(box, ready[url]); return; }
      if (failed[url]) { none(box); return; }
      none(box, "Loading");
      box.dataset.pic = url;
      (holders[url] = holders[url] || []).push(box);
      io.observe(box);
    }
    function kick() { if (!timer) timer = setTimeout(pull, 100); }
    function settle(r) {
      Object.keys(r.ready || {}).forEach((u) => {
        ready[u] = r.ready[u];
        (holders[u] || []).forEach((b) => { if (b.isConnected) put(b, ready[u]); });
        delete holders[u];
        visible.delete(u);
      });
      Object.keys(r.failed || {}).forEach((u) => {
        failed[u] = r.failed[u];
        (holders[u] || []).forEach((b) => none(b));
        delete holders[u];
        visible.delete(u);
      });
    }
    function pull() {
      timer = null;
      const want = [];
      visible.forEach((u) => { if (!ready[u] && !failed[u]) want.push(u); });
      if (!want.length || !live) return;
      Engine.post("/api/thumbs", { urls: want.slice(0, 160) }).then((r) => {
        settle(r);
        if (r.waiting > 0) timer = setTimeout(pull, r.blocked_until ? 15000 : 700);
      }).catch(() => { timer = setTimeout(pull, 3000); });
    }
    function reset() { io.disconnect(); visible = new Set(); holders = {}; }
    // one picture, wanted now (the item's big picture)
    function one(url, cb) {
      if (ready[url]) { cb(ready[url]); return; }
      let tries = 0;
      const ask = () => {
        Engine.post("/api/thumbs", { urls: [url] }).then((r) => {
          settle(r);
          if (ready[url]) cb(ready[url]);
          else if (r.failed && r.failed[url]) cb(null, r.failed[url]);
          else if (++tries < 240) setTimeout(ask, 500);
        }).catch((e) => cb(null, e.message));
      };
      ask();
    }
    return { attach: attach, reset: reset, one: one };
  })();

  /* ---- the rail's search box ---------------------------------------------------------- */
  function setSource(src) {
    S.src = src === "congress" ? "congress" : "loc";
    keep("src", S.src);
    document.querySelectorAll(".src-toggle button").forEach((b) => b.classList.toggle("on", b.dataset.src === S.src));
    $("loc-opts").classList.toggle("hidden", S.src !== "loc");
    $("congress-opts").classList.toggle("hidden", S.src !== "congress");
    $("q").placeholder = S.src === "loc" ? "Search the collections" : "HR 815, PL 118-50, or a name";
  }
  document.querySelectorAll(".src-toggle button").forEach((b) => b.addEventListener("click", () => {
    setSource(b.dataset.src);
    if (S.src === "congress") {
      if (S.cview) { screen("congress"); } else { congressHome(); }
    } else if (S.info) screen("results"); else screen("welcome");
    $("q").focus();
  }));

  function railParams() {
    const p = {};
    const q = $("q").value.trim();
    p.q = [q];
    const from = $("date-from").value.trim(), to = $("date-to").value.trim();
    if (from || to) p.dates = [(from || "1000") + "/" + (to || String(new Date().getFullYear()))];
    if ($("sort").value) p.sb = [$("sort").value];
    return p;
  }
  function syncRail(query) {
    const p = query.params || {};
    $("q").value = (p.q || [""])[0] || "";
    const fmt = S.formats.some((f) => f.key === query.endpoint) ? query.endpoint : "search";
    $("format").value = fmt;
    const d = (p.dates || [""])[0] || "";
    const m = /^(\d{3,4})?\/(\d{3,4})?$/.exec(d);
    $("date-from").value = m && m[1] && m[1] !== "1000" ? m[1] : "";
    $("date-to").value = m && m[2] ? m[2] : "";
    $("sort").value = (p.sb || [""])[0] || "";
  }

  $("search-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (S.src === "congress") { congressSearch($("q").value.trim()); return; }
    runSearch({ endpoint: $("format").value || "search", params: railParams() });
  });
  $("per").addEventListener("change", () => {
    S.per = Number($("per").value) || 100;
    Engine.post("/api/per", { per: S.per }).catch(() => {});
    if (S.query && S.src === "loc") runSearch(S.query);
  });

  /* ---- a loc.gov search ------------------------------------------------------------------ */
  function runSearch(query, opts) {
    opts = opts || {};
    const append = !!opts.append;
    const page = append ? S.page + 1 : 1;
    const seq = ++S.seq;
    if (!append) {
      S.query = { endpoint: query.endpoint || "search", params: query.params || {} };
      syncRail(S.query);
      $("r-eyebrow").textContent = formatLabel(S.query.endpoint);
      const q = ((S.query.params.q || [""])[0] || "").trim();
      $("r-title").textContent = q ? "“" + q + "”" : "Everything";
      if (!S.info) { $("r-meta").textContent = ""; }
      notice($("r-notice"), "");
      screen("results");
    }
    $("r-more").disabled = true;
    busy(true, $("v-results"), page > 1 ? "Asking loc.gov for page " + page : "Asking loc.gov");
    markHistoryBusy(true);
    Engine.post("/api/search", { endpoint: S.query.endpoint, params: S.query.params, page: page, per: S.per, refresh: !!opts.refresh })
      .then((r) => {
        if (seq !== S.seq) return;
        S.info = r;
        S.page = r.page;
        S.keptIds = new Set(r.kept_ids || []);
        S.results = append ? S.results.concat(r.results) : r.results;
        if (!append) { Pics.reset(); $("refine").value = ""; }
        paintResultsHead();
        paintFacets();
        paintResults();
        loadHistory();
        keep("last", JSON.stringify(S.query));
      })
      .catch((e) => {
        if (seq !== S.seq) return;
        notice($("r-notice"), e.message);
        if (!append && !S.results.length) { $("grid").textContent = ""; $("r-count").textContent = ""; }
      })
      .finally(() => { if (seq === S.seq) { busy(false); markHistoryBusy(false); $("r-more").disabled = false; } });
  }

  function paintResultsHead() {
    const r = S.info;
    const bits = [plural(r.hits, "result", "results")];
    if (r.stale) bits.push("loc.gov did not answer: the copy saved " + ago(r.age));
    else if (r.cached) bits.push("saved copy, " + ago(r.age));
    else bits.push("loc.gov took " + r.seconds + " s");
    bits.push("page " + fmtN(S.page) + " of " + fmtN(r.pages));
    $("r-meta").textContent = bits.join(" · ");
    $("r-eyebrow").textContent = formatLabel(r.endpoint);
    // the filters that are on, from loc.gov's own facets
    const box = $("r-active");
    box.textContent = "";
    const on = [];
    (r.facets || []).forEach((g) => g.filters.forEach((f) => { if (f.selected && f.off) on.push({ g: g, f: f }); }));
    if (on.length) {
      box.appendChild(el("span", "lab", "Narrowed to"));
      on.forEach((x) => {
        const p = el("button", "pill");
        p.type = "button";
        p.title = "Take this filter off";
        p.appendChild(el("span", "", x.g.label + ": " + x.f.title));
        p.appendChild(el("span", "x", "×"));
        p.addEventListener("click", () => runSearch(x.f.off));
        box.appendChild(p);
      });
    }
    box.classList.toggle("hidden", !on.length);
  }
  function ago(sec) {
    sec = Number(sec) || 0;
    if (sec < 90) return "just now";
    if (sec < 3600) return Math.round(sec / 60) + " min ago";
    if (sec < 48 * 3600) return Math.round(sec / 3600) + " h ago";
    return Math.round(sec / 86400) + " days ago";
  }

  function paintFacets() {
    const box = $("r-facets");
    box.textContent = "";
    const groups = (S.info && S.info.facets) || [];
    if (!groups.length) { box.appendChild(el("div", "facet-empty", "No facets for this search.")); return; }
    groups.forEach((g) => {
      const sec = el("div", "facet");
      sec.appendChild(el("h4", "", g.label));
      const list = el("div");
      const rows = g.filters;
      const LIMIT = 6;
      rows.forEach((f, i) => {
        const b = el("button", "f" + (f.selected ? " on" : ""));
        b.type = "button";
        b.appendChild(el("span", "t", f.title));
        b.appendChild(el("span", "n", fmtN(f.count)));
        b.title = f.selected ? "Take this filter off" : "Narrow to " + f.title;
        if (i >= LIMIT && !f.selected) b.classList.add("hidden", "extra");
        b.addEventListener("click", () => {
          const target = f.selected ? f.off : f.on;
          if (target) runSearch(target);
        });
        list.appendChild(b);
      });
      sec.appendChild(list);
      if (rows.length > LIMIT) {
        const more = el("button", "link-btn more", "More");
        more.type = "button";
        more.addEventListener("click", () => {
          const open = more.textContent === "More";
          list.querySelectorAll(".extra").forEach((x) => x.classList.toggle("hidden", !open));
          more.textContent = open ? "Fewer" : "More";
        });
        sec.appendChild(more);
      }
      box.appendChild(sec);
    });
  }

  function matches(r, words) {
    if (!words.length) return true;
    const hay = (r.title + " " + r.date + " " + r.description + " " + r.subjects.join(" ") + " " + r.contributors.join(" ") +
      " " + r.places.join(" ") + " " + r.partof.join(" ") + " " + r.formats.join(" ")).toLowerCase();
    return words.every((w) => hay.indexOf(w) >= 0);
  }
  function paintResults() {
    const words = $("refine").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    S.shown = S.results.filter((r) => matches(r, words) && (!S.picsOnly || r.images.length));
    const grid = $("grid");
    grid.className = "grid " + S.view;
    grid.textContent = "";
    Pics.reset();
    if (!S.shown.length && S.results.length) grid.appendChild(el("div", "empty-res", "Nothing loaded matches the filter."));
    if (!S.results.length) {
      const box = el("div", "empty-res");
      const q = ((S.query && S.query.params.q) || [""])[0];
      box.appendChild(el("p", "", "loc.gov found nothing" + (q ? " for “" + q + "”" : "") + ". It matches words as typed, so check the spelling."));
      const acts = el("div", "actions");
      if (S.query && S.query.endpoint !== "search") {
        const b = el("button", "ghost", "Search Everything instead");
        b.type = "button";
        b.addEventListener("click", () => runSearch({ endpoint: "search", params: S.query.params }));
        acts.appendChild(b);
      }
      const on = [];
      ((S.info && S.info.facets) || []).forEach((g) => g.filters.forEach((f) => { if (f.selected && f.off) on.push(f); }));
      if (on.length) {
        const b = el("button", "ghost", "Take the filters off");
        b.type = "button";
        b.addEventListener("click", () => runSearch({ endpoint: S.query.endpoint, params: { q: S.query.params.q || [""] } }));
        acts.appendChild(b);
      }
      if (acts.childNodes.length) box.appendChild(acts);
      grid.appendChild(box);
    }
    const frag = document.createDocumentFragment();
    S.shown.forEach((r, i) => frag.appendChild(S.view === "gallery" ? tile(r, i) : row(r, i)));
    grid.appendChild(frag);
    const total = S.info ? S.info.hits : S.results.length;
    let count = (S.shown.length !== S.results.length ? fmtN(S.shown.length) + " shown of " : "") +
      fmtN(S.results.length) + " loaded of " + plural(total, "result", "results");
    $("r-count").textContent = count;
    const more = S.info && S.page < S.info.pages && S.results.length < 100000;
    $("r-more").classList.toggle("hidden", !more);
    if (more) $("r-more").textContent = "Load the next " + fmtN(Math.min(S.per, total - S.results.length)) + "";
    $("size-pick").classList.toggle("hidden", S.view !== "gallery");
  }
  function tile(r, i) {
    const b = el("button", "tile" + (S.keptIds.has(r.id) ? " kept" : ""));
    b.type = "button";
    const pic = el("div", "pic");
    Pics.attach(pic, r.thumb || r.images[0]);
    b.appendChild(pic);
    const cap = el("div", "cap");
    cap.appendChild(el("div", "t", r.title));
    cap.appendChild(el("div", "d", [cleanDate(r.date), r.formats[0]].filter(Boolean).join(" · ")));
    b.appendChild(cap);
    b.title = r.title;
    b.addEventListener("click", () => openItem(i));
    return b;
  }
  function row(r, i) {
    const b = el("button", "row");
    b.type = "button";
    const pic = el("div", "pic");
    Pics.attach(pic, r.thumb || r.images[0]);
    b.appendChild(pic);
    const body = el("div");
    body.appendChild(el("div", "t", r.title));
    body.appendChild(el("div", "m", [cleanDate(r.date), r.formats.join(", "), r.contributors.slice(0, 2).join("; "),
      S.keptIds.has(r.id) ? "KEPT" : ""].filter(Boolean).join(" · ")));
    if (r.description) body.appendChild(el("div", "x", r.description));
    if (r.subjects.length) {
      const tags = el("div", "tags");
      r.subjects.slice(0, 6).forEach((s) => tags.appendChild(el("span", "", s)));
      body.appendChild(tags);
    }
    b.appendChild(body);
    b.addEventListener("click", () => openItem(i));
    return b;
  }

  let refineTimer = null;
  $("refine").addEventListener("input", () => { clearTimeout(refineTimer); refineTimer = setTimeout(paintResults, 120); });
  $("pics-only").addEventListener("click", () => {
    S.picsOnly = !S.picsOnly;
    $("pics-only").setAttribute("aria-pressed", String(S.picsOnly));
    keep("pics", S.picsOnly ? "1" : "0");
    paintResults();
  });
  document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
    S.view = b.dataset.view;
    keep("view", S.view);
    document.querySelectorAll(".seg button").forEach((x) => x.classList.toggle("on", x === b));
    paintResults();
  }));
  $("tile-size").addEventListener("input", () => {
    document.documentElement.style.setProperty("--tile", $("tile-size").value + "px");
    keep("tile", $("tile-size").value);
  });
  $("r-more").addEventListener("click", () => runSearch(S.query, { append: true }));
  $("r-refresh").addEventListener("click", () => { if (S.query) runSearch(S.query, { refresh: true }); });
  $("r-web").addEventListener("click", () => { if (S.info) openExternal(S.info.web); });
  $("r-export").addEventListener("click", () => exportRows(S.shown, S.info ? S.info.label : "loc-results"));

  function exportRows(rows, name) {
    if (!rows || !rows.length) return;
    Engine.post("/api/export", { rows: rows, name: String(name || "loc-results").replace(/[“”"]/g, "") })
      .then((r) => { if (r.saved) flash("Saved " + plural(r.rows, "row", "rows") + " to " + r.path); })
      .catch((e) => flash(e.message));
  }

  /* ---- one item ------------------------------------------------------------------------- */
  function openItem(i, rec) {
    S.itemIndex = typeof i === "number" ? i : -1;
    S.itemRec = rec || S.shown[i];
    if (!S.itemRec) return;
    const r = S.itemRec;
    S.item = null;
    S.itemPage = 0;
    $("i-eyebrow").textContent = (r.formats && r.formats[0]) || "Item";
    $("i-title").textContent = r.title;
    $("i-meta").textContent = cleanDate(r.date);
    $("i-prev").disabled = S.itemIndex <= 0;
    $("i-next").disabled = S.itemIndex < 0 || S.itemIndex >= S.shown.length - 1;
    paintKeep();
    notice($("i-notice"), "");
    $("i-frame").textContent = "";
    $("i-frame").appendChild(el("span", "note", "Loading."));
    $("i-pager").classList.add("hidden");
    ["i-summary-card", "i-who-card", "i-subj-card", "i-rights-card", "i-files-card", "i-cite-card"].forEach((x) => $(x).classList.add("hidden"));
    $("i-fields").textContent = "";
    screen("item");
    const seq = ++S.seq;
    busy(true, $("v-item"), "Asking loc.gov for the item");
    Engine.post("/api/item", { url: r.item || r.url, id: r.id }).then((it) => {
      if (seq !== S.seq) return;
      S.item = it;
      paintItem();
    }).catch((e) => {
      if (seq !== S.seq) return;
      notice($("i-notice"), e.message);
      paintItemFromResult();
    }).finally(() => { if (seq === S.seq) busy(false); });
  }
  function paintItemFromResult() {
    const r = S.itemRec;
    const big = (r.images || [])[(r.images || []).length - 1];
    if (big) showPicture([big]); else { $("i-frame").textContent = ""; $("i-frame").appendChild(el("span", "note", "No picture.")); }
    if (r.description) { $("i-summary").textContent = r.description; $("i-summary-card").classList.remove("hidden"); }
    tags($("i-who"), r.contributors || [], "i-who-card");
    tags($("i-subj"), r.subjects || [], "i-subj-card");
  }
  function paintItem() {
    const it = S.item, r = S.itemRec;
    if (it.missing) {
      notice($("i-notice"), "loc.gov has no item page for this record (a catalog entry with nothing online). Open on loc.gov shows the catalog record.");
      paintItemFromResult();
      return;
    }
    $("i-title").textContent = it.title || r.title;
    const meta = [cleanDate(it.date || r.date), it.call_number ? "Call number " + it.call_number : ""];
    if (it.stale) meta.push("loc.gov did not answer: the copy saved " + ago(it.age));
    else if (it.cached) meta.push("saved copy, " + ago(it.age));
    else meta.push("loc.gov took " + it.seconds + " s");
    $("i-meta").textContent = meta.filter(Boolean).join(" · ");
    if (it.formats && it.formats[0]) $("i-eyebrow").textContent = it.formats[0];
    // the picture, and a pager when the item has more than one
    const pages = it.large && it.large.length ? it.large : (it.images || []).slice(-1).map((u) => [u]);
    S.itemPages = pages;
    if (pages.length) showPage(0); else { $("i-frame").textContent = ""; $("i-frame").appendChild(el("span", "note", "No picture online for this item.")); }
    $("i-summary").textContent = it.summary || r.description || "";
    $("i-summary-card").classList.toggle("hidden", !$("i-summary").textContent);
    tags($("i-who"), it.contributors.length ? it.contributors : (r.contributors || []), "i-who-card");
    tags($("i-subj"), it.subjects.length ? it.subjects : (r.subjects || []), "i-subj-card");
    $("i-rights").textContent = it.rights || "";
    $("i-rights-card").classList.toggle("hidden", !it.rights);
    // every field
    const t = $("i-fields");
    t.textContent = "";
    (it.fields || []).forEach((f) => {
      const tr = el("tr");
      tr.appendChild(el("td", "", f.label));
      const td = el("td");
      f.values.forEach((v) => {
        const line = el("div");
        if (/^https?:\/\//.test(v)) line.appendChild(extLink(v, v)); else line.textContent = v;
        td.appendChild(line);
      });
      tr.appendChild(td);
      t.appendChild(tr);
    });
    // files
    const ft = $("i-files");
    ft.textContent = "";
    (it.files || []).forEach((f) => {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", f.label));
      const td = el("td");
      td.appendChild(extLink(f.url.split("/").pop() || f.url, f.url));
      tr.appendChild(td);
      tr.appendChild(el("td", "num", f.size ? bytes(f.size) : ""));
      ft.appendChild(tr);
    });
    $("i-files-card").classList.toggle("hidden", !(it.files || []).length);
    const cite = $("i-cite");
    cite.textContent = "";
    Object.keys(it.cite || {}).forEach((k) => {
      if (!it.cite[k]) return;
      const d = el("div", "cite-block");
      d.appendChild(el("b", "", k.toUpperCase()));
      d.appendChild(document.createTextNode(it.cite[k]));
      cite.appendChild(d);
    });
    $("i-cite-card").classList.toggle("hidden", !cite.childNodes.length);
  }
  function tags(box, list, card) {
    box.textContent = "";
    list.slice(0, 40).forEach((s) => {
      const b = el("button", "", s);
      b.type = "button";
      b.title = "Search for this";
      b.addEventListener("click", () => {
        setSource("loc");
        const q = s.replace(/,?\s*\d{4}-(\d{4})?.*$/, "").replace(/\s*\(.*\)\s*$/, "").trim();
        $("q").value = q;
        runSearch({ endpoint: S.query ? S.query.endpoint : "search", params: Object.assign(railParams(), { q: [q] }) });
      });
      box.appendChild(b);
    });
    $(card).classList.toggle("hidden", !list.length);
  }
  // cands: the sizes loc.gov keeps for one picture, largest first; the first that comes back is shown
  function showPicture(cands) {
    cands = Array.isArray(cands) ? cands.filter(Boolean) : [cands];
    const frame = $("i-frame");
    frame.textContent = "";
    frame.appendChild(el("span", "note", "Fetching the picture."));
    const want = {};
    S.wantPic = want;
    S.picUrl = cands[0];
    let i = 0, lastWhy = "";
    const next = () => {
      if (S.wantPic !== want) return;
      if (i >= cands.length) {
        frame.textContent = "";
        frame.appendChild(el("span", "note", "The picture could not be fetched" + (lastWhy ? ": " + lastWhy : ".")));
        return;
      }
      const url = cands[i++];
      Pics.one(url, (uri, why) => {
        if (S.screen !== "item" || S.wantPic !== want) return;
        if (!uri) { lastWhy = why || ""; next(); return; }
        S.picUrl = url;
        frame.textContent = "";
        const img = new Image();
        img.alt = S.itemRec ? S.itemRec.title : "";
        img.src = uri;
        img.title = "Open this picture in the browser";
        img.addEventListener("click", () => openExternal(url));
        frame.appendChild(img);
      });
    };
    next();
  }
  function showPage(n) {
    const pages = S.itemPages || [];
    if (!pages.length) return;
    S.itemPage = Math.max(0, Math.min(n, pages.length - 1));
    showPicture(pages[S.itemPage]);
    $("i-pager").classList.remove("hidden");
    $("i-page-label").textContent = pages.length > 1 ? "Picture " + (S.itemPage + 1) + " of " + pages.length : "1 picture";
    $("i-page-prev").disabled = S.itemPage <= 0;
    $("i-page-next").disabled = S.itemPage >= pages.length - 1;
    $("i-page-prev").classList.toggle("hidden", pages.length < 2);
    $("i-page-next").classList.toggle("hidden", pages.length < 2);
  }
  $("i-page-prev").addEventListener("click", () => showPage(S.itemPage - 1));
  $("i-page-next").addEventListener("click", () => showPage(S.itemPage + 1));
  $("i-full").addEventListener("click", () => { if (S.picUrl) openExternal(S.picUrl); });
  $("i-back").addEventListener("click", () => { if (S.backTo === "kept") showKept(); else if (S.info) { screen("results"); } else screen("welcome"); });
  $("i-prev").addEventListener("click", () => { if (S.itemIndex > 0) openItem(S.itemIndex - 1); });
  $("i-next").addEventListener("click", () => { if (S.itemIndex >= 0 && S.itemIndex < S.shown.length - 1) openItem(S.itemIndex + 1); });
  $("i-web").addEventListener("click", () => openExternal((S.item && S.item.web) || (S.itemRec && (S.itemRec.item || S.itemRec.url))));
  function paintKeep() {
    const on = S.itemRec && S.keptIds.has(S.itemRec.id);
    $("i-keep").textContent = on ? "Kept" : "Keep";
    $("i-keep").classList.toggle("on", !!on);
  }
  $("i-keep").addEventListener("click", () => {
    const r = S.itemRec;
    if (!r) return;
    const on = S.keptIds.has(r.id);
    const call = on ? Engine.post("/api/unkeep", { id: r.id }) : Engine.post("/api/keep", { rec: Object.assign({ source: "loc", kind: "item" }, r) });
    call.then((x) => { takeKept(x.kept); paintKeep(); }).catch((e) => notice($("i-notice"), e.message));
  });

  /* ---- kept ------------------------------------------------------------------------------- */
  function takeKept(list) {
    S.kept = list || [];
    S.keptIds = new Set(S.kept.map((k) => k.id));
    $("btn-kept").textContent = "Kept " + S.kept.length;
  }
  function showKept() {
    screen("kept");
    S.backTo = "kept";
    $("k-meta").textContent = S.kept.length ? plural(S.kept.length, "item", "items") + ", saved on this computer" : "Nothing kept yet. Open an item and press Keep.";
    const grid = $("k-grid");
    grid.textContent = "";
    Pics.reset();
    S.kept.forEach((k) => {
      const b = el("button", "tile");
      b.type = "button";
      const pic = el("div", "pic");
      if (k.source === "congress") { pic.appendChild(el("span", "ph", k.kind === "member" ? "Member" : "Bill")); }
      else Pics.attach(pic, k.thumb || (k.images || [])[0]);
      b.appendChild(pic);
      const cap = el("div", "cap");
      cap.appendChild(el("div", "t", k.title));
      cap.appendChild(el("div", "d", [cleanDate(k.date), k.source === "congress" ? "Congress.gov" : (k.formats || [])[0], "kept " + when(k.kept)].filter(Boolean).join(" · ")));
      b.appendChild(cap);
      b.addEventListener("click", () => {
        if (k.source === "congress") {
          setSource("congress");
          if (k.kind === "member") openMember(k.item && k.item.id); else openBill(k.item || {});
        } else { S.backTo = "kept"; openItem(-1, k); }
      });
      grid.appendChild(b);
    });
  }
  $("btn-kept").addEventListener("click", showKept);
  $("k-export").addEventListener("click", () => exportRows(S.kept, "kept-items"));

  /* ---- recent searches ---------------------------------------------------------------------- */
  function loadHistory() {
    Engine.get("/api/history").then((r) => { S.history = r.history || []; paintHistory(); }).catch(() => {});
  }
  function paintHistory() {
    const nav = $("history");
    nav.textContent = "";
    if (!S.history.length) { nav.appendChild(el("div", "note", "Searches show here. Run again, they open from the saved copy.")); return; }
    S.history.forEach((h) => {
      const b = el("button", "scan-item");
      b.type = "button";
      b.dataset.sig = h.sig;
      b.appendChild(el("div", "q", h.label));
      const where = h.source === "congress" ? "Congress.gov" : formatLabel(h.endpoint);
      b.appendChild(el("div", "s", [where, h.hits !== null && h.hits !== undefined ? fmtN(h.hits) : "", when(h.ran)].filter(Boolean).join(" · ")));
      b.title = h.label;
      b.addEventListener("click", () => {
        if (h.source === "congress") {
          setSource("congress");
          $("q").value = (h.params.q || [""])[0] || "";
          $("former").checked = (h.params.former || ["false"])[0] === "true";
          congressSearch($("q").value);
        } else {
          setSource("loc");
          runSearch({ endpoint: h.endpoint, params: h.params });
        }
      });
      nav.appendChild(b);
    });
    paintHistoryOn();
  }
  function paintHistoryOn() {
    const sig = S.src === "loc" ? (S.info && S.info.sig) : (S.cview && S.cview.sig);
    $("history").querySelectorAll(".scan-item").forEach((b) => b.classList.toggle("on", !!sig && b.dataset.sig === sig));
  }
  function markHistoryBusy(on) { if (!on) paintHistoryOn(); }

  /* ---- Congress.gov ------------------------------------------------------------------------ */
  function cHead(eyebrow, title, meta, opts) {
    opts = opts || {};
    $("c-eyebrow").textContent = eyebrow;
    $("c-title").textContent = title;
    $("c-meta").textContent = meta || "";
    $("c-back").classList.toggle("hidden", S.cstack.length < 1);
    $("c-web").classList.toggle("hidden", !opts.web);
    $("c-web").onclick = opts.web ? () => openExternal(opts.web) : null;
    $("c-keep").classList.toggle("hidden", !opts.keep);
    if (opts.keep) {
      const on = S.keptIds.has(opts.keep.id);
      $("c-keep").textContent = on ? "Kept" : "Keep";
      $("c-keep").onclick = () => {
        const call = S.keptIds.has(opts.keep.id) ? Engine.post("/api/unkeep", { id: opts.keep.id }) : Engine.post("/api/keep", { rec: opts.keep });
        call.then((x) => { takeKept(x.kept); $("c-keep").textContent = S.keptIds.has(opts.keep.id) ? "Kept" : "Keep"; })
          .catch((e) => notice($("c-notice"), e.message));
      };
    }
  }
  function congressHome() {
    screen("congress");
    S.cstack = [];
    cHead("Congress.gov", "Bills, laws and members", S.hasKey ? "Your Congress.gov key is built in." : "No Congress.gov key is built into this copy.");
    const body = $("c-body");
    body.textContent = "";
    notice($("c-notice"), S.hasKey ? "" : "Without a key Congress.gov answers nothing. Put the key in local\\congress_api_key.txt and build again.");
    const tips = el("div", "tips");
    [["A bill", "HR 815, S 25, H.Res. 5. Add the Congress (118th) for an older one; the default is the " + S.congressNow + "th."],
      ["A public law", "PL 118-50 opens the bill that became it."],
      ["A member", "Any part of a name, a state or a party. Tick Former members too for everyone since 1789."],
      ["The newest bills", "Search with the box empty: the 250 bills of the " + S.congressNow + "th Congress updated last. Words filter their titles."]].forEach((t) => {
      const c = el("div", "card");
      c.appendChild(el("h3", "", t[0]));
      c.appendChild(el("p", "why", t[1]));
      tips.appendChild(c);
    });
    body.appendChild(tips);
  }
  function cGo(promiseFn, label, push) {
    const seq = ++S.seq;
    screen("congress");
    notice($("c-notice"), "");
    busy(true, $("v-congress"), label);
    return promiseFn().then((r) => {
      if (seq !== S.seq) return;
      if (push && S.cview) S.cstack.push(S.cview);
      S.cview = r;
      paintCongress();
      loadHistory();
    }).catch((e) => {
      if (seq !== S.seq) return;
      notice($("c-notice"), e.message);
    }).finally(() => { if (seq === S.seq) busy(false); });
  }
  function congressSearch(q) {
    S.cstack = [];
    S.cview = null;
    $("c-body").textContent = "";
    cHead("Congress.gov", q || "Newest bills", "");
    return cGo(() => Engine.post("/api/congress/search", { q: q, former: $("former").checked }), "Asking Congress.gov", false);
  }
  function openBill(b) {
    if (!b || !b.congress) return;
    return cGo(() => Engine.post("/api/congress/bill", { congress: b.congress, type: b.type, number: b.number }), "Asking Congress.gov for the bill", true);
  }
  function openMember(id) {
    if (!id) return;
    return cGo(() => Engine.post("/api/congress/member", { id: id }), "Asking Congress.gov for the member", true);
  }
  $("c-back").addEventListener("click", () => {
    if (!S.cstack.length) return;
    S.cview = S.cstack.pop();
    paintCongress();
  });

  function table(head, rows, onRow) {
    const wrap = el("div", "table-scroll");
    const t = el("table");
    const tr = el("tr");
    head.forEach((h) => tr.appendChild(el("th", h.cls || "", h.label)));
    t.appendChild(tr);
    rows.forEach((r) => {
      const row = el("tr", onRow ? "go" : "");
      r.cells.forEach((c, i) => {
        const td = el("td", head[i].cls || "");
        if (c instanceof Node) td.appendChild(c); else td.textContent = c === null || c === undefined ? "" : String(c);
        row.appendChild(td);
      });
      if (onRow) row.addEventListener("click", () => onRow(r.data));
      t.appendChild(row);
    });
    wrap.appendChild(t);
    return wrap;
  }
  function section(title, child) {
    const s = el("div", "card c-section");
    s.appendChild(el("h3", "", title));
    if (child) s.appendChild(child);
    return s;
  }
  function billRows(list) {
    return table([{ label: "Bill", cls: "cite" }, { label: "Title" }, { label: "Latest action" }, { label: "Updated", cls: "num" }],
      list.map((b) => ({ cells: [b.cite.replace(/ \(.*\)$/, "") + " · " + b.congress, b.title, b.latest + (b.relation ? " (" + b.relation + ")" : ""), b.updated], data: b })),
      (b) => openBill(b));
  }

  function paintCongress() {
    const v = S.cview;
    const body = $("c-body");
    body.textContent = "";
    Pics.reset();
    if (!v) { congressHome(); return; }
    paintHistoryOn();
    if (v.kind === "list") {
      cHead("Congress.gov", v.q ? "“" + v.q + "”" : "Newest bills",
        plural(v.members.length, "member", "members") + " · " + plural(v.bills.length, "bill", "bills") +
        (v.q ? " (bills: among the " + S.congressNow + "th Congress's 250 updated last)" : ", the " + S.congressNow + "th Congress's updated last"));
      if (v.members.length) {
        const people = el("div", "people");
        v.members.forEach((m) => {
          const b = el("button", "person-card");
          b.type = "button";
          const pic = el("div", "pic");
          Pics.attach(pic, m.image);
          b.appendChild(pic);
          const t = el("div");
          t.appendChild(el("div", "n", m.name));
          t.appendChild(el("div", "s", [m.party, m.state + (m.district ? "-" + m.district : ""), m.chambers.join(", ").replace("House of Representatives", "House"), m.years].filter(Boolean).join(" · ")));
          b.appendChild(t);
          b.addEventListener("click", () => openMember(m.id));
          people.appendChild(b);
        });
        body.appendChild(section("Members", people));
      }
      if (v.bills.length) body.appendChild(section("Bills", billRows(v.bills)));
      if (!v.members.length && !v.bills.length) body.appendChild(el("p", "empty-res", "Nothing matched. Congress.gov has no word search: try a bill number (HR 815), a public law (PL 118-50) or a member's name."));
      return;
    }
    if (v.kind === "bill") {
      const b = v.bill;
      cHead("Congress.gov · " + b.cite, b.title,
        ["Introduced " + b.introduced, b.policy, b.laws.join(", ")].filter((x) => x && x !== "Introduced ").join(" · "),
        { web: b.web, keep: { id: "congress:bill:" + b.congress + ":" + b.type + ":" + b.number, title: b.title, date: b.introduced,
          description: b.cite, source: "congress", kind: "bill", url: b.web, item: { congress: b.congress, type: b.type, number: b.number } } });
      const status = el("div");
      status.appendChild(el("p", "", b.latest || "No action recorded."));
      if (b.sponsors.length) {
        const who = el("div", "taglist");
        b.sponsors.forEach((s) => {
          const x = el("button", "", "Sponsor: " + s.name);
          x.type = "button";
          x.addEventListener("click", () => openMember(s.id));
          who.appendChild(x);
        });
        who.style.marginTop = "8px";
        status.appendChild(who);
      }
      body.appendChild(section("Status", status));
      if (b.summary) {
        const s = el("div", "bill-summary");
        s.appendChild(el("p", "note", [b.summary.label, b.summary.date].filter(Boolean).join(" · ")));
        b.summary.text.forEach((p) => s.appendChild(el("p", "", p)));
        body.appendChild(section("Summary", s));
      }
      if (b.texts.length) {
        body.appendChild(section("Text", table([{ label: "Version" }, { label: "Date", cls: "num" }, { label: "File" }],
          b.texts.map((t) => ({ cells: [t.version, t.date, extLink(t.format, t.url)] })))));
      }
      if (b.actions.length) {
        const box = el("div", "scroll-box");
        box.appendChild(table([{ label: "Date", cls: "num" }, { label: "Action" }], b.actions.map((a) => ({ cells: [a.date, a.text] }))));
        body.appendChild(section("Actions (" + fmtN(b.actions.length) + ")", box));
      }
      if (b.cosponsors.length) {
        const box = el("div", "scroll-box");
        box.appendChild(table([{ label: "Cosponsor" }, { label: "Since", cls: "num" }],
          b.cosponsors.map((c) => ({ cells: [c.name, c.date], data: c })), (c) => openMember(c.id)));
        body.appendChild(section("Cosponsors (" + fmtN(b.cosponsors.length) + ")", box));
      }
      if (b.subjects.length) {
        const t = el("div", "taglist");
        b.subjects.forEach((s) => t.appendChild(el("span", "", s)));
        body.appendChild(section("Subjects", t));
      }
      if (b.related.length) body.appendChild(section("Related bills", billRows(b.related)));
      return;
    }
    if (v.kind === "member") {
      const m = v.member;
      cHead("Congress.gov · Member", m.name, [m.party, m.state, m.born ? "born " + m.born : "", m.died ? "died " + m.died : ""].filter(Boolean).join(" · "),
        { web: m.web, keep: { id: "congress:member:" + m.id, title: m.name, description: [m.party, m.state].join(" · "),
          source: "congress", kind: "member", url: m.web, item: { id: m.id } } });
      const head = el("div", "member-head");
      const pic = el("div", "portrait");
      Pics.attach(pic, m.image);
      head.appendChild(pic);
      const facts = el("div");
      facts.appendChild(table([{ label: "Chamber" }, { label: "Congress", cls: "num" }, { label: "State" }, { label: "Years", cls: "num" }],
        m.terms.map((t) => ({ cells: [t.chamber, t.congress, t.state + (t.district ? "-" + t.district : ""), (t.start || "") + "-" + (t.end || "now")] }))));
      if (m.website) { const p = el("p"); p.style.marginTop = "10px"; p.appendChild(extLink(m.website, m.website)); facts.appendChild(p); }
      head.appendChild(facts);
      body.appendChild(section("Terms", head));
      if (m.sponsored.length) body.appendChild(section("Sponsored (" + fmtN(m.counts.sponsored || m.sponsored.length) + "; the latest " + m.sponsored.length + ")", billRows(m.sponsored)));
    }
  }

  /* ---- the foot of the rail: asks this minute, blocks --------------------------------------- */
  function paintStatus() {
    const st = S.status;
    if (!st) return;
    const g = st.loc, im = st.images;
    const lo = $("gov-loc");
    if (g.blocked_until) { lo.textContent = "loc.gov blocked us until " + clock(g.blocked_until); lo.className = "bad"; }
    else { lo.textContent = "loc.gov " + g.used + " of " + g.per_minute + " asks this minute" + (g.waiting ? ", " + g.waiting + " waiting" : ""); lo.className = ""; }
    const pi = $("gov-img");
    if (im.blocked_until) { pi.textContent = "pictures blocked until " + clock(im.blocked_until); pi.className = "bad"; }
    else { pi.textContent = "pictures " + im.used + " of " + im.per_minute + " a minute" + (st.thumbs_queued ? ", " + st.thumbs_queued + " queued" : ""); pi.className = ""; }
  }
  function pollStatus() {
    if (!live) return;
    Engine.get("/api/status").then((st) => { S.status = st; paintStatus(); }).catch(() => {}).finally(() => setTimeout(pollStatus, 2000));
  }

  /* ---- keys ----------------------------------------------------------------------------------- */
  document.addEventListener("keydown", (ev) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((ev.target && ev.target.tagName) || "");
    if (ev.key === "/" && !typing) { ev.preventDefault(); $("q").focus(); $("q").select(); return; }
    if (typing) return;
    if (S.screen === "item") {
      if (ev.key === "ArrowLeft") { ev.preventDefault(); $("i-prev").click(); }
      if (ev.key === "ArrowRight") { ev.preventDefault(); $("i-next").click(); }
      if (ev.key === "Escape") { ev.preventDefault(); $("i-back").click(); }
    } else if (S.screen === "congress" && ev.key === "Escape") { $("c-back").click(); }
  });

  /* ---- log, settings ----------------------------------------------------------------------- */
  let logSince = 0, logTimer = null;
  function pullLog(reset) {
    if (reset) { logSince = 0; $("log-body").textContent = ""; }
    Engine.get("/api/logs?since=" + logSince).then((data) => {
      (data.lines || []).forEach((line) => {
        $("log-body").textContent += line.t + "  " + line.m + "\n";
        logSince = Math.max(logSince, line.n);
      });
      $("log-title").textContent = data.path + " · live";
      $("log-body").scrollTop = $("log-body").scrollHeight;
    }).catch(() => {});
  }
  function closeLog() { $("log-drawer").classList.add("hidden"); clearInterval(logTimer); logTimer = null; }
  $("btn-log").addEventListener("click", () => {
    if (!$("log-drawer").classList.contains("hidden")) { closeLog(); return; }
    $("log-drawer").classList.remove("hidden");
    pullLog(true);
    logTimer = setInterval(() => pullLog(false), 1000);
  });
  $("log-close").addEventListener("click", closeLog);

  function paintClose(choice) {
    document.querySelectorAll(".settings-choice[data-close]").forEach((b) => b.classList.toggle("on", b.dataset.close === choice));
  }
  function paintStorage() {
    Engine.get("/api/storage").then((s) => {
      $("storage-note").textContent = plural(s.cache.answers, "saved answer", "saved answers") + " (" + bytes(s.cache.bytes) + "), " +
        plural(s.pictures.pictures, "picture", "pictures") + " (" + bytes(s.pictures.bytes) + "). Folder: " + s.data;
    }).catch(() => {});
  }
  $("btn-settings").addEventListener("click", () => {
    const panel = $("settings-panel");
    panel.classList.toggle("hidden");
    if (!panel.classList.contains("hidden")) {
      Engine.get("/api/close").then((r) => paintClose(r.close)).catch(() => {});
      paintStorage();
      $("clear-cache").textContent = "Clear saved answers and pictures";
      $("clear-history").textContent = "Clear recent searches";
    }
  });
  $("settings-close").addEventListener("click", () => $("settings-panel").classList.add("hidden"));
  document.querySelectorAll(".settings-choice[data-close]").forEach((b) => b.addEventListener("click", () => {
    Engine.post("/api/close", { close: b.dataset.close }).then((r) => { paintClose(r.close); flash("The next close uses this."); }).catch((e) => flash(e.message));
  }));
  function twoClick(btn, label, run) {
    btn.addEventListener("click", () => {
      if (btn.dataset.armed !== "1") { btn.dataset.armed = "1"; btn.textContent = "Click again to " + label.toLowerCase(); setTimeout(() => { btn.dataset.armed = ""; btn.textContent = label; }, 4000); return; }
      btn.dataset.armed = "";
      btn.textContent = label;
      run();
    });
  }
  twoClick($("clear-cache"), "Clear saved answers and pictures", () => {
    Engine.post("/api/clear-cache", {}).then((r) => { flash("Cleared " + plural(r.answers, "answer", "answers") + " and " + plural(r.pictures, "picture", "pictures") + "."); paintStorage(); }).catch((e) => flash(e.message));
  });
  twoClick($("clear-history"), "Clear recent searches", () => {
    Engine.post("/api/clear-history", {}).then(() => { S.history = []; paintHistory(); flash("Recent searches cleared."); }).catch((e) => flash(e.message));
  });

  /* ---- start ----------------------------------------------------------------------------------- */
  if (window.NWGlobe) NWGlobe.mount(document.querySelector(".brand .mark"), { mark: true });
  if (window.NWGlobe) NWGlobe.mount($("welcome-globe"));
  S.view = recall("view", "gallery") === "list" ? "list" : "gallery";
  document.querySelectorAll(".seg button").forEach((x) => x.classList.toggle("on", x.dataset.view === S.view));
  S.picsOnly = recall("pics", "0") === "1";
  $("pics-only").setAttribute("aria-pressed", String(S.picsOnly));
  const tileSize = recall("tile", "180");
  $("tile-size").value = tileSize;
  document.documentElement.style.setProperty("--tile", tileSize + "px");

  if (!live) {
    notice($("r-notice"), "");
    $("v-welcome").querySelector(".lede").textContent = "This page is the window of the LOC Power Search app. Open the app from Desktop\\TOOL BOX.";
    return;
  }
  Engine.get("/api/boot").then((b) => {
    S.formats = b.formats || [];
    const sel = $("format");
    S.formats.forEach((f) => { const o = el("option", "", f.label); o.value = f.key; sel.appendChild(o); });
    S.per = b.per || 100;
    if (!Array.prototype.some.call($("per").options, (o) => Number(o.value) === S.per)) { const o = el("option", "", String(S.per)); $("per").appendChild(o); }
    $("per").value = String(S.per);
    $("version").textContent = "Net Works Lab LLC · " + b.version;
    S.history = b.history || [];
    takeKept(b.kept);
    S.status = b.status;
    S.hasKey = !!(b.congress && b.congress.key);
    S.congressNow = (b.congress && b.congress.congress) || 119;
    $("key-note").textContent = S.hasKey ? "Built into this app. It goes only to api.congress.gov." : "Not built in: Congress.gov answers nothing.";
    paintHistory();
    paintStatus();
    pollStatus();
    setSource(recall("src", "loc"));
    if (S.src === "congress") { congressHome(); return; }
    // reopen the last search: from the saved copy when it is fresh, so nothing is asked at start
    let last = null;
    try { last = JSON.parse(recall("last", "null")); } catch (e) { last = null; }
    if (last && last.endpoint) runSearch(last); else screen("welcome");
  }).catch((e) => { notice($("r-notice"), e.message); });
})();
