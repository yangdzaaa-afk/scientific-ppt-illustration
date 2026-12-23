# SPDX-License-Identifier: MIT
"""Small runtime helpers shared by the lightweight command-line entry points."""

from __future__ import annotations

import sys


def configure_utf8_output() -> None:
    """Keep JSON and Chinese task names readable on Windows consoles.

    The library APIs still return ordinary Python objects.  This only affects
    command-line rendering, and gracefully does nothing on streams that cannot
    be reconfigured.
    """

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
