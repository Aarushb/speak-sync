# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks the shipped per app status strings against tooltips captured from real apps and app source."""

from __future__ import annotations

import pytest

from speak_sync.core.profiles import load_default_profiles
from speak_sync.models import SyncState

PROFILES, PROBLEMS = load_default_profiles()

# Tooltips captured live on Windows 11 (Dropbox 283.4.6250, OneDrive 26.218).
OBSERVED = [
    ("dropbox", "Dropbox 283.4.6250 - Up to date", SyncState.IDLE),
    ("dropbox", 'Dropbox 283.4.6250 - Uploading "report.pdf"....', SyncState.SYNCING),
    ("dropbox", 'Dropbox 283.4.6250 - Uploading "report.pdf" (1,289 KB/sec, 2 secs)', SyncState.SYNCING),
    ("dropbox", "Dropbox 283.4.6250 - Syncing", SyncState.SYNCING),
    ("dropbox", 'Dropbox 283.4.6250 - Indexing "report.pdf"....', SyncState.INDEXING),
    ("dropbox", "Dropbox 283.4.6250 - Pausing", SyncState.PAUSED),
    ("dropbox", "Dropbox 283.4.6250 - Syncing paused", SyncState.PAUSED),
    ("dropbox", "Dropbox 283.4.6250 - Starting... Syncing", SyncState.SYNCING),
    ("dropbox", 'Dropbox 283.4.6250 - Uploading "paused notes.txt"....', SyncState.SYNCING),
    ("onedrive", "OneDrive - Personal - Backed up and synced", SyncState.IDLE),
    ("onedrive", "OneDrive - Personal - Uploading file (14%)", SyncState.SYNCING),
    ("onedrive", "OneDrive - Personal - Paused", SyncState.PAUSED),
]

# Tooltips built from app source code. Not yet seen on a running app.
FROM_SOURCE = [
    ("megasync", "MEGA 5.1.0 - Up to date", SyncState.IDLE),
    ("megasync", "MEGA 5.1.0 - Syncing", SyncState.SYNCING),
    ("megasync", "MEGA 5.1.0 - Scanning", SyncState.INDEXING),
    ("megasync", "MEGA 5.1.0 - Waiting", SyncState.SYNCING),
    ("megasync", "MEGA 5.1.0 - Stalled", SyncState.ERROR),
    ("megasync", "MEGA 5.1.0 - No Internet connection", SyncState.DISCONNECTED),
    ("megasync", "MEGA 5.1.0 - You are not logged in", SyncState.DISCONNECTED),
    ("megasync", "MEGA 5.1.0 - Transfer quota exceeded", SyncState.ERROR),
    ("nextcloud", "Last sync was successful.", SyncState.IDLE),
    ("nextcloud", "Sync is running.", SyncState.SYNCING),
    ("nextcloud", "Preparing for sync.", SyncState.SYNCING),
    ("nextcloud", "Sync is paused.", SyncState.PAUSED),
    ("nextcloud", "Setup error.", SyncState.ERROR),
    ("nextcloud", "Please sign in", SyncState.DISCONNECTED),
    ("nextcloud", "Disconnected from cloud.example.com", SyncState.DISCONNECTED),
    ("syncthing", "Idling", SyncState.IDLE),
    ("syncthing", "Home PC: Synchronizing", SyncState.SYNCING),
    ("syncthing", "Scanning", SyncState.INDEXING),
    ("syncthing", "Device paused - At least one device is paused", SyncState.PAUSED),
    ("syncthing", "Not connected to Syncthing", SyncState.DISCONNECTED),
    ("syncthing", "Reconnecting to Syncthing", SyncState.DISCONNECTED),
]


def test_all_shipped_files_load_without_problems() -> None:
    assert PROBLEMS == []


@pytest.mark.parametrize(("source_id", "tooltip", "expected"), OBSERVED)
def test_observed_tooltips_classify_correctly(source_id: str, tooltip: str, expected: SyncState) -> None:
    assert PROFILES.classify(tooltip, source_id) == expected


@pytest.mark.parametrize(("source_id", "tooltip", "expected"), FROM_SOURCE)
def test_source_derived_tooltips_classify_correctly(
    source_id: str, tooltip: str, expected: SyncState
) -> None:
    assert PROFILES.classify(tooltip, source_id) == expected


def test_every_built_in_app_has_a_file() -> None:
    from speak_sync.config import default_source_rules

    shipped = {layer.id for sid in (r.id for r in default_source_rules()) for layer in PROFILES.layers_for(sid)}
    for rule in default_source_rules():
        assert rule.id in shipped


@pytest.mark.parametrize(
    ("tooltip", "expected_source"),
    [
        ("MEGA 5.1.0 - Up to date", "megasync"),
        ("Last sync was successful.", "nextcloud"),
        ("Sync is running.", "nextcloud"),
        ("Idling", "syncthing"),
        ("Home PC: Synchronizing", "syncthing"),
        ("Dropbox 283.4.6250 - Up to date", "dropbox"),
    ],
)
def test_tooltips_without_the_app_name_still_find_their_source(tooltip: str, expected_source: str) -> None:
    from speak_sync.config import default_source_rules
    from speak_sync.core.monitor import match_icons_to_rules
    from speak_sync.models import TrayIconItem

    icon = TrayIconItem(raw_tooltip=tooltip, cleaned_tooltip=tooltip)
    pairs, _ = match_icons_to_rules([icon], default_source_rules(), profiles=PROFILES)
    assert [rule.id for rule, _ in pairs] == [expected_source]


@pytest.mark.parametrize("tooltip", ["Omega 5.1 Tool", "Discord", "Steam", "Volume: 50%"])
def test_unrelated_tooltips_are_not_claimed_by_any_source(tooltip: str) -> None:
    from speak_sync.config import default_source_rules
    from speak_sync.core.monitor import match_icons_to_rules
    from speak_sync.models import TrayIconItem

    icon = TrayIconItem(raw_tooltip=tooltip, cleaned_tooltip=tooltip)
    pairs, unmatched = match_icons_to_rules([icon], default_source_rules(), profiles=PROFILES)
    assert pairs == []
    assert unmatched == [icon]


def test_only_phrases_seen_on_a_real_app_are_marked_verified() -> None:
    """A verified flag must mean the phrase was observed, so docs and source code can never claim it."""
    from speak_sync.core.profiles import builtin_strings_dir, load_profiles_dir

    profiles, _ = load_profiles_dir(builtin_strings_dir())
    wrong = [
        f"{profile.id}: {entry.text} ({entry.source})"
        for profile in profiles.values()
        for entries in profile.states.values()
        for entry in entries
        if entry.verified and entry.source not in {"observed", "adapter"}
    ]
    assert wrong == []
