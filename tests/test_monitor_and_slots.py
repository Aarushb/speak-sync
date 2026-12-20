# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for TrayMonitorService, slot assignment, and transition debouncing."""

from __future__ import annotations

from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.models import (
    ChangeType,
    SourceRule,
    SyncState,
    TrayIconItem,
    TrayLocation,
)


def _make_icon(text: str, location: TrayLocation = TrayLocation.VISIBLE) -> TrayIconItem:
    return TrayIconItem(raw_tooltip=text, cleaned_tooltip=text, location=location)


def test_monitor_slot_assignment_and_queries() -> None:
    backend = StaticTrayBackend(
        [
            _make_icon("Dropbox 274.4.4841 - Up to date", TrayLocation.VISIBLE),
            _make_icon("Google Drive - Everything is up to date", TrayLocation.OVERFLOW),
            _make_icon("Discord", TrayLocation.OVERFLOW),
            _make_icon("SpeakSync - 2 sources up to date", TrayLocation.VISIBLE),
        ]
    )
    cfg = AppConfig()
    monitor = TrayMonitorService(backend, cfg)

    events = monitor.poll()
    assert len(events) == 2
    assert all(e.change_type == ChangeType.APPEARED for e in events)

    slots = monitor.get_active_slots()
    assert len(slots) == 2
    assert slots[0].slot == 1
    assert slots[0].source_id == "dropbox"
    assert slots[0].location == TrayLocation.VISIBLE
    assert slots[1].slot == 2
    assert slots[1].source_id == "google_drive"
    assert slots[1].location == TrayLocation.OVERFLOW

    assert monitor.format_slot_announcement(1) == "Dropbox: Up to date"
    assert monitor.format_slot_announcement(2) == "Google Drive: Everything is up to date"
    assert monitor.format_slot_announcement(3) == "OneDrive: Not running"
    assert monitor.format_slot_announcement(99) == "Slot 99: No source assigned"

    summary = monitor.format_summary_announcement()
    assert "2 active sources." in summary
    assert "Dropbox: Up to date." in summary
    assert "Google Drive: Everything is up to date." in summary
    assert "Slot" not in summary

    unmonitored = monitor.get_unmonitored_icons()
    assert len(unmonitored) == 1
    assert unmonitored[0].cleaned_tooltip == "Discord"


def test_monitor_transition_debouncing_and_active_transfer() -> None:
    backend = StaticTrayBackend(
        [_make_icon("Dropbox 274.4.4841 - Up to date", TrayLocation.VISIBLE)]
    )
    cfg = AppConfig()
    monitor = TrayMonitorService(backend, cfg)

    initial_events = monitor.poll()
    assert len(initial_events) == 1
    assert monitor.should_speak_event(initial_events[0], is_initial_poll=True) is False
    assert monitor.has_active_transfer() is False

    # Transition to SYNCING
    backend.set_items(
        [_make_icon("Dropbox 274.4.4841 - Uploading 5 files (2.1 MB/sec)", TrayLocation.VISIBLE)]
    )
    sync_start_events = monitor.poll()
    assert len(sync_start_events) == 1
    assert sync_start_events[0].change_type == ChangeType.STATE_CHANGED
    assert sync_start_events[0].new_state == SyncState.SYNCING
    assert monitor.should_speak_event(sync_start_events[0]) is True
    assert monitor.has_active_transfer() is True
    assert "Syncing: Dropbox" in monitor.format_tray_tooltip_summary()

    # Intermediate progress tick (5 files -> 3 files) stays in SYNCING
    backend.set_items(
        [_make_icon("Dropbox 274.4.4841 - Uploading 3 files (2.4 MB/sec)", TrayLocation.VISIBLE)]
    )
    tick_events = monitor.poll()
    assert len(tick_events) == 1
    assert tick_events[0].change_type == ChangeType.DETAIL_UPDATED
    assert monitor.should_speak_event(tick_events[0]) is False
    # Yet on-demand slot query reflects the latest file count!
    assert "Uploading 3 files" in monitor.format_slot_announcement(1)

    # Transition back to IDLE
    backend.set_items([_make_icon("Dropbox 274.4.4841 - Up to date", TrayLocation.VISIBLE)])
    finish_events = monitor.poll()
    assert len(finish_events) == 1
    assert finish_events[0].change_type == ChangeType.STATE_CHANGED
    assert finish_events[0].new_state == SyncState.IDLE
    assert monitor.should_speak_event(finish_events[0]) is True
    assert monitor.has_active_transfer() is False


def _three_sources(**overrides: bool) -> AppConfig:
    """Return a config with Dropbox, OneDrive and Resilio Sync in that order."""
    return AppConfig(
        sources=[
            SourceRule(id="dropbox", display_name="Dropbox", keywords=["dropbox"], **overrides),
            SourceRule(id="onedrive", display_name="OneDrive", keywords=["onedrive"]),
            SourceRule(id="resilio_sync", display_name="Resilio Sync", keywords=["resilio"]),
        ]
    )


def test_slot_is_the_row_position_even_when_earlier_apps_are_not_running() -> None:
    """Hotkey 2 must keep reaching OneDrive when Dropbox is closed, so muscle memory holds."""
    backend = StaticTrayBackend([_make_icon("OneDrive - Personal - Up to date")])
    monitor = TrayMonitorService(backend, _three_sources())
    monitor.poll()

    assert [(s.slot, s.source_id) for s in monitor.get_active_slots()] == [(2, "onedrive")]
    assert monitor.format_slot_announcement(2) == "OneDrive: Personal - Up to date"
    assert monitor.format_slot_announcement(1) == "Dropbox: Not running"
    assert monitor.format_slot_announcement(3) == "Resilio Sync: Not running"


def test_slot_announcement_says_when_the_source_is_disabled_or_missing() -> None:
    backend = StaticTrayBackend([_make_icon("Dropbox - Up to date")])
    monitor = TrayMonitorService(backend, _three_sources(enabled=False))
    monitor.poll()

    assert monitor.get_active_slots() == []
    assert monitor.format_slot_announcement(1) == "Dropbox: Disabled"
    assert monitor.format_slot_announcement(4) == "Slot 4: No source assigned"


def test_moving_a_source_changes_its_slot() -> None:
    cfg = _three_sources()
    cfg.move_source("onedrive", -1)
    monitor = TrayMonitorService(StaticTrayBackend([_make_icon("OneDrive - Up to date")]), cfg)
    monitor.poll()

    assert [(s.slot, s.source_id) for s in monitor.get_active_slots()] == [(1, "onedrive")]


def test_monitor_uses_user_string_override(tmp_path) -> None:
    """A user file in the strings folder changes how a built-in app's tooltip is classified."""
    import json

    from speak_sync.core.profiles import load_default_profiles

    (tmp_path / "dropbox.json").write_text(
        json.dumps({"states": {"idle": ["all caught up"]}}), encoding="utf-8"
    )
    profiles, problems = load_default_profiles(tmp_path)
    assert problems == []

    backend = StaticTrayBackend([TrayIconItem("Dropbox 1.0 - All caught up", "Dropbox 1.0 - All caught up")])
    monitor = TrayMonitorService(backend, AppConfig(), profiles)
    monitor.poll()

    slot = monitor.get_slot_status(1)
    assert slot is not None
    assert slot.state == SyncState.IDLE


def test_monitor_without_profiles_uses_shipped_strings() -> None:
    """The nextcloud idle phrase is only known through the shipped per app file."""
    backend = StaticTrayBackend(
        [TrayIconItem("Nextcloud - Last sync was successful.", "Nextcloud - Last sync was successful.")]
    )
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()

    active = monitor.get_active_slots()
    assert [s.source_id for s in active] == ["nextcloud"]
    assert active[0].state == SyncState.IDLE


def test_reload_profiles_picks_up_a_newly_written_user_file(tmp_path) -> None:
    import json

    text = "Dropbox 1.0 - Chilling out"
    backend = StaticTrayBackend([TrayIconItem(text, text)])
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()
    assert monitor.get_slot_status(1).state == SyncState.UNKNOWN  # type: ignore[union-attr]

    (tmp_path / "dropbox.json").write_text(json.dumps({"states": {"idle": ["chilling out"]}}), encoding="utf-8")
    assert monitor.reload_profiles(tmp_path) == []
    monitor.poll()
    assert monitor.get_slot_status(1).state == SyncState.IDLE  # type: ignore[union-attr]


def test_on_demand_query_keeps_events_for_next_poll() -> None:
    backend = StaticTrayBackend([_make_icon("Dropbox - Syncing"), _make_icon("OneDrive - Up to date")])
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()

    # Dropbox finishes just before the user queries the OneDrive slot (row 3 in the default list)
    backend.set_items([_make_icon("Dropbox - Up to date"), _make_icon("OneDrive - Up to date")])
    assert monitor.format_slot_announcement(3, refresh=True) == "OneDrive: Up to date"

    events = monitor.poll()
    assert [(e.source_id, e.new_state) for e in events] == [("dropbox", SyncState.IDLE)]
    assert monitor.poll() == []


def test_sources_past_the_ninth_row_get_a_slot_but_no_hotkey_hint() -> None:
    """Rows past nine have a slot number for speech, but only 1 to 9 can be bound to keys."""
    sources = [SourceRule(id=f"s{i}", display_name=f"App {i}", keywords=[f"app{i:02d}"]) for i in range(1, 12)]
    backend = StaticTrayBackend([_make_icon("app11 - Up to date")])
    monitor = TrayMonitorService(backend, AppConfig(sources=sources))
    monitor.poll()

    assert [(s.slot, s.source_id) for s in monitor.get_active_slots()] == [(11, "s11")]
    assert monitor.format_slot_announcement(11) == "App 11: app11 - Up to date"


def test_tooltip_never_calls_unavailable_or_paused_sources_up_to_date() -> None:
    backend = StaticTrayBackend(
        [_make_icon("Dropbox - Up to date"), _make_icon("Google Drive")]
    )
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()
    assert monitor.format_tray_tooltip_summary() == "SpeakSync - Up to date: Dropbox; Status unavailable: Google Drive"

    backend.set_items([_make_icon("Dropbox - Syncing paused"), _make_icon("Google Drive")])
    monitor.poll()
    assert monitor.format_tray_tooltip_summary() == "SpeakSync - Paused: Dropbox; Status unavailable: Google Drive"

    backend.set_items([_make_icon("Dropbox - Up to date"), _make_icon("OneDrive - Up to date")])
    monitor.poll()
    assert monitor.format_tray_tooltip_summary() == "SpeakSync - 2 sources up to date"


def test_a_source_that_becomes_unreadable_is_not_announced() -> None:
    backend = StaticTrayBackend([_make_icon("Dropbox - Up to date")])
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()

    backend.set_items([_make_icon("Dropbox")])
    events = monitor.poll()
    assert [(e.change_type, e.new_state) for e in events] == [(ChangeType.STATE_CHANGED, SyncState.UNKNOWN)]
    assert monitor.should_speak_event(events[0]) is False
    # The hotkey still tells the user on request
    assert monitor.format_slot_announcement(1) == "Dropbox: Status unavailable"

    backend.set_items([_make_icon("Dropbox - Up to date")])
    back = monitor.poll()
    assert monitor.should_speak_event(back[0]) is True
