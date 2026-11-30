"""Hermes Web Strip — local HTML extract with an optional Jina fallback."""

from __future__ import annotations

__version__ = "0.1.1"

from .provider import (  # noqa: F401
    WebStripProvider,
    extract_one,
    recent_events,
    register_provider,
    reset_state,
    stats,
)


def register(ctx) -> None:
    register_provider(ctx)
