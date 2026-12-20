# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for status string profiles: parsing, layered lookup and user override loading."""

from __future__ import annotations

import json
from pathlib import Path

from speak_sync.core.profiles import (
    ProfileSet,
    StringProfile,
    load_user_profiles,
    parse_profile,
)
from speak_sync.models import SyncState


def make_profile(profile_id: str, **states: list[str]) -> StringProfile:
    """Build a profile from plain state to string lists."""
    profile, problems = parse_profile({"id": profile_id, "states": states})
    assert problems == []
    return profile


def test_parse_accepts_plain_strings_and_objects() -> None:
    profile, problems = parse_profile(
        {
            "id": "demo",
            "states": {
                "idle": ["Up to date", {"text": "Backed up and synced", "source": "observed", "verified": True}],
            },
        }
    )
    assert problems == []
    texts = [entry.text for entry in profile.states[SyncState.IDLE]]
    assert texts == ["Up to date", "Backed up and synced"]
    assert profile.states[SyncState.IDLE][1].verified is True
    assert profile.states[SyncState.IDLE][1].source == "observed"


def test_parse_accepts_active_alias_and_drops_blank_entries() -> None:
    profile, problems = parse_profile({"id": "demo", "states": {"active": ["Uploading", "  "]}})
    assert problems == []
    assert [e.text for e in profile.states[SyncState.SYNCING]] == ["Uploading"]


def test_parse_reports_unknown_state_names() -> None:
    profile, problems = parse_profile({"id": "demo", "states": {"sleeping": ["zzz"], "idle": ["ok"]}})
    assert any("sleeping" in p for p in problems)
    assert [e.text for e in profile.states[SyncState.IDLE]] == ["ok"]


def test_parse_rejects_non_object_input() -> None:
    profile, problems = parse_profile(["not", "an", "object"])  # type: ignore[arg-type]
    assert profile.states == {}
    assert problems


def test_match_is_case_insensitive_and_respects_state_priority() -> None:
    profile = make_profile("demo", idle=["up to date"], error=["storage full"])
    assert profile.match("DEMO - Up To Date") == SyncState.IDLE
    assert profile.match("Up to date but storage full") == SyncState.ERROR
    assert profile.match("nothing relevant") is None


def test_user_layer_beats_builtin_and_generic() -> None:
    user = make_profile("dropbox", idle=["all good"])
    builtin = make_profile("dropbox", syncing=["all good"])
    generic = make_profile("generic", paused=["all good"])
    profiles = ProfileSet(builtin={"dropbox": builtin}, generic=generic, user={"dropbox": user})
    assert profiles.classify("Dropbox - All good", "dropbox") == SyncState.IDLE


def test_falls_back_to_generic_when_app_has_no_hit() -> None:
    builtin = make_profile("dropbox", idle=["up to date"])
    generic = make_profile("generic", syncing=["uploading"])
    profiles = ProfileSet(builtin={"dropbox": builtin}, generic=generic)
    assert profiles.classify("Dropbox - Uploading file", "dropbox") == SyncState.SYNCING
    assert profiles.classify("Dropbox - Mystery", "dropbox") == SyncState.UNKNOWN


def test_unknown_source_id_uses_generic_only() -> None:
    generic = make_profile("generic", syncing=["uploading"])
    profiles = ProfileSet(builtin={}, generic=generic)
    assert profiles.classify("Custom - Uploading", "my_custom_app") == SyncState.SYNCING


def test_replace_flag_ignores_lower_layers() -> None:
    user, problems = parse_profile({"id": "dropbox", "replace": True, "states": {"idle": ["calm"]}})
    assert problems == []
    builtin = make_profile("dropbox", syncing=["uploading"])
    generic = make_profile("generic", syncing=["uploading"])
    profiles = ProfileSet(builtin={"dropbox": builtin}, generic=generic, user={"dropbox": user})
    assert profiles.classify("Dropbox - Uploading", "dropbox") == SyncState.UNKNOWN
    assert profiles.classify("Dropbox - Calm", "dropbox") == SyncState.IDLE


def test_load_user_profiles_reads_valid_files_and_reports_bad_ones(tmp_path: Path) -> None:
    (tmp_path / "dropbox.json").write_text(
        json.dumps({"states": {"idle": ["my custom idle"]}}), encoding="utf-8"
    )
    (tmp_path / "broken.json").write_text("{ not json", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignore me", encoding="utf-8")

    profiles, problems = load_user_profiles(tmp_path)

    assert set(profiles) == {"dropbox"}
    assert profiles["dropbox"].match("Dropbox - My Custom Idle") == SyncState.IDLE
    assert any("broken.json" in p for p in problems)


def test_load_user_profiles_missing_directory_is_empty(tmp_path: Path) -> None:
    profiles, problems = load_user_profiles(tmp_path / "does_not_exist")
    assert profiles == {}
    assert problems == []


def test_keywords_are_parsed_and_merged_across_user_and_builtin_layers() -> None:
    builtin, problems = parse_profile({"id": "app", "keywords": ["alpha", " "], "states": {}})
    assert problems == [] and builtin.keywords == ["alpha"]
    user, _ = parse_profile({"id": "app", "keywords": ["beta"], "states": {}})
    generic, _ = parse_profile({"id": "generic", "keywords": ["ignored"], "states": {}})
    profiles = ProfileSet(builtin={"app": builtin}, generic=generic, user={"app": user})
    assert profiles.keywords_for("app") == ["beta", "alpha"]
    assert profiles.keywords_for("other") == []


def test_keywords_must_be_a_list() -> None:
    _, problems = parse_profile({"id": "app", "keywords": "alpha", "states": {}})
    assert any("keywords" in p for p in problems)


def test_explain_names_the_layer_and_phrase_that_decided() -> None:
    user = make_profile("dropbox", idle=["all good"])
    builtin = make_profile("dropbox", syncing=["uploading"])
    generic = make_profile("generic", paused=["paused"])
    profiles = ProfileSet(builtin={"dropbox": builtin}, generic=generic, user={"dropbox": user})

    assert profiles.explain("Dropbox - All good", "dropbox") == (SyncState.IDLE, "your file", "all good")
    assert profiles.explain("Dropbox - Uploading", "dropbox") == (SyncState.SYNCING, "built-in", "uploading")
    assert profiles.explain("Dropbox - Paused", "dropbox") == (SyncState.PAUSED, "generic", "paused")
    assert profiles.explain("Dropbox - Mystery", "dropbox") == (SyncState.UNKNOWN, "", "")


def test_phrases_only_match_at_the_start_of_a_word() -> None:
    """A phrase buried inside a longer word is not a match, so Downloading is not Loading."""
    from speak_sync.core.profiles import phrase_in_text

    assert phrase_in_text("loading...", "loading...")
    assert phrase_in_text("loading...", "app - loading... please wait")
    assert not phrase_in_text("loading...", "downloading...")
    assert phrase_in_text("sync", "synchronizing")
    assert phrase_in_text("loading...", "downloading... loading...")
