# SPDX-License-Identifier: MIT
"""Identity must be proven before work and re-checked before requesting exit."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_session import origin_session


@pytest.fixture
def server(monkeypatch):
    op = Mock(oext=True, po=False)

    def show():
        op.po = True
        return False

    op.get_show.side_effect = show
    op.lt_float.side_effect = lambda v: 0 if v.startswith("run.") else 84.0
    op.exit.side_effect = lambda: setattr(op, "po", False)
    handle = Mock()
    proc = SimpleNamespace(
        EnumProcesses=lambda: [40, 42], GetModuleFileNameEx=lambda *_: "Origin64.exe"
    )
    event = Mock(WAIT_TIMEOUT=258, WAIT_OBJECT_0=0)
    event.WaitForSingleObject.side_effect = [258, 0]
    for name, module in (
        ("originpro", op),
        ("win32process", proc),
        ("win32api", SimpleNamespace(OpenProcess=lambda *args: handle)),
        ("win32event", event),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    return op, handle, event


def test_exit_even_on_error(server):
    op, handle, event = server
    with pytest.raises(ValueError), origin_session():
        op.set_show.assert_called_once_with(False)
        raise ValueError("Synthetic edit error")
    op.exit.assert_called_once()
    handle.Close.assert_called_once()
    assert event.WaitForSingleObject.call_count == 2


def test_already_attached_is_untouched(server):
    op, _, _ = server
    op.po = True
    with pytest.raises(RuntimeError), origin_session():
        pytest.fail()
    assert not op.mock_calls


@pytest.mark.parametrize("pid", [40.0, float("nan"), 0.0])
def test_existing_or_unknown_pid(server, pid):
    op, _, _ = server
    op.lt_float.side_effect = [0, pid]
    with pytest.raises(RuntimeError), origin_session():
        pytest.fail()
    op.exit.assert_not_called()
    op.set_show.assert_not_called()


def test_identity_changed(server):
    op, handle, _ = server
    op.lt_float.side_effect = [0, 84.0, 84.0, 42.0]
    with pytest.raises(RuntimeError, match="ownership"), origin_session():
        pass
    op.exit.assert_not_called()
    handle.Close.assert_called_once()


def test_no_forced_exit_on_timeout(server):
    op, handle, event = server
    event.WaitForSingleObject.side_effect = [258, 258]
    with pytest.raises(RuntimeError, match="did not exit"), origin_session():
        pass
    op.exit.assert_called_once()
    handle.Close.assert_called_once()
