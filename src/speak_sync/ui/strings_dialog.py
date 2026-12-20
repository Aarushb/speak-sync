# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Dialog for adding and removing the user's own status phrases for one source."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import wx

from speak_sync.core.monitor import TrayMonitorService
from speak_sync.core.pastecleaner import CleanedStatus, clean_pasted_status
from speak_sync.core.user_strings import (
    UserStringsError,
    add_phrase,
    list_user_phrases,
    remove_phrase,
)
from speak_sync.models import SourceRule, SyncState
from speak_sync.ui.gui_helper import BoxSizerHelper, set_accessible_name

# What each state means in plain words, in the order shown in the list.
MEANINGS: list[tuple[str, SyncState]] = [
    ("Idle: finished and up to date", SyncState.IDLE),
    ("Active: syncing or in progress", SyncState.SYNCING),
    ("Indexing: scanning or preparing", SyncState.INDEXING),
    ("Paused", SyncState.PAUSED),
    ("Error: needs attention", SyncState.ERROR),
    ("Disconnected or signed out", SyncState.DISCONNECTED),
]


class EditStringsDialog(wx.Dialog):
    """Lets a person teach SpeakSync what an app's status text means, by pasting it from a screen reader."""

    def __init__(
        self,
        parent: wx.Window | None,
        rule: SourceRule,
        strings_dir: Path,
        monitor: TrayMonitorService,
        *,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title=f"Edit Strings for {rule.display_name}",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.rule = rule
        self.strings_dir = strings_dir
        self.monitor = monitor
        self._on_changed = on_changed

        helper = BoxSizerHelper(self, wx.VERTICAL)
        intro = wx.StaticText(
            self,
            label=(
                "Choose what a status means, then paste the text your screen reader reads for it. "
                "SpeakSync removes extras like the app name, version, file names and numbers."
            ),
        )
        intro.Wrap(self.FromDIP(560))
        helper.add_item(intro, flag=wx.ALL, border=8)

        _, self.meaning_choice = helper.add_labeled_control(
            "&Meaning of this status:",
            wx.Choice,
            choices=[label for label, _state in MEANINGS],
        )
        self.meaning_choice.SetSelection(0)

        _, self.paste_text = helper.add_labeled_control(
            "&Paste or type the status text:",
            wx.TextCtrl,
            proportion=1,
            style=wx.TE_MULTILINE,
        )
        self.paste_text.SetMinSize(self.FromDIP(wx.Size(560, 80)))

        self.clean_btn = wx.Button(self, label="&Clean Up Text")
        set_accessible_name(self.clean_btn, "Clean Up Text")
        helper.add_item(self.clean_btn, flag=wx.LEFT | wx.RIGHT, border=6)

        _, self.preview_text = helper.add_labeled_control(
            "&Preview of what will be added:",
            wx.TextCtrl,
            proportion=1,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.preview_text.SetMinSize(self.FromDIP(wx.Size(560, 90)))

        self.add_btn = wx.Button(self, label="&Add Phrases")
        set_accessible_name(self.add_btn, "Add Phrases")
        helper.add_item(self.add_btn, flag=wx.LEFT | wx.RIGHT, border=6)

        _, self.phrase_list = helper.add_labeled_control(
            "Your &phrases for this source:",
            wx.ListCtrl,
            proportion=1,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.phrase_list.InsertColumn(0, "Meaning", width=self.FromDIP(260))
        self.phrase_list.InsertColumn(1, "Phrase", width=self.FromDIP(300))
        self.phrase_list.SetMinSize(self.FromDIP(wx.Size(580, 130)))

        self.remove_btn = wx.Button(self, label="&Remove Selected Phrase")
        set_accessible_name(self.remove_btn, "Remove Selected Phrase")
        helper.add_item(self.remove_btn, flag=wx.LEFT | wx.RIGHT, border=6)

        self.close_btn = wx.Button(self, wx.ID_CANCEL, label="Close")
        helper.add_item(self.close_btn, flag=wx.ALL | wx.ALIGN_RIGHT, border=8)

        self.clean_btn.Bind(wx.EVT_BUTTON, self._on_clean)
        self.add_btn.Bind(wx.EVT_BUTTON, self._on_add)
        self.remove_btn.Bind(wx.EVT_BUTTON, self._on_remove)

        self.SetSizerAndFit(helper.sizer)
        self.SetMinSize(self.GetSize())
        self.refresh_phrase_list()

    def _notify(self, message: str) -> None:
        """Show a short message to the user."""
        wx.MessageBox(message, "SpeakSync", wx.OK | wx.ICON_INFORMATION, self)

    def selected_state(self) -> SyncState:
        """Return the state chosen in the meaning list."""
        return MEANINGS[max(0, self.meaning_choice.GetSelection())][1]

    def _describe(self, result: CleanedStatus) -> str:
        """Build the preview text: the phrases first, then what changed, then anything to check."""
        lines: list[str] = []
        if result.phrases:
            noun = "phrase" if len(result.phrases) == 1 else "phrases"
            lines.append(f"Will add {len(result.phrases)} {noun}:")
            lines.extend(result.phrases)
        else:
            lines.append("No phrase to add.")
        if result.removed:
            lines.append("")
            lines.append("What was removed:")
            lines.extend(result.removed)
        if result.warnings:
            lines.append("")
            lines.append("Please check:")
            lines.extend(result.warnings)
        return "\n".join(lines)

    def _on_clean(self, _event: wx.CommandEvent | None = None) -> CleanedStatus:
        """Clean the pasted text, show the preview and move focus there so a screen reader reads it."""
        result = clean_pasted_status(self.paste_text.GetValue())
        self.preview_text.SetValue(self._describe(result))
        self.preview_text.SetInsertionPoint(0)
        self.preview_text.SetFocus()
        return result

    def _on_add(self, _event: wx.CommandEvent | None = None) -> None:
        """Add the cleaned phrases to the user's file for this source and apply them straight away."""
        result = clean_pasted_status(self.paste_text.GetValue())
        if not result.phrases:
            self.preview_text.SetValue(self._describe(result))
            self._notify("There is nothing to add yet. " + (result.warnings[0] if result.warnings else ""))
            return
        state = self.selected_state()
        added: list[str] = []
        existing: list[str] = []
        try:
            for phrase in result.phrases:
                (added if add_phrase(self.strings_dir, self.rule.id, state, phrase) else existing).append(phrase)
        except UserStringsError as exc:
            self._notify(str(exc))
            return
        self._apply_changes()
        self.paste_text.SetValue("")
        self.preview_text.SetValue("")
        parts: list[str] = []
        if added:
            parts.append("Added: " + ", ".join(added) + ".")
        if existing:
            parts.append("Already there: " + ", ".join(existing) + ".")
        self._notify(" ".join(parts))
        self.paste_text.SetFocus()

    def _on_remove(self, _event: wx.CommandEvent | None = None) -> None:
        """Remove the selected phrase from the user's file."""
        index = self.phrase_list.GetFirstSelected()
        if index < 0 or index >= len(self._rows):
            self._notify("Select a phrase in the list first.")
            return
        state, phrase = self._rows[index]
        try:
            remove_phrase(self.strings_dir, self.rule.id, state, phrase)
        except UserStringsError as exc:
            self._notify(str(exc))
            return
        self._apply_changes()
        self._notify(f"Removed: {phrase}.")

    def _apply_changes(self) -> None:
        """Reload the strings so the change is live, refresh the list and tell the app."""
        self.monitor.reload_profiles(self.strings_dir)
        self.refresh_phrase_list()
        if self._on_changed is not None:
            self._on_changed()

    def refresh_phrase_list(self) -> None:
        """Fill the list with the user's own phrases for this source."""
        self.phrase_list.DeleteAllItems()
        self._rows: list[tuple[SyncState, str]] = []
        try:
            phrases = list_user_phrases(self.strings_dir, self.rule.id)
        except UserStringsError as exc:
            self._notify(str(exc))
            return
        labels = {state: label for label, state in MEANINGS}
        for _label, state in MEANINGS:
            for phrase in phrases.get(state, []):
                row = self.phrase_list.InsertItem(self.phrase_list.GetItemCount(), labels[state])
                self.phrase_list.SetItem(row, 1, phrase)
                self._rows.append((state, phrase))
        if self._rows:
            self.phrase_list.Select(0)
            self.phrase_list.Focus(0)
