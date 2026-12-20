# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Accessible multi-tab Manage Monitored Sources & Settings dialog."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import copy
from pathlib import Path
import wx

from speak_sync import __version__
from speak_sync.config import AppConfig
from speak_sync.core.diagnostics import build_diagnostics_report, effective_strings_text
from speak_sync.core.folders import open_sync_folder
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.models import SourceRule
from speak_sync.services.audio import AudioCueService
from speak_sync.services.hotkey import (
    SUPPORTED_MODIFIER_PRESETS,
    flags_to_modifier,
    modifier_to_flags,
    normalize_modifier_display,
)
from speak_sync.ui.gui_helper import BoxSizerHelper, ShortcutReferenceDialog, set_accessible_name
from speak_sync.ui.learn_dialog import LearnDialog
from speak_sync.ui.strings_dialog import EditStringsDialog
from speak_sync.ui.tray_picker_dialog import CustomSourceRuleDialog, DetectTrayIconsDialog


class ManageSourcesDialog(wx.Dialog):
    """Accessible configuration dialog for managing monitored tray sources, speech, audio, and hotkeys."""

    def __init__(
        self,
        parent: wx.Window | None,
        config: AppConfig,
        monitor: TrayMonitorService,
        audio_service: AudioCueService | None = None,
        *,
        on_apply_callback: Callable[[AppConfig], None] | None = None,
        strings_dir: Path | None = None,
        string_problems: Sequence[str] = (),
        speak: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="SpeakSync - Manage Sources & Settings",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.working_config = copy.deepcopy(config)
        self.monitor = monitor
        self.audio_service = audio_service
        self._on_apply_callback = on_apply_callback
        self.strings_dir = strings_dir
        self.string_problems = list(string_problems)
        self._speak = speak

        main_helper = BoxSizerHelper(self, wx.VERTICAL)
        self.notebook = wx.Notebook(self)
        set_accessible_name(self.notebook, "Settings Categories")

        self.sources_panel = self._build_sources_tab(self.notebook)
        self.speech_audio_panel = self._build_speech_audio_tab(self.notebook)
        self.hotkeys_panel = self._build_hotkeys_general_tab(self.notebook)
        self.activity_panel = self._build_activity_log_tab(self.notebook)

        self.notebook.AddPage(self.sources_panel, "Monitored Sources")
        self.notebook.AddPage(self.speech_audio_panel, "Speech && Audio Cues")
        self.notebook.AddPage(self.hotkeys_panel, "Hotkeys && General")
        self.notebook.AddPage(self.activity_panel, "Activity Log")

        main_helper.add_item(self.notebook, proportion=1, flag=wx.EXPAND | wx.ALL, border=8)

        footer_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.shortcuts_btn = wx.Button(self, label="&Keyboard Shortcuts (F1)")
        set_accessible_name(self.shortcuts_btn, "Keyboard Shortcuts (F1)")
        self.shortcuts_btn.Bind(wx.EVT_BUTTON, lambda _e: self.show_shortcut_reference())
        footer_sizer.Add(self.shortcuts_btn, 0, wx.RIGHT, 12)
        footer_sizer.AddStretchSpacer(1)

        std_btns = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        if std_btns:
            footer_sizer.Add(std_btns, 0, wx.EXPAND)

        main_helper.add_item(
            footer_sizer,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            border=10,
        )

        self.SetSizerAndFit(main_helper.sizer)
        min_size = self.FromDIP(wx.Size(880, 560))
        cur_size = self.GetSize()
        self.SetSize(wx.Size(max(cur_size.width, min_size.width), max(cur_size.height, min_size.height)))
        self.SetMinSize(self.GetSize())
        self.Bind(wx.EVT_BUTTON, self._on_ok, id=wx.ID_OK)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.refresh_sources_list()
        self.refresh_activity_log()

    def _build_sources_tab(self, parent: wx.Notebook) -> wx.Panel:
        panel = wx.Panel(parent)
        helper = BoxSizerHelper(panel, wx.VERTICAL)

        _, self.sources_list = helper.add_labeled_control(
            "&Configured Cloud and System Tray Sources:",
            wx.ListCtrl,
            proportion=1,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        # Each row has a check box that turns the source on or off, so a screen reader says "checked".
        self.sources_list.EnableCheckBoxes(True)
        self._refreshing_sources = False
        # A source's row number is its hotkey number, so there is no separate slot column.
        # Keywords are not listed here, they can be read and changed under Edit Source.
        self.sources_list.InsertColumn(0, "Source Name", width=panel.FromDIP(200))
        self.sources_list.InsertColumn(1, "Live Tray Status", width=panel.FromDIP(560))
        self.sources_list.SetMinSize(panel.FromDIP(wx.Size(840, 210)))

        btn_row1 = wx.BoxSizer(wx.HORIZONTAL)
        self.add_source_btn = wx.Button(panel, label="&Add Source...")
        self.edit_source_btn = wx.Button(panel, label="&Edit Source...")

        for btn in (
            self.add_source_btn,
            self.edit_source_btn,
        ):
            set_accessible_name(btn, btn.GetLabel())
            btn_row1.Add(btn, 0, wx.RIGHT, 6)

        btn_row2 = wx.BoxSizer(wx.HORIZONTAL)
        self.move_up_btn = wx.Button(panel, label="Move &Up")
        self.move_down_btn = wx.Button(panel, label="Move &Down")
        self.remove_source_btn = wx.Button(panel, label="&Remove Source")

        for btn in (self.move_up_btn, self.move_down_btn, self.remove_source_btn):
            set_accessible_name(btn, btn.GetLabel())
            btn_row2.Add(btn, 0, wx.RIGHT, 6)

        btn_row3 = wx.BoxSizer(wx.HORIZONTAL)
        self.open_strings_btn = wx.Button(panel, label="Open Strings &Folder")
        self.export_strings_btn = wx.Button(panel, label="E&xport Strings for Source...")
        self.copy_diagnostics_btn = wx.Button(panel, label="Copy Dia&gnostics")

        for btn in (self.open_strings_btn, self.export_strings_btn, self.copy_diagnostics_btn):
            set_accessible_name(btn, btn.GetLabel())
            btn_row3.Add(btn, 0, wx.RIGHT, 6)

        helper.add_item(btn_row1, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=6)
        helper.add_item(btn_row2, flag=wx.ALL, border=6)
        btn_row4 = wx.BoxSizer(wx.HORIZONTAL)
        self.edit_strings_btn = wx.Button(panel, label="Edit &Strings for Source...")
        self.learn_strings_btn = wx.Button(panel, label="&Learn Strings from App...")

        for btn in (self.edit_strings_btn, self.learn_strings_btn):
            set_accessible_name(btn, btn.GetLabel())
            btn_row4.Add(btn, 0, wx.RIGHT, 6)

        helper.add_item(btn_row3, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=6)
        helper.add_item(btn_row4, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=6)

        self.add_source_btn.Bind(wx.EVT_BUTTON, self._on_add_source)
        self.edit_source_btn.Bind(wx.EVT_BUTTON, self._on_edit_source)
        # Enter or a double click on a row opens it for editing
        self.sources_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_edit_source)
        self.sources_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_source_selection_changed)
        self.sources_list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_source_selection_changed)
        self.sources_list.Bind(wx.EVT_LIST_ITEM_CHECKED, self._on_source_check_changed)
        self.sources_list.Bind(wx.EVT_LIST_ITEM_UNCHECKED, self._on_source_check_changed)
        self.move_up_btn.Bind(wx.EVT_BUTTON, lambda _e: self._on_move_source(-1))
        self.move_down_btn.Bind(wx.EVT_BUTTON, lambda _e: self._on_move_source(1))
        self.remove_source_btn.Bind(wx.EVT_BUTTON, self._on_remove_source)
        self.open_strings_btn.Bind(wx.EVT_BUTTON, self._on_open_strings_folder)
        self.export_strings_btn.Bind(wx.EVT_BUTTON, self._on_export_strings)
        self.copy_diagnostics_btn.Bind(wx.EVT_BUTTON, self._on_copy_diagnostics)
        self.edit_strings_btn.Bind(wx.EVT_BUTTON, self._on_edit_strings)
        self.learn_strings_btn.Bind(wx.EVT_BUTTON, self._on_learn_strings)

        panel.SetSizer(helper.sizer)
        return panel

    def _notify(self, message: str, title: str = "SpeakSync") -> None:
        """Show a short confirmation or error message to the user."""
        wx.MessageBox(message, title, wx.OK | wx.ICON_INFORMATION, self)

    def _copy_to_clipboard(self, text: str) -> bool:
        """Place text on the clipboard and return True if it worked."""
        if not wx.TheClipboard.Open():
            return False
        try:
            wx.TheClipboard.SetData(wx.TextDataObject(text))
        finally:
            wx.TheClipboard.Close()
        return True

    def _choose_export_path(self, default_name: str) -> Path | None:
        """Ask where to save an exported file, returning None if the user cancels."""
        with wx.FileDialog(
            self,
            "Export effective strings",
            defaultFile=default_name,
            wildcard="JSON files (*.json)|*.json",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as chooser:
            if chooser.ShowModal() != wx.ID_OK:
                return None
            return Path(chooser.GetPath())

    def _strings_dialog_target(self) -> SourceRule | None:
        """Return the selected source if the strings tools can be used, otherwise explain why not."""
        rule = self.get_selected_rule()
        if rule is None:
            self._notify("Select a source in the list first.")
            return None
        if self.strings_dir is None:
            self._notify("The strings folder location is not available.")
            return None
        return rule

    def _after_strings_changed(self) -> None:
        """Refresh the live status column after the user's strings changed."""
        self.monitor.refresh()
        self.refresh_sources_list(select_index=self.get_selected_source_index())

    def _on_edit_strings(self, _event: wx.CommandEvent) -> None:
        """Open the dialog for adding and removing your own phrases for the selected source."""
        rule = self._strings_dialog_target()
        if rule is None or self.strings_dir is None:
            return
        dlg = EditStringsDialog(
            self, rule, self.strings_dir, self.monitor, on_changed=self._after_strings_changed
        )
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _on_learn_strings(self, _event: wx.CommandEvent) -> None:
        """Open learn mode, which watches the selected app while you make it sync."""
        rule = self._strings_dialog_target()
        if rule is None or self.strings_dir is None:
            return
        dlg = LearnDialog(
            self,
            rule,
            self.strings_dir,
            self.monitor,
            speak=self._speak,
            on_changed=self._after_strings_changed,
        )
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _on_open_strings_folder(self, _event: wx.CommandEvent) -> None:
        """Open the folder for your own status string files, creating it first if needed."""
        if self.strings_dir is None:
            self._notify("The strings folder location is not available.")
            return
        try:
            self.strings_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._notify(f"Could not create the strings folder: {exc}")
            return
        if not open_sync_folder(self.strings_dir):
            self._notify(f"Could not open the folder. It is at: {self.strings_dir}")

    def _on_export_strings(self, _event: wx.CommandEvent) -> None:
        """Save the merged strings in use for the selected source to a file you choose."""
        rule = self.get_selected_rule()
        if rule is None:
            self._notify("Select a source in the list first.")
            return
        target = self._choose_export_path(f"{rule.id}_effective_strings.json")
        if target is None:
            return
        try:
            target.write_text(effective_strings_text(self.monitor.profiles, rule.id), encoding="utf-8")
        except OSError as exc:
            self._notify(f"Could not save the file: {exc}")
            return
        self._notify(f"Saved the strings in use for {rule.display_name} to {target}.")

    def _on_copy_diagnostics(self, _event: wx.CommandEvent) -> None:
        """Copy a diagnostics report of every tray icon and how it was classified to the clipboard."""
        self.monitor.refresh()
        report = build_diagnostics_report(
            self.monitor,
            version=__version__,
            platform_name=self.monitor.backend.platform_name,
            problems=self.string_problems,
        )
        if self._copy_to_clipboard(report):
            self._notify("Diagnostics copied to the clipboard. Check it for account or file names before sharing.")
        else:
            self._notify("Could not access the clipboard.")

    def _build_speech_audio_tab(self, parent: wx.Notebook) -> wx.Panel:
        panel = wx.Panel(parent)
        helper = BoxSizerHelper(panel, wx.VERTICAL)

        speech_box = wx.StaticBoxSizer(
            wx.VERTICAL,
            panel,
            "Screen Reader Speech Output (Prism)",
        )
        speech_parent = speech_box.GetStaticBox()
        self.chk_enable_speech = wx.CheckBox(
            speech_parent,
            label="&Enable screen reader speech and braille announcements",
        )
        self.chk_speak_start = wx.CheckBox(
            speech_parent,
            label="Speak when syncing or indexing &starts",
        )
        self.chk_speak_finish = wx.CheckBox(
            speech_parent,
            label="Speak when syncing &finishes (Up to date)",
        )
        self.chk_speak_error = wx.CheckBox(
            speech_parent,
            label="Speak on sync &errors, paused, or disconnected states",
        )
        self.chk_speak_appear = wx.CheckBox(
            speech_parent,
            label="Speak when monitored sources &appear or close",
        )
        self.chk_strip_unread = wx.CheckBox(
            speech_parent,
            label="Strip &unread notification counts from Dropbox idle status",
        )
        self.chk_speak_startup = wx.CheckBox(
            speech_parent,
            label='Speak &startup greeting ("SpeakSync is monitoring your cloud sync tray icons.")',
        )

        self.chk_enable_speech.SetValue(self.working_config.enable_speech)
        self.chk_speak_startup.SetValue(self.working_config.speak_startup_greeting)
        self.chk_speak_start.SetValue(self.working_config.speak_on_start_sync)
        self.chk_speak_finish.SetValue(self.working_config.speak_on_finish_sync)
        self.chk_speak_error.SetValue(self.working_config.speak_on_error_or_pause)
        self.chk_speak_appear.SetValue(self.working_config.speak_on_appear_disappear)
        self.chk_strip_unread.SetValue(self.working_config.strip_unread_notifications)

        for chk in (
            self.chk_enable_speech,
            self.chk_speak_startup,
            self.chk_speak_start,
            self.chk_speak_finish,
            self.chk_speak_error,
            self.chk_speak_appear,
            self.chk_strip_unread,
        ):
            set_accessible_name(chk, chk.GetLabel())
            speech_box.Add(chk, 0, wx.ALL, 4)

        helper.add_item(speech_box, flag=wx.EXPAND | wx.ALL, border=8)

        audio_box = wx.StaticBoxSizer(
            wx.VERTICAL,
            panel,
            "Three-Stage Sync Earcons (start.flac, loopty.flac, finish.flac)",
        )
        audio_parent = audio_box.GetStaticBox()
        self.chk_enable_sounds = wx.CheckBox(
            audio_parent,
            label="&Play start and finish audio cues when sync state changes",
        )
        self.chk_enable_loop = wx.CheckBox(
            audio_parent,
            label="Play sustain &loop sound while syncing is active (loopty.flac)",
        )
        self.chk_enable_sounds.SetValue(self.working_config.enable_sounds)
        self.chk_enable_loop.SetValue(self.working_config.enable_loop_sound)
        set_accessible_name(self.chk_enable_sounds, self.chk_enable_sounds.GetLabel())
        set_accessible_name(self.chk_enable_loop, self.chk_enable_loop.GetLabel())
        audio_box.Add(self.chk_enable_sounds, 0, wx.ALL, 4)
        audio_box.Add(self.chk_enable_loop, 0, wx.ALL, 4)

        loop_row = wx.BoxSizer(wx.HORIZONTAL)
        loop_lbl = wx.StaticText(audio_parent, label="Sustain &Loop Interval (seconds):")
        self.spin_loop_interval = wx.SpinCtrlDouble(
            audio_parent,
            min=0.5,
            max=30.0,
            initial=self.working_config.loop_interval_seconds,
            inc=0.5,
        )
        self.spin_loop_interval.SetDigits(1)
        set_accessible_name(self.spin_loop_interval, "Sustain Loop Interval (seconds)")
        loop_row.Add(loop_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        loop_row.Add(self.spin_loop_interval, 0, wx.ALIGN_CENTER_VERTICAL)
        audio_box.Add(loop_row, 0, wx.ALL, 6)

        test_btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_test_start = wx.Button(audio_parent, label="Preview &Start Cue")
        self.btn_test_loop = wx.Button(audio_parent, label="Preview L&oop Cue")
        self.btn_test_finish = wx.Button(audio_parent, label="Preview &Finish Cue")
        for btn in (self.btn_test_start, self.btn_test_loop, self.btn_test_finish):
            set_accessible_name(btn, btn.GetLabel())
            test_btn_row.Add(btn, 0, wx.RIGHT, 6)
        audio_box.Add(test_btn_row, 0, wx.ALL, 6)

        self.btn_test_start.Bind(wx.EVT_BUTTON, lambda _e: self._preview_sound("start"))
        self.btn_test_loop.Bind(wx.EVT_BUTTON, lambda _e: self._preview_sound("loop"))
        self.btn_test_finish.Bind(wx.EVT_BUTTON, lambda _e: self._preview_sound("finish"))

        helper.add_item(audio_box, flag=wx.EXPAND | wx.ALL, border=8)
        panel.SetSizer(helper.sizer)
        return panel

    def _build_hotkeys_general_tab(self, parent: wx.Notebook) -> wx.Panel:
        panel = wx.Panel(parent)
        helper = BoxSizerHelper(panel, wx.VERTICAL)

        presets = list(SUPPORTED_MODIFIER_PRESETS)
        current_mod = normalize_modifier_display(self.working_config.hotkey_modifier)
        if current_mod not in presets:
            presets.insert(0, current_mod)

        _, self.modifier_choice = helper.add_labeled_control(
            "&Global Slot Hotkey Modifier (press Modifier + 1..9 to speak Slot 1..9):",
            wx.Choice,
            choices=presets,
        )
        self.modifier_choice.SetSelection(presets.index(current_mod))
        self.modifier_choice.Bind(wx.EVT_CHOICE, self._on_modifier_changed)

        mod_box = wx.StaticBoxSizer(
            wx.HORIZONTAL,
            panel,
            "Remap Modifier Keys (Number Row 1-9 and 0 Remain Fixed)",
        )
        mod_parent = mod_box.GetStaticBox()
        has_ctrl, has_alt, has_shift, has_win = modifier_to_flags(current_mod)

        self.chk_mod_ctrl = wx.CheckBox(mod_parent, label="Use &Ctrl modifier")
        self.chk_mod_alt = wx.CheckBox(mod_parent, label="Use &Alt modifier")
        self.chk_mod_shift = wx.CheckBox(mod_parent, label="Use &Shift modifier")
        self.chk_mod_win = wx.CheckBox(mod_parent, label="Use &Win modifier")

        self.chk_mod_ctrl.SetValue(has_ctrl)
        self.chk_mod_alt.SetValue(has_alt)
        self.chk_mod_shift.SetValue(has_shift)
        self.chk_mod_win.SetValue(has_win)

        for chk in (
            self.chk_mod_ctrl,
            self.chk_mod_alt,
            self.chk_mod_shift,
            self.chk_mod_win,
        ):
            set_accessible_name(chk, chk.GetLabel())
            chk.Bind(wx.EVT_CHECKBOX, self._on_modifier_checkboxes_changed)
            mod_box.Add(chk, 0, wx.ALL, 6)

        helper.add_item(mod_box, flag=wx.EXPAND | wx.ALL, border=6)

        _, self.summary_hotkey_input = helper.add_labeled_control(
            "Speak &All Active Sources Summary Hotkey:",
            wx.TextCtrl,
            value=self.working_config.summary_hotkey,
        )
        _, self.manage_hotkey_input = helper.add_labeled_control(
            "Open &Manage Sources && Settings Hotkey:",
            wx.TextCtrl,
            value=self.working_config.manage_hotkey,
        )

        _, self.spin_poll_interval = helper.add_labeled_control(
            "System Tray Background &Poll Interval (seconds):",
            wx.SpinCtrlDouble,
            min=0.5,
            max=30.0,
            initial=self.working_config.poll_interval_seconds,
            inc=0.25,
        )
        self.spin_poll_interval.SetDigits(2)
        poll_help_text = (
            "Tip: Decreasing interval (e.g. 0.5s – 0.75s) makes sync detection faster "
            "and more responsive for quick file edits, but slightly increases CPU usage. "
            "Increasing it reduces background CPU usage."
        )
        self.spin_poll_interval.SetToolTip(poll_help_text)
        poll_help_lbl = wx.StaticText(panel, label=poll_help_text)
        set_accessible_name(poll_help_lbl, poll_help_text)
        helper.add_item(poll_help_lbl, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)

        self.chk_run_on_startup = wx.CheckBox(
            panel,
            label="&Run SpeakSync automatically on system startup",
        )
        self.chk_run_on_startup.SetValue(self.working_config.run_on_startup)
        set_accessible_name(self.chk_run_on_startup, self.chk_run_on_startup.GetLabel())
        helper.add_item(self.chk_run_on_startup, flag=wx.ALL, border=8)

        panel.SetSizer(helper.sizer)
        return panel

    def _build_activity_log_tab(self, parent: wx.Notebook) -> wx.Panel:
        panel = wx.Panel(parent)
        helper = BoxSizerHelper(panel, wx.VERTICAL)

        _, self.activity_list = helper.add_labeled_control(
            "&Recent Sync Activity Transitions:",
            wx.ListCtrl,
            proportion=1,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.activity_list.InsertColumn(0, "Time", width=panel.FromDIP(95))
        self.activity_list.InsertColumn(1, "Source", width=panel.FromDIP(135))
        self.activity_list.InsertColumn(2, "State", width=panel.FromDIP(115))
        self.activity_list.InsertColumn(3, "Announcement", width=panel.FromDIP(420))
        self.activity_list.SetMinSize(panel.FromDIP(wx.Size(800, 210)))

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.copy_activity_btn = wx.Button(panel, label="&Copy Selected Entry")
        self.refresh_activity_btn = wx.Button(panel, label="&Refresh Log")
        self.clear_activity_btn = wx.Button(panel, label="C&lear Log")

        for btn in (
            self.copy_activity_btn,
            self.refresh_activity_btn,
            self.clear_activity_btn,
        ):
            set_accessible_name(btn, btn.GetLabel())
            btn_row.Add(btn, 0, wx.RIGHT, 6)

        helper.add_item(btn_row, flag=wx.ALL, border=6)

        self.copy_activity_btn.Bind(wx.EVT_BUTTON, self._on_copy_activity_entry)
        self.refresh_activity_btn.Bind(wx.EVT_BUTTON, lambda _e: self.refresh_activity_log())
        self.clear_activity_btn.Bind(wx.EVT_BUTTON, self._on_clear_activity_log)

        panel.SetSizer(helper.sizer)
        return panel

    def refresh_activity_log(self) -> None:
        """Populate the activity log ListCtrl with recent transitions (newest first)."""
        self.activity_list.DeleteAllItems()
        entries = self.monitor.activity_log.get_entries(newest_first=True)
        for idx, entry in enumerate(entries):
            row = self.activity_list.InsertItem(idx, entry.display_time)
            self.activity_list.SetItem(row, 1, entry.display_name)
            self.activity_list.SetItem(row, 2, entry.state.display_label)
            self.activity_list.SetItem(row, 3, entry.spoken_text)
        if entries:
            self.activity_list.Select(0)
            self.activity_list.Focus(0)

    def _on_copy_activity_entry(self, _event: wx.CommandEvent) -> None:
        idx = self.activity_list.GetFirstSelected()
        entries = self.monitor.activity_log.get_entries(newest_first=True)
        if 0 <= idx < len(entries):
            text = entries[idx].format_line()
            if wx.TheClipboard.Open():
                try:
                    wx.TheClipboard.SetData(wx.TextDataObject(text))
                finally:
                    wx.TheClipboard.Close()

    def _on_clear_activity_log(self, _event: wx.CommandEvent) -> None:
        self.monitor.activity_log.clear()
        self.refresh_activity_log()

    def refresh_sources_list(self, select_index: int | None = None) -> None:
        """Populate the sources ListCtrl with current rules and live tray statuses."""
        active_by_id = {s.source_id: s for s in self.monitor.get_active_slots()}
        self._refreshing_sources = True
        self.sources_list.DeleteAllItems()

        for idx, rule in enumerate(self.working_config.sources):
            live = active_by_id.get(rule.id)
            if live is not None:
                status_text = f"{live.spoken_text} ({live.location.display_label})"
            else:
                status_text = "Not currently in tray"

            row = self.sources_list.InsertItem(idx, rule.display_name)
            self.sources_list.SetItem(row, 1, status_text)
            self.sources_list.CheckItem(row, rule.enabled)
        self._refreshing_sources = False

        count = len(self.working_config.sources)
        if count > 0:
            target = select_index if (select_index is not None and 0 <= select_index < count) else 0
            self.sources_list.Select(target)
            self.sources_list.Focus(target)
        self._update_source_buttons()

    def get_selected_source_index(self) -> int:
        return self.sources_list.GetFirstSelected()

    def get_selected_rule(self) -> SourceRule | None:
        idx = self.get_selected_source_index()
        if 0 <= idx < len(self.working_config.sources):
            return self.working_config.sources[idx]
        return None

    def _update_source_buttons(self) -> None:
        """Enable the buttons that act on the selected source only while a source is selected."""
        has_selection = self.get_selected_source_index() != wx.NOT_FOUND
        # Move Up and Move Down are deliberately not turned off at the ends of the list. Disabling a
        # button while it has keyboard focus makes Windows move focus on silently, which a screen
        # reader user cannot see. Pressing them at an end does nothing instead.
        for btn in (
            self.edit_source_btn,
            self.move_up_btn,
            self.move_down_btn,
            self.remove_source_btn,
            self.export_strings_btn,
            self.edit_strings_btn,
            self.learn_strings_btn,
        ):
            btn.Enable(has_selection)

    def _on_source_selection_changed(self, event: wx.ListEvent) -> None:
        """Keep the per-source buttons in step with the list selection."""
        if not self._refreshing_sources:
            self._update_source_buttons()
        event.Skip()

    def _on_add_source(self, _event: wx.CommandEvent) -> None:
        """Add a source from a detected tray icon, or from a name and keyword typed by hand."""
        self.monitor.refresh()
        candidates = self.monitor.get_unmonitored_icons() or self.monitor.get_all_discovered_icons()
        dlg = DetectTrayIconsDialog(
            self,
            candidates,
            rescan_callback=lambda: (
                self.monitor.refresh(),
                self.monitor.get_unmonitored_icons() or self.monitor.get_all_discovered_icons(),
            )[1],
        )
        try:
            if dlg.ShowModal() == wx.ID_OK:
                new_rule = dlg.get_created_rule()
                if new_rule is not None:
                    self.working_config.add_or_update_source(new_rule)
                    self.refresh_sources_list(len(self.working_config.sources) - 1)
        finally:
            dlg.Destroy()

    def _on_edit_source(self, _event: wx.CommandEvent) -> None:
        """Open the selected source to change its name and keywords."""
        idx = self.get_selected_source_index()
        rule = self.get_selected_rule()
        if rule is None:
            return
        dlg = CustomSourceRuleDialog(self, existing_rule=rule)
        try:
            if dlg.ShowModal() == wx.ID_OK:
                updated = dlg.get_rule()
                if updated is not None:
                    self.working_config.sources[idx] = updated
                    self.refresh_sources_list(idx)
        finally:
            dlg.Destroy()

    def _on_source_check_changed(self, event: wx.ListEvent) -> None:
        """Turn a source on or off when the user checks or unchecks its row."""
        index = event.GetIndex()
        if self._refreshing_sources or not 0 <= index < len(self.working_config.sources):
            return
        self.working_config.sources[index].enabled = self.sources_list.IsItemChecked(index)

    def _on_move_source(self, delta: int) -> None:
        idx = self.get_selected_source_index()
        rule = self.get_selected_rule()
        if rule is None:
            return
        if self.working_config.move_source(rule.id, delta):
            new_idx = max(0, min(len(self.working_config.sources) - 1, idx + delta))
            self.refresh_sources_list(new_idx)

    def _on_remove_source(self, _event: wx.CommandEvent) -> None:
        idx = self.get_selected_source_index()
        rule = self.get_selected_rule()
        if rule is None:
            return
        if self.working_config.remove_or_disable_source(rule.id):
            new_idx = min(idx, max(0, len(self.working_config.sources) - 1))
            self.refresh_sources_list(new_idx)

    def _on_modifier_changed(self, _event: wx.CommandEvent) -> None:
        sel = self.modifier_choice.GetSelection()
        if sel != wx.NOT_FOUND:
            mod = self.modifier_choice.GetString(sel)
            has_ctrl, has_alt, has_shift, has_win = modifier_to_flags(mod)
            self.chk_mod_ctrl.SetValue(has_ctrl)
            self.chk_mod_alt.SetValue(has_alt)
            self.chk_mod_shift.SetValue(has_shift)
            self.chk_mod_win.SetValue(has_win)
            self.summary_hotkey_input.SetValue(f"{mod}+0")
            self.manage_hotkey_input.SetValue(f"{mod}+M")

    def _on_modifier_checkboxes_changed(self, _event: wx.CommandEvent) -> None:
        has_ctrl = self.chk_mod_ctrl.GetValue()
        has_alt = self.chk_mod_alt.GetValue()
        has_shift = self.chk_mod_shift.GetValue()
        has_win = self.chk_mod_win.GetValue()
        if not (has_ctrl or has_alt or has_shift or has_win):
            has_alt = True
            has_shift = True
            self.chk_mod_alt.SetValue(True)
            self.chk_mod_shift.SetValue(True)
        mod = flags_to_modifier(ctrl=has_ctrl, alt=has_alt, shift=has_shift, win=has_win)
        idx = self.modifier_choice.FindString(mod)
        if idx == wx.NOT_FOUND:
            idx = self.modifier_choice.Append(mod)
        self.modifier_choice.SetSelection(idx)
        self.summary_hotkey_input.SetValue(f"{mod}+0")
        self.manage_hotkey_input.SetValue(f"{mod}+M")

    def _preview_sound(self, cue_type: str) -> None:
        if self.audio_service is None:
            return
        prev_enabled = self.audio_service.config.enable_sounds
        prev_loop = self.audio_service.config.enable_loop_sound
        try:
            self.audio_service.config.enable_sounds = True
            self.audio_service.config.enable_loop_sound = True
            if cue_type == "start":
                self.audio_service.play_start()
            elif cue_type == "loop":
                self.audio_service.play_loop()
            elif cue_type == "finish":
                self.audio_service.play_finish()
        finally:
            self.audio_service.config.enable_sounds = prev_enabled
            self.audio_service.config.enable_loop_sound = prev_loop

    def show_shortcut_reference(self) -> None:
        sel = self.modifier_choice.GetSelection()
        mod = (
            self.modifier_choice.GetString(sel)
            if sel != wx.NOT_FOUND
            else self.working_config.hotkey_modifier
        )
        dlg = ShortcutReferenceDialog(self, modifier=mod)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        code = event.GetKeyCode()
        if code == wx.WXK_F1:
            self.show_shortcut_reference()
            return
        if code == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_CANCEL)
            return
        event.Skip()

    def apply_to_config(self) -> AppConfig:
        """Read all form controls into working_config and return it."""
        self.working_config.enable_speech = self.chk_enable_speech.GetValue()
        self.working_config.speak_startup_greeting = self.chk_speak_startup.GetValue()
        self.working_config.speak_on_start_sync = self.chk_speak_start.GetValue()
        self.working_config.speak_on_finish_sync = self.chk_speak_finish.GetValue()
        self.working_config.speak_on_error_or_pause = self.chk_speak_error.GetValue()
        self.working_config.speak_on_appear_disappear = self.chk_speak_appear.GetValue()
        self.working_config.strip_unread_notifications = self.chk_strip_unread.GetValue()

        self.working_config.enable_sounds = self.chk_enable_sounds.GetValue()
        self.working_config.enable_loop_sound = self.chk_enable_loop.GetValue()
        self.working_config.loop_interval_seconds = float(self.spin_loop_interval.GetValue())

        sel = self.modifier_choice.GetSelection()
        if sel != wx.NOT_FOUND:
            self.working_config.hotkey_modifier = self.modifier_choice.GetString(sel)
        else:
            self.working_config.hotkey_modifier = flags_to_modifier(
                ctrl=self.chk_mod_ctrl.GetValue(),
                alt=self.chk_mod_alt.GetValue(),
                shift=self.chk_mod_shift.GetValue(),
                win=self.chk_mod_win.GetValue(),
            )
        self.working_config.summary_hotkey = (
            self.summary_hotkey_input.GetValue().strip()
            or f"{self.working_config.hotkey_modifier}+0"
        )
        self.working_config.manage_hotkey = (
            self.manage_hotkey_input.GetValue().strip()
            or f"{self.working_config.hotkey_modifier}+M"
        )
        self.working_config.poll_interval_seconds = float(self.spin_poll_interval.GetValue())
        self.working_config.run_on_startup = self.chk_run_on_startup.GetValue()
        return self.working_config

    def _on_ok(self, _event: wx.CommandEvent) -> None:
        updated = self.apply_to_config()
        if self._on_apply_callback is not None:
            self._on_apply_callback(updated)
        self.EndModal(wx.ID_OK)
