/* Hermes Web Strip dashboard — plain IIFE, React from the dashboard SDK. v0.1.0
   Read-only: overview, sample HTML test (no network, no disk), artwork. No remote assets. */
(function () {
  "use strict";
  var SDK = window.__HERMES_PLUGIN_SDK__;
  var React = SDK.React;
  var useState = SDK.hooks.useState;
  var useEffect = SDK.hooks.useEffect;
  var useCallback = SDK.hooks.useCallback;
  var C = SDK.components || {};
  var Button = C.Button || "button";
  var fetchJSON = SDK.fetchJSON;
  var API = "/api/plugins/web-strip";

  function el(type, props) {
    var kids = Array.prototype.slice.call(arguments, 2);
    return React.createElement.apply(React, [type, props || null].concat(kids));
  }

  function withProfile(path) {
    var profile = "";
    try { profile = (new URLSearchParams(window.location.search || "").get("profile") || "").trim(); }
    catch (e) { profile = ""; }
    if (!profile) return path;
    return path + (path.indexOf("?") >= 0 ? "&" : "?") + "profile=" + encodeURIComponent(profile);
  }

  function Banner() {
    var s = useState(null), src = s[0], setSrc = s[1];
    var f = useState(false), failed = f[0], setFailed = f[1];
    useEffect(function () {
      var url = null, live = true;
      var load = SDK.authedFetch ? SDK.authedFetch(withProfile(API + "/banner")) : fetch(withProfile(API + "/banner"));
      load.then(function (res) {
        if (!res || !res.ok) throw new Error("banner");
        return res.blob();
      }).then(function (blob) {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      }).catch(function () { if (live) setFailed(true); });
      return function () { live = false; if (url) URL.revokeObjectURL(url); };
    }, []);
    var showArt = src && !failed;
    return el("figure", { className: "webstrip-hero" + (showArt ? " has-art" : "") },
        showArt ? el("img", { className: "webstrip-hero-img", src: src, alt: "Hermes Web Strip: local HTML extract, optional Jina fallback." })
          : el("div", { className: "webstrip-hero-fallback" },
              el("span", { className: "webstrip-ring", "aria-hidden": "true" }),
              el("p", { className: "webstrip-kicker" }, "Hermes Web Strip"),
              el("h2", { className: "webstrip-title" }, "Strip the page. Keep the words.")));
  }

  function Pill(props) {
    return el("div", { className: "webstrip-pill" },
      el("span", { className: "webstrip-pill-k" }, props.label),
      el("span", { className: "webstrip-pill-v" + (props.tone ? " " + props.tone : "") }, props.value),
      props.sub ? el("span", { className: "webstrip-pill-s" }, props.sub) : null);
  }

  function Bars(props) {
    var rows = props.rows || [];
    var max = rows.reduce(function (m, r) { return Math.max(m, r[1]); }, 0) || 1;
    if (!rows.length) return el("p", { className: "webstrip-muted" }, props.empty || "Nothing yet.");
    return el("ul", { className: "webstrip-bars" }, rows.map(function (r) {
      return el("li", { key: r[0] },
        el("span", { className: "webstrip-bar-k" }, r[0]),
        el("span", { className: "webstrip-bar-track" },
          el("span", { className: "webstrip-bar-fill " + (r[2] || ""), style: { width: Math.max(4, Math.round(100 * r[1] / max)) + "%" } })),
        el("span", { className: "webstrip-bar-v" }, String(r[1])));
    }));
  }

  function Card(props) {
    return el("section", { className: "webstrip-card" + (props.wide ? " wide" : "") },
      el("header", { className: "webstrip-card-h" },
        el("h3", null, props.title),
        props.hint ? el("span", { className: "webstrip-muted" }, props.hint) : null),
      props.children);
  }

  function WebStripPage() {
    var o = useState(null), data = o[0], setData = o[1];
    var e = useState(null), err = e[0], setErr = e[1];
    var b = useState(null), busy = b[0], setBusy = b[1];
    var t = useState(null), test = t[0], setTest = t[1];

    var refresh = useCallback(function () {
      setBusy("refresh");
      return fetchJSON(withProfile(API + "/overview"))
        .then(function (r) { setData(r); setErr(null); })
        .catch(function (x) { setErr(String((x && x.message) || x)); })
        .finally(function () { setBusy(null); });
    }, []);

    function runTest() {
      setBusy("test");
      fetchJSON(withProfile(API + "/test"), {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}"
      }).then(function (r) { setTest(r); setErr(null); return refresh(); })
        .catch(function (x) { setErr(String((x && x.message) || x)); setBusy(null); });
    }

    useEffect(function () { refresh(); }, [refresh]);

    if (!data && !err) {
      return el("div", { className: "webstrip-page webstrip-loading", role: "status" },
        el("span", { className: "webstrip-ring small", "aria-hidden": "true" }), " Reading Web Strip…");
    }

    var st = (data && data.stats) || {};
    var cfg = (data && data.config) || {};
    var history = (data && data.history) || [];
    var httpx = data && data.httpx;

    return el("div", { className: "webstrip-page" },
      el("div", { className: "webstrip-top" },
        el(Banner),
        el("div", { className: "webstrip-side" },
          el("p", { className: "webstrip-kicker" }, "Hermes Web Strip"),
          el("h2", { className: "webstrip-title" }, "Strip the page. Keep the words."),
          el("p", { className: "webstrip-lede" },
            "A keyless web_extract backend: fetch the page yourself, strip HTML with the standard library, and optionally retry thin pages through Jina Reader. Private and metadata targets are refused."),
          el("p", { className: "webstrip-meta" },
            "v", (data && data.version) || "?", " · timeout ", el("code", null, String(cfg.timeout_seconds || 0)), "s",
            " · cap ", el("code", null, String(cfg.max_chars || 0))),
          el("div", { className: "webstrip-actions" },
            el(Button, { className: "webstrip-btn", variant: "outline", size: "sm", onClick: runTest, disabled: !!busy,
                         title: "Strip a built-in HTML sample. No network, nothing written to disk." },
              busy === "test" ? "Running…" : "Strip sample HTML"),
            el(Button, { className: "webstrip-btn", variant: "outline", size: "sm", onClick: refresh, disabled: !!busy },
              busy === "refresh" ? "Refreshing…" : "Refresh status")),
          err ? el("p", { className: "webstrip-error", role: "alert" }, err) : null)),
      el("div", { className: "webstrip-pills" },
        el(Pill, { label: "httpx", value: httpx ? "Available" : "Missing", tone: httpx ? "good" : "bad", sub: "required to extract" }),
        el(Pill, { label: "Jina fallback", value: cfg.jina_fallback ? "On" : "Off",
                   tone: cfg.jina_fallback ? "good" : "", sub: "r.jina.ai, no API key" }),
        el(Pill, { label: "HTTP extracts", value: String(st.http_ok || 0), tone: st.http_ok ? "good" : "", sub: "direct fetch + strip" }),
        el(Pill, { label: "Jina extracts", value: String(st.jina_ok || 0), sub: "fallback or X shortcut" }),
        el(Pill, { label: "Blocked", value: String(st.blocked || 0), tone: st.blocked ? "warn" : "", sub: "SSRF / policy gate" })),
      el("div", { className: "webstrip-grid" },
        el(Card, { title: "Event counts", hint: "this process, in memory" },
          el(Bars, { rows: [
            ["http ok", st.http_ok || 0, "good"],
            ["jina ok", st.jina_ok || 0, "calm"],
            ["blocked", st.blocked || 0, "bad"],
            ["errors", st.errors || 0, ""],
            ["X shortcut", st.x_shortcut || 0, ""]
          ], empty: "No extracts yet." })),
        el(Card, { title: "Configuration", hint: "plugins.entries.web-strip.settings" },
          el("dl", { className: "webstrip-dl" },
            el("dt", null, "Jina fallback"), el("dd", null, cfg.jina_fallback ? "on" : "off"),
            el("dt", null, "X/Twitter shortcut"), el("dd", null, cfg.x_jina_shortcut ? "on" : "off"),
            el("dt", null, "Timeout"), el("dd", null, String(cfg.timeout_seconds || 0) + " s"),
            el("dt", null, "Max characters"), el("dd", null, String(cfg.max_chars || 0)))),
        el(Card, { title: "Recent extracts", hint: "host and title only", wide: true },
          history.length ? el("ul", { className: "webstrip-events" }, history.slice().reverse().map(function (ev, i) {
            var tone = (ev.action === "http_ok" || ev.action === "jina_ok") ? "good" : (ev.action === "blocked" ? "bad" : "warn");
            return el("li", { key: i, className: tone },
              el("span", { className: "webstrip-mono" }, ev.action || ""), " ", ev.host || "",
              ev.title ? " — " + ev.title : "",
              ev.chars ? " (" + ev.chars + " chars)" : "",
              ev.error ? " — " + ev.error : "");
          })) : el("p", { className: "webstrip-muted" }, "No extracts yet this process.")),
        test ? el(Card, { title: "Sample strip", hint: "no network, nothing written", wide: true },
          el("p", { className: test.ok ? "webstrip-muted" : "webstrip-error" },
            test.ok ? "Title: " + (test.title || "") + " · " + String(test.chars || 0) + " characters · via " + (test.via || test.mode || "sample")
                    : ("Sample strip failed" + (test.error ? ": " + test.error : "."))),
          test.content ? el("pre", { className: "webstrip-pre" }, test.content) : null) : null),
      el("footer", { className: "webstrip-footer" }, "FETCH IT HERE · STRIP THE HTML · JINA ONLY WHEN YOU ASK · NEVER DIAL PRIVATE"));
  }

  window.__HERMES_PLUGINS__.register("web-strip", WebStripPage);
})();
