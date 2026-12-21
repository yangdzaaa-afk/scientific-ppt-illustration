# SPDX-License-Identifier: MIT
"""Owned Office COM sessions shared by render, review and replacement tools."""

from contextlib import contextmanager
from pathlib import Path
import time


_PROCESS_ACCESS = 0x100410
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SYNCHRONIZE = 0x100000
_WAIT_TIMEOUT = 258
_WAIT_OBJECT_0 = 0


def _application_pid(app):
    """Read the PID bound to the COM application's top-level window."""
    import ctypes

    for attribute in ("Hwnd", "HWND"):
        try:
            hwnd = int(getattr(app, attribute))
        except Exception:
            continue
        if not hwnd:
            continue
        pid = ctypes.c_ulong()
        if ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
            return int(pid.value)
    return None


def _open_process(pid, api):
    for access in (
        _PROCESS_ACCESS,
        _PROCESS_QUERY_LIMITED_INFORMATION | _SYNCHRONIZE,
        _PROCESS_QUERY_LIMITED_INFORMATION,
    ):
        try:
            return api.OpenProcess(access, False, pid)
        except Exception:
            continue
    return None


def _process_image(pid, handle, process):
    try:
        return Path(process.GetModuleFileNameEx(handle, 0)).name.lower()
    except Exception:
        import psutil

        return Path(psutil.Process(pid).exe()).name.lower()


def _owned_process(before, process, api, executables, *, application_pid=None, timeout=10.0):
    """Return (pid, handle) for the COM-bound Office process.

    A window-bound PID is authoritative. Process-delta discovery remains only
    as a fallback for Office builds that expose no application window handle.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        running = set(process.EnumProcesses())
        if application_pid is not None:
            if application_pid not in running:
                time.sleep(.05)
                continue
            handle = _open_process(application_pid, api)
            if handle is None:
                time.sleep(.05)
                continue
            try:
                image = _process_image(application_pid, handle, process)
            except Exception:
                handle.Close()
                continue
            if image in executables:
                return application_pid, handle
            handle.Close()
            raise RuntimeError(
                f"COM application PID {application_pid} is not a requested Office host"
            )
        candidates = []
        for pid in running - before:
            handle = _open_process(pid, api)
            if handle is None:
                continue
            try:
                image = _process_image(pid, handle, process)
            except Exception:
                handle.Close()
                continue
            if image in executables:
                candidates.append((pid, handle))
            else:
                handle.Close()
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1:
            for _, handle in candidates:
                handle.Close()
            raise RuntimeError(
                "Ambiguous Office process ownership. No Office instance was closed."
            )
        time.sleep(.05)
    raise RuntimeError("Cannot identify the private Office instance created by this task")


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
    import win32api
    import win32event
    import win32process

    # Take the baseline before DispatchEx. If Office returns an existing
    # single-instance process, ownership remains unknown and it must not be
    # closed by this context.
    before = set(win32process.EnumProcesses())
    app = win32.DispatchEx(progid)
    handle = None
    try:
        pid = None
        pid, handle = _owned_process(
            before,
            win32process,
            win32api,
            executables,
            application_pid=_application_pid(app),
        )
        yield app
    finally:
        if handle is not None:
            timeout_error = None
            try:
                app.Quit()
                app = None
                result = win32event.WaitForSingleObject(handle, 10000)
                if result != _WAIT_OBJECT_0:
                    # Word and Excel can flush document caches after Quit.
                    # Wait longer without force-killing the owned process.
                    result = win32event.WaitForSingleObject(handle, 20000)
                if result != _WAIT_OBJECT_0:
                    # Some Office builds return a non-signaled wrapper handle
                    # even after the executable has disappeared. Confirm by
                    # process enumeration before reporting a real timeout.
                    if pid not in set(win32process.EnumProcesses()):
                        result = _WAIT_OBJECT_0
                if result != _WAIT_OBJECT_0:
                    timeout_error = RuntimeError(
                        f"Private {progid} PID {pid} did not exit within 10 seconds"
                    )
            finally:
                handle.Close()
            if timeout_error is not None:
                # Releasing the process handle can be the final event that
                # lets Word/Excel tear down. Recheck before reporting failure.
                time.sleep(.25)
                if pid not in set(win32process.EnumProcesses()):
                    timeout_error = None
            if timeout_error is not None:
                raise timeout_error


def powerpoint_session():
    return office_session(
        "PowerPoint.Application", ("powerpnt.exe", "powerpoint.exe")
    )


def word_session():
    return office_session("Word.Application", ("winword.exe",))


def excel_session():
    return office_session("Excel.Application", ("excel.exe",))
