# SPDX-License-Identifier: MIT
"""One private, hidden Origin automation server per operation on Windows."""

from contextlib import contextmanager
from pathlib import Path
import threading
import traceback

# Private server leased by the active outermost session on each thread.  A
# nested ``with origin_session()`` reuses it after re-verifying PID and
# visibility, so composite Origin workflows start one server, not one per
# helper call.  Cleanup still happens only at the outermost exit.
_ACTIVE_SESSIONS: dict = {}
_SESSION_LOCK = threading.RLock()


def _server_pid(op):
    value = op.lt_float("spi_private_pid()")
    if not 0 < value < 2**32 or int(value) != value:
        raise RuntimeError("Origin server identity unavailable")
    return int(value)


def _identify(op, before):
    if op.get_show():
        raise RuntimeError("Unexpected visible Origin session, refusing access")
    helper = Path(__file__).with_name("origin_session_pid.c").resolve()
    op.set_lt_str("spiPidSource", str(helper))
    if op.lt_float('run.LoadOC("%(spiPidSource$)",16)') != 0:
        raise RuntimeError("Cannot load Origin PID helper")
    pid = _server_pid(op)
    if pid in before:
        raise RuntimeError("Refusing to use a pre-existing Origin process")
    return pid


@contextmanager
def origin_session():
    import originpro as op
    import win32api
    import win32event
    import win32process

    key = threading.get_ident()
    with _SESSION_LOCK:
        lease = _ACTIVE_SESSIONS.get(key)
        if lease is not None:
            if lease["op"] is not op:
                lease = None
            else:
                lease["depth"] += 1
    if lease is not None:
        try:
            if (not op.oext or not op.po or op.get_show()
                    or _server_pid(op) != lease["pid"]):
                raise RuntimeError(
                    "Origin ownership or visibility changed during nested session"
                )
            yield op
        finally:
            with _SESSION_LOCK:
                lease["depth"] -= 1
        return

    # The external originpro wrapper creates Application lazily. Never adopt an
    # already initialized wrapper, or use ApplicationSI/attach.
    if not op.oext or bool(op.po):
        raise RuntimeError(
            "Run from fresh external Python without an Origin connection"
        )
    before = set(win32process.EnumProcesses())
    handle = None
    try:
        pid = _identify(op, before)
        # Hold a reference to the process object across teardown. No terminate rights.
        handle = win32api.OpenProcess(0x100410, False, pid)
        image = Path(win32process.GetModuleFileNameEx(handle, 0)).name.lower()
        if image not in ("origin64.exe", "origin.exe") or _server_pid(op) != pid:
            raise RuntimeError("Unexpected Origin process identity")
        try:
            op.set_show(False)
            if op.get_show():
                raise RuntimeError("Cannot keep the private Origin server hidden")
            with _SESSION_LOCK:
                _ACTIVE_SESSIONS[key] = {"op": op, "pid": pid, "depth": 1}
            try:
                yield op
            except Exception as error:
                # Unwound helper frames can keep graph/sheet COM proxies alive
                # past Application.Exit. Release their locals, keeping the
                # original exception and stack. Active frames are skipped.
                traceback.clear_frames(error.__traceback__)
                raise
            finally:
                with _SESSION_LOCK:
                    _ACTIVE_SESSIONS.pop(key, None)
        finally:
            if win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT:
                if not op.po or _server_pid(op) != pid or op.get_show():
                    raise RuntimeError(
                        f"Origin ownership or visibility changed, no exit requested for PID {pid}"
                    )
                op.exit()
                if (
                    win32event.WaitForSingleObject(handle, 10000)
                    != win32event.WAIT_OBJECT_0
                ):
                    raise RuntimeError(
                        f"Private Origin PID {pid} did not exit within 10 seconds"
                    )
    finally:
        if handle is not None:
            handle.Close()
        if op.po:
            # Release only, even on a failed ownership check. Never kill by PID.
            op.detach()
