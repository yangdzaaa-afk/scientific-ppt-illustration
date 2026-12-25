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


def publish_new_directory(source, destination):
    """Atomic directory publication without replacing any existing directory."""
    import ctypes
    import os

    if os.name == 'nt':
        # Windows rename fails if the destination already exists.
        os.rename(source, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        function = libc.renamex_np
        args = (os.fsencode(source), os.fsencode(destination), 4)  # RENAME_EXCL
    elif hasattr(libc, 'renameat2'):
        function = libc.renameat2
        args = (-100, os.fsencode(source), -100, os.fsencode(destination), 1)  # RENAME_NOREPLACE
    else:
        raise RuntimeError('exclusive atomic directory rename is unavailable')
    if function(*args) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))
