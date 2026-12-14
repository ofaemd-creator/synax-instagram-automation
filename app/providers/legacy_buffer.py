"""Isolated optional legacy Buffer adapter — disabled by default in standalone SYNAX Social Studio."""

from __future__ import annotations

import os


def is_legacy_buffer_enabled() -> bool:
    return os.environ.get("SYNAX_ENABLE_LEGACY_BUFFER", "0").strip() == "1"
