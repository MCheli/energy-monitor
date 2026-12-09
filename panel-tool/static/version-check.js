// Reload an open tab once a new front-end build is deployed. The server stamps
// <meta name="build-id"> into every page and serves the current id at
// /api/version; this compares the two when the tab becomes visible, regains
// focus, and every 5 minutes while visible (throttled to once per 30 s).
(function () {
  var meta = document.querySelector('meta[name="build-id"]');
  var current = meta && meta.content;
  if (!current || !window.fetch) return;

  var MIN_GAP_MS = 30 * 1000;
  var POLL_MS = 5 * 60 * 1000;
  var GUARD_KEY = "build-id-reload";
  var lastCheck = 0;
  var pending = null;  // newer build seen while the user was typing; loaded
                       // when the tab next becomes visible

  function typing() {
    var el = document.activeElement;
    if (!el) return false;
    if (el.isContentEditable) return true;
    var tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
  }

  function reloadTo(next) {
    // Loop guard: one reload per target build per 5 minutes, so a proxy or
    // stale pod still serving the old page can't make the tab reload forever.
    try {
      var prev = JSON.parse(sessionStorage.getItem(GUARD_KEY) || "null");
      if (prev && prev.id === next && Date.now() - prev.at < POLL_MS) return;
      sessionStorage.setItem(GUARD_KEY, JSON.stringify({ id: next, at: Date.now() }));
    } catch (e) { /* storage blocked: reload anyway, the throttle still applies */ }
    location.reload();
  }

  function apply(next) {
    if (typing()) { pending = next; return; }
    pending = null;
    reloadTo(next);
  }

  function check(returning) {
    if (document.visibilityState !== "visible") return;
    if (pending) return returning ? reloadTo(pending) : apply(pending);
    var now = Date.now();
    if (now - lastCheck < MIN_GAP_MS) return;
    lastCheck = now;
    fetch("/api/version", { cache: "no-store", credentials: "same-origin", redirect: "manual" })
      .then(function (r) {
        // Ignore errors, auth challenges and redirects (opaque or followed).
        if (r.status !== 200 || r.redirected || r.type === "opaqueredirect") return null;
        return r.json();
      })
      .then(function (data) {
        var next = data && data.build;
        if (typeof next === "string" && next && next !== current) apply(next);
      })
      .catch(function () {});
  }

  document.addEventListener("visibilitychange", function () { check(true); });
  window.addEventListener("focus", function () { check(); });
  window.addEventListener("pageshow", function (e) { if (e.persisted) check(); });
  setInterval(function () { check(); }, POLL_MS);
})();
