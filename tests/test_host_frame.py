# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests that the app keeps a hidden top-level window so the wx main loop does not end at once."""

import wx

from speak_sync.__main__ import create_host_frame


def test_host_frame_is_top_level_and_hidden(wx_app: wx.App) -> None:
    """The keep-alive frame must count as a top-level window without being shown."""
    frame = create_host_frame()
    try:
        assert frame in wx.GetTopLevelWindows()
        assert not frame.IsShown()
    finally:
        frame.Destroy()
