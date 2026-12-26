# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import office_session as sessions


@pytest.fixture
def host(monkeypatch):
    app = Mock(Visible=False, Hwnd=300)
    app.ProtectedViewWindows.Count = 0
    app.Presentations.Count = 0
    app.Workbooks.Count = 0
    app.Documents.Count = 0
    client = ModuleType("win32com.client")
    client.DispatchEx = Mock(return_value=app)
    package = ModuleType("win32com")
    package.client = client
    process = SimpleNamespace(
        EnumProcesses=Mock(side_effect=[[10, 20], [10, 20, 30, 40]]),
        GetWindowThreadProcessId=Mock(side_effect=lambda h: (1, h // 10)),
        GetProcessId=Mock(return_value=30),
        GetModuleFileNameEx=Mock(return_value="POWERPNT.EXE"),
    )
    handle = Mock()
    api = SimpleNamespace(OpenProcess=Mock(return_value=handle))
    event = SimpleNamespace(WaitForSingleObject=Mock(return_value=0))
    class ComError(Exception):
        def __init__(self, hresult):
            self.hresult = hresult

    com = SimpleNamespace(COINIT_APARTMENTTHREADED=2, CoInitializeEx=Mock(),
                          CoUninitialize=Mock(), com_error=ComError)
    monkeypatch.setitem(sys.modules, "pythoncom", com)
    for name, module in (("win32com", package), ("win32com.client", client),
                         ("win32process", process), ("win32api", api), ("win32event", event)):
        monkeypatch.setitem(sys.modules, name, module)
    return SimpleNamespace(app=app, handle=handle, event=event, api=api, process=process, com=com,
                           dispatch=client.DispatchEx)


@pytest.mark.parametrize("session,image", [(sessions.powerpoint_session, "POWERPNT.EXE"),
                                           (sessions.word_session, "WINWORD.EXE"),
                                           (sessions.excel_session, "EXCEL.EXE")])
def test_nested_session_on_same_thread_reuses_owned_host(host, session, image):
    host.process.GetModuleFileNameEx.return_value = image
    with session() as outer:
        with session() as inner:
            assert inner.Hwnd == outer.Hwnd == 300
            host.dispatch.assert_called_once()
            host.app.Quit.assert_not_called()
        # Leaving the inner block must not close the host used by the outer block.
        host.app.Quit.assert_not_called()
        with session() as third:
            assert third.Hwnd == 300
    host.dispatch.assert_called_once()
    host.app.Quit.assert_called_once()
    host.com.CoInitializeEx.assert_called_once()
    host.com.CoUninitialize.assert_called_once()
    assert sessions._ACTIVE_HOSTS == {}


def test_nested_session_refuses_changed_host(host):
    with pytest.raises(RuntimeError, match="changed during nested session"):
        with sessions.powerpoint_session():
            host.app.Hwnd = 100
            try:
                with sessions.powerpoint_session():
                    pytest.fail("changed host was leased")
            finally:
                host.app.Hwnd = 300
    host.dispatch.assert_called_once()
    host.app.Quit.assert_called_once()
    assert sessions._ACTIVE_HOSTS == {}


def test_session_after_outer_exit_launches_a_new_host(host):
    with sessions.powerpoint_session():
        pass
    host.process.EnumProcesses.side_effect = [[10, 20], [10, 20, 30, 40]]
    with sessions.powerpoint_session():
        pass
    assert host.dispatch.call_count == 2
    assert host.app.Quit.call_count == 2
    assert sessions._ACTIVE_HOSTS == {}


def test_only_bound_pid_can_be_used_when_two_hosts_start(host):
    with sessions.powerpoint_session() as current:
        assert current.Hwnd == 300
    host.api.OpenProcess.assert_called_once_with(sessions._PROCESS_ACCESS, False, 30)
    host.app.Quit.assert_called_once()
    host.com.CoInitializeEx.assert_called_once_with(2)
    host.com.CoUninitialize.assert_called_once()
    host.event.WaitForSingleObject.assert_called_once_with(host.handle, 30000)
    host.handle.Close.assert_called_once()


@pytest.mark.parametrize("session", [sessions.powerpoint_session, sessions.excel_session,
                                      sessions.word_session])
def test_com_pid_before_dispatch_never_yields_or_quits(host, session):
    host.app.Hwnd = 100
    with pytest.raises(RuntimeError, match="existed before"):
        with session():
            pytest.fail("existing host was yielded")
    host.api.OpenProcess.assert_not_called()
    host.app.Quit.assert_not_called()
    host.com.CoUninitialize.assert_called_once()


@pytest.mark.parametrize("running", [[10, 20, 30], [10, 20, 30, 40]])
def test_no_ownership_by_process_delta_alone(host, running):
    host.process.EnumProcesses.side_effect = [[10, 20], running]
    host.app.Hwnd = host.app.HWND = 0
    with pytest.raises(RuntimeError, match="identify"):
        with sessions.excel_session():
            pytest.fail("unbound host was yielded")
    host.app.Quit.assert_not_called()
    host.api.OpenProcess.assert_not_called()


@pytest.mark.parametrize("change", ["visible", "documents", "pid", "executable", "protected"])
def test_reverify_before_quit(host, change):
    with pytest.raises(RuntimeError):
        with sessions.powerpoint_session() as app:
            if change == "visible":
                app.Visible = True
            elif change == "documents":
                app.Presentations.Count = 1
            elif change == "protected":
                app.ProtectedViewWindows.Count = 1
            elif change == "pid":
                app.Hwnd = 100
            else:
                host.process.GetModuleFileNameEx.return_value = "wrong.exe"
    host.app.Quit.assert_not_called()
    host.handle.Close.assert_called_once()


@pytest.mark.parametrize("bad", ["pid", "image"])
def test_wrong_process_handle_or_image_is_released(host, bad):
    if bad == "pid":
        host.process.GetProcessId.return_value = 40
    else:
        host.process.GetModuleFileNameEx.return_value = "EXCEL.EXE"
    with pytest.raises(RuntimeError, match="requested Office host"):
        with sessions.powerpoint_session():
            pytest.fail("wrong host")
    host.app.Quit.assert_not_called()
    host.handle.Close.assert_called_once()


def test_word_probe_is_closed_even_for_existing_pid(host):
    host.app.Hwnd = host.app.HWND = 0
    marker = host.app.Documents.Add.return_value
    marker.Windows.return_value.Hwnd = 100
    with pytest.raises(RuntimeError, match="existed before"):
        with sessions.word_session():
            pytest.fail("existing Word instance")
    marker.Close.assert_called_once_with(0)
    host.app.Quit.assert_not_called()


def test_hidden_powerpoint_rejects_unverified_file_holder(host, monkeypatch):
    host.app.Hwnd = host.app.HWND = 0
    marker = Mock(ReadOnly=False)
    def open_marker(name, *args):
        marker.FullName = name
        return marker
    host.app.Presentations.Open.side_effect = open_marker
    monkeypatch.setattr(sessions, "_file_pid", Mock(side_effect=OSError("ambiguous")))
    with pytest.raises(OSError, match="ambiguous"):
        with sessions.powerpoint_session():
            pytest.fail("unverified host")
    marker.Close.assert_called_once()
    assert not Path(marker.FullName).exists()
    host.app.Quit.assert_not_called()


def test_timeout_reported_without_forced_exit(host):
    host.event.WaitForSingleObject.return_value = 258
    with pytest.raises(RuntimeError, match="30 seconds"):
        with sessions.powerpoint_session():
            pass
    host.handle.Close.assert_called_once()
    host.app.Quit.assert_called_once()


def test_office_preserves_origin_com_apartment(host):
    host.com.CoInitializeEx.side_effect = host.com.com_error(sessions._RPC_E_CHANGED_MODE)
    with sessions.powerpoint_session():
        pass
    host.app.Quit.assert_called_once()
    host.com.CoUninitialize.assert_not_called()


def test_hidden_dispatch_release_requires_verified_exit(host):
    host.app._oleobj_ = object()
    host.event.WaitForSingleObject.return_value = 258
    with pytest.raises(RuntimeError, match="30 seconds"):
        with sessions.powerpoint_session():
            pass
    host.app.Quit.assert_not_called()
    host.event.WaitForSingleObject.assert_called_once_with(host.handle, 30000)
    host.handle.Close.assert_called_once()


@pytest.mark.parametrize("change", ["pid", "foreign_doc", "protected_doc"])
def test_hidden_dispatch_never_bypasses_ownership_checks(host, change):
    host.app._oleobj_ = object()
    with pytest.raises(RuntimeError):
        with sessions.powerpoint_session():
            if change == "pid":
                host.app.Hwnd = 100
            elif change == "foreign_doc":
                host.app.Presentations.Count = 1
            else:
                host.app.ProtectedViewWindows.Count = 1
    host.event.WaitForSingleObject.assert_not_called()
    host.app.Quit.assert_not_called()
    host.handle.Close.assert_called_once()
