# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for programmatic system tray icon generation."""

from __future__ import annotations

import wx
from speak_sync.ui.icon_gen import create_tray_bitmap, create_tray_icon


def test_create_tray_icons_for_all_modes(wx_app: wx.App) -> None:
    for mode in ("idle", "syncing", "problem"):
        bmp = create_tray_bitmap(status_mode=mode, size=32)
        assert bmp.IsOk() is True
        assert bmp.GetWidth() == 32
        assert bmp.GetHeight() == 32

        icon = create_tray_icon(status_mode=mode, size=32)
        assert icon.IsOk() is True
