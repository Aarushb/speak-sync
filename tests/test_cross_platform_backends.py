# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for LinuxTrayBackend, MacOSTrayBackend, StaticTrayBackend, and create_tray_backend."""

from __future__ import annotations

from pathlib import Path

from speak_sync.backends import (
    LinuxTrayBackend,
    MacOSTrayBackend,
    StaticTrayBackend,
    WindowsTrayBackend,
    create_tray_backend,
)
from speak_sync.backends.linux import parse_sni_registered_items
from speak_sync.backends.macos import (
    MenuExtraEntry,
    ScanResult,
    ScanStatus,
    entries_to_icons,
)
from speak_sync.models import TrayIconItem, TrayLocation


def test_create_tray_backend_factory() -> None:
    win = create_tray_backend("win32")
    assert isinstance(win, WindowsTrayBackend)
    win.close()

    mac = create_tray_backend("darwin")
    assert isinstance(mac, MacOSTrayBackend)

    lin = create_tray_backend("linux")
    assert isinstance(lin, LinuxTrayBackend)


def test_static_tray_backend() -> None:
    item = TrayIconItem(
        raw_tooltip="Dropbox - Up to date",
        cleaned_tooltip="Dropbox - Up to date",
        location=TrayLocation.VISIBLE,
    )
    backend = StaticTrayBackend([item])
    assert backend.platform_name == "StaticTestBackend"
    assert backend.get_tray_icons() == [item]


def test_parse_sni_registered_items_and_linux_backend(tmp_path: Path) -> None:
    watcher_output = (
        "(<[':1.84/org/ayatana/NotificationItem/dropbox_client_1', "
        "'org.kde.StatusNotifierItem-4120-1/StatusNotifierItem']>,)"
    )
    parsed = parse_sni_registered_items(watcher_output)
    assert parsed == [
        (":1.84", "/org/ayatana/NotificationItem/dropbox_client_1"),
        ("org.kde.StatusNotifierItem-4120-1", "/StatusNotifierItem"),
    ]

    def fake_runner(cmd: list[str]) -> str:
        if "RegisteredStatusNotifierItems" in cmd:
            return watcher_output
        if ":1.84" in cmd:
            return "({'Title': <'Dropbox'>, 'ToolTip': <'Syncing 3 files...'>},)"
        if "org.kde.StatusNotifierItem-4120-1" in cmd:
            return "({'Title': <'Nextcloud'>, 'ToolTip': <'All files are in sync'>},)"
        return ""

    backend = LinuxTrayBackend(
        command_runner=fake_runner,
        dropbox_socket_path=tmp_path / "nonexistent_socket",
    )
    icons = backend.get_tray_icons()
    assert len(icons) == 2
    assert icons[0].cleaned_tooltip == "Dropbox - Syncing 3 files..."
    assert icons[1].cleaned_tooltip == "Nextcloud - All files are in sync"


UPLOADING_TEXT = (
    "Dropbox 281.4.5455\nUploading 6 files (307.4 KB/sec, 4 mins). You have 8 unread notifications"
)


def test_macos_entries_to_icons_uses_tooltip_normalization() -> None:
    entries = [
        MenuExtraEntry("Dropbox", ["", "", UPLOADING_TEXT, ""]),
        MenuExtraEntry("OneDrive", ["", "OneDrive - Personal - Up to date", "", ""]),
        MenuExtraEntry("Clock", ["", "", "", ""]),
        MenuExtraEntry("Dropbox", ["", "", UPLOADING_TEXT, ""]),
    ]
    icons = entries_to_icons(entries, strip_unread_notifications=True)
    assert [i.process_name for i in icons] == ["Dropbox", "OneDrive", "Clock"]
    assert icons[0].cleaned_tooltip == (
        "Dropbox 281.4.5455 - Uploading 6 files (307.4 KB/sec, 4 mins)"
    )
    assert icons[1].cleaned_tooltip == "OneDrive - Personal - Up to date"
    assert icons[2].cleaned_tooltip == "Clock"


def test_macos_backend_reports_denied_scan_instead_of_silent_empty() -> None:
    denied = ScanResult(ScanStatus.DENIED, message="Accessibility permission is not granted.")
    backend = MacOSTrayBackend(scanner=lambda: denied)
    assert backend.get_tray_icons() == []
    assert backend.scan_problem == "Accessibility permission is not granted."


def test_macos_backend_empty_successful_scan_has_no_problem() -> None:
    backend = MacOSTrayBackend(scanner=lambda: ScanResult(ScanStatus.OK, timed_out=["Hung App"]))
    assert backend.get_tray_icons() == []
    assert backend.scan_problem == ""
    assert backend.last_scan.timed_out == ["Hung App"]


def test_macos_backend_returns_scanned_icons() -> None:
    entries = [MenuExtraEntry("Dropbox", ["", "", "Dropbox\nUp to date", ""])]
    backend = MacOSTrayBackend(scanner=lambda: ScanResult(ScanStatus.OK, entries=entries))
    icons = backend.get_tray_icons()
    assert [i.cleaned_tooltip for i in icons] == ["Dropbox - Up to date"]


def test_macos_scan_skips_own_process(monkeypatch) -> None:
    import os
    import sys
    import types

    from speak_sync.backends.macos import scan_menu_bar_extras

    queried_pids: list[int] = []

    class FakeApp:
        def __init__(self, pid: int, name: str, policy: int = 0) -> None:
            self._pid = pid
            self._name = name
            self._policy = policy

        def activationPolicy(self) -> int:
            return self._policy

        def processIdentifier(self) -> int:
            return self._pid

        def localizedName(self) -> str:
            return self._name

    class FakeWorkspace:
        def runningApplications(self):
            return [
                FakeApp(os.getpid(), "SpeakSync", policy=1),
                FakeApp(999999, "Dropbox", policy=1),
                FakeApp(888888, "Daemon", policy=2),
            ]

    fake_appkit = types.ModuleType("AppKit")
    fake_appkit.NSWorkspace = types.SimpleNamespace(sharedWorkspace=lambda: FakeWorkspace())

    fake_as = types.ModuleType("ApplicationServices")
    fake_as.kAXErrorSuccess = 0
    fake_as.kAXErrorAPIDisabled = -25211
    fake_as.kAXErrorCannotComplete = -25204
    fake_as.AXIsProcessTrusted = lambda: True

    def fake_create_app(pid: int):
        queried_pids.append(pid)
        return ("app", pid)

    fake_as.AXUIElementCreateApplication = fake_create_app
    fake_as.AXUIElementSetMessagingTimeout = lambda _el, _t: 0

    def fake_copy_attr(el, attr, _unused):
        if el == ("app", 999999) and attr == "AXExtrasMenuBar":
            return (0, "bar")
        if el == "bar" and attr == "AXChildren":
            return (0, ["child"])
        if el == "child" and attr == "AXHelp":
            return (0, "Up to date.")
        return (-1, None)

    fake_as.AXUIElementCopyAttributeValue = fake_copy_attr

    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)
    monkeypatch.setitem(sys.modules, "ApplicationServices", fake_as)

    result = scan_menu_bar_extras()
    assert result.status is ScanStatus.OK
    assert queried_pids == [999999]
    assert len(result.entries) == 1
    assert result.entries[0].process_name == "Dropbox"
    assert "Up to date." in result.entries[0].texts
