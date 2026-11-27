"""0.74.26 (docs/FRAMEWORK.md): Trucker Life - the app host and nothing else. Every feature is an addon: base_main makes
the app class from the addons that are installed and on (feature_addons.compose). No addon is imported from here or
from anything it reaches (tools/deploy/base_closure.py checks it)."""
from __future__ import annotations

from .host import AppHost


class BaseApp(AppHost):
    """The Framework's host: the window, the poll, the tachograph, the Addons tab, the updates."""

    CORE_OWNER = "base"                     # its own core (-DTL_BASE, shipped in companion/core) into the game
