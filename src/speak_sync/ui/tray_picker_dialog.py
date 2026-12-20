# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Accessible dialogs for picking a source from live visible/hidden tray icons or adding custom keyword rules."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import re
import wx

from speak_sync.models import SourceRule, TrayIconItem
from speak_sync.ui.gui_helper import BoxSizerHelper, set_accessible_name

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def infer_app_name_and_keyword(cleaned_tooltip: str) -> tuple[str, str]:
    """Infer a concise display name and keyword from a cleaned tray tooltip string."""
    if not cleaned_tooltip.strip():
        return "Custom App", "custom"
    head = cleaned_tooltip.split(" - ")[0].split(":")[0].strip()
    # Strip trailing version number if present (e.g. 'Dropbox 274.4.4841' -> 'Dropbox')
    tokens = head.split()
    if len(tokens) > 1 and any(ch.isdigit() for ch in tokens[-1]):
        head = " ".join(tokens[:-1]).strip()
    display = head or cleaned_tooltip[:30].strip()
    return display, display.lower()


def make_source_id(display_name: str) -> str:
    slug = _SLUG_RE.sub("_", display_name.lower()).strip("_")
    return slug or "custom_source"


CUSTOM_ROW_LABEL = "Custom source: type your own name and keyword"


class DetectTrayIconsDialog(wx.Dialog):
    """Dialog that lists live visible and hidden tray icons so the user can add any app as a monitored source."""

    def __init__(
        self,
        parent: wx.Window | None,
        icons: Sequence[TrayIconItem],
        *,
        rescan_callback: Callable[[], Sequence[TrayIconItem]] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Add Source from Detected System Tray Icons",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self._icons: list[TrayIconItem] = list(icons)
        self._rescan_callback = rescan_callback
        self._populating = False

        helper = BoxSizerHelper(self, wx.VERTICAL)

        _, self.icon_list = helper.add_labeled_control(
            "&Detected System Tray Icons (Visible and Hidden Tray):",
            wx.ListCtrl,
            proportion=1,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.icon_list.InsertColumn(0, "Tray Tooltip / Application", width=self.FromDIP(440))
        self.icon_list.InsertColumn(1, "Location", width=self.FromDIP(150))
        self.icon_list.SetMinSize(self.FromDIP(wx.Size(610, 190)))

        helper.add_item(
            wx.StaticText(
                self,
                label=(
                    "Choosing a detected icon fills in the name and keyword. For an app that is not listed, "
                    "for example because it is not running, keep the first row, Custom source, and type "
                    "its name and keyword yourself."
                ),
            ),
            flag=wx.LEFT | wx.RIGHT | wx.BOTTOM,
            border=6,
        )
        _, self.name_input = helper.add_labeled_control(
            "Source &Display Name:",
            wx.TextCtrl,
        )
        _, self.keyword_input = helper.add_labeled_control(
            "Matching &Keyword:",
            wx.TextCtrl,
        )

        # After the name and keyword, since refreshing acts on the list and not on the chosen source
        if self._rescan_callback is not None:
            self.refresh_btn = wx.Button(self, label="&Refresh Tray List")
            set_accessible_name(self.refresh_btn, "Refresh Tray List")
            helper.add_item(self.refresh_btn, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=6)
            self.refresh_btn.Bind(wx.EVT_BUTTON, self._on_refresh)

        btn_sizer = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        if btn_sizer:
            helper.add_item(btn_sizer, flag=wx.ALIGN_RIGHT | wx.ALL, border=10)

        self.SetSizerAndFit(helper.sizer)
        min_size = self.FromDIP(wx.Size(660, 500))
        cur_size = self.GetSize()
        self.SetSize(wx.Size(max(cur_size.width, min_size.width), max(cur_size.height, min_size.height)))
        self.SetMinSize(self.GetSize())
        self.icon_list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_item_selected)
        self.Bind(wx.EVT_BUTTON, self._on_ok, id=wx.ID_OK)
        self._populate_list()

    def _on_ok(self, event: wx.CommandEvent) -> None:
        """Keep the dialog open and say what is missing instead of closing without adding anything."""
        if self.get_created_rule() is not None:
            event.Skip()
            return
        empty = self.name_input if not self.name_input.GetValue().strip() else self.keyword_input
        wx.MessageBox("Enter both a display name and a keyword.", "SpeakSync", wx.OK | wx.ICON_INFORMATION, self)
        empty.SetFocus()

    def _populate_list(self) -> None:
        """Fill the list with the custom row first, then every detected icon, and select the custom row."""
        self._populating = True
        try:
            self.icon_list.DeleteAllItems()
            self.icon_list.InsertItem(0, CUSTOM_ROW_LABEL)
            for idx, item in enumerate(self._icons, start=1):
                row = self.icon_list.InsertItem(idx, item.cleaned_tooltip)
                self.icon_list.SetItem(row, 1, item.location.display_label)
            self.icon_list.Select(0)
            self.icon_list.Focus(0)
        finally:
            self._populating = False

    def _update_fields_from_index(self, index: int) -> None:
        """Fill the name and keyword from the chosen icon, or empty them for the custom row."""
        if index == 0:
            self.name_input.SetValue("")
            self.keyword_input.SetValue("")
        elif 1 <= index <= len(self._icons):
            display, keyword = infer_app_name_and_keyword(self._icons[index - 1].cleaned_tooltip)
            self.name_input.SetValue(display)
            self.keyword_input.SetValue(keyword)

    def _on_item_selected(self, event: wx.ListEvent) -> None:
        """Update the fields when the user picks a row, but not while the list is being redrawn."""
        if not self._populating:
            self._update_fields_from_index(event.GetIndex())

    def _on_refresh(self, _event: wx.CommandEvent) -> None:
        if self._rescan_callback is not None:
            self._icons = list(self._rescan_callback())
            self._populate_list()

    def get_created_rule(self) -> SourceRule | None:
        display = self.name_input.GetValue().strip()
        keyword = self.keyword_input.GetValue().strip()
        if not display or not keyword:
            return None
        return SourceRule(
            id=make_source_id(display),
            display_name=display,
            keywords=[k.strip() for k in keyword.split(",") if k.strip()],
            enabled=True,
            builtin=False,
        )


class CustomSourceRuleDialog(wx.Dialog):
    """Dialog for adding or editing a custom keyword-based source rule."""

    def __init__(
        self,
        parent: wx.Window | None,
        existing_rule: SourceRule | None = None,
    ) -> None:
        title = "Edit Monitored Source" if existing_rule else "Add Custom Keyword Source"
        super().__init__(
            parent,
            title=title,
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self._existing = existing_rule

        helper = BoxSizerHelper(self, wx.VERTICAL)
        _, self.name_input = helper.add_labeled_control(
            "Source &Display Name:",
            wx.TextCtrl,
            value=existing_rule.display_name if existing_rule else "",
        )
        _, self.keywords_input = helper.add_labeled_control(
            "Matching &Keywords (comma-separated):",
            wx.TextCtrl,
            value=", ".join(existing_rule.keywords) if existing_rule else "",
        )

        btn_sizer = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        if btn_sizer:
            helper.add_item(btn_sizer, flag=wx.ALIGN_RIGHT | wx.ALL, border=10)

        self.SetSizerAndFit(helper.sizer)
        min_size = self.FromDIP(wx.Size(480, 320))
        cur_size = self.GetSize()
        self.SetSize(wx.Size(max(cur_size.width, min_size.width), max(cur_size.height, min_size.height)))
        self.SetMinSize(self.GetSize())
        self.Bind(wx.EVT_BUTTON, self._on_ok, id=wx.ID_OK)

    def _on_ok(self, event: wx.CommandEvent) -> None:
        """Keep the dialog open and say what is missing instead of closing without saving anything."""
        if self.get_rule() is not None:
            event.Skip()
            return
        empty = self.name_input if not self.name_input.GetValue().strip() else self.keywords_input
        wx.MessageBox("Enter both a display name and at least one keyword.", "SpeakSync", wx.OK | wx.ICON_INFORMATION, self)
        empty.SetFocus()

    def get_rule(self) -> SourceRule | None:
        display = self.name_input.GetValue().strip()
        raw_kw = self.keywords_input.GetValue().strip()
        keywords = [k.strip() for k in raw_kw.split(",") if k.strip()]
        if not display or not keywords:
            return None
        source_id = self._existing.id if self._existing else make_source_id(display)
        builtin = self._existing.builtin if self._existing else False
        enabled = self._existing.enabled if self._existing else True
        return SourceRule(
            id=source_id,
            display_name=display,
            keywords=keywords,
            enabled=enabled,
            builtin=builtin,
        )
