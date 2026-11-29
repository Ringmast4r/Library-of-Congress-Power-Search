// Smoke test on the REAL window. The EXE is opened from its Desktop\TOOL BOX shortcut with WebView2's own
// debugging switch (WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9338, set for that one
// launch only), and this script talks to the page the owner would be looking at. Afterwards exit the app and
// open it again clean, so no debugging port stays open. Nothing here is part of the shipped app.
//
//   node scripts\smoke_window.js check                  the bridge answers, the globe is drawn, the version, the screen
//   node scripts\smoke_window.js eval "<javascript>"    one expression in the page (await allowed)
//   node scripts\smoke_window.js shot <file.png>        a picture of the whole page
//   node scripts\smoke_window.js frames <folder> [n] [ms]  n pictures ms apart (for scripts\globe_check.py)
//
// Needs Node 22 or later (its built-in WebSocket and fetch).
const fs = require("fs");
const path = require("path");
const PORT = process.env.LPS_DEBUG_PORT || "9338";

async function page() {
  const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json();
  const tab = tabs.find((t) => t.type === "page" && /index\.html/.test(t.url)) || tabs.find((t) => t.type === "page");
  if (!tab) throw new Error("the window's page is not open");
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((ok, bad) => { ws.onopen = ok; ws.onerror = () => bad(new Error("could not reach the window")); });
  let id = 0;
  const waiting = new Map();
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.id && waiting.has(msg.id)) { waiting.get(msg.id)(msg); waiting.delete(msg.id); }
  };
  const run = (expression) => new Promise((ok, bad) => {
    const n = ++id;
    waiting.set(n, (msg) => {
      const r = msg.result || {};
      if (msg.error || r.exceptionDetails) bad(new Error(JSON.stringify(msg.error || r.exceptionDetails.exception || r.exceptionDetails).slice(0, 500)));
      else ok(r.result ? r.result.value : undefined);
    });
    ws.send(JSON.stringify({ id: n, method: "Runtime.evaluate", params: { expression, awaitPromise: true, returnByValue: true } }));
  });
  const send = (method, params) => new Promise((ok) => { const n = ++id; waiting.set(n, (msg) => ok(msg.result || {})); ws.send(JSON.stringify({ id: n, method, params: params || {} })); });
  return { run, send, close: () => ws.close(), url: tab.url };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function shot(p, file) {
  const r = await p.send("Page.captureScreenshot", { format: "png" });
  fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
  fs.writeFileSync(file, Buffer.from(r.data, "base64"));
}

async function main() {
  const [cmd, ...args] = process.argv.slice(2);
  const p = await page();
  try {
    if (cmd === "check") {
      console.log(await p.run(`(async () => {
        const h = await window.pywebview.api.call("GET", "/api/health", null);
        const st = await window.pywebview.api.call("GET", "/api/status", null);
        const on = ["welcome","results","item","kept","congress"].filter((s) => !document.getElementById("v-" + s).classList.contains("hidden"));
        return JSON.stringify({ version: h.data.version, theme: document.documentElement.dataset.theme,
          globe_drawn: document.querySelector(".brand .mark").classList.contains("drawn"),
          foot: document.getElementById("version").textContent, screen: on, key: st.data.congress_key,
          loc: st.data.loc, title: document.title });
      })()`));
    } else if (cmd === "eval") {
      console.log(await p.run(`(async () => { const v = await (async () => (${args[0]}))(); return typeof v === "string" ? v : JSON.stringify(v); })()`));
    } else if (cmd === "shot") {
      await shot(p, args[0] || "shot.png");
      console.log("saved", args[0]);
    } else if (cmd === "frames") {
      const folder = args[0] || "frames";
      const n = Number(args[1] || 30), ms = Number(args[2] || 110);
      fs.mkdirSync(folder, { recursive: true });
      for (let i = 0; i < n; i++) {
        await shot(p, path.join(folder, `f${String(i).padStart(3, "0")}.png`));
        await sleep(ms);
      }
      const rects = await p.run(`(() => { const dpr = window.devicePixelRatio || 1;
        const r = (el) => { const b = el.getBoundingClientRect(); return [Math.round(b.left*dpr), Math.round(b.top*dpr), Math.round(b.right*dpr), Math.round(b.bottom*dpr)]; };
        return JSON.stringify({ globe: r(document.querySelector(".brand .mark")), words: r(document.querySelector(".brand .wordmark")),
          row: r(document.querySelector(".brand")) }); })()`);
      fs.writeFileSync(path.join(folder, "rects.json"), rects);
      console.log("saved", n, "pictures to", folder);
    } else {
      console.log("commands: check | eval <js> | shot <file> | frames <folder> [n] [ms]");
    }
  } finally {
    p.close();
  }
}

main().catch((e) => { console.error(String(e && e.message || e)); process.exit(1); });
