"""Dashboard backend and static page tests (no user-dir writes)."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

DASH = ROOT / "dashboard"

try:
    import fastapi  # noqa: F401
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    HAVE_FASTAPI = True
except Exception:  # pragma: no cover
    HAVE_FASTAPI = False


def _stub_fastapi():
    fa = types.ModuleType("fastapi")

    class HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    class APIRouter:
        def __init__(self):
            self.routes = {}

        def _reg(self, method, path):
            def deco(fn):
                self.routes[(method, path)] = fn
                return fn
            return deco

        def get(self, path, **kw):
            return self._reg("GET", path)

        def post(self, path, **kw):
            return self._reg("POST", path)

    class FileResponse:
        def __init__(self, path, media_type=None, **kw):
            self.path, self.media_type = Path(path), media_type

    def Body(default=None, **kw):
        return default

    fa.APIRouter, fa.HTTPException, fa.Body = APIRouter, HTTPException, Body
    resp = types.ModuleType("fastapi.responses")
    resp.FileResponse = FileResponse
    fa.responses = resp
    return {"fastapi": fa, "fastapi.responses": resp}


class DashboardCase(unittest.TestCase):
    def setUp(self):
        from hermes_web_strip import provider
        provider.reset_state()
        self.settings = {
            "jina_fallback": True,
            "x_jina_shortcut": True,
            "timeout_seconds": 25,
            "max_chars": 120000,
        }
        hc = types.ModuleType("hermes_cli.config")
        hc.load_config_readonly = lambda: {"plugins": {"entries": {"web-strip": {"settings": self.settings}}}}
        parent = types.ModuleType("hermes_cli")
        parent.config = hc
        mods = {"hermes_cli": parent, "hermes_cli.config": hc}
        if not HAVE_FASTAPI:
            mods.update(_stub_fastapi())
        self._patch = mock.patch.dict(sys.modules, mods)
        self._patch.start()
        for name in list(sys.modules):
            if name.endswith("web_strip_dash_api_under_test"):
                sys.modules.pop(name)
        spec = importlib.util.spec_from_file_location("web_strip_dash_api_under_test", DASH / "plugin_api.py")
        self.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.api)

    def tearDown(self):
        self._patch.stop()


class DashboardRoutes(DashboardCase):
    def test_overview_config_and_stats(self):
        o = self.api.overview()
        self.assertTrue(o["ok"])
        self.assertEqual(o["plugin"], "web-strip")
        self.assertEqual(o["version"], "0.1.0")
        self.assertTrue(o["config"]["jina_fallback"])
        self.assertTrue(o["config"]["x_jina_shortcut"])
        self.assertEqual(o["config"]["max_chars"], 120000)
        self.assertEqual(o["stats"]["http_ok"], 0)
        self.assertEqual(o["history"], [])

    def test_overview_reads_plugin_settings(self):
        self.settings["jina_fallback"] = False
        self.settings["timeout_seconds"] = 9
        o = self.api.overview()
        self.assertFalse(o["config"]["jina_fallback"])
        self.assertEqual(o["config"]["timeout_seconds"], 9)

    def test_overview_writes_nothing(self):
        before = {p: p.stat().st_mtime for p in (ROOT / "assets").glob("*")}
        self.assertTrue(self.api.overview()["ok"])
        after = {p: p.stat().st_mtime for p in (ROOT / "assets").glob("*")}
        self.assertEqual(before, after)

    def test_sample_html_strip_is_dry(self):
        r = self.api.run_test()
        self.assertTrue(r["ok"] and r["dry_run"])
        self.assertEqual(r["mode"], "sample")
        self.assertEqual(r["title"], "Sample Page")
        self.assertIn("Visible paragraph", r["content"])
        self.assertNotIn("should-not-appear", r["content"])
        self.assertFalse(r["wrote_to_disk"])

    def test_live_loopback_is_blocked_and_writes_nothing(self):
        r = self.api.run_test("http://127.0.0.1/admin")
        self.assertEqual(r["mode"], "live")
        self.assertIn("Blocked", r.get("error") or "")
        self.assertFalse(r["wrote_to_disk"])
        self.assertFalse(r["content"])

    def test_banner_served_from_assets(self):
        resp = self.api.banner()
        path = Path(getattr(resp, "path", ""))
        self.assertEqual(path.resolve(), (ROOT / "assets" / "banner.png").resolve())
        self.assertEqual(getattr(resp, "media_type", None), "image/png")

    def test_banner_missing_is_404(self):
        self.api.BANNER_PATH = Path("/tmp/web-strip-no-such-banner.png")
        with self.assertRaises(Exception) as ctx:
            self.api.banner()
        self.assertEqual(getattr(ctx.exception, "status_code", None), 404)

    def test_health(self):
        h = self.api.health()
        self.assertTrue(h["ok"])
        self.assertEqual(h["plugin"], "web-strip")
        self.assertEqual(h["version"], "0.1.0")
        self.assertEqual(h["label"], "Hermes Web Strip")


@unittest.skipUnless(HAVE_FASTAPI, "FastAPI not installed (the Hermes dashboard venv has it)")
class DashboardHTTP(DashboardCase):
    def setUp(self):
        super().setUp()
        app = FastAPI()
        app.include_router(self.api.router, prefix="/api/plugins/web-strip")
        self.client = TestClient(app)

    def test_http_routes(self):
        self.assertEqual(self.client.get("/api/plugins/web-strip/overview").status_code, 200)
        body = self.client.post("/api/plugins/web-strip/test", json={}).json()
        self.assertTrue(body["dry_run"] and body["ok"])
        self.assertEqual(body["mode"], "sample")
        blocked = self.client.post("/api/plugins/web-strip/test", json={"url": "http://127.0.0.1/"}).json()
        self.assertIn("Blocked", blocked.get("error") or "")
        b = self.client.get("/api/plugins/web-strip/banner")
        self.assertEqual(b.status_code, 200)
        self.assertEqual(b.headers["content-type"], "image/png")
        self.assertEqual(b.content, (ROOT / "assets" / "banner.png").read_bytes())
        self.assertEqual(self.client.get("/api/plugins/web-strip/health").json()["version"], "0.1.0")

    def test_no_write_routes_exposed(self):
        methods = {(sorted(r.methods)[0], r.path) for r in self.api.router.routes}
        self.assertEqual(methods, {("GET", "/overview"), ("POST", "/test"), ("GET", "/banner"), ("GET", "/health")})


class DashboardStatic(unittest.TestCase):
    def test_manifest_points_at_real_files(self):
        m = json.loads((DASH / "manifest.json").read_text())
        self.assertEqual(m["name"], "web-strip")
        for key in ("entry", "css", "api"):
            self.assertTrue((DASH / m[key]).is_file(), key)
        self.assertEqual(m["version"], re.search(r"(?m)^version:\s*(\S+)", (ROOT / "plugin.yaml").read_text()).group(1))
        self.assertEqual(m["tab"]["path"], "/web-strip")

    def test_page_registers_and_stays_inside_the_sdk(self):
        js = (DASH / "dist" / "index.js").read_text()
        self.assertIn('window.__HERMES_PLUGINS__.register("web-strip"', js)
        for bad in ("eval(", "new Function", "import(", "http://", "https://", "document.body", "data-slot",
                    "innerHTML"):
            self.assertNotIn(bad, js, bad)
        used = set(re.findall(r'API \+ "(/[a-z-]+)"', js))
        self.assertEqual(used, {"/overview", "/test", "/banner"})

    def test_css_is_scoped_and_local(self):
        css = (DASH / "dist" / "style.css").read_text()
        self.assertNotIn("@import", css)
        self.assertNotIn("url(", css)
        selectors = re.findall(r"(?m)^([^\s@}/][^{]*)\{", css)
        for sel in selectors:
            for part in sel.split(","):
                part = part.strip()
                if part and not part.startswith(("from", "to", "50%")):
                    self.assertIn("webstrip", part, part)

    def test_assets_dimensions(self):
        import struct

        def png_size(p):
            b = p.read_bytes()[:24]
            self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
            return struct.unpack(">II", b[16:24])

        self.assertEqual(png_size(ROOT / "assets" / "banner.png"), (1200, 600))
        self.assertEqual(png_size(ROOT / "assets" / "screenshot-dashboard.png"), (1280, 720))


if __name__ == "__main__":
    unittest.main()
