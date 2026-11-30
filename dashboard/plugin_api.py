"""Hermes Web Strip dashboard backend — mounted at /api/plugins/web-strip/.

Read-only by design: an overview of in-memory extract stats, a test that
strips a built-in HTML sample (no network, no disk writes) or optionally
extracts a caller-supplied URL (network only, still no disk writes), the
banner artwork and a health probe. FastAPI ships with the dashboard process;
this plugin does not declare it as a dependency.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()

_ROOT = Path(__file__).resolve().parents[1]


def _load_library() -> ModuleType:
    """Import this install's ``hermes_web_strip`` package by path, under a private name.

    The dashboard imports this file on its own, outside the plugin package, so a
    relative import is not available. Putting the plugin folder on ``sys.path``
    would let its files shadow Hermes' own top-level modules for the rest of the
    process, so the package is loaded from its path instead, under a name unique
    to this install (two profiles' installs never share module state).
    """
    pkg_dir = Path(__file__).resolve().parents[1] / "hermes_web_strip"
    name = "_hermes_web_strip_" + hashlib.sha1(str(pkg_dir).encode()).hexdigest()[:12]
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, pkg_dir / "__init__.py", submodule_search_locations=[str(pkg_dir)])
    if spec is None or spec.loader is None:  # pragma: no cover - broken install
        raise ImportError(f"cannot load {pkg_dir}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


_lib = _load_library()


def _lib_mod(sub: str) -> ModuleType:
    return importlib.import_module("." + sub, _lib.__name__)


def _lib_attr(name: str) -> Any:
    try:
        return getattr(_lib, name)
    except AttributeError:
        return _lib_mod(name)


__version__ = _lib_attr("__version__")
provider = _lib_attr("provider")
PLUGIN_ID = _lib_mod("config").PLUGIN_ID
load_settings = _lib_mod("config").load_settings
settings_from_hermes = _lib_mod("config").settings_from_hermes
html_to_text = _lib_mod("htmltext").html_to_text

BANNER_PATH = _ROOT / "assets" / "banner.png"

SAMPLE_HTML = """<!doctype html>
<html><head><title>Sample Page</title>
<script>secret = "should-not-appear";</script>
<style>body { color: red; }</style>
</head>
<body>
<h1>Welcome</h1>
<p>Visible paragraph with <b>bold</b> text.</p>
<div>A second block.</div>
</body></html>
"""


def _settings():
    try:
        from hermes_cli.config import load_config_readonly
        cfg = load_config_readonly() or {}
    except Exception:
        return settings_from_hermes()
    entries = ((cfg.get("plugins") or {}).get("entries") or {})
    raw = (entries.get(PLUGIN_ID) or {}).get("settings") or {}
    if not isinstance(raw, dict):
        raw = {}
    return load_settings(overrides=raw)


def overview() -> Dict[str, Any]:
    cfg = _settings()
    httpx_ok = False
    try:
        import httpx  # noqa: F401
        httpx_ok = True
    except ImportError:
        httpx_ok = False
    events = provider.recent_events()
    history = [
        {
            "action": ev.get("action"),
            "host": ev.get("host"),
            "title": ev.get("title"),
            "chars": ev.get("chars"),
            "error": ev.get("error"),
            "age_seconds": round(time.time() - float(ev["ts"]), 1) if ev.get("ts") else None,
        }
        for ev in events
    ]
    return {
        "ok": True,
        "plugin": PLUGIN_ID,
        "version": __version__,
        "httpx": httpx_ok,
        "config": {
            "jina_fallback": cfg.jina_fallback,
            "x_jina_shortcut": cfg.x_jina_shortcut,
            "timeout_seconds": cfg.timeout_seconds,
            "max_chars": cfg.max_chars,
        },
        "stats": provider.stats(),
        "history": history,
    }


@router.get("/overview")
def overview_route() -> Dict[str, Any]:
    return overview()


def run_test(url: Optional[str] = None) -> Dict[str, Any]:
    """Default: strip a built-in HTML sample (no network, no disk).

    If *url* is provided, run a live extract of that URL (network only;
    still writes nothing to disk). Unsafe URLs are refused by the SSRF gate.
    """
    if not url:
        title, text = html_to_text(SAMPLE_HTML)
        return {
            "ok": True,
            "dry_run": True,
            "mode": "sample",
            "title": title,
            "content": text,
            "chars": len(text),
            "via": "html_strip",
            "wrote_to_disk": False,
        }
    cfg = _settings()
    result = provider.extract_one(url, settings=cfg)
    content = result.get("content") or ""
    return {
        "ok": not result.get("error") or bool(content),
        "dry_run": True,
        "mode": "live",
        "url": result.get("url"),
        "title": result.get("title") or "",
        "content": content[:2000],
        "chars": len(content),
        "error": result.get("error"),
        "via": (result.get("metadata") or {}).get("via"),
        "wrote_to_disk": False,
    }


@router.post("/test")
def test_route(payload: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    url = None
    if isinstance(payload, dict):
        url = (payload.get("url") or "").strip() or None
    return run_test(url)


@router.get("/banner")
def banner():
    if not BANNER_PATH.is_file():
        raise HTTPException(status_code=404, detail="assets/banner.png is not in the plugin")
    return FileResponse(BANNER_PATH, media_type="image/png", content_disposition_type="inline")


@router.get("/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "plugin": PLUGIN_ID, "label": "Hermes Web Strip", "version": __version__}
