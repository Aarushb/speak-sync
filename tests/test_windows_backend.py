# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit and live integration tests for WindowsTrayBackend (visible and hidden overflow tray)."""

from __future__ import annotations

import sys
import threading
import time
from unittest.mock import MagicMock
import pytest

from speak_sync.backends.windows import (
    WindowsTrayBackend,
    ensure_default_desktop,
    get_windows_build_info,
    resolve_tray_container_hwnds,
)
from speak_sync.models import TrayLocation

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only tray backend tests")


def test_get_windows_build_info() -> None:
    is_w11, is_22h2, build = get_windows_build_info()
    assert build > 0
    if build >= 22621:
        assert is_w11 is True
        assert is_22h2 is True


def test_resolve_tray_container_hwnds_finds_visible_and_overflow() -> None:
    assert ensure_default_desktop() is True
    targets = resolve_tray_container_hwnds()
    assert len(targets) >= 1
    locations = {t.location for t in targets}
    assert TrayLocation.VISIBLE in locations
    if TrayLocation.OVERFLOW in locations:
        assert len(targets) >= 2


def test_windows_tray_backend_live_hidden_overflow_icon_lifecycle() -> None:
    import win32con
    import win32gui

    ensure_default_desktop()
    targets = resolve_tray_container_hwnds()
    if TrayLocation.OVERFLOW not in {t.location for t in targets}:
        pytest.skip("Windows overflow container window not initialized in headless environment")

    backend = WindowsTrayBackend()

    initial_icons = backend.get_tray_icons()
    assert len(initial_icons) > 0

    wc = win32gui.WNDCLASS()
    wc.hInstance = win32gui.GetModuleHandle(None)
    wc.lpszClassName = "SpeakSyncLiveOverflowTestWnd"
    wc.lpfnWndProc = {win32con.WM_DESTROY: lambda h, m, w, l: 0}
    atom = win32gui.RegisterClass(wc)
    hwnd = win32gui.CreateWindow(
        atom,
        "SpeakSyncLiveOverflowTestWnd",
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        wc.hInstance,
        None,
    )
    hicon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
    uid = 9421

    try:
        nid_add = (
            hwnd,
            uid,
            win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
            win32con.WM_USER + 42,
            hicon,
            "SpeakSyncHiddenProbe\nIndexing 12 files...",
        )
        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid_add)

        matched = None
        for _ in range(15):
            time.sleep(0.1)
            icons = backend.get_tray_icons()
            for item in icons:
                if "SpeakSyncHiddenProbe" in item.cleaned_tooltip:
                    matched = item
                    break
            if matched is not None:
                break

        assert matched is not None, "Newly added tray icon should be detected in hidden overflow"
        assert matched.location == TrayLocation.OVERFLOW
        assert "Indexing 12 files..." in matched.cleaned_tooltip

        # Update tooltip while overflow remains completely closed
        nid_mod = (
            hwnd,
            uid,
            win32gui.NIF_TIP,
            win32con.WM_USER + 42,
            hicon,
            "SpeakSyncHiddenProbe\nUp to date",
        )
        win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid_mod)

        updated = None
        for _ in range(15):
            time.sleep(0.1)
            icons = backend.get_tray_icons()
            for item in icons:
                if (
                    "SpeakSyncHiddenProbe" in item.cleaned_tooltip
                    and "Up to date" in item.cleaned_tooltip
                ):
                    updated = item
                    break
            if updated is not None:
                break

        assert updated is not None, "Modified tooltip in hidden overflow should update in real time"
        assert updated.location == TrayLocation.OVERFLOW

    finally:
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (hwnd, uid))
        except Exception:
            pass
        win32gui.DestroyWindow(hwnd)
        win32gui.UnregisterClass(atom, wc.hInstance)
        backend.close()


class _FakeUIAElement:
    """Minimal stand-in for a cached UIA element exposing the properties the backend reads."""

    def __init__(self, name: str, auto_id: str = "NotifyItemIcon") -> None:
        self.CachedName = name
        self.CachedAutomationId = auto_id


class _FakeUIAArray:
    """Minimal stand-in for an IUIAutomationElementArray."""

    def __init__(self, elements: list[_FakeUIAElement]) -> None:
        self._elements = elements
        self.Length = len(elements)

    def GetElement(self, idx: int) -> _FakeUIAElement:
        """Return the element at the given index."""
        return self._elements[idx]


class _FakeContainer:
    """Container whose tray icons are only reachable through a descendant search."""

    def __init__(self, descendants: list[_FakeUIAElement]) -> None:
        self._descendants = descendants

    def FindAllBuildCache(self, scope: int, condition: object, cache_req: object) -> _FakeUIAArray:
        """Return nothing for a children search and the icons for a descendants search."""
        if scope == 4:
            return _FakeUIAArray(self._descendants)
        return _FakeUIAArray([])


def test_visible_tray_icons_nested_below_taskbar_frame_are_found(monkeypatch: pytest.MonkeyPatch) -> None:
    from speak_sync.backends.windows import TrayContainerTarget

    backend = WindowsTrayBackend()
    try:
        container = _FakeContainer(
            [_FakeUIAElement(" Dropbox 283.4.6250\nUp to date. You have 11 unread notifications")]
        )
        monkeypatch.setattr(backend, "_get_element_for_hwnd", lambda hwnd: container)
        target = TrayContainerTarget(
            hwnd=0x1234, location=TrayLocation.VISIBLE, container_kind="xaml_input_site"
        )
        items = backend._extract_items_from_target(target)
    finally:
        backend.close()

    assert len(items) == 1
    assert items[0].location == TrayLocation.VISIBLE
    assert items[0].cleaned_tooltip.startswith("Dropbox 283.4.6250")


def test_ensure_default_desktop_does_not_leak_handles(monkeypatch: pytest.MonkeyPatch) -> None:
    from speak_sync.backends import windows

    handles: list[int] = []
    user32 = MagicMock()
    user32.OpenDesktopW.side_effect = lambda *_a: handles.append(1) or 1
    user32.CloseDesktop.side_effect = lambda *_a: handles.pop()
    monkeypatch.setattr(windows, "_get_user32", lambda: user32)

    for attached in (0, 1):
        monkeypatch.setattr(windows, "_thread_desktop", threading.local())
        user32.SetThreadDesktop.return_value = attached
        for _ in range(5):
            ensure_default_desktop()
        assert len(handles) == attached
