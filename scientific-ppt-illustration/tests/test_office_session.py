import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from office_session import _owned_process, powerpoint_session


def fake_modules(monkeypatch):
    app = Mock()
    client = ModuleType("win32com.client")
    client.DispatchEx = Mock(return_value=app)
    package = ModuleType("win32com")
    package.client = client
    process = SimpleNamespace(
        EnumProcesses=Mock(side_effect=[[10, 20], [10, 20, 30]]),
        GetModuleFileNameEx=lambda handle, _: "POWERPNT.EXE",
    )
    handle = Mock()
    api = SimpleNamespace(OpenProcess=lambda *args: handle)
    event = SimpleNamespace(WaitForSingleObject=Mock(return_value=0))
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setitem(sys.modules, "win32process", process)
    monkeypatch.setitem(sys.modules, "win32api", api)
    monkeypatch.setitem(sys.modules, "win32event", event)
    return app, handle, event


def test_powerpoint_session_uses_dispatch_ex_and_waits_for_owned_process(monkeypatch):
    app, handle, event = fake_modules(monkeypatch)
    with powerpoint_session() as current:
        assert current is app
    app.Quit.assert_called_once()
    event.WaitForSingleObject.assert_called_once_with(handle, 10000)
    handle.Close.assert_called_once()


def test_owned_process_prefers_com_bound_pid(monkeypatch):
    handle = Mock()
    process = SimpleNamespace(
        EnumProcesses=Mock(side_effect=[[10], [10, 20]]),
        GetModuleFileNameEx=lambda current, _: "EXCEL.EXE",
    )
    api = SimpleNamespace(OpenProcess=lambda *args: handle)
    assert _owned_process(
        {10}, process, api, ("excel.exe",), application_pid=20, timeout=0.2
    ) == (20, handle)
    handle.Close.assert_not_called()


def test_owned_process_rejects_ambiguous_fallback():
    handles = [Mock(), Mock()]
    opened = list(handles)
    process = SimpleNamespace(
        EnumProcesses=lambda: [10, 20, 30],
        GetModuleFileNameEx=lambda current, _: "POWERPNT.EXE",
    )
    api = SimpleNamespace(OpenProcess=lambda *args: handles.pop(0))
    with pytest.raises(RuntimeError, match="Ambiguous"):
        _owned_process({10}, process, api, ("powerpnt.exe",), timeout=0.1)
    assert all(handle.Close.called for handle in opened)


def test_powerpoint_session_does_not_yield_when_process_identity_is_missing(monkeypatch):
    app, _, _ = fake_modules(monkeypatch)
    sys.modules["win32process"].EnumProcesses = lambda: [10]
    with pytest.raises(RuntimeError, match="identify"):
        with powerpoint_session():
            pytest.fail("session should not yield without a new PowerPoint process")
    # Ownership was never established, so an existing Office instance is not
    # closed as a cleanup side effect.
    assert app.Quit.call_count == 0
