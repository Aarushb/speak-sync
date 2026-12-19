# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for GlobalHotkeyService, hotkey parsing, modifier remapping, and double-press detection."""

from __future__ import annotations

import ctypes
import sys
import pytest
import wx

from speak_sync.services.hotkey import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    GlobalHotkeyService,
    flags_to_modifier,
    modifier_to_flags,
    normalize_modifier_display,
    parse_hotkey_spec,
    register_win32_hotkey,
    to_pynput_combo,
)


def test_parse_hotkey_spec_and_pynput_conversion() -> None:
    assert parse_hotkey_spec("Alt+Shift+1") == (MOD_ALT | MOD_SHIFT, ord("1"))
    assert parse_hotkey_spec("Alt+Shift+!") == (MOD_ALT | MOD_SHIFT, ord("1"))
    assert parse_hotkey_spec("<ctrl>+<shift>+<cmd>+m") == (
        MOD_CONTROL | MOD_SHIFT | MOD_WIN,
        ord("M"),
    )
    assert parse_hotkey_spec("invalid") is None

    assert to_pynput_combo("Alt+Shift+1") == "<alt>+<shift>+1"
    assert to_pynput_combo("Ctrl+Shift+Win+M") == "<ctrl>+<shift>+<cmd>+m"
    assert normalize_modifier_display("<alt>+<shift>") == "Alt+Shift"
    assert normalize_modifier_display("") == "Alt+Shift"


def test_modifier_flag_roundtrip() -> None:
    assert modifier_to_flags("Alt+Shift") == (False, True, True, False)
    assert modifier_to_flags("Ctrl+Alt+Shift") == (True, True, True, False)
    assert flags_to_modifier(ctrl=True, alt=True, shift=False, win=False) == "Ctrl+Alt"
    assert flags_to_modifier() == "Alt+Shift"


def test_global_hotkey_service_single_and_double_press() -> None:
    slot_calls: list[tuple[int, bool]] = []
    summary_calls: list[int] = []
    manage_calls: list[int] = []

    svc = GlobalHotkeyService(
        on_slot_hotkey=lambda slot, is_double: slot_calls.append((slot, is_double)),
        on_summary_hotkey=lambda: summary_calls.append(1),
        on_manage_hotkey=lambda: manage_calls.append(1),
    )

    bindings = svc.build_hotkey_map()
    assert "Alt+Shift+1" in bindings
    assert "Alt+Shift+9" in bindings
    assert "Alt+Shift+0" in bindings
    assert "Alt+Shift+M" in bindings

    # Remap modifier to Ctrl+Alt+Shift while number row 1-9 and 0 remain fixed
    remapped = svc.build_hotkey_map("Ctrl+Alt+Shift", "Alt+Shift+0", "Ctrl+Alt+Shift+M")
    assert "Ctrl+Alt+Shift+1" in remapped
    assert "Ctrl+Alt+Shift+9" in remapped
    assert "Ctrl+Alt+Shift+0" in remapped

    # First press at t=10.0 -> single press (is_double=False)
    assert svc.handle_slot_trigger(1, now=10.0) is False
    assert slot_calls[-1] == (1, False)

    # Second press at t=10.25 (within 0.45s threshold) -> double press (is_double=True)
    assert svc.handle_slot_trigger(1, now=10.25) is True
    assert slot_calls[-1] == (1, True)

    # Third press at t=12.0 (after threshold) -> single press again
    assert svc.handle_slot_trigger(1, now=12.0) is False
    assert slot_calls[-1] == (1, False)

    svc.handle_summary_trigger()
    assert len(summary_calls) == 1

    svc.handle_manage_trigger()
    assert len(manage_calls) == 1


def test_hotkey_service_no_wx_frame_on_non_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    registered: list[str] = []

    class FakeCarbonHotKeys:
        def register(self, spec, _callback):
            registered.append(spec)
            return True

        def unregister_all(self):
            registered.clear()

    monkeypatch.setattr(
        "speak_sync.services.carbon_hotkeys.CarbonHotKeys", FakeCarbonHotKeys
    )

    class DummyApp:
        @staticmethod
        def Get():
            return object()

    class DummyModule:
        App = DummyApp

        class Frame:
            def __init__(self, *args, **kwargs):
                raise AssertionError("Frame should never be instantiated on non-Windows")

    svc = GlobalHotkeyService(
        on_slot_hotkey=lambda _s, _d: None,
        on_summary_hotkey=lambda: None,
        on_manage_hotkey=lambda: None,
    )
    # On darwin, start should NOT attempt to create wx.Frame
    assert svc.start(wx_module=DummyModule)
    assert svc._wx_host_frame is None
    assert "Alt+Shift+1" in registered and "Alt+Shift+M" in registered
    svc.stop()
    assert registered == []



def test_carbon_hotkey_conversion() -> None:
    from speak_sync.services.carbon_hotkeys import to_carbon_hotkey

    assert to_carbon_hotkey("Alt+Shift+1") == (0x0800 | 0x0200, 18)
    assert to_carbon_hotkey("Ctrl+Alt+Shift+M") == (0x1000 | 0x0800 | 0x0200, 46)
    assert to_carbon_hotkey("Win+0") == (0x0100, 29)
    assert to_carbon_hotkey("Alt+Shift+Q") == (0x0800 | 0x0200, 12)
    assert to_carbon_hotkey("nonsense") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Requires Win32 RegisterHotKey")
def test_win32_hotkeys_register_dispatch_and_unregister(wx_app: wx.App) -> None:
    calls: list[int] = []
    svc = GlobalHotkeyService(
        on_slot_hotkey=lambda slot, _double: calls.append(slot),
        on_summary_hotkey=lambda: calls.append(0),
        on_manage_hotkey=lambda: calls.append(10),
    )
    assert svc.start("Ctrl+Alt+Shift", "Ctrl+Alt+Shift+0", "Ctrl+Alt+Shift+M", wx_module=wx)
    try:
        assert len(svc._registered_wx_ids) == 11
        hwnd = svc._wx_host_frame.GetHandle()
        # A taken combination cannot be registered a second time
        mods, vk = parse_hotkey_spec("Ctrl+Alt+Shift+1")
        assert not register_win32_hotkey(hwnd, 1, mods, vk)
        # WM_HOTKEY for slot 1
        ctypes.WinDLL("user32").SendMessageW(ctypes.c_void_p(hwnd), 0x0312, 7000, (vk << 16) | mods)
        assert calls == [1]
    finally:
        svc.stop()

    frame = wx.Frame(None)
    try:
        assert register_win32_hotkey(frame.GetHandle(), 1, mods, vk)
        assert frame.UnregisterHotKey(1)
    finally:
        frame.Destroy()
