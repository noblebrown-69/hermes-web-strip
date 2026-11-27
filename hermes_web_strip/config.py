"""Plugin settings for Web Strip. Defaults match plugin.yaml config_schema."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

PLUGIN_ID = "web-strip"
PROVIDER_ID = "web_strip"

DEFAULT_JINA_FALLBACK = True
DEFAULT_X_JINA_SHORTCUT = True
DEFAULT_TIMEOUT_SECONDS = 25.0
DEFAULT_MAX_CHARS = 120_000
JINA_PREFIX = "https://r.jina.ai/"


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _as_float(value: Any, default: float, *, minimum: float = 1.0, maximum: float = 120.0) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, n))


def _as_int(value: Any, default: int, *, minimum: int = 1000, maximum: int = 500_000) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, n))


@dataclass(frozen=True)
class Settings:
    jina_fallback: bool = DEFAULT_JINA_FALLBACK
    x_jina_shortcut: bool = DEFAULT_X_JINA_SHORTCUT
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_chars: int = DEFAULT_MAX_CHARS


def load_settings(getter: Callable[[str], Any] | None = None, overrides: dict | None = None) -> Settings:
    data: dict[str, Any] = {}
    if getter is not None:
        for key in ("jina_fallback", "x_jina_shortcut", "timeout_seconds", "max_chars"):
            val = getter(key)
            if val is not None:
                data[key] = val
    if overrides:
        data.update(overrides)
    return Settings(
        jina_fallback=_as_bool(data.get("jina_fallback"), DEFAULT_JINA_FALLBACK),
        x_jina_shortcut=_as_bool(data.get("x_jina_shortcut"), DEFAULT_X_JINA_SHORTCUT),
        timeout_seconds=_as_float(data.get("timeout_seconds"), DEFAULT_TIMEOUT_SECONDS),
        max_chars=_as_int(data.get("max_chars"), DEFAULT_MAX_CHARS),
    )


def settings_from_hermes() -> Settings:
    try:
        from hermes_cli.config import load_config_readonly

        cfg = load_config_readonly() or {}
        entries = ((cfg.get("plugins") or {}).get("entries") or {})
        settings = (entries.get(PLUGIN_ID) or {}).get("settings") or {}
        if not isinstance(settings, dict):
            settings = {}
        return load_settings(overrides=settings)
    except Exception:
        return load_settings()
