"""SSRF / redirect-hop tests: no real network, no disk writes."""
from __future__ import annotations

import unittest

from helpers import ROOT, FakeClient, FakeResponse, factory_for, public_resolver  # noqa: F401

from hermes_web_strip.safety import UnsafeURL, check_url, guarded_get, next_redirect


class CheckUrlTests(unittest.TestCase):
    def assert_blocked(self, url, needle=None):
        with self.assertRaises(UnsafeURL) as ctx:
            check_url(url, use_hermes=False, resolver=public_resolver)
        if needle:
            self.assertIn(needle, str(ctx.exception))

    def test_loopback_and_localhost(self):
        for url in ("http://127.0.0.1/", "http://127.0.0.1:8080/x", "https://127.1.2.3/"):
            self.assert_blocked(url, "private")
        self.assert_blocked("http://localhost/index", "internal hostname")
        self.assert_blocked("http://[::1]/", "private")

    def test_private_ranges(self):
        for url in (
            "http://10.0.0.1/",
            "http://10.255.255.254/",
            "http://192.168.1.1/",
            "http://172.16.0.1/",
            "http://172.31.255.1/",
            "http://100.64.1.2/",
        ):
            self.assert_blocked(url, "private")

    def test_link_local_and_metadata(self):
        self.assert_blocked("http://169.254.1.1/", "private")
        self.assert_blocked("http://169.254.169.254/latest/meta-data", "metadata")
        self.assert_blocked("http://metadata.google.internal/", "internal hostname")
        self.assert_blocked("http://metadata/", "internal hostname")

    def test_unspecified_and_bad_schemes(self):
        self.assert_blocked("http://0.0.0.0/", "private")
        self.assert_blocked("ftp://example.com/", "scheme")
        self.assert_blocked("file:///etc/passwd", "scheme")
        self.assert_blocked("http://user:pass@example.com/", "userinfo")
        self.assert_blocked("", "empty")

    def test_public_literal_and_hostname(self):
        # 1.1.1.1 and example.com (mocked public A) are allowed when Hermes tools are off.
        self.assertEqual(check_url("https://1.1.1.1/", use_hermes=False), "https://1.1.1.1/")
        self.assertEqual(
            check_url("https://example.com/path", use_hermes=False, resolver=public_resolver),
            "https://example.com/path",
        )

    def test_dns_failure_is_blocked(self):
        def boom(host, port=None, *a, **k):
            raise OSError("name or service not known")
        with self.assertRaises(UnsafeURL) as ctx:
            check_url("https://no-such-host.invalid/", use_hermes=False, resolver=boom)
        self.assertIn("DNS", str(ctx.exception))


class RedirectTests(unittest.TestCase):
    def test_redirect_to_loopback_is_not_dialed(self):
        start = "https://example.com/open"
        evil = "http://127.0.0.1/secret"
        client = FakeClient({
            start: FakeResponse(302, headers={"Location": evil}, url=start),
            evil: FakeResponse(200, text="should never be fetched", url=evil),
        })
        with self.assertRaises(UnsafeURL) as ctx:
            guarded_get(
                start,
                client=client,
                timeout=5,
                headers={},
                resolver=public_resolver,
                use_hermes=False,
            )
        self.assertIn("127.0.0.1", str(ctx.exception))
        self.assertEqual(client.requested, [start])  # never dialed the loopback hop

    def test_redirect_to_metadata_is_not_dialed(self):
        start = "https://example.com/open"
        meta = "http://169.254.169.254/latest/meta-data"
        client = FakeClient({start: FakeResponse(301, headers={"Location": meta}, url=start)})
        with self.assertRaises(UnsafeURL):
            guarded_get(start, client=client, timeout=5, headers={},
                        resolver=public_resolver, use_hermes=False)
        self.assertEqual(client.requested, [start])

    def test_relative_redirect_resolved_and_fetched(self):
        start = "https://example.com/a"
        nxt = "https://example.com/b"
        client = FakeClient({
            start: FakeResponse(302, headers={"Location": "/b"}, url=start),
            nxt: FakeResponse(200, text="ok", url=nxt),
        })
        resp = guarded_get(start, client=client, timeout=5, headers={},
                           resolver=public_resolver, use_hermes=False)
        self.assertEqual(resp.text, "ok")
        self.assertEqual(client.requested, [start, nxt])

    def test_too_many_redirects(self):
        # Cycle among public paths.
        routes = {}
        for i in range(8):
            url = f"https://example.com/r{i}"
            nxt = f"https://example.com/r{(i + 1) % 8}"
            routes[url] = FakeResponse(302, headers={"Location": nxt}, url=url)
        client = FakeClient(routes)
        with self.assertRaises(UnsafeURL) as ctx:
            guarded_get("https://example.com/r0", client=client, timeout=5, headers={},
                        resolver=public_resolver, use_hermes=False, max_redirects=5)
        self.assertIn("too many redirects", str(ctx.exception))
        self.assertEqual(len(client.requested), 6)  # initial + 5 hops, then stop

    def test_next_redirect_rejects_empty(self):
        with self.assertRaises(UnsafeURL):
            next_redirect("https://example.com/", "")


if __name__ == "__main__":
    unittest.main()
