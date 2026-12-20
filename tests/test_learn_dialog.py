# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for the Learn Strings dialog, driven through a full idle, busy, idle cycle."""

from __future__ import annotations

import json
from pathlib import Path

import wx

from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.models import SyncState, TrayIconItem
from speak_sync.ui.learn_dialog import LearnDialog
from speak_sync.ui.strings_dialog import MEANINGS

CALM = "Demo - Calm"
BUSY = "Demo - Crunching data (45%)"


def _make(tmp_path: Path, tooltip: str | None = CALM):
    from speak_sync.models import SourceRule

    items = [TrayIconItem(tooltip, tooltip)] if tooltip else []
    backend = StaticTrayBackend(items)
    cfg = AppConfig()
    rule = SourceRule(id="demo", display_name="Demo", keywords=["demo"])
    cfg.add_or_update_source(rule)
    monitor = TrayMonitorService(backend, cfg)
    spoken: list[str] = []
    changed: list[int] = []
    dlg = LearnDialog(
        None, rule, tmp_path / "strings", monitor, speak=spoken.append, on_changed=lambda: changed.append(1)
    )
    messages: list[str] = []
    dlg._notify = lambda message: messages.append(message)  # type: ignore[method-assign]
    return dlg, backend, monitor, spoken, changed, messages


def _set(backend: StaticTrayBackend, text: str) -> None:
    backend.set_items([TrayIconItem(text, text)])


def _run_cycle(dlg: LearnDialog, backend: StaticTrayBackend) -> None:
    dlg._on_start()
    for text, times in ((CALM, 2), (BUSY, 3), (CALM, 6)):
        _set(backend, text)
        for _ in range(times):
            dlg._poll_once()


def test_full_cycle_ends_by_itself_and_lists_the_new_phrases(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, backend, _, spoken, _, _ = _make(tmp_path)
    try:
        assert dlg.start_btn.IsEnabled()
        _run_cycle(dlg, backend)
        assert dlg.session is not None and dlg.session.finished
        rows = [(dlg.results_list.GetItemText(i, 0), dlg.results_list.GetItemText(i, 2)) for i in range(dlg.results_list.GetItemCount())]
        notes = dlg.notes_text.GetValue()
    finally:
        dlg.Destroy()
    assert rows == [("Calm", "Will be added"), ("Crunching data", "Will be added")]
    assert "whole cycle was seen" in notes
    assert any("Learning started" in s for s in spoken)
    assert "Demo: Crunching data" in spoken
    assert "Demo: Calm" in spoken
    assert any("Finished. 2 new phrases found." == s for s in spoken)


def test_save_writes_the_chosen_phrases_and_applies_them(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, backend, monitor, _, changed, _ = _make(tmp_path)
    try:
        _run_cycle(dlg, backend)
        dlg.close_called = False
        dlg.Close = lambda *a, **k: setattr(dlg, "close_called", True)  # type: ignore[method-assign]
        dlg._on_save()
        monitor.poll()
        _set(backend, BUSY)
        monitor.poll()
        state = monitor.get_slot_status(1).state  # type: ignore[union-attr]
    finally:
        dlg.Destroy()
    data = json.loads((tmp_path / "strings" / "demo.json").read_text(encoding="utf-8"))
    assert data["states"]["idle"] == ["Calm"]
    assert data["states"]["active"] == ["Crunching data"]
    assert state == SyncState.SYNCING
    assert changed == [1]


def test_changing_the_meaning_and_skipping_a_row_are_respected(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, backend, _, _, _, _ = _make(tmp_path)
    try:
        _run_cycle(dlg, backend)
        dlg.results_list.Select(1)
        dlg.meaning_choice.SetSelection([s for _, s in MEANINGS].index(SyncState.INDEXING))
        dlg._on_meaning_changed()
        dlg.results_list.Select(0)
        dlg._on_toggle()  # skip Calm
        dlg.Close = lambda *a, **k: None  # type: ignore[method-assign]
        dlg._on_save()
    finally:
        dlg.Destroy()
    data = json.loads((tmp_path / "strings" / "demo.json").read_text(encoding="utf-8"))
    assert data["states"] == {"indexing": ["Crunching data"]}


def test_done_ends_early_and_explains_that_it_did_not_come_full_circle(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, backend, _, _, _, _ = _make(tmp_path)
    try:
        dlg._on_start()
        for text in (CALM, CALM, BUSY, BUSY):
            _set(backend, text)
            dlg._poll_once()
        dlg._on_done()
        notes = dlg.notes_text.GetValue()
        count = dlg.results_list.GetItemCount()
    finally:
        dlg.Destroy()
    assert "before the app returned" in notes
    assert count == 2


def test_unchanged_text_reports_nothing_to_learn(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, _, _, _, messages = _make(tmp_path)
    try:
        dlg._on_start()
        for _ in range(5):
            dlg._poll_once()
        dlg._on_done()
        notes = dlg.notes_text.GetValue()
        dlg._on_save()  # the only phrase is the idle start, which is still offered
    finally:
        dlg.Destroy()
    assert "never changed" in notes


def test_app_not_running_disables_start(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, _, _, _, _ = _make(tmp_path, tooltip=None)
    try:
        assert not dlg.start_btn.IsEnabled()
        assert "was not found in the system tray" in dlg.intro.GetLabel()
    finally:
        dlg.Destroy()


def test_closing_the_dialog_stops_the_timer(wx_app: wx.App, tmp_path: Path) -> None:
    dlg, _, _, _, _, _ = _make(tmp_path)
    dlg._on_start()
    timer = dlg._timer
    assert timer.IsRunning()
    dlg.Destroy()
    wx.SafeYield()
    assert not timer.IsRunning()
