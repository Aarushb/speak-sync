# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for OS autostart command generation and Linux XDG autostart handling."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path
import pytest
import wx

from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.core import autostart
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.ui.tray import SpeakSyncTrayIcon


def test_get_launch_command() -> None:
    cmd = autostart.get_launch_command()
    assert "-m speak_sync" in cmd


def test_linux_xdg_autostart_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(autostart.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert autostart.is_autostart_enabled() is False
    assert autostart.set_autostart_enabled(True) is True
    assert autostart.is_autostart_enabled() is True

    desktop_file = tmp_path / "autostart" / "speak-sync.desktop"
    assert desktop_file.exists()
    assert "SpeakSync" in desktop_file.read_text(encoding="utf-8")

    assert autostart.set_autostart_enabled(False) is True
    assert autostart.is_autostart_enabled() is False


def test_macos_launch_agent_arguments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(autostart.sys, "platform", "darwin")
    monkeypatch.setattr(autostart.Path, "home", lambda: tmp_path)
    plist = tmp_path / "Library" / "LaunchAgents" / "com.aarushb.speak_sync.plist"

    assert autostart.set_autostart_enabled(True) is True
    args = plistlib.loads(plist.read_bytes())["ProgramArguments"]
    assert args[1:] == ["-m", "speak_sync"]

    # The packaged app rejects "-m speak_sync", so it must be launched without arguments
    monkeypatch.setattr(autostart.sys, "frozen", True, raising=False)
    assert autostart.set_autostart_enabled(True) is True
    args = plistlib.loads(plist.read_bytes())["ProgramArguments"]
    assert args == [sys.executable]


class _FakeKey(dict):
    """Registry key usable as a context manager."""

    def __enter__(self) -> _FakeKey:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


class _FakeRegistry:
    """In-memory winreg replacement so tests never touch the real registry."""

    HKEY_CURRENT_USER = KEY_READ = KEY_SET_VALUE = REG_SZ = 1

    def __init__(self) -> None:
        self.keys = {
            autostart.RUN_KEY_PATH: _FakeKey(),
            autostart.STARTUP_APPROVED_KEY_PATH: _FakeKey(),
        }

    def OpenKey(self, _root: int, path: str, *_args: int) -> _FakeKey:  # noqa: N802
        return self.keys[path]

    def QueryValueEx(self, key: _FakeKey, name: str) -> tuple[object, int]:  # noqa: N802
        if name not in key:
            raise FileNotFoundError(name)
        return key[name], self.REG_SZ

    def SetValueEx(self, key: _FakeKey, name: str, _res: int, _type: int, value: str) -> None:  # noqa: N802
        key[name] = value

    def DeleteValue(self, key: _FakeKey, name: str) -> None:  # noqa: N802
        if name not in key:
            raise FileNotFoundError(name)
        del key[name]


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> _FakeRegistry:
    fake = _FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(autostart.sys, "platform", "win32")
    return fake


def test_windows_autostart_roundtrip(registry: _FakeRegistry) -> None:
    assert autostart.is_autostart_enabled() is False
    assert autostart.set_autostart_enabled(True) is True
    assert autostart.is_autostart_enabled() is True
    assert autostart.set_autostart_enabled(False) is True
    assert autostart.is_autostart_enabled() is False
    assert registry.keys[autostart.RUN_KEY_PATH] == {}


def test_windows_autostart_respects_task_manager(registry: _FakeRegistry) -> None:
    autostart.set_autostart_enabled(True)
    approved = registry.keys[autostart.STARTUP_APPROVED_KEY_PATH]

    approved["SpeakSync"] = bytes([2]) + bytes(11)
    assert autostart.is_autostart_enabled() is True

    approved["SpeakSync"] = bytes([3]) + bytes(11)
    assert autostart.is_autostart_enabled() is False

    # Turning it on in the app must also undo the Task Manager override
    autostart.set_autostart_enabled(True)
    assert autostart.is_autostart_enabled() is True


def test_tray_menu_shows_autostart_set_by_installer(
    wx_app: wx.App, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("speak_sync.ui.tray.is_autostart_enabled", lambda: True)
    cfg = AppConfig(run_on_startup=False)
    tray = SpeakSyncTrayIcon(
        config=cfg,
        monitor=TrayMonitorService(StaticTrayBackend(), cfg),
        on_speak_slot=lambda _s: None,
        on_copy_slot=lambda _s: None,
        on_speak_summary=lambda: None,
        on_open_manage_dialog=lambda: None,
        on_open_shortcuts_dialog=lambda: None,
        on_config_mutated=lambda: None,
        on_exit=lambda: None,
    )
    try:
        menu = tray.build_context_menu()
        item = menu.FindItemById(menu.FindItem("Run on System Startup"))
        assert item.IsChecked()

        # One click must turn it off, not on
        tray._toggle_startup(wx.CommandEvent())
        assert cfg.run_on_startup is False
        menu.Destroy()
    finally:
        tray.Destroy()
