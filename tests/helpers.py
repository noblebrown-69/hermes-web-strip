from __future__ import annotations

import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PUBLIC_IP = "93.184.216.34"


def public_resolver(host, port=None, *args, **kwargs):
    """Return a public A record for well-known test hostnames; otherwise defer."""
    host = host.split("%", 1)[0]
    if host in {"example.com", "www.example.com", "r.jina.ai", "x.com", "twitter.com", "www.x.com"}:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, port or 0))]
    return socket.getaddrinfo(host, port)


class FakeResponse:
    def __init__(self, status=200, text="", headers=None, url=""):
        self.status_code = status
        self.text = text
        self.content = text.encode("utf-8") if isinstance(text, str) else text
        self.headers = headers or {}
        self.url = url
        self.is_redirect = status in (301, 302, 303, 307, 308)


class FakeClient:
    def __init__(self, routes: dict):
        self.routes = routes
        self.requested: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url, **kwargs):
        self.requested.append(url)
        if url not in self.routes:
            raise AssertionError(f"unexpected request: {url}")
        val = self.routes[url]
        return val() if callable(val) else val


def factory_for(client: FakeClient):
    def factory():
        return client
    return factory
