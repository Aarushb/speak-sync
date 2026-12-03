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
