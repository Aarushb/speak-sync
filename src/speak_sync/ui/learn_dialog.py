# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Dialog that watches an app's tray text while the user makes it sync, then offers the phrases it saw."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import wx

from speak_sync.core.learn import LearnSession, Proposal, read_source_tooltip
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.core.user_strings import UserStringsError, add_phrase
from speak_sync.models import SourceRule, SyncState
from speak_sync.ui.gui_helper import BoxSizerHelper, set_accessible_name
from speak_sync.ui.strings_dialog import MEANINGS

POLL_MILLISECONDS = 250


@dataclass
class _Row:
    """One proposed phrase in the results list, with the user's choices about it."""

    phrase: str
    state: SyncState
    known: bool
    include: bool


class LearnDialog(wx.Dialog):
    """Guides the user through teaching SpeakSync an app's status text by watching it change."""

    def __init__(
        self,
        parent: wx.Window | None,
        rule: SourceRule,
        strings_dir: Path,
        monitor: TrayMonitorService,
        *,
        speak: Callable[[str], None] | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title=f"Learn Strings for {rule.display_name}",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.rule = rule
        self.strings_dir = strings_dir
        self.monitor = monitor
        self._speak = speak
        self._on_changed = on_changed
        self.session: LearnSession | None = None
        self._rows: list[_Row] = []
        self._timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda _e: self._poll_once(), self._timer)

        helper = BoxSizerHelper(self, wx.VERTICAL)
        self.intro = wx.StaticText(self, label="")
        helper.add_item(self.intro, flag=wx.ALL, border=8)

        # Step one and two: the live reading and the readings recorded so far.
        _, self.readings_text = helper.add_labeled_control(
            "&Text from the app:",
            wx.TextCtrl,
            proportion=1,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.readings_text.SetMinSize(self.FromDIP(wx.Size(560, 110)))

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.start_btn = wx.Button(self, label="&Start Learning")
        self.done_btn = wx.Button(self, label="&Done")
        for btn in (self.start_btn, self.done_btn):
            set_accessible_name(btn, btn.GetLabel())
            buttons.Add(btn, 0, wx.RIGHT, 6)
        helper.add_item(buttons, flag=wx.LEFT | wx.RIGHT, border=6)

        # Step three: the proposed phrases.
        self.results_label, self.results_list = helper.add_labeled_control(
            "&Phrases found:",
            wx.ListCtrl,
            proportion=1,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.results_list.InsertColumn(0, "Phrase", width=self.FromDIP(200))
        self.results_list.InsertColumn(1, "Meaning", width=self.FromDIP(230))
        self.results_list.InsertColumn(2, "What will happen", width=self.FromDIP(150))
        self.results_list.SetMinSize(self.FromDIP(wx.Size(600, 130)))

        self.meaning_label, self.meaning_choice = helper.add_labeled_control(
            "&Meaning of the selected phrase:",
            wx.Choice,
            choices=[label for label, _state in MEANINGS],
        )
        results_buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.toggle_btn = wx.Button(self, label="Add or S&kip Selected")
        self.save_btn = wx.Button(self, label="Save &Phrases")
        for btn in (self.toggle_btn, self.save_btn):
            set_accessible_name(btn, btn.GetLabel())
            results_buttons.Add(btn, 0, wx.RIGHT, 6)
        helper.add_item(results_buttons, flag=wx.LEFT | wx.RIGHT, border=6)

        self.notes_label, self.notes_text = helper.add_labeled_control(
            "&Notes:",
            wx.TextCtrl,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
        )
        self.notes_text.SetMinSize(self.FromDIP(wx.Size(560, 70)))

        self.cancel_btn = wx.Button(self, wx.ID_CANCEL, label="Cancel")
        helper.add_item(self.cancel_btn, flag=wx.ALL | wx.ALIGN_RIGHT, border=8)

        self.start_btn.Bind(wx.EVT_BUTTON, self._on_start)
        self.done_btn.Bind(wx.EVT_BUTTON, self._on_done)
        self.toggle_btn.Bind(wx.EVT_BUTTON, self._on_toggle)
        self.save_btn.Bind(wx.EVT_BUTTON, self._on_save)
        self.meaning_choice.Bind(wx.EVT_CHOICE, self._on_meaning_changed)
        self.results_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_row_selected)

        self.SetSizerAndFit(helper.sizer)
        self.SetMinSize(self.GetSize())
        self._show_ready_step()

    # Small helpers

    def _notify(self, message: str) -> None:
        """Show a short message to the user."""
        wx.MessageBox(message, "SpeakSync", wx.OK | wx.ICON_INFORMATION, self)

    def _say(self, text: str) -> None:
        """Speak a short progress message through the app's speech, if available."""
        if self._speak is not None:
            self._speak(text)

    def Destroy(self) -> bool:  # noqa: N802 - wx naming
        """Stop the polling timer first, so nothing keeps reading the tray after the dialog is gone."""
        if self._timer.IsRunning():
            self._timer.Stop()
        return super().Destroy()

    def _show_step(self, *, ready: bool, capturing: bool, results: bool) -> None:
        """Show only the controls that belong to the current step, then re-fit the dialog."""
        self.start_btn.Show(ready)
        self.done_btn.Show(capturing)
        for ctrl in (
            self.results_label,
            self.results_list,
            self.meaning_label,
            self.meaning_choice,
            self.toggle_btn,
            self.save_btn,
            self.notes_label,
            self.notes_text,
        ):
            ctrl.Show(results)
        self.Layout()
        self.Fit()

    # Step one: ready

    def _show_ready_step(self) -> None:
        """Explain the first step and show what the app says right now."""
        current = read_source_tooltip(self.monitor.backend, self.rule, self.monitor.profiles)
        self._show_step(ready=True, capturing=False, results=False)
        if current is None:
            self.intro.SetLabel(
                f"{self.rule.display_name} was not found in the system tray. Start the app, then open this again."
            )
            self.start_btn.Disable()
            self.readings_text.SetValue("")
            return
        self.intro.SetLabel(
            f"Step 1. Make sure {self.rule.display_name} is idle and finished syncing. "
            "The text below is what it says now. Then choose Start Learning."
        )
        self.intro.Wrap(self.FromDIP(560))
        self.readings_text.SetValue(current.replace("\r", ""))
        self.start_btn.Enable()

    # Step two: capturing

    def _on_start(self, _event: wx.CommandEvent | None = None) -> None:
        """Begin recording. The text now showing is taken as the idle starting point."""
        self.session = LearnSession(self.rule.id, self.monitor.profiles)
        self._show_step(ready=False, capturing=True, results=False)
        self.intro.SetLabel(
            "Step 2. Make the app do some work, for example add or delete a file in its folder. "
            "SpeakSync is watching and will stop by itself when the app is back to its first status. "
            "You can also choose Done at any time."
        )
        self.intro.Wrap(self.FromDIP(560))
        self.readings_text.SetValue("")
        self._poll_once()
        self._say(f"Learning started. Watching {self.rule.display_name}.")
        self._timer.Start(POLL_MILLISECONDS)
        self.done_btn.SetFocus()

    def _poll_once(self) -> None:
        """Read the app's text once, record it, and react when it changes or the session ends."""
        if self.session is None or self.session.finished:
            return
        text = read_source_tooltip(self.monitor.backend, self.rule, self.monitor.profiles)
        if text is None:
            return
        before = self.session.latest_phrases
        self.session.feed(text)
        after = self.session.latest_phrases
        if after != before and after:
            line = ", ".join(after)
            current = self.readings_text.GetValue()
            self.readings_text.SetValue((current + "\n" if current else "") + line)
            self._say(f"{self.rule.display_name}: {line}")
        if self.session.finished:
            self._show_results_step()

    def _on_done(self, _event: wx.CommandEvent | None = None) -> None:
        """End recording now, whatever the app is showing."""
        if self.session is not None and not self.session.finished:
            self.session.finish("user")
        self._show_results_step()

    # Step three: results

    def _show_results_step(self) -> None:
        """Stop watching and list the phrases that were seen, with a guess at what each means."""
        self._timer.Stop()
        assert self.session is not None
        proposals: list[Proposal] = self.session.proposals()
        self._rows = [_Row(p.phrase, p.state, p.already_known, not p.already_known) for p in proposals]
        self._show_step(ready=False, capturing=False, results=True)

        notes: list[str] = []
        if self.session.finish_reason == "returned":
            notes.append("The app returned to its first status, so the whole cycle was seen.")
        else:
            notes.append("You ended this before the app returned to its first status.")
        if not self.session.seen_change:
            notes.append("The text never changed, so there is nothing to learn. Try again with something that makes the app sync.")
        for item in self.session.ambiguous():
            notes.append(f'"{item.phrase}" showed up both at the start and during the work, so it was left out.')
        if any(row.known for row in self._rows):
            notes.append("Phrases marked Already known are already understood, so they are skipped unless you add them.")
        self.notes_text.SetValue("\n".join(notes))
        self.intro.SetLabel(
            "Step 3. Check what was found. Change the meaning of a phrase if the guess is wrong, "
            "skip any you do not want, then choose Save Phrases."
        )
        self.intro.Wrap(self.FromDIP(560))

        self._refresh_rows()
        count = sum(1 for r in self._rows if r.include)
        self._say(f"Finished. {count} new {'phrase' if count == 1 else 'phrases'} found.")
        self.results_list.SetFocus()

    def _refresh_rows(self, select: int = 0) -> None:
        """Redraw the results list from the row data and keep a row selected."""
        labels = {state: label for label, state in MEANINGS}
        self.results_list.DeleteAllItems()
        for index, row in enumerate(self._rows):
            self.results_list.InsertItem(index, row.phrase)
            self.results_list.SetItem(index, 1, labels.get(row.state, row.state.value))
            if row.include:
                action = "Will be added"
            else:
                action = "Already known, skipped" if row.known else "Skipped"
            self.results_list.SetItem(index, 2, action)
        if self._rows:
            select = max(0, min(select, len(self._rows) - 1))
            self.results_list.Select(select)
            self.results_list.Focus(select)
            self._sync_choice(select)

    def _sync_choice(self, index: int) -> None:
        """Show the selected row's meaning in the choice control."""
        states = [state for _label, state in MEANINGS]
        state = self._rows[index].state
        self.meaning_choice.SetSelection(states.index(state) if state in states else 0)

    def _on_row_selected(self, event: wx.ListEvent) -> None:
        """Keep the meaning choice in step with the selected row."""
        index = event.GetIndex()
        if 0 <= index < len(self._rows):
            self._sync_choice(index)

    def _on_meaning_changed(self, _event: wx.CommandEvent | None = None) -> None:
        """Apply the chosen meaning to the selected row."""
        index = self.results_list.GetFirstSelected()
        if 0 <= index < len(self._rows):
            self._rows[index].state = MEANINGS[max(0, self.meaning_choice.GetSelection())][1]
            self._refresh_rows(index)

    def _on_toggle(self, _event: wx.CommandEvent | None = None) -> None:
        """Flip whether the selected phrase will be saved."""
        index = self.results_list.GetFirstSelected()
        if 0 <= index < len(self._rows):
            self._rows[index].include = not self._rows[index].include
            self._refresh_rows(index)

    def _on_save(self, _event: wx.CommandEvent | None = None) -> None:
        """Save every phrase marked to be added, apply them now and close."""
        chosen = [row for row in self._rows if row.include]
        if not chosen:
            self._notify("No phrases are marked to be added.")
            return
        try:
            for row in chosen:
                add_phrase(self.strings_dir, self.rule.id, row.state, row.phrase)
        except UserStringsError as exc:
            self._notify(str(exc))
            return
        self.monitor.reload_profiles(self.strings_dir)
        if self._on_changed is not None:
            self._on_changed()
        self._say(f"Saved {len(chosen)} {'phrase' if len(chosen) == 1 else 'phrases'}.")
        if self.IsModal():
            self.EndModal(wx.ID_OK)
        else:
            self.Close()
