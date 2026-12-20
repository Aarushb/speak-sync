# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for adding and removing phrases in the user's status string files."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from speak_sync.core.profiles import load_user_profiles
from speak_sync.core.user_strings import (
    UserStringsError,
    add_phrase,
    list_user_phrases,
    remove_phrase,
)
from speak_sync.models import SyncState


def test_add_creates_the_file_and_the_loader_reads_it_back(tmp_path: Path) -> None:
    folder = tmp_path / "strings"
    assert add_phrase(folder, "dropbox", SyncState.IDLE, "all caught up") is True

    profiles, problems = load_user_profiles(folder)
    assert problems == []
    assert profiles["dropbox"].match("Dropbox - All caught up") == SyncState.IDLE


def test_syncing_is_written_as_active_in_the_file(tmp_path: Path) -> None:
    add_phrase(tmp_path, "dropbox", SyncState.SYNCING, "working on it")
    data = json.loads((tmp_path / "dropbox.json").read_text(encoding="utf-8"))
    assert data["states"]["active"] == ["working on it"]


def test_adding_a_duplicate_does_nothing_and_ignores_case(tmp_path: Path) -> None:
    add_phrase(tmp_path, "dropbox", SyncState.IDLE, "All caught up")
    assert add_phrase(tmp_path, "dropbox", SyncState.IDLE, "all CAUGHT up") is False
    assert list_user_phrases(tmp_path, "dropbox") == {SyncState.IDLE: ["All caught up"]}


def test_other_keys_and_object_entries_in_an_existing_file_are_kept(tmp_path: Path) -> None:
    (tmp_path / "dropbox.json").write_text(
        json.dumps(
            {
                "keywords": ["my dropbox"],
                "replace": True,
                "states": {"idle": [{"text": "calm", "source": "user", "verified": True}]},
            }
        ),
        encoding="utf-8",
    )
    add_phrase(tmp_path, "dropbox", SyncState.IDLE, "settled")

    data = json.loads((tmp_path / "dropbox.json").read_text(encoding="utf-8"))
    assert data["keywords"] == ["my dropbox"] and data["replace"] is True
    assert data["states"]["idle"][0] == {"text": "calm", "source": "user", "verified": True}
    assert data["states"]["idle"][1] == "settled"
    assert list_user_phrases(tmp_path, "dropbox")[SyncState.IDLE] == ["calm", "settled"]


def test_remove_deletes_only_the_chosen_phrase(tmp_path: Path) -> None:
    add_phrase(tmp_path, "dropbox", SyncState.IDLE, "one")
    add_phrase(tmp_path, "dropbox", SyncState.IDLE, "two")
    assert remove_phrase(tmp_path, "dropbox", SyncState.IDLE, "ONE") is True
    assert remove_phrase(tmp_path, "dropbox", SyncState.IDLE, "missing") is False
    assert list_user_phrases(tmp_path, "dropbox") == {SyncState.IDLE: ["two"]}


def test_a_broken_existing_file_is_never_overwritten(tmp_path: Path) -> None:
    broken = tmp_path / "dropbox.json"
    broken.write_text("{ not json", encoding="utf-8")
    with pytest.raises(UserStringsError):
        add_phrase(tmp_path, "dropbox", SyncState.IDLE, "x phrase")
    assert broken.read_text(encoding="utf-8") == "{ not json"


def test_blank_phrases_and_unsafe_source_ids_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(UserStringsError):
        add_phrase(tmp_path, "dropbox", SyncState.IDLE, "   ")
    with pytest.raises(UserStringsError):
        add_phrase(tmp_path, "../evil", SyncState.IDLE, "phrase")
    assert list(tmp_path.iterdir()) == []


def test_listing_a_missing_file_is_empty(tmp_path: Path) -> None:
    assert list_user_phrases(tmp_path, "nothing") == {}
