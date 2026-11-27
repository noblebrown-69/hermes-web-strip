from __future__ import annotations

import unittest

from helpers import FakeClient, FakeResponse, factory_for, public_resolver

from hermes_web_strip.config import Settings, load_settings
from hermes_web_strip.provider import (
    WebStripProvider,
    extract_one,
    fetch_http,
    is_x_url,
    reset_state,
    stats,
)


HTML = """<!doctype html><html><head><title>Example</title></head>
<body><h1>Example Domain</h1><p>This domain is for use in illustrative examples in documents.</p>
<p>More than eighty characters of visible text so the extract is not treated as thin content at all.</p>
</body></html>"""

THIN = """<!doctype html><html><head><title>App</title></head><body><div id="root"></div></body></html>"""


def _settings(**kw):
    base = dict(jina_fallback=True, x_jina_shortcut=True, timeout_seconds=5, max_chars=120000)
    base.update(kw)
    return Settings(**base)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        reset_state()

    def test_http_extract_success(self):
        url = "https://example.com/"
        client = FakeClient({url: FakeResponse(200, HTML, headers={"content-type": "text/html"}, url=url)})
        out = extract_one(url, settings=_settings(), client_factory=factory_for(client),
                          resolver=public_resolver, use_hermes=False)
        self.assertEqual(out["title"], "Example")
        self.assertIn("Example Domain", out["content"])
        self.assertEqual(out["metadata"]["via"], "http")
        self.assertEqual(out["metadata"]["backend"], "web_strip")
        self.assertNotIn("error", out)
        self.assertEqual(stats()["http_ok"], 1)

    def test_jina_fallback_on_thin_page(self):
        url = "https://example.com/app"
        jina = "https://r.jina.ai/" + url
        http_client = FakeClient({url: FakeResponse(200, THIN, headers={"content-type": "text/html"}, url=url)})
        jina_body = "Title: Real Article\n\nThis is the readable body from Jina Reader, long enough to keep."
        jina_client = FakeClient({jina: FakeResponse(200, jina_body, headers={"content-type": "text/plain"}, url=jina)})
        out = extract_one(
            url,
            settings=_settings(jina_fallback=True),
            client_factory=factory_for(http_client),
            jina_client_factory=factory_for(jina_client),
            resolver=public_resolver,
            use_hermes=False,
        )
        self.assertEqual(out["title"], "Real Article")
        self.assertIn("readable body", out["content"])
        self.assertEqual(out["metadata"]["via"], "jina")
        self.assertEqual(stats()["jina_ok"], 1)
        self.assertEqual(http_client.requested, [url])
        self.assertEqual(jina_client.requested, [jina])

    def test_jina_fallback_can_be_disabled(self):
        url = "https://example.com/app"
        http_client = FakeClient({url: FakeResponse(200, THIN, headers={"content-type": "text/html"}, url=url)})
        jina_client = FakeClient({})  # any request would fail the test
        out = extract_one(
            url,
            settings=_settings(jina_fallback=False),
            client_factory=factory_for(http_client),
            jina_client_factory=factory_for(jina_client),
            resolver=public_resolver,
            use_hermes=False,
        )
        self.assertIn("error", out)
        self.assertIn("little/no extractable text", out["error"])
        self.assertEqual(jina_client.requested, [])
        self.assertEqual(stats()["errors"], 1)

    def test_private_url_never_reaches_jina(self):
        url = "http://127.0.0.1/admin"
        jina_client = FakeClient({})
        out = extract_one(
            url,
            settings=_settings(jina_fallback=True),
            jina_client_factory=factory_for(jina_client),
            resolver=public_resolver,
            use_hermes=False,
        )
        self.assertIn("Blocked", out["error"])
        self.assertEqual(jina_client.requested, [])
        self.assertEqual(stats()["blocked"], 1)

    def test_x_shortcut_uses_jina_and_login_wall_message(self):
        url = "https://x.com/someone/status/1"
        jina = "https://r.jina.ai/" + url
        jina_client = FakeClient({jina: FakeResponse(403, "login wall", url=jina)})
        http_client = FakeClient({})
        out = extract_one(
            url,
            settings=_settings(x_jina_shortcut=True),
            client_factory=factory_for(http_client),
            jina_client_factory=factory_for(jina_client),
            resolver=public_resolver,
            use_hermes=False,
        )
        self.assertIn("X/Twitter", out["error"])
        self.assertEqual(http_client.requested, [])  # never tried a direct scrape
        self.assertEqual(jina_client.requested, [jina])
        self.assertTrue(is_x_url(url) and is_x_url("https://twitter.com/a"))

    def test_x_shortcut_can_be_disabled(self):
        url = "https://x.com/someone/status/1"
        # Direct HTTP is attempted when the shortcut is off; we return thin HTML, Jina off.
        http_client = FakeClient({url: FakeResponse(200, THIN, headers={"content-type": "text/html"}, url=url)})
        out = extract_one(
            url,
            settings=_settings(x_jina_shortcut=False, jina_fallback=False),
            client_factory=factory_for(http_client),
            resolver=public_resolver,
            use_hermes=False,
        )
        self.assertEqual(http_client.requested, [url])
        self.assertIn("error", out)

    def test_truncation(self):
        url = "https://example.com/long"
        body = "plain text " * 5000
        client = FakeClient({url: FakeResponse(200, body, headers={"content-type": "text/plain"}, url=url)})
        out = extract_one(
            url,
            settings=_settings(max_chars=200, jina_fallback=False),
            client_factory=factory_for(client),
            resolver=public_resolver,
            use_hermes=False,
        )
        self.assertTrue(out["content"].endswith("[truncated]"))
        self.assertLessEqual(len(out["content"]), 200 + len("\n\n[truncated]"))

    def test_http_error_and_empty_url(self):
        url = "https://example.com/missing"
        client = FakeClient({url: FakeResponse(404, "nope", url=url)})
        out = extract_one(url, settings=_settings(jina_fallback=False),
                          client_factory=factory_for(client),
                          resolver=public_resolver, use_hermes=False)
        self.assertIn("HTTP 404", out["error"])
        empty = extract_one("  ", settings=_settings(), use_hermes=False)
        self.assertEqual(empty["error"], "Empty URL")

    def test_provider_interface_and_batch(self):
        url = "https://example.com/"
        client = FakeClient({url: FakeResponse(200, HTML, headers={"content-type": "text/html"}, url=url)})
        prov = WebStripProvider(settings=_settings(), client_factory=factory_for(client),
                                resolver=public_resolver, use_hermes=False)
        self.assertEqual(prov.name, "web_strip")
        self.assertFalse(prov.supports_search())
        self.assertTrue(prov.supports_extract())
        results = prov.extract([url, ""])
        self.assertEqual(len(results), 2)
        self.assertIn("Example Domain", results[0]["content"])
        self.assertEqual(results[1]["error"], "Empty URL")

    def test_load_settings_parsing(self):
        s = load_settings(overrides={"jina_fallback": "off", "x_jina_shortcut": "1",
                                     "timeout_seconds": "7.5", "max_chars": "50"})
        self.assertFalse(s.jina_fallback)
        self.assertTrue(s.x_jina_shortcut)
        self.assertEqual(s.timeout_seconds, 7.5)
        self.assertEqual(s.max_chars, 1000)  # minimum


if __name__ == "__main__":
    unittest.main()
