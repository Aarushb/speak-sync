# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for the Edit Strings dialog: cleaning pasted text, saving phrases and removing them."""

from __future__ import annotations

import json
from pathlib import Path

import wx

from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.models import SyncState, TrayIconItem
from speak_sync.ui.strings_dialog import MEANINGS, EditStringsDialog

NVDA_TEXT = " Dropbox 283.4.6250\nCrunching numbers (45%). You have 11 unread notifications  button  2 of 2"


def _make(tmp_path: Path) -> tuple[EditStringsDialog, TrayMonitorService, list[str], list[int]]:
    text = "Dropbox 283.4.6250 - Crunching numbers (45%)"
    monitor = TrayMonitorService(StaticTrayBackend([TrayIconItem(text, text)]), AppConfig())
    monitor.poll()
    rule = AppConfig().get_source("dropbox")
    assert rule is not None
    changed: list[int] = []
    dlg = EditStringsDialog(None, rule, tmp_path / "strings", monitor, on_changed=lambda: changed.append(1))
    messages: list[str] = []
    dlg._notify = lambda message: messages.append(message)  # type: ignore[method-assign]
    return dlg, monitor, messages, changed


def test_clean_up_shows_the_phrase_and_what_was_removed(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, _, _ = _make(tmp_path)
    try:
        dlg.paste_text.SetValue(NVDA_TEXT)
        result = dlg._on_clean()
        preview = dlg.preview_text.GetValue()
    finally:
        dlg.Destroy()
    assert result.phrases == ["Crunching numbers"]
    assert "Will add 1 phrase:" in preview
    assert "Crunching numbers" in preview
    assert "What was removed:" in preview


def test_add_saves_the_phrase_and_the_monitor_uses_it_immediately(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, monitor, messages, changed = _make(tmp_path)
    try:
        assert monitor.get_slot_status(1).state == SyncState.UNKNOWN  # type: ignore[union-attr]
        dlg.paste_text.SetValue(NVDA_TEXT)
        dlg.meaning_choice.SetSelection([s for _, s in MEANINGS].index(SyncState.SYNCING))
        dlg._on_add()
        monitor.poll()
        slot_state = monitor.get_slot_status(1).state  # type: ignore[union-attr]
        listed = [dlg.phrase_list.GetItemText(0, 1)]
        pasted_after = dlg.paste_text.GetValue()
    finally:
        dlg.Destroy()

    data = json.loads((tmp_path / "strings" / "dropbox.json").read_text(encoding="utf-8"))
    assert data["states"]["active"] == ["Crunching numbers"]
    assert slot_state == SyncState.SYNCING
    assert listed == ["Crunching numbers"]
    assert pasted_after == ""
    assert changed == [1]
    assert messages[-1] == "Added: Crunching numbers."


def test_adding_the_same_phrase_twice_reports_it_is_already_there(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, messages, _ = _make(tmp_path)
    try:
        for _ in range(2):
            dlg.paste_text.SetValue(NVDA_TEXT)
            dlg._on_add()
    finally:
        dlg.Destroy()
    assert messages[-1] == "Already there: Crunching numbers."


def test_nothing_to_add_explains_why_and_writes_no_file(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, messages, _ = _make(tmp_path)
    try:
        dlg.paste_text.SetValue("button  2 of 2")
        dlg._on_add()
    finally:
        dlg.Destroy()
    assert messages[-1].startswith("There is nothing to add yet.")
    assert not (tmp_path / "strings").exists()


def test_remove_deletes_the_selected_phrase(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, monitor, messages, _ = _make(tmp_path)
    try:
        dlg.paste_text.SetValue(NVDA_TEXT)
        dlg._on_add()
        dlg.phrase_list.Select(0)
        dlg._on_remove()
        remaining = dlg.phrase_list.GetItemCount()
        monitor.poll()
        state = monitor.get_slot_status(1).state  # type: ignore[union-attr]
    finally:
        dlg.Destroy()
    assert remaining == 0
    assert state == SyncState.UNKNOWN
    assert messages[-1] == "Removed: Crunching numbers."


def test_remove_without_a_selection_asks_for_one(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, messages, _ = _make(tmp_path)
    try:
        dlg._on_remove()
    finally:
        dlg.Destroy()
    assert messages[-1] == "Select a phrase in the list first."
