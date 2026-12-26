# SPDX-License-Identifier: MIT
"""Owned Office COM sessions shared by render, review and replacement tools."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from weakref import proxy

_RPC_E_CHANGED_MODE = -2147417850
_PROCESS_ACCESS = 0x100410  # SYNCHRONIZE | QUERY_INFORMATION | VM_READ
_COLLECTION = {"Word.Application": "Documents", "Excel.Application": "Workbooks",
               "PowerPoint.Application": "Presentations"}


def _application_pid(app):
    """Read the PID of a window supplied by this COM object."""
    import win32process

    for attribute in ("Hwnd", "HWND"):
        try:
            value = getattr(app, attribute)
            hwnd = int(value() if callable(value) else value)
            if hwnd:
                return win32process.GetWindowThreadProcessId(hwnd)[1] or None
        except Exception:
            continue
    return None


def _file_pid(path):
    """Ask Windows Restart Manager which single process holds our private file."""
    import ctypes as ct
    from ctypes import wintypes as wt

    class Owner(ct.Structure):
        _fields_ = [("pid", wt.DWORD), ("started", wt.FILETIME),
                    ("name", wt.WCHAR * 256), ("service", wt.WCHAR * 64),
                    ("kind", wt.DWORD), ("status", wt.DWORD),
                    ("session", wt.DWORD), ("restartable", wt.BOOL)]

    rm = ct.WinDLL("rstrtmgr")
    session, key = wt.DWORD(), ct.create_unicode_buffer(33)
    def check(code):
        if code:
            raise ct.WinError(code)

    check(rm.RmStartSession(ct.byref(session), 0, key))
    try:
        paths = (wt.LPCWSTR * 1)(str(path))
        check(rm.RmRegisterResources(session, 1, paths, 0, None, 0, None))
        needed, count, reason = wt.UINT(), wt.UINT(1), wt.DWORD()
        owner = Owner()
        check(rm.RmGetList(session, ct.byref(needed), ct.byref(count),
                           ct.byref(owner), ct.byref(reason)))
        if count.value != 1 or not owner.pid:
            raise RuntimeError("Cannot identify the holder of the private presentation")
        return owner.pid
    finally:
        rm.RmEndSession(session)


def _require_idle(app, progid):
    """Require a fresh hidden host before it is bound to this task."""
    if (app.Visible or getattr(app, _COLLECTION[progid]).Count
            or app.ProtectedViewWindows.Count):
        raise RuntimeError(f"{progid} is visible or has open documents. Refusing ownership")


def _require_documents_closed(app, progid):
    """Check the owned host is empty without requiring PowerPoint to hide.

    PowerPoint can become visible when a presentation is created and may reject
    ``Application.Visible = False``. The host is already PID-bound at this
    point, so visibility is not an ownership signal during its own teardown.
    """
    if (getattr(app, _COLLECTION[progid]).Count
            or app.ProtectedViewWindows.Count):
        raise RuntimeError(f"{progid} still has open documents")


def _bound_pid(app, progid):
    """No process-name fallback, even when exactly one new process exists."""
    _require_idle(app, progid)
    pid = _application_pid(app)
    if pid:
        return pid
    if progid == "Word.Application":
        # Word exposes HWND on Window, not Application.
        doc = app.Documents.Add(Visible=False)
        try:
            return _application_pid(doc.Windows(1))
        finally:
            doc.Close(0)
    if progid == "PowerPoint.Application":
        # Windowless PowerPoint has no HWND. Open a unique, writable marker
        # through this exact COM object and query the OS for its sole holder.
        from pptx import Presentation

        with TemporaryDirectory() as folder:
            path = Path(folder) / "owner.pptx"
            Presentation().save(path)
            doc = app.Presentations.Open(str(path), False, False, False)
            try:
                if doc.ReadOnly or Path(doc.FullName) != path:
                    raise RuntimeError("Cannot bind private PowerPoint probe")
                return _file_pid(path)
            finally:
                doc.Close()
    return None


def _check_handle(pid, handle, process, executables):
    if (process.GetProcessId(handle) != pid
            or Path(process.GetModuleFileNameEx(handle, 0)).name.lower() not in executables):
        raise RuntimeError(f"PID {pid} is not the requested Office host")


def _owned_process(before, process, api, executables, *, application_pid=None, timeout=10.0):
    """Only the directly bound PID is eligible. Never substitute another PID."""
    pid = application_pid
    if not pid:
        raise RuntimeError("Cannot identify the private Office instance")
    if pid in before:
        raise RuntimeError(f"COM application PID {pid} existed before this task")
    if pid not in process.EnumProcesses():
        raise RuntimeError(f"COM application PID {pid} is no longer running")
    handle = api.OpenProcess(_PROCESS_ACCESS, False, pid)
    try:
        _check_handle(pid, handle, process, executables)
        return pid, handle
    except BaseException:
        handle.Close()
        raise


@contextmanager
def _private_host(progid, executables):
    import win32api
    import win32event
    import win32process
    import win32com.client as win32

    before = set(win32process.EnumProcesses())
    app = win32.DispatchEx(progid)
    pid, handle = _owned_process(
        before, win32process, win32api, executables, application_pid=_bound_pid(app, progid)
    )
    try:
        _require_idle(app, progid)
        try:
            # A caller's 'as app' binding otherwise keeps Excel alive during wait.
            yield proxy(app)
        finally:
            # Re-verify the bound host without requiring the application to be
            # hidden. PowerPoint may reject Visible=False after Add(), while a
            # changed HWND still identifies a different host.
            observed_pid = _application_pid(app)
            if observed_pid and observed_pid != pid:
                raise RuntimeError(f"{progid} PID changed or became unavailable. Refusing Quit")
            if app.Visible:
                try:
                    app.Visible = False
                except Exception:
                    if progid != "PowerPoint.Application":
                        raise RuntimeError(f"{progid} became visible. Refusing Quit")
                    # PowerPoint's own window can be non-hideable after a
                    # presentation was created. It is still our PID-bound host.
                else:
                    # A mock or a host that can hide was made visible during
                    # the task, which remains a re-verification failure.
                    raise RuntimeError(f"{progid} became visible. Refusing Quit")
            _require_documents_closed(app, progid)
            _check_handle(pid, handle, win32process, executables)
            # A hidden automation-only PowerPoint server exits on final
            # Release. Keep IDispatch alive until pywin32 has dropped its
            # type information. Quit first can disconnect those proxies.
            if (progid == "PowerPoint.Application" and not app.Visible
                    and getattr(app, "__dict__", {}).get("_oleobj_") is not None):
                dispatch = app._oleobj_
                del app
                del dispatch
            else:
                app.Quit()
                del app
            if win32event.WaitForSingleObject(handle, 30000) != 0:
                raise RuntimeError(f"Private {progid} PID {pid} did not exit within 30 seconds")
    finally:
        handle.Close()


# Owned hosts leased by an active outermost session, keyed by program and
# thread.  A nested ``with`` block on the same thread reuses the already
# verified host instead of launching another Office process; the outermost
# block keeps all identity, visibility, document and exit checks.
_ACTIVE_HOSTS: dict = {}
_HOST_LOCK = threading.RLock()


@contextmanager
def office_session(progid, executables):
    """Yield an isolated host. Callers must close their documents before exit.

    Nested sessions for the same program on the same thread lease the parent's
    owned host after re-verifying its PID.  The parent still performs the full
    pre-quit verification and is the only block that requests ``Quit``.
    """
    import pythoncom

    key = (progid, threading.get_ident())
    with _HOST_LOCK:
        lease = _ACTIVE_HOSTS.get(key)
        if lease is not None:
            lease["depth"] += 1
    if lease is not None:
        try:
            if _application_pid(lease["app"]) != lease["pid"]:
                raise RuntimeError(f"{progid} changed during nested session")
            yield lease["app"]
        finally:
            with _HOST_LOCK:
                lease["depth"] -= 1
        return

    # COM initialization is per thread. Origin can release its apartment
    # during cleanup even when pywin32 was imported earlier in the process.
    initialized_here = False
    try:
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
            initialized_here = True
        except pythoncom.com_error as error:
            if error.hresult != _RPC_E_CHANGED_MODE:
                raise
            # Origin has already initialized this thread in a different mode.
        with _private_host(progid, executables) as app:
            lease = {"app": app, "pid": _application_pid(app), "depth": 1}
            if lease["pid"] is not None:
                with _HOST_LOCK:
                    _ACTIVE_HOSTS[key] = lease
            try:
                yield app
            finally:
                with _HOST_LOCK:
                    _ACTIVE_HOSTS.pop(key, None)
    finally:
        if initialized_here:
            pythoncom.CoUninitialize()


def powerpoint_session():
    return office_session("PowerPoint.Application", ("powerpnt.exe", "powerpoint.exe"))


def word_session():
    return office_session("Word.Application", ("winword.exe",))


def excel_session():
    return office_session("Excel.Application", ("excel.exe",))
