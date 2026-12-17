# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for BoxSizerHelper control labeling and ShortcutReferenceDialog."""

from __future__ import annotations

import wx
from speak_sync.ui.gui_helper import BoxSizerHelper, ShortcutReferenceDialog


def test_box_sizer_helper_labeled_control(wx_app: wx.App) -> None:
    dlg = wx.Dialog(None, title="Test Host")
    try:
        helper = BoxSizerHelper(dlg)
        label, text_ctrl = helper.add_labeled_control("&Custom Keyword:", wx.TextCtrl)
        assert label.GetLabel() == "&Custom Keyword:"
        assert text_ctrl.GetName() == "Custom Keyword"
    finally:
        dlg.Destroy()


def test_shortcut_reference_dialog(wx_app: wx.App) -> None:
    dlg = ShortcutReferenceDialog(None, modifier="Ctrl+Shift+Win")
    try:
        assert dlg.list_ctrl.GetItemCount() >= 8
        first_shortcut = dlg.list_ctrl.GetItemText(0, 0)
        assert "Ctrl+Shift+Win+1" in first_shortcut
        assert dlg.list_ctrl.GetName() == "Available Keyboard Shortcuts"
    finally:
        dlg.Destroy()
