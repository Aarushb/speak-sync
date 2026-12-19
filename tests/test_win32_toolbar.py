# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for legacy Windows 10 / 11-21H2 ToolbarWindow32 memory parser."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
import pytest

from speak_sync.backends.win32_toolbar import (
    TBBUTTON64,
    parse_utf16_buffer,
    read_toolbar_tray_icons,
)
from speak_sync.models import TrayLocation


def test_parse_utf16_buffer_extracts_null_terminated_string() -> None:
    raw = "Dropbox 274.4.4841\nUp to date\x00trailing_garbage".encode("utf-16-le")
    assert parse_utf16_buffer(raw) == "Dropbox 274.4.4841\nUp to date"
    assert parse_utf16_buffer(b"") == ""


def test_tbbutton64_struct_layout() -> None:
    assert ctypes.sizeof(TBBUTTON64) == 32


def test_read_toolbar_tray_icons_handles_invalid_hwnd() -> None:
    assert read_toolbar_tray_icons(0, TrayLocation.OVERFLOW) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Requires a live Win32 toolbar")
def test_read_toolbar_tray_icons_from_live_toolbar() -> None:
    from speak_sync.backends.win32_toolbar import _load_win32_dlls

    user32, kernel32 = _load_win32_dlls()
    assert kernel32.VirtualAllocEx.restype is wintypes.LPVOID

    ctypes.WinDLL("comctl32").InitCommonControls()
    user32.CreateWindowExW.restype = wintypes.HWND
    hwnd = user32.CreateWindowExW(
        0, "ToolbarWindow32", None, 0, 0, 0, 0, 0, None, None, None, None
    )
    assert hwnd
    try:
        text = ctypes.create_unicode_buffer("Dropbox 274.4.4841\nUp to date")
        button = TBBUTTON64(idCommand=1, iString=ctypes.addressof(text))
        user32.SendMessageW(hwnd, 0x041E, ctypes.sizeof(TBBUTTON64), 0)  # TB_BUTTONSTRUCTSIZE
        assert user32.SendMessageW(hwnd, 0x0444, 1, ctypes.addressof(button))  # TB_ADDBUTTONSW

        icons = read_toolbar_tray_icons(hwnd, TrayLocation.OVERFLOW)
        assert [i.cleaned_tooltip for i in icons] == ["Dropbox 274.4.4841 - Up to date"]
    finally:
        user32.DestroyWindow(wintypes.HWND(hwnd))
