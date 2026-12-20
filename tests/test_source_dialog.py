# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for ManageSourcesDialog UI, source operations, and settings application."""

from __future__ import annotations

import wx
from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.models import TrayIconItem, TrayLocation
from speak_sync.ui.source_dialog import ManageSourcesDialog


def test_manage_sources_dialog_population_and_apply(wx_app: wx.App) -> None:
    backend = StaticTrayBackend(
        [
            TrayIconItem(
                raw_tooltip="Dropbox 274.4.4841 - Up to date",
                cleaned_tooltip="Dropbox 274.4.4841 - Up to date",
                location=TrayLocation.VISIBLE,
            ),
            TrayIconItem(
                raw_tooltip="Google Drive - Everything is up to date",
                cleaned_tooltip="Google Drive - Everything is up to date",
                location=TrayLocation.OVERFLOW,
            ),
        ]
    )
    cfg = AppConfig()
    monitor = TrayMonitorService(backend, cfg)
    monitor.poll()

    applied_configs: list[AppConfig] = []
    dlg = ManageSourcesDialog(
        None,
        cfg,
        monitor,
        on_apply_callback=lambda c: applied_configs.append(c),
    )
    try:
        assert dlg.notebook.GetPageCount() == 4
        assert dlg.sources_list.GetItemCount() == len(cfg.sources)
        assert dlg.sources_list.GetItemCount() >= 2
        assert dlg.sources_list.GetItemText(0, 0) == "Dropbox"
        assert "Visible Tray" in dlg.sources_list.GetItemText(0, 1)

        assert dlg.sources_list.GetItemText(1, 0) == "Google Drive"
        assert "Hidden Tray" in dlg.sources_list.GetItemText(1, 1)

        # Activity log should have recorded the two initial appearances
        assert dlg.activity_list.GetItemCount() == 2
        dlg._on_clear_activity_log(wx.CommandEvent())
        assert dlg.activity_list.GetItemCount() == 0

        # Move Google Drive (index 1) up to index 0
        dlg.sources_list.Select(1)
        dlg._on_move_source(-1)
        assert dlg.working_config.sources[0].id == "google_drive"

        # Unchecking the first row's check box disables that source
        assert dlg.sources_list.IsItemChecked(0)
        dlg.sources_list.CheckItem(0, False)
        wx.SafeYield()
        assert dlg.working_config.sources[0].enabled is False
        assert not dlg.sources_list.IsItemChecked(0)

        # Default modifier checkboxes should have Alt and Shift checked
        assert dlg.chk_mod_alt.GetValue() is True
        assert dlg.chk_mod_shift.GetValue() is True
        assert dlg.chk_mod_ctrl.GetValue() is False
        assert dlg.chk_mod_win.GetValue() is False

        # Modify speech & hotkey settings via modifier checkboxes
        dlg.chk_strip_unread.SetValue(True)
        dlg.spin_loop_interval.SetValue(4.0)
        dlg.chk_mod_ctrl.SetValue(True)
        dlg._on_modifier_checkboxes_changed(wx.CommandEvent())

        updated = dlg.apply_to_config()
        assert updated.strip_unread_notifications is True
        assert updated.loop_interval_seconds == 4.0
        assert updated.hotkey_modifier == "Ctrl+Alt+Shift"
        assert updated.summary_hotkey == "Ctrl+Alt+Shift+0"
        assert updated.manage_hotkey == "Ctrl+Alt+Shift+M"
    finally:
        dlg.Destroy()


def _dialog_with_dropbox(tmp_path) -> tuple[ManageSourcesDialog, list[str]]:
    backend = StaticTrayBackend(
        [TrayIconItem("Dropbox 1.0 - Up to date", "Dropbox 1.0 - Up to date", TrayLocation.VISIBLE)]
    )
    cfg = AppConfig()
    monitor = TrayMonitorService(backend, cfg)
    monitor.poll()
    dlg = ManageSourcesDialog(None, cfg, monitor, strings_dir=tmp_path / "strings", string_problems=["bad.json: x"])
    messages: list[str] = []
    dlg._notify = lambda message, title="SpeakSync": messages.append(message)  # type: ignore[method-assign]
    return dlg, messages


def test_open_strings_folder_creates_it_and_opens_it(wx_app: wx.App, tmp_path, monkeypatch) -> None:
    opened: list = []
    monkeypatch.setattr("speak_sync.ui.source_dialog.open_sync_folder", lambda p: opened.append(p) or True)
    dlg, _ = _dialog_with_dropbox(tmp_path)
    try:
        dlg._on_open_strings_folder(wx.CommandEvent())
    finally:
        dlg.Destroy()
    assert (tmp_path / "strings").is_dir()
    assert opened == [tmp_path / "strings"]


def test_export_strings_writes_the_selected_sources_merged_strings(wx_app: wx.App, tmp_path) -> None:
    import json

    dlg, messages = _dialog_with_dropbox(tmp_path)
    target = tmp_path / "out.json"
    dlg._choose_export_path = lambda name: target  # type: ignore[method-assign]
    try:
        dlg.sources_list.Select(0, False)
        dlg._on_export_strings(wx.CommandEvent())  # nothing selected
        assert messages[-1] == "Select a source in the list first."
        dlg.sources_list.Select(0)
        dlg._on_export_strings(wx.CommandEvent())
    finally:
        dlg.Destroy()
    assert json.loads(target.read_text(encoding="utf-8"))["id"] == "dropbox"
    assert "Saved the strings in use for Dropbox" in messages[-1]


def test_copy_diagnostics_puts_the_report_on_the_clipboard(wx_app: wx.App, tmp_path) -> None:
    dlg, messages = _dialog_with_dropbox(tmp_path)
    copied: list[str] = []
    dlg._copy_to_clipboard = lambda text: copied.append(text) or True  # type: ignore[method-assign]
    try:
        dlg._on_copy_diagnostics(wx.CommandEvent())
    finally:
        dlg.Destroy()
    assert "Dropbox" in copied[0] and "bad.json: x" in copied[0]
    assert "Diagnostics copied" in messages[-1]


def test_edit_and_learn_buttons_open_their_dialogs_for_the_selected_source(
    wx_app: wx.App, tmp_path, monkeypatch
) -> None:
    opened: list[tuple[str, str]] = []

    class _FakeDialog:
        def __init__(self, label: str):
            self.label = label

        def ShowModal(self) -> int:
            return wx.ID_CANCEL

        def Destroy(self) -> bool:
            return True

    def _fake(label: str):
        def _make(parent, rule, strings_dir, monitor, **kwargs):
            opened.append((label, rule.id))
            assert strings_dir == tmp_path / "strings"
            kwargs["on_changed"]()  # simulate a change so the list refresh path runs
            return _FakeDialog(label)

        return _make

    monkeypatch.setattr("speak_sync.ui.source_dialog.EditStringsDialog", _fake("edit"))
    monkeypatch.setattr("speak_sync.ui.source_dialog.LearnDialog", _fake("learn"))
    dlg, messages = _dialog_with_dropbox(tmp_path)
    try:
        dlg.sources_list.Select(0, False)
        dlg._on_edit_strings(wx.CommandEvent())
        assert messages[-1] == "Select a source in the list first."
        dlg.sources_list.Select(0)
        dlg._on_edit_strings(wx.CommandEvent())
        dlg._on_learn_strings(wx.CommandEvent())
    finally:
        dlg.Destroy()
    assert opened == [("edit", "dropbox"), ("learn", "dropbox")]


def test_source_check_boxes_follow_the_enabled_state_and_survive_a_refresh(wx_app: wx.App, tmp_path) -> None:
    dlg, _messages = _dialog_with_dropbox(tmp_path)
    try:
        dlg.working_config.sources[1].enabled = False
        dlg.refresh_sources_list()
        assert [dlg.sources_list.IsItemChecked(i) for i in range(2)] == [True, False]

        dlg.sources_list.CheckItem(1, True)
        wx.SafeYield()
        assert dlg.working_config.sources[1].enabled is True

        # Redrawing the list must not flip any source by accident
        dlg.refresh_sources_list()
        assert [r.enabled for r in dlg.working_config.sources[:2]] == [True, True]
    finally:
        dlg.Destroy()


def test_enter_on_a_row_opens_edit_and_add_custom_is_gone(wx_app: wx.App, tmp_path, monkeypatch) -> None:
    opened: list[str] = []

    class _Fake:
        def __init__(self, parent, existing_rule=None):
            opened.append(existing_rule.id)

        def ShowModal(self) -> int:
            return wx.ID_CANCEL

        def get_rule(self):
            return None

        def Destroy(self) -> bool:
            return True

    monkeypatch.setattr("speak_sync.ui.source_dialog.CustomSourceRuleDialog", _Fake)
    dlg, _messages = _dialog_with_dropbox(tmp_path)
    try:
        assert not hasattr(dlg, "add_custom_btn")
        assert dlg.sources_list.GetColumnCount() == 2

        # Pressing Enter on a row sends an activate event for that row
        dlg.sources_list.Select(0)
        event = wx.ListEvent(wx.wxEVT_LIST_ITEM_ACTIVATED, dlg.sources_list.GetId())
        event.SetEventObject(dlg.sources_list)
        dlg.sources_list.GetEventHandler().ProcessEvent(event)
        assert opened == ["dropbox"]
    finally:
        dlg.Destroy()


def test_per_source_buttons_follow_the_selection(wx_app: wx.App, tmp_path) -> None:
    dlg, _messages = _dialog_with_dropbox(tmp_path)
    try:
        per_source = (
            dlg.edit_source_btn, dlg.move_up_btn, dlg.move_down_btn,
            dlg.remove_source_btn, dlg.export_strings_btn, dlg.edit_strings_btn, dlg.learn_strings_btn,
        )
        assert all(btn.IsEnabled() for btn in per_source)
        assert dlg.add_source_btn.IsEnabled()

        # With nothing selected, the per-source buttons are off but Add stays on
        dlg.sources_list.Select(dlg.sources_list.GetFirstSelected(), False)
        wx.SafeYield()
        assert not any(btn.IsEnabled() for btn in per_source)
        assert dlg.add_source_btn.IsEnabled()
    finally:
        dlg.Destroy()


def test_buttons_for_the_selected_source_come_before_the_general_ones_in_tab_order(
    wx_app: wx.App, tmp_path
) -> None:
    dlg, _messages = _dialog_with_dropbox(tmp_path)
    try:
        expected = [
            dlg.edit_source_btn, dlg.move_up_btn, dlg.move_down_btn, dlg.remove_source_btn,
            dlg.edit_strings_btn, dlg.learn_strings_btn, dlg.export_strings_btn,
            dlg.add_source_btn, dlg.open_strings_btn, dlg.copy_diagnostics_btn,
        ]
        order = [c for c in dlg.sources_list.GetParent().GetChildren() if c in expected]
        assert order == expected
    finally:
        dlg.Destroy()
