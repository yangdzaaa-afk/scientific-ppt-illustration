# SPDX-License-Identifier: MIT
"""Owned Office COM sessions shared by render, review and replacement tools."""

from contextlib import contextmanager


@contextmanager
def powerpoint_session():
    """Create and close a private PowerPoint instance owned by this operation.

    DispatchEx prevents accidental attachment to a user's existing instance.
    The caller owns documents opened through the yielded application and must
    close them before the context exits.
    """
    try:
        import win32com.client as win32
    except ImportError as error:
        raise RuntimeError("PowerPoint automation requires pywin32") from error
    app = win32.DispatchEx("PowerPoint.Application")
    try:
        yield app
    finally:
        app.Quit()
