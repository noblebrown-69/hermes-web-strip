"""Web Strip extract provider: local HTTP + HTML strip, optional Jina fallback."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, List
from urllib.parse import urlparse

from .config import JINA_PREFIX, PROVIDER_ID, Settings, settings_from_hermes
from .htmltext import html_to_text
from .safety import UnsafeURL, check_url, guarded_get

logger = logging.getLogger("plugins.web_strip")

_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
_X_HOSTS = {"x.com", "twitter.com", "mobile.twitter.com", "www.x.com", "www.twitter.com"}

_LOCK = threading.Lock()
_HISTORY: list[dict[str, Any]] = []
_STATS: dict[str, int] = {
    "http_ok": 0,
    "jina_ok": 0,
    "blocked": 0,
    "errors": 0,
    "x_shortcut": 0,
}
_HISTORY_CAP = 50


def reset_state() -> None:
    with _LOCK:
        _HISTORY.clear()
        for key in list(_STATS):
            _STATS[key] = 0


def recent_events(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        return list(_HISTORY[-limit:])


def stats() -> dict[str, int]:
    with _LOCK:
        return dict(_STATS)


def _record(action: str, url: str, *, title: str = "", chars: int = 0, error: str = "") -> None:
    with _LOCK:
        if action in _STATS:
            _STATS[action] += 1
        _HISTORY.append({
            "action": action,
            "host": (urlparse(url).hostname or "") if url else "",
            "title": title[:80],
            "chars": chars,
            "error": (error or "")[:200],
            "ts": time.time(),
        })
        del _HISTORY[:-_HISTORY_CAP]


def is_x_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in _X_HOSTS


def _truncate(text: str, max_chars: int) -> str:
    if len(text) > max_chars:
        return text[:max_chars] + "\n\n[truncated]"
    return text


def _http_client_cls():
    import httpx
    return httpx.Client


def _headers() -> dict[str, str]:
    return {"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml"}


def fetch_http(
    url: str,
    *,
    settings: Settings,
    client_factory: Callable | None = None,
    resolver=None,
    use_hermes: bool = True,
) -> tuple[str, str, str | None, str]:
    """Return (title, text, error, source). source is 'http' on success."""
    import httpx

    kwargs: dict[str, Any] = {
        "follow_redirects": False,
        "timeout": settings.timeout_seconds,
        "headers": _headers(),
    }
    factory = client_factory or (lambda: httpx.Client(**kwargs))
    guard_kwargs: dict[str, Any] = {"use_hermes": use_hermes}
    if resolver is not None:
        guard_kwargs["resolver"] = resolver
    try:
        with factory() as client:
            resp = guarded_get(
                url,
                client=client,
                timeout=settings.timeout_seconds,
                headers=_headers(),
                **guard_kwargs,
            )
    except UnsafeURL as exc:
        return "", "", str(exc), "blocked"
    except Exception as exc:
        return "", "", f"Fetch failed: {type(exc).__name__}: {exc}", "error"

    status = getattr(resp, "status_code", 0)
    if status >= 400:
        return "", "", f"HTTP {status} fetching {url}", "error"
    headers = getattr(resp, "headers", {}) or {}
    ctype = ""
    if hasattr(headers, "get"):
        ctype = (headers.get("content-type") or headers.get("Content-Type") or "").lower()
    body = getattr(resp, "text", None)
    if body is None:
        raw = getattr(resp, "content", b"") or b""
        body = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    body = body or ""
    if "html" not in ctype and "<html" not in body[:500].lower():
        title, content = url, body.strip()
        return title, _truncate(content, settings.max_chars), None, "http"
    title, content = html_to_text(body)
    title = title or url
    if len(content) < 40:
        return title, content, "Page returned little/no extractable text (likely JS-rendered or login-walled)", "http"
    return title, _truncate(content, settings.max_chars), None, "http"


def fetch_jina(
    url: str,
    *,
    settings: Settings,
    client_factory: Callable | None = None,
    resolver=None,
    use_hermes: bool = True,
) -> tuple[str, str, str | None, str]:
    """Fetch via r.jina.ai. The *target* URL is checked first so private URLs are never sent."""
    import httpx

    try:
        check_url(url, resolver=resolver or __import__("socket").getaddrinfo, use_hermes=use_hermes)
    except UnsafeURL as exc:
        return "", "", str(exc), "blocked"
    jina_url = JINA_PREFIX + url
    try:
        check_url(jina_url, resolver=resolver or __import__("socket").getaddrinfo, use_hermes=use_hermes)
    except UnsafeURL as exc:
        return "", "", str(exc), "blocked"

    kwargs: dict[str, Any] = {
        "follow_redirects": False,
        "timeout": max(settings.timeout_seconds, 30.0),
        "headers": {"Accept": "text/plain", "User-Agent": _UA},
    }
    factory = client_factory or (lambda: httpx.Client(**kwargs))
    guard_kwargs: dict[str, Any] = {"use_hermes": use_hermes}
    if resolver is not None:
        guard_kwargs["resolver"] = resolver
    try:
        with factory() as client:
            resp = guarded_get(
                jina_url,
                client=client,
                timeout=max(settings.timeout_seconds, 30.0),
                headers={"Accept": "text/plain", "User-Agent": _UA},
                **guard_kwargs,
            )
    except UnsafeURL as exc:
        return "", "", str(exc), "blocked"
    except Exception as exc:
        return "", "", f"Jina Reader failed: {type(exc).__name__}: {exc}", "error"

    status = getattr(resp, "status_code", 0)
    if status >= 400:
        text = (getattr(resp, "text", None) or "")[:300]
        return "", "", f"Jina Reader HTTP {status}: {text}", "error"
    text = (getattr(resp, "text", None) or "").strip()
    if not text:
        return "", "", "Jina Reader returned empty content", "error"
    if "AbuseAlleviationError" in text or "blocked" in text[:200].lower():
        return "", "", text[:500], "error"
    title = url
    for line in text.splitlines()[:5]:
        if line.lower().startswith("title:"):
            title = line.split(":", 1)[1].strip() or title
            break
    return title, _truncate(text, settings.max_chars), None, "jina"


def extract_one(
    url: str,
    *,
    settings: Settings | None = None,
    client_factory: Callable | None = None,
    jina_client_factory: Callable | None = None,
    resolver=None,
    use_hermes: bool = True,
) -> Dict[str, Any]:
    """Extract a single URL. Writes nothing to disk. Returns a provider result dict."""
    cfg = settings or settings_from_hermes()
    url = str(url).strip()
    result: Dict[str, Any] = {"url": url, "title": "", "content": "", "raw_content": ""}
    if not url:
        result["error"] = "Empty URL"
        return result

    kw = dict(settings=cfg, resolver=resolver, use_hermes=use_hermes)

    if cfg.x_jina_shortcut and is_x_url(url):
        title, content, err, source = fetch_jina(
            url, client_factory=jina_client_factory or client_factory, **kw
        )
        _record("x_shortcut", url, title=title, chars=len(content), error=err or "")
        if err or not content:
            _record("errors" if source != "blocked" else "blocked", url, error=err or "empty content")
            result["error"] = (
                "X/Twitter status pages cannot be reliably extracted with free "
                "anonymous tools (login wall / JS app / anti-bot). "
                f"Detail: {err or 'empty content'}. "
                "Workaround: paste the tweet text, use a screenshot, or enable "
                "Hermes x_search with xAI credentials if available."
            )
            return result
        _record("jina_ok", url, title=title, chars=len(content))
        result.update({
            "title": title or url,
            "content": content,
            "raw_content": content,
            "metadata": {"sourceURL": url, "backend": PROVIDER_ID, "via": "jina"},
        })
        return result

    title, content, err, source = fetch_http(url, client_factory=client_factory, **kw)
    if source == "blocked":
        _record("blocked", url, error=err or "")
        result["error"] = err
        return result

    used = "http"
    if (err or len(content) < 80) and cfg.jina_fallback:
        j_title, j_content, j_err, j_source = fetch_jina(
            url, client_factory=jina_client_factory or client_factory, **kw
        )
        if j_content and not j_err:
            title, content, err, used = j_title, j_content, None, "jina"
        elif err and j_err:
            err = f"{err}; Jina fallback: {j_err}"
            if j_source == "blocked" and source != "blocked":
                pass

    if err:
        key = "blocked" if str(err).startswith("Blocked:") else "errors"
        _record(key, url, title=title, chars=len(content or ""), error=err)
        result["title"] = title or (url if content else "")
        result["error"] = err
        if content:
            result["content"] = content
            result["raw_content"] = content
            result["metadata"] = {"sourceURL": url, "backend": PROVIDER_ID, "via": used}
        return result

    _record("jina_ok" if used == "jina" else "http_ok", url, title=title, chars=len(content))
    result.update({
        "title": title or url,
        "content": content,
        "raw_content": content,
        "metadata": {"sourceURL": url, "backend": PROVIDER_ID, "via": used},
    })
    return result


class WebStripProvider:
    """Free extract-only backend: direct HTTP + HTML strip; optional Jina fallback."""

    def __init__(self, settings: Settings | None = None, **hooks: Any) -> None:
        self._settings = settings
        self._hooks = hooks

    @property
    def name(self) -> str:
        return PROVIDER_ID

    @property
    def display_name(self) -> str:
        return "Web Strip (local HTML strip, optional Jina fallback)"

    def is_available(self) -> bool:
        try:
            import httpx  # noqa: F401
            return True
        except ImportError:
            return False

    def supports_search(self) -> bool:
        return False

    def supports_extract(self) -> bool:
        return True

    def extract(self, urls: List[str], **kwargs: Any) -> List[Dict[str, Any]]:
        cfg = self._settings or settings_from_hermes()
        results: List[Dict[str, Any]] = []
        for url in urls:
            results.append(extract_one(url, settings=cfg, **self._hooks))
        return results


def register_provider(ctx) -> None:
    # Prefer the official WebSearchProvider base when Hermes is present.
    try:
        from agent.web_search_provider import WebSearchProvider
    except ImportError:
        ctx.register_web_search_provider(WebStripProvider())
        return

    class _Bound(WebStripProvider, WebSearchProvider):
        pass

    ctx.register_web_search_provider(_Bound())
