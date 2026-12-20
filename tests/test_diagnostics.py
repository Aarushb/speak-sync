# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for the effective strings export and the diagnostics report text."""

from __future__ import annotations

import json
from pathlib import Path

from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.core.diagnostics import build_diagnostics_report, effective_strings_text
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.core.profiles import load_default_profiles
from speak_sync.models import TrayIconItem, TrayLocation


def test_effective_strings_merge_layers_in_priority_order(tmp_path: Path) -> None:
    (tmp_path / "dropbox.json").write_text(
        json.dumps({"keywords": ["my dropbox"], "states": {"idle": ["all caught up"]}}),
        encoding="utf-8",
    )
    profiles, _ = load_default_profiles(tmp_path)

    data = json.loads(effective_strings_text(profiles, "dropbox"))

    assert data["id"] == "dropbox"
    assert data["layers"] == ["your file", "built-in", "generic"]
    assert "my dropbox" in data["keywords"]
    idle = data["states"]["idle"]
    assert idle[0] == {"text": "all caught up", "layer": "your file", "source": "", "verified": False}
    assert any(e["text"] == "Up to date" and e["layer"] == "built-in" and e["verified"] for e in idle)
    assert any(e["layer"] == "generic" for e in idle)


def test_effective_strings_for_unknown_source_is_generic_only() -> None:
    profiles, _ = load_default_profiles()
    data = json.loads(effective_strings_text(profiles, "my_custom_app"))
    assert data["layers"] == ["generic"]


def _monitor() -> TrayMonitorService:
    backend = StaticTrayBackend(
        [
            TrayIconItem(
                raw_tooltip=" Dropbox 283.4.6250\nUploading \"paused.txt\".... You have 11 unread notifications",
                cleaned_tooltip="Dropbox 283.4.6250 - Uploading \"paused.txt\".... You have 11 unread notifications",
                location=TrayLocation.VISIBLE,
            ),
            TrayIconItem(
                raw_tooltip="WhatsApp",
                cleaned_tooltip="WhatsApp",
                location=TrayLocation.OVERFLOW,
            ),
        ]
    )
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()
    return monitor


def test_diagnostics_report_shows_raw_text_state_and_deciding_phrase() -> None:
    report = build_diagnostics_report(_monitor(), version="9.9.9", platform_name="Test Backend", problems=[])

    assert "SpeakSync 9.9.9" in report
    assert "Test Backend" in report
    assert "Monitored sources" in report
    assert "Dropbox" in report
    assert "\\n" in report  # raw text is shown with its line breaks made visible
    assert "state: syncing" in report
    assert 'decided by: built-in, phrase "Uploading"' in report
    assert "Other tray icons" in report and "WhatsApp" in report


def test_diagnostics_report_warns_before_sharing_and_lists_string_file_problems() -> None:
    report = build_diagnostics_report(
        _monitor(), version="9.9.9", platform_name="Test", problems=["broken.json: could not be read."]
    )
    assert "account names" in report.lower()
    assert "broken.json: could not be read." in report


def test_diagnostics_report_with_nothing_running_still_reads_cleanly() -> None:
    monitor = TrayMonitorService(StaticTrayBackend([]), AppConfig())
    monitor.poll()
    report = build_diagnostics_report(monitor, version="1.0", platform_name="Test", problems=[])
    assert "No monitored sources" in report
    assert "No other tray icons" in report


def test_report_says_the_status_is_unavailable_when_nothing_matched() -> None:
    backend = StaticTrayBackend([TrayIconItem("Google Drive", "Google Drive")])
    monitor = TrayMonitorService(backend, AppConfig())
    monitor.poll()
    report = build_diagnostics_report(monitor, version="1.0", platform_name="test", problems=[])
    assert "state: status unavailable" in report
    assert "decided by: nothing matched, so the status is unavailable" in report
