# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Learn mode: records how an app's tooltip changes over time and proposes a phrase for each state."""

from __future__ import annotations

from dataclasses import dataclass

from speak_sync.backends.base import TrayBackend
from speak_sync.core.classifier import deduplicate_win11_prefix
from speak_sync.core.monitor import match_icons_to_rules
from speak_sync.core.pastecleaner import clean_pasted_status
from speak_sync.core.profiles import ProfileSet
from speak_sync.models import SourceRule, SyncState


def read_source_tooltip(backend: TrayBackend, rule: SourceRule, profiles: ProfileSet) -> str | None:
    """Return the app's current tooltip text with its line breaks, or None if its icon is not found."""
    pairs, _ = match_icons_to_rules(backend.get_tray_icons(), [rule], profiles=profiles)
    if not pairs:
        return None
    return deduplicate_win11_prefix(pairs[0][1].raw_tooltip)


@dataclass(frozen=True)
class Proposal:
    """A phrase learn mode suggests adding, with its guessed meaning and whether SpeakSync already knows it."""

    phrase: str
    state: SyncState
    already_known: bool
    seen_count: int


@dataclass
class _Reading:
    """One distinct tooltip reading and how many polls in a row showed it."""

    phrases: tuple[str, ...]
    polls: int = 1


class LearnSession:
    """Watches one app's tooltip text from a known idle start and ends when it comes full circle.

    The session starts with the app idle. Every distinct reading is recorded in order. It ends
    by itself once the text returns to the starting reading and stays there for a few polls, or
    when the user ends it. It never uses a timer, so slow syncs and fast ones both work.
    """

    def __init__(self, source_id: str, profiles: ProfileSet, stable_polls: int = 4) -> None:
        self.source_id = source_id
        self.profiles = profiles
        self.stable_polls = max(1, stable_polls)
        self.finished = False
        self.finish_reason = ""
        self._baseline: tuple[str, ...] | None = None
        self._timeline: list[_Reading] = []
        self._counts: dict[str, int] = {}

    @property
    def baseline_phrases(self) -> list[str]:
        """The phrases of the starting reading, empty until one has been seen."""
        return list(self._baseline) if self._baseline else []

    @property
    def latest_phrases(self) -> list[str]:
        """The phrases of the most recent reading."""
        return list(self._timeline[-1].phrases) if self._timeline else []

    @property
    def seen_change(self) -> bool:
        """True once any reading differed from the starting one."""
        return any(entry.phrases != self._baseline for entry in self._timeline)

    def feed(self, tooltip: str) -> None:
        """Record one reading of the tooltip text. Blank readings and readings after the end are ignored."""
        if self.finished:
            return
        phrases = clean_pasted_status(tooltip).phrases
        if not phrases:
            return
        key = tuple(phrases)
        for phrase in key:
            self._counts[phrase.lower()] = self._counts.get(phrase.lower(), 0) + 1

        if self._baseline is None:
            self._baseline = key
            self._timeline.append(_Reading(key))
            return

        if self._timeline[-1].phrases == key:
            self._timeline[-1].polls += 1
        else:
            self._timeline.append(_Reading(key))

        if key == self._baseline and self.seen_change and self._timeline[-1].polls >= self.stable_polls:
            self.finish("returned")

    def finish(self, reason: str = "user") -> None:
        """End the session. A reason of user means the person ended it before it came full circle."""
        if not self.finished:
            self.finished = True
            self.finish_reason = reason

    def _phrase_groups(self) -> tuple[list[str], list[str], list[str]]:
        """Split phrases into start only, middle only and ambiguous (seen in both)."""
        baseline = list(self._baseline or ())
        middle: list[str] = []
        for entry in self._timeline:
            if entry.phrases != self._baseline:
                for phrase in entry.phrases:
                    if phrase.lower() not in (m.lower() for m in middle):
                        middle.append(phrase)
        base_lower = {b.lower() for b in baseline}
        mid_lower = {m.lower() for m in middle}
        both = base_lower & mid_lower
        return (
            [b for b in baseline if b.lower() not in both],
            [m for m in middle if m.lower() not in both],
            [b for b in baseline if b.lower() in both],
        )

    def ambiguous(self) -> list[Proposal]:
        """Phrases seen both at the start and in the middle, which cannot be given one meaning."""
        _, _, both = self._phrase_groups()
        return [
            Proposal(p, SyncState.UNKNOWN, False, self._counts.get(p.lower(), 0)) for p in both
        ]

    def proposals(self) -> list[Proposal]:
        """Suggested phrases: the start is idle, the middle is active unless SpeakSync already knows better."""
        start, middle, _ = self._phrase_groups()
        result: list[Proposal] = []
        for phrase in start:
            known = self.profiles.classify(phrase, self.source_id)
            result.append(
                Proposal(phrase, SyncState.IDLE, known == SyncState.IDLE, self._counts.get(phrase.lower(), 0))
            )
        for phrase in middle:
            known = self.profiles.classify(phrase, self.source_id)
            if known != SyncState.UNKNOWN:
                result.append(Proposal(phrase, known, True, self._counts.get(phrase.lower(), 0)))
            else:
                result.append(
                    Proposal(phrase, SyncState.SYNCING, False, self._counts.get(phrase.lower(), 0))
                )
        return result
