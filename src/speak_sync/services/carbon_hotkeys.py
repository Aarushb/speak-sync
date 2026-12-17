# Copyright (c) 2026 Aarush Bhat
# Copyright (c) 2026 Ivan Soto
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""macOS global hotkeys through Carbon RegisterEventHotKey.

Unlike an event tap this runs on the main thread, needs no Accessibility or Input Monitoring
permission, and never sees Caps Lock events (which crash a pynput listener thread on current macOS).
"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable

from speak_sync.services.hotkey import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    parse_hotkey_spec,
)

logger = logging.getLogger(__name__)

CARBON_PATH = "/System/Library/Frameworks/Carbon.framework/Carbon"

K_EVENT_CLASS_KEYBOARD = 0x6B657962  # 'keyb'
K_EVENT_HOT_KEY_PRESSED = 5
K_EVENT_PARAM_DIRECT_OBJECT = 0x2D2D2D2D  # '----'
TYPE_EVENT_HOT_KEY_ID = 0x686B6964  # 'hkid'
HOT_KEY_SIGNATURE = 0x5359534B  # 'SYSK'

CARBON_COMMAND = 0x0100
CARBON_SHIFT = 0x0200
CARBON_OPTION = 0x0800
CARBON_CONTROL = 0x1000

# ANSI virtual key codes; Carbon hotkeys match physical keys, not characters.
KEY_CODES: dict[str, int] = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
    "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29,
    "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
}  # fmt: skip


class EventTypeSpec(ctypes.Structure):
    _fields_ = [("event_class", ctypes.c_uint32), ("event_kind", ctypes.c_uint32)]


class EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


HANDLER_TYPE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def to_carbon_hotkey(spec: str) -> tuple[int, int] | None:
    """Convert 'Alt+Shift+1' into (carbon_modifiers, virtual_key_code), or None if unsupported."""
    parsed = parse_hotkey_spec(spec)
    if parsed is None:
        return None
    mod_mask, vk = parsed
    key_code = KEY_CODES.get(chr(vk).lower())
    if key_code is None:
        return None
    modifiers = 0
    for win32_flag, carbon_flag in (
        (MOD_ALT, CARBON_OPTION),
        (MOD_CONTROL, CARBON_CONTROL),
        (MOD_SHIFT, CARBON_SHIFT),
        (MOD_WIN, CARBON_COMMAND),
    ):
        if mod_mask & win32_flag:
            modifiers |= carbon_flag
    return modifiers, key_code


class CarbonHotKeys:
    """Registers hotkeys with the application event target; callbacks run on the main thread."""

    def __init__(self) -> None:
        self._carbon = ctypes.CDLL(CARBON_PATH)
        self._carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
        self._carbon.InstallEventHandler.argtypes = [
            ctypes.c_void_p, HANDLER_TYPE, ctypes.c_uint32,
            ctypes.POINTER(EventTypeSpec), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        ]  # fmt: skip
        self._carbon.RegisterEventHotKey.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, EventHotKeyID,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
        ]  # fmt: skip
        self._carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        self._carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]
        self._carbon.GetEventParameter.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
            ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p,
        ]  # fmt: skip
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._hotkey_refs: list[ctypes.c_void_p] = []
        self._handler_ref = ctypes.c_void_p()
        self._handler = HANDLER_TYPE(self._on_event)
        self._installed = False

    def register(self, spec: str, callback: Callable[[], None]) -> bool:
        """Register one hotkey; returns False if the spec is unsupported or already taken."""
        carbon_hotkey = to_carbon_hotkey(spec)
        if carbon_hotkey is None:
            return False
        if not self._installed and not self._install_handler():
            return False
        modifiers, key_code = carbon_hotkey
        hotkey_id = len(self._callbacks) + 1
        ref = ctypes.c_void_p()
        status = self._carbon.RegisterEventHotKey(
            key_code,
            modifiers,
            EventHotKeyID(HOT_KEY_SIGNATURE, hotkey_id),
            self._carbon.GetApplicationEventTarget(),
            0,
            ctypes.byref(ref),
        )
        if status != 0:
            logger.warning("RegisterEventHotKey failed for %s (status %d)", spec, status)
            return False
        self._callbacks[hotkey_id] = callback
        self._hotkey_refs.append(ref)
        return True

    def unregister_all(self) -> None:
        for ref in self._hotkey_refs:
            self._carbon.UnregisterEventHotKey(ref)
        self._hotkey_refs.clear()
        self._callbacks.clear()
        if self._installed:
            self._carbon.RemoveEventHandler(self._handler_ref)
            self._installed = False

    def _install_handler(self) -> bool:
        spec = EventTypeSpec(K_EVENT_CLASS_KEYBOARD, K_EVENT_HOT_KEY_PRESSED)
        status = self._carbon.InstallEventHandler(
            self._carbon.GetApplicationEventTarget(),
            self._handler,
            1,
            ctypes.byref(spec),
            None,
            ctypes.byref(self._handler_ref),
        )
        if status != 0:
            logger.warning("InstallEventHandler failed (status %d)", status)
            return False
        self._installed = True
        return True

    def _on_event(self, _call_ref, event, _user_data) -> int:
        hotkey_id = EventHotKeyID()
        status = self._carbon.GetEventParameter(
            event,
            K_EVENT_PARAM_DIRECT_OBJECT,
            TYPE_EVENT_HOT_KEY_ID,
            None,
            ctypes.sizeof(hotkey_id),
            None,
            ctypes.byref(hotkey_id),
        )
        callback = self._callbacks.get(hotkey_id.id) if status == 0 else None
        if callback is not None:
            try:
                callback()
            except Exception:
                logger.exception("Hotkey callback failed")
        return 0
