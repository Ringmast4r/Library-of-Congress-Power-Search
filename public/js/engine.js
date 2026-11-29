/* LOC // Power Search: how the page reaches the engine.
 *
 * In the app the page is a file inside the EXE and the engine is the same process: every call goes
 * through pywebview's bridge (window.pywebview.api.call). There is no web server and no port. A large
 * answer arrives in parts, which are joined here before parsing.
 *
 *   Engine.get("/api/terms")                 -> the answer, or throws Error(the engine's own message)
 *   Engine.post("/api/theme", { theme })
 *
 * The app marks its own window's address with #app. The same page opened in a browser (the plain
 * local site) has no engine: Engine.inApp is false, the page shows the snapshot in js/data.js and
 * hides what needs an engine.
 */
(function (global) {
  "use strict";
  var inApp = /(^|[#&])app(&|$)/.test(location.hash);
  if (/(^|[#&])theme=dark(&|$)/.test(location.hash)) document.documentElement.dataset.theme = "dark";

  var ready = inApp ? new Promise(function (resolve) {
    var ok = function () { return global.pywebview && global.pywebview.api && global.pywebview.api.call; };
    if (ok()) { resolve(); return; }
    global.addEventListener("pywebviewready", function () { resolve(); }, { once: true });
    var t = setInterval(function () { if (ok()) { clearInterval(t); resolve(); } }, 50);
  }) : Promise.reject(new Error("This page is the plain local site: it has no engine."));
  ready.catch(function () { /* asked for only in the app */ });

  async function call(method, path, body) {
    await ready;
    var api = global.pywebview.api;
    var r = await api.call(method, path, body === undefined ? null : body);
    var data = r.data;
    if (r.parts) {
      var pieces = [];
      for (var i = 0; i < r.parts; i++) pieces.push(await api.part(r.token, i));
      data = JSON.parse(pieces.join(""));
    }
    if (!(r.code >= 200 && r.code < 300)) throw new Error((data && data.error) || ("The engine answered " + r.code + "."));
    return data || {};
  }

  global.Engine = {
    inApp: inApp,
    get: function (path) { return call("GET", path); },
    post: function (path, body) { return call("POST", path, body || {}); }
  };
})(window);
