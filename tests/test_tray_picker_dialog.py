# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for DetectTrayIconsDialog and CustomSourceRuleDialog."""

from __future__ import annotations

import wx
from speak_sync.models import SourceRule, TrayIconItem, TrayLocation
from speak_sync.ui.tray_picker_dialog import (
    CustomSourceRuleDialog,
    DetectTrayIconsDialog,
    infer_app_name_and_keyword,
)


def test_infer_app_name_and_keyword() -> None:
    assert infer_app_name_and_keyword("Dropbox 274.4.4841 - Up to date") == ("Dropbox", "dropbox")
    assert infer_app_name_and_keyword("Resilio Sync") == ("Resilio Sync", "resilio sync")


def test_detect_tray_icons_dialog(wx_app: wx.App) -> None:
    icons = [
        TrayIconItem(
            raw_tooltip="pCloud Drive - Up to date",
            cleaned_tooltip="pCloud Drive - Up to date",
            location=TrayLocation.OVERFLOW,
        ),
        TrayIconItem(
            raw_tooltip="Box Drive - Synced",
            cleaned_tooltip="Box Drive - Synced",
            location=TrayLocation.VISIBLE,
        ),
    ]
    dlg = DetectTrayIconsDialog(None, icons)
    try:
        # The first row is the custom source entry, then one row per detected icon
        assert dlg.icon_list.GetItemCount() == 3
        assert dlg.icon_list.GetItemText(0) == "Custom source: type your own name and keyword"
        assert dlg.icon_list.GetFirstSelected() == 0
        assert dlg.name_input.GetValue() == ""
        assert dlg.keyword_input.GetValue() == ""

        dlg.icon_list.Select(1)
        wx.SafeYield()
        assert dlg.name_input.GetValue() == "pCloud Drive"
        assert dlg.keyword_input.GetValue() == "pcloud drive"
        rule = dlg.get_created_rule()
        assert rule is not None
        assert rule.id == "pcloud_drive"
        assert rule.keywords == ["pcloud drive"]
    finally:
        dlg.Destroy()


def test_custom_source_rule_dialog(wx_app: wx.App) -> None:
    dlg = CustomSourceRuleDialog(None)
    try:
        dlg.name_input.SetValue("Seafile")
        dlg.keywords_input.SetValue("seafile, seadrive")
        rule = dlg.get_rule()
        assert rule is not None
        assert rule.id == "seafile"
        assert rule.display_name == "Seafile"
        assert rule.keywords == ["seafile", "seadrive"]
    finally:
        dlg.Destroy()


def test_editing_disabled_source_keeps_it_disabled(wx_app: wx.App) -> None:
    existing = SourceRule(id="seafile", display_name="Seafile", keywords=["seafile"], enabled=False)
    dlg = CustomSourceRuleDialog(None, existing_rule=existing)
    try:
        dlg.name_input.SetValue("Seafile Work")
        rule = dlg.get_rule()
        assert rule is not None
        assert rule.display_name == "Seafile Work"
        assert rule.enabled is False
    finally:
        dlg.Destroy()


def _press_ok(dlg: wx.Dialog) -> bool:
    """Send the OK button event and return True if the dialog let it through to close."""
    event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
    event.SetEventObject(dlg)
    dlg._on_ok(event)
    return event.GetSkipped()


def test_add_dialog_refuses_to_close_without_a_name_and_keyword(wx_app: wx.App, monkeypatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *_a, **_k: messages.append(text))
    dlg = DetectTrayIconsDialog(None, [])
    try:
        assert _press_ok(dlg) is False
        assert messages == ["Enter both a display name and a keyword."]

        dlg.name_input.SetValue("Test App")
        assert _press_ok(dlg) is False
        assert dlg.FindFocus() is dlg.keyword_input

        dlg.keyword_input.SetValue("testapp")
        assert _press_ok(dlg) is True
        assert dlg.get_created_rule().display_name == "Test App"  # type: ignore[union-attr]
    finally:
        dlg.Destroy()


def test_edit_dialog_refuses_to_close_without_a_keyword(wx_app: wx.App, monkeypatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *_a, **_k: messages.append(text))
    dlg = CustomSourceRuleDialog(None, existing_rule=SourceRule(id="x", display_name="X", keywords=["x"]))
    try:
        dlg.keywords_input.SetValue("")
        assert _press_ok(dlg) is False
        assert messages == ["Enter both a display name and at least one keyword."]
        dlg.keywords_input.SetValue("x, y")
        assert _press_ok(dlg) is True
    finally:
        dlg.Destroy()


def test_custom_row_clears_the_fields_and_typed_text_survives_a_refresh(wx_app: wx.App) -> None:
    icons = [TrayIconItem("Box Drive - Synced", "Box Drive - Synced", location=TrayLocation.VISIBLE)]
    dlg = DetectTrayIconsDialog(None, icons, rescan_callback=lambda: icons)
    try:
        dlg.icon_list.Select(1)
        wx.SafeYield()
        assert dlg.name_input.GetValue() == "Box Drive"

        # Going back to the custom row empties the boxes so nothing has to be deleted first
        dlg.icon_list.Select(0)
        wx.SafeYield()
        assert (dlg.name_input.GetValue(), dlg.keyword_input.GetValue()) == ("", "")

        dlg.name_input.SetValue("Seafile")
        dlg.keyword_input.SetValue("seafile")
        dlg._on_refresh(wx.CommandEvent())
        wx.SafeYield()
        assert (dlg.name_input.GetValue(), dlg.keyword_input.GetValue()) == ("Seafile", "seafile")
        assert dlg.get_created_rule().id == "seafile"  # type: ignore[union-attr]
    finally:
        dlg.Destroy()


def test_refresh_comes_after_the_name_and_keyword_in_tab_order(wx_app: wx.App) -> None:
    dlg = DetectTrayIconsDialog(None, [], rescan_callback=lambda: [])
    try:
        expected = [dlg.icon_list, dlg.name_input, dlg.keyword_input, dlg.refresh_btn]
        order = [c for c in dlg.GetChildren() if c in expected]
        assert order == expected
    finally:
        dlg.Destroy()
