# SPDX-License-Identifier: MIT
"""Owned Office COM sessions shared by render, review and replacement tools."""

from contextlib import contextmanager
from pathlib import Path
import time


_PROCESS_ACCESS = 0x100410
_WAIT_TIMEOUT = 258
_WAIT_OBJECT_0 = 0


def _owned_process(before, process, api, executables, *, timeout=10.0):
    """Return (pid, handle) for the new process of the requested Office host."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for pid in set(process.EnumProcesses()) - before:
            handle = api.OpenProcess(_PROCESS_ACCESS, False, pid)
            try:
                image = Path(process.GetModuleFileNameEx(handle, 0)).name.lower()
            except Exception:
                handle.Close()
                continue
            if image in executables:
                return pid, handle
            handle.Close()
        time.sleep(.05)
    raise RuntimeError("Cannot identify the PowerPoint instance created by this task")


@contextmanager
def office_session(progid, executables):
    """Create and close a private Office instance owned by this operation.

    DispatchEx prevents accidental attachment to a user's existing instance.
    The caller owns documents opened through the yielded application and must
    close them before the context exits.
    """
    try:
        import win32com.client as win32
    except ImportError as error:
        raise RuntimeError("Office automation requires pywin32") from error
    app = win32.DispatchEx(progid)
    import win32api
    import win32event
    import win32process

    before = set(win32process.EnumProcesses())
    handle = None
    try:
        pid = None
        pid, handle = _owned_process(before, win32process, win32api, executables)
        yield app
    finally:
        app.Quit()
        if handle is not None:
            try:
                if win32event.WaitForSingleObject(handle, 10000) != _WAIT_OBJECT_0:
                    raise RuntimeError(
                        f"Private PowerPoint PID {pid} did not exit within 10 seconds"
                    )
            finally:
                handle.Close()


def powerpoint_session():
    return office_session(
        "PowerPoint.Application", ("powerpnt.exe", "powerpoint.exe")
    )


def word_session():
    return office_session("Word.Application", ("winword.exe",))


def excel_session():
    return office_session("Excel.Application", ("excel.exe",))
