# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for turning pasted screen reader or tooltip text into short status phrases."""

from __future__ import annotations

import pytest

from speak_sync.core.pastecleaner import clean_pasted_status


@pytest.mark.parametrize(
    ("pasted", "expected"),
    [
        # Screen reader speech with role and position words, as read by NVDA.
        (
            " Dropbox 283.4.6250\nUp to date. You have 11 unread notifications  button  2 of 2",
            ["Up to date"],
        ),
        (" Dropbox 283.4.6250 Up to date. You have 11 unread notifications button 2 of 2", ["Up to date"]),
        ("OneDrive - Personal\r\nBacked up and synced  button  1 of 3", ["Backed up and synced"]),
        # Raw tooltips and SpeakSync's own cleaned form.
        ("Dropbox 283.4.6250 - Up to date", ["Up to date"]),
        ("OneDrive - Personal - Backed up and synced", ["Backed up and synced"]),
        ("Last sync was successful.", ["Last sync was successful"]),
        # Numbers, speeds, percentages and file names are cut away.
        (' Dropbox 283.4.6250\nUploading "report.pdf" (1,289 KB/sec, 2 secs).', ["Uploading"]),
        ("OneDrive - Personal\nUploading file (14%)", ["Uploading file"]),
        ("Syncing 12 files", ["Syncing"]),
        ("Dropbox 1.0 - Syncing....", ["Syncing"]),
        ("Dropbox 283.4.6250\nIndexing \u201cmy notes.txt\u201d....", ["Indexing"]),
        # More than one status line gives more than one phrase.
        (" Dropbox 283.4.6250\nStarting...\nSyncing.... You have 11 unread notifications", ["Starting", "Syncing"]),
        # Already clean text passes through unchanged.
        ("Backed up and synced", ["Backed up and synced"]),
        ("Syncing paused", ["Syncing paused"]),
    ],
)
def test_pasted_text_is_reduced_to_the_status_phrase(pasted: str, expected: list[str]) -> None:
    assert clean_pasted_status(pasted).phrases == expected


def test_result_explains_what_was_removed() -> None:
    result = clean_pasted_status(" Dropbox 283.4.6250\nUp to date. You have 11 unread notifications  button  2 of 2")
    joined = " ".join(result.removed).lower()
    assert "button" in joined
    assert "notification" in joined
    assert "first line" in joined


def test_leading_number_falls_back_to_removing_numbers() -> None:
    result = clean_pasted_status("3 files remaining")
    assert result.phrases == ["files remaining"]
    assert result.warnings


def test_empty_or_unusable_input_gives_no_phrase_and_a_warning() -> None:
    for text in ("", "   \n  ", "button  2 of 2"):
        result = clean_pasted_status(text)
        assert result.phrases == []
        assert result.warnings


def test_very_short_phrases_are_flagged() -> None:
    result = clean_pasted_status("Dropbox 1.0 - OK")
    assert result.phrases == ["OK"]
    assert any("short" in w.lower() for w in result.warnings)


def test_duplicate_phrases_are_listed_once() -> None:
    assert clean_pasted_status("Dropbox 1.0\nSyncing\nSyncing").phrases == ["Syncing"]
