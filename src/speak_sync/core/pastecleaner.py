# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Turns pasted screen reader or tooltip text into short status phrases, using plain regular expressions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Role and position words a screen reader adds after the tooltip text. The list is
# deliberately short so real status words are never eaten.
_ROLE_SUFFIX_RE = re.compile(
    r"(?:(?:^|\s+)(?:\d+\s+of\s+\d+|toggle button|split button|menu item|list item|button|tool\s?tip|graphic|clickable))+\s*$",
    re.IGNORECASE,
)

_NOTIFICATIONS_RE = re.compile(
    r"\.*\s*you have (?:\d+|new|no) (?:unread |new )?(?:\w+ )?notifications?\.?",
    re.IGNORECASE,
)

# App name followed by a version. Two dots (283.4.6250) is enough on its own, a single
# dot (1.0) needs a dash or colon after it so "Uploading 1.5 MB" is not mistaken for one.
_NAME_VERSION_RE = re.compile(
    r"^\s*[^\d\n]{2,40}?\s+v?(?:\d+(?:\.\d+){2,}\s*(?:[-:]\s*)?|\d+\.\d+\s*[-:]\s*)"
)

_CUT_POINT_RE = re.compile(r'["\u201c(\d]')
_NUMBER_RE = re.compile(r"\d[\d,.]*\s*%?")
_EDGE_PUNCTUATION = " \t.,:;-\u2026\u2013\u2014"


@dataclass(frozen=True)
class CleanedStatus:
    """The phrases found in a pasted string, what was removed to get them, and anything to double check."""

    phrases: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _trim(text: str) -> str:
    """Strip spaces and trailing punctuation such as full stops and ellipses from both ends."""
    return text.strip(_EDGE_PUNCTUATION)


def _shorten_to_phrase(line: str, removed: list[str]) -> tuple[str, bool]:
    """Cut a status line at the first quote, bracket or number, returning the phrase and a fallback flag."""
    cut = _CUT_POINT_RE.search(line)
    if cut is None:
        return _trim(line), False
    head = _trim(line[: cut.start()])
    if head:
        removed.append(f'Removed "{line[cut.start():].strip()}" (file names, numbers and speeds change).')
        return head, False
    return _trim(_NUMBER_RE.sub(" ", line)), True


def clean_pasted_status(pasted: str) -> CleanedStatus:
    """Reduce pasted text to the short phrases that identify a status, listing what was removed."""
    removed: list[str] = []
    warnings: list[str] = []

    text = pasted.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return CleanedStatus(warnings=["There was no text to clean."])

    without_role = _ROLE_SUFFIX_RE.sub("", text)
    if without_role != text:
        removed.append("Removed the screen reader's role and position words, such as button or 2 of 2.")
        text = without_role.strip()

    without_notifications = _NOTIFICATIONS_RE.sub("", text)
    if without_notifications != text:
        removed.append("Removed the unread notifications message, which comes and goes.")
        text = without_notifications.strip()

    lines = [" ".join(line.split()) for line in text.split("\n")]
    lines = [line for line in lines if line]

    if len(lines) >= 2:
        removed.append(f'Treated the first line, "{lines[0]}", as the app name and dropped it.')
        lines = lines[1:]
    elif lines:
        stripped = _NAME_VERSION_RE.sub("", lines[0], count=1)
        if stripped != lines[0]:
            removed.append("Removed the app name and version at the start.")
            lines = [stripped.strip()]
        elif " - " in lines[0]:
            removed.append("Kept only the part after the last dash, treating the rest as the app name.")
            lines = [lines[0].rsplit(" - ", 1)[1]]

    phrases: list[str] = []
    for line in lines:
        phrase, used_fallback = _shorten_to_phrase(line, removed)
        if used_fallback and phrase:
            warnings.append(f'"{line}" starts with a number, so the numbers were removed instead. Check the result.')
        if phrase and phrase not in phrases:
            phrases.append(phrase)

    if not phrases:
        warnings.append("Nothing was left after cleaning. Paste the line that describes the status.")
    for phrase in phrases:
        if len(phrase) < 4:
            warnings.append(f'"{phrase}" is very short and may match more than you intend.')
    return CleanedStatus(phrases=phrases, removed=removed, warnings=warnings)
