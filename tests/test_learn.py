# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for learn mode: recording a tooltip timeline and proposing phrases for each state."""

from __future__ import annotations

from speak_sync.core.learn import LearnSession
from speak_sync.core.profiles import ProfileSet, StringProfile, load_default_profiles, parse_profile
from speak_sync.models import SyncState

NOTE = " You have 11 unread notifications"
IDLE = f" Dropbox 283.4.6250\nUp to date.{NOTE}"
UPLOADING = f' Dropbox 283.4.6250\nUploading "probe.bin"....{NOTE}'
UPLOADING_SPEED = f' Dropbox 283.4.6250\nUploading "probe.bin" (1,289 KB/sec, 2 secs).{NOTE}'
SYNCING = f" Dropbox 283.4.6250\nSyncing....{NOTE}"


def feed(session: LearnSession, text: str, times: int = 1) -> None:
    for _ in range(times):
        session.feed(text)


def empty_profiles() -> ProfileSet:
    return ProfileSet(builtin={}, generic=StringProfile(id="generic"))


def test_dropbox_timeline_finishes_by_itself_when_it_returns_to_the_start() -> None:
    session = LearnSession("dropbox", load_default_profiles()[0], stable_polls=3)
    feed(session, IDLE, 4)
    assert not session.finished
    feed(session, UPLOADING, 2)
    feed(session, UPLOADING_SPEED)
    feed(session, SYNCING)
    assert not session.finished
    feed(session, IDLE, 2)
    assert not session.finished  # needs three steady polls back at the start
    feed(session, IDLE)
    assert session.finished and session.finish_reason == "returned"

    by_phrase = {p.phrase: p for p in session.proposals()}
    assert set(by_phrase) == {"Up to date", "Uploading", "Syncing"}
    assert by_phrase["Up to date"].state == SyncState.IDLE
    assert by_phrase["Uploading"].state == SyncState.SYNCING
    assert by_phrase["Syncing"].state == SyncState.SYNCING
    assert all(p.already_known for p in by_phrase.values())


def test_nothing_ends_the_session_if_the_text_never_changes() -> None:
    session = LearnSession("dropbox", empty_profiles(), stable_polls=2)
    feed(session, IDLE, 50)
    assert not session.finished
    assert not session.seen_change


def test_user_can_end_it_early_and_the_last_text_is_kept() -> None:
    session = LearnSession("dropbox", empty_profiles(), stable_polls=3)
    feed(session, IDLE, 3)
    feed(session, SYNCING, 2)
    session.finish()
    assert session.finished and session.finish_reason == "user"
    phrases = {p.phrase: p.state for p in session.proposals()}
    assert phrases == {"Up to date": SyncState.IDLE, "Syncing": SyncState.SYNCING}


def test_unknown_phrases_are_proposed_and_marked_as_new() -> None:
    session = LearnSession("demo", empty_profiles(), stable_polls=2)
    feed(session, "Demo - Calm", 2)
    feed(session, "Demo - Crunching data (45%)", 2)
    feed(session, "Demo - Calm", 2)
    by_phrase = {p.phrase: p for p in session.proposals()}
    assert by_phrase["Crunching data"].state == SyncState.SYNCING
    assert by_phrase["Crunching data"].already_known is False
    assert by_phrase["Calm"].state == SyncState.IDLE


def test_known_special_states_keep_their_meaning_in_the_middle() -> None:
    profile, _ = parse_profile({"id": "demo", "states": {"paused": ["on hold"]}})
    profiles = ProfileSet(builtin={"demo": profile}, generic=StringProfile(id="generic"))
    session = LearnSession("demo", profiles, stable_polls=2)
    feed(session, "Demo - Calm", 2)
    feed(session, "Demo - On hold", 2)
    feed(session, "Demo - Calm", 2)
    by_phrase = {p.phrase: p for p in session.proposals()}
    assert by_phrase["On hold"].state == SyncState.PAUSED
    assert by_phrase["On hold"].already_known is True


def test_two_status_lines_become_two_phrases() -> None:
    session = LearnSession("dropbox", empty_profiles(), stable_polls=2)
    feed(session, IDLE, 2)
    feed(session, f" Dropbox 283.4.6250\nStarting...\nSyncing....{NOTE}", 2)
    feed(session, IDLE, 2)
    assert {p.phrase for p in session.proposals()} == {"Up to date", "Starting", "Syncing"}


def test_a_phrase_seen_at_the_start_and_in_the_middle_is_ambiguous() -> None:
    session = LearnSession("demo", empty_profiles(), stable_polls=2)
    feed(session, "Demo 1.0\nReady\nQuiet", 2)
    feed(session, "Demo 1.0\nReady\nBusy", 2)
    feed(session, "Demo 1.0\nReady\nQuiet", 2)
    assert session.finished
    assert [p.phrase for p in session.ambiguous()] == ["Ready"]
    assert "Ready" not in {p.phrase for p in session.proposals()}


def test_blank_samples_are_ignored_and_feeding_after_the_end_does_nothing() -> None:
    session = LearnSession("demo", empty_profiles(), stable_polls=2)
    session.feed("")
    session.feed("   ")
    assert session.baseline_phrases == []
    feed(session, "Demo - Calm", 2)
    feed(session, "Demo - Busy", 1)
    session.finish()
    before = [p.phrase for p in session.proposals()]
    feed(session, "Demo - Something else", 5)
    assert [p.phrase for p in session.proposals()] == before


def test_read_source_tooltip_returns_the_apps_raw_text_with_line_breaks() -> None:
    from speak_sync.backends.base import StaticTrayBackend
    from speak_sync.config import AppConfig
    from speak_sync.core.learn import read_source_tooltip
    from speak_sync.models import TrayIconItem

    backend = StaticTrayBackend(
        [TrayIconItem("WhatsApp", "WhatsApp"), TrayIconItem(IDLE, "Dropbox 283.4.6250 - Up to date")]
    )
    rule = AppConfig().get_source("dropbox")
    assert rule is not None
    assert read_source_tooltip(backend, rule, load_default_profiles()[0]) == IDLE.strip()


def test_read_source_tooltip_is_none_when_the_app_is_not_running() -> None:
    from speak_sync.backends.base import StaticTrayBackend
    from speak_sync.config import AppConfig
    from speak_sync.core.learn import read_source_tooltip

    rule = AppConfig().get_source("dropbox")
    assert rule is not None
    assert read_source_tooltip(StaticTrayBackend([]), rule, load_default_profiles()[0]) is None
