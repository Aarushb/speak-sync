# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Integration tests for SpeakSyncController and CLI entrypoint."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
import pytest
import wx

from speak_sync.__main__ import build_arg_parser, main, run_cli_one_shot
from speak_sync.app import SpeakSyncController
from speak_sync.backends.base import StaticTrayBackend
from speak_sync.config import AppConfig
from speak_sync.models import TrayIconItem, TrayLocation
from speak_sync.services.audio import AudioCueService
from speak_sync.services.speech import SpeechService
from speak_sync.services.updater import UpdateInfo


class _RecorderBackend:
    name = "RecorderPrism"

    def __init__(self) -> None:
        self.outputs: list[str] = []

    def output(self, text: str, interrupt: bool = True) -> None:
        self.outputs.append(text)

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.outputs.append(text)


def test_controller_end_to_end_transitions(wx_app: wx.App, tmp_path: Path) -> None:
    backend = StaticTrayBackend(
        [
            TrayIconItem(
                raw_tooltip="Dropbox 274.4.4841 - Up to date",
                cleaned_tooltip="Dropbox 274.4.4841 - Up to date",
                location=TrayLocation.VISIBLE,
            ),
            TrayIconItem(
                raw_tooltip="Google Drive - Everything is up to date",
                cleaned_tooltip="Google Drive - Everything is up to date",
                location=TrayLocation.OVERFLOW,
            ),
        ]
    )
    cfg = AppConfig()
    recorder = _RecorderBackend()
    speech = SpeechService(enabled=True, backend=recorder)
    played_cues: list[str] = []
    audio = AudioCueService(cfg, player_fn=lambda p: (played_cues.append(p.name), True)[1])

    ctrl = SpeakSyncController(
        config=cfg,
        config_path=tmp_path / "config.json",
        backend=backend,
        speech_service=speech,
        audio_service=audio,
        create_tray_ui=False,
        register_hotkeys=False,
    )
    try:
        # Initial poll should speak startup greeting when enabled
        assert recorder.outputs == [
            "SpeakSync is monitoring your cloud sync tray icons."
        ]
        assert played_cues == []

        # Query Slot 1 and Slot 2 via hotkey callback
        ctrl.on_slot_hotkey_triggered(1, is_double_press=False)
        assert recorder.outputs[-1] == "Dropbox: Up to date"

        ctrl.on_slot_hotkey_triggered(2, is_double_press=False)
        assert recorder.outputs[-1] == "Google Drive: Everything is up to date"

        # Transition Google Drive (in hidden tray) to Syncing
        backend.set_items(
            [
                TrayIconItem(
                    raw_tooltip="Dropbox 274.4.4841 - Up to date",
                    cleaned_tooltip="Dropbox 274.4.4841 - Up to date",
                    location=TrayLocation.VISIBLE,
                ),
                TrayIconItem(
                    raw_tooltip="Google Drive - Syncing 3 of 8",
                    cleaned_tooltip="Google Drive - Syncing 3 of 8",
                    location=TrayLocation.OVERFLOW,
                ),
            ]
        )
        ctrl.poll_once(is_initial=False)
        assert recorder.outputs[-1] == "Google Drive: Syncing 3 of 8"
        assert played_cues == ["start.ogg"]

        # Transition Google Drive back to Up to date
        backend.set_items(
            [
                TrayIconItem(
                    raw_tooltip="Dropbox 274.4.4841 - Up to date",
                    cleaned_tooltip="Dropbox 274.4.4841 - Up to date",
                    location=TrayLocation.VISIBLE,
                ),
                TrayIconItem(
                    raw_tooltip="Google Drive - Everything is up to date",
                    cleaned_tooltip="Google Drive - Everything is up to date",
                    location=TrayLocation.OVERFLOW,
                ),
            ]
        )
        ctrl.poll_once(is_initial=False)
        assert recorder.outputs[-1] == "Google Drive: Everything is up to date"
        assert played_cues == ["start.ogg", "finish.ogg"]
    finally:
        ctrl.shutdown()


def test_cli_one_shot_commands(capsys: pytest.CaptureFixture[str]) -> None:
    backend = StaticTrayBackend(
        [
            TrayIconItem(
                raw_tooltip="Dropbox 274.4.4841 - Up to date",
                cleaned_tooltip="Dropbox 274.4.4841 - Up to date",
                location=TrayLocation.VISIBLE,
            ),
            TrayIconItem(
                raw_tooltip="Google Drive - Everything is up to date",
                cleaned_tooltip="Google Drive - Everything is up to date",
                location=TrayLocation.OVERFLOW,
            ),
        ]
    )
    parser = build_arg_parser()

    args_list = parser.parse_args(["--list-tray", "--no-speak"])
    assert run_cli_one_shot(args_list, backend=backend) == 0
    out_list = capsys.readouterr().out
    assert "[Visible Tray] Dropbox 274.4.4841 - Up to date" in out_list
    assert "[Hidden Tray] Google Drive - Everything is up to date" in out_list

    args_slot = parser.parse_args(["--slot", "2", "--no-speak"])
    assert run_cli_one_shot(args_slot, backend=backend) == 0
    out_slot = capsys.readouterr().out
    assert "Google Drive: Everything is up to date" in out_slot

    args_status = parser.parse_args(["--status", "--no-speak"])
    assert run_cli_one_shot(args_status, backend=backend) == 0
    out_status = capsys.readouterr().out
    assert "2 active sources." in out_status


def test_shutdown_exits_main_loop_while_dialog_is_open(wx_app: wx.App, tmp_path: Path) -> None:
    host = wx.Frame(None)
    ctrl = SpeakSyncController(
        config=AppConfig(),
        config_path=tmp_path / "config.json",
        backend=StaticTrayBackend(),
        speech_service=SpeechService(enabled=True, backend=_RecorderBackend()),
        create_tray_ui=False,
        register_hotkeys=False,
    )
    timed_out: list[bool] = []
    guard = wx.CallLater(15000, lambda: (timed_out.append(True), wx_app.ExitMainLoop()))
    wx.CallAfter(ctrl.open_shortcuts_dialog)
    wx.CallLater(500, ctrl.shutdown)
    try:
        wx_app.MainLoop()
    finally:
        guard.Stop()
        host.Destroy()
    assert timed_out == []


def test_background_update_check_repeats_and_announces_once(
    wx_app: wx.App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = UpdateInfo("v9.9.9", "9.9.9", "SpeakSync v9.9.9", "", "", "", "", 0, True, True)
    monkeypatch.setattr("speak_sync.app.check_for_updates", lambda **_kw: info)
    ctrl = SpeakSyncController(
        config=AppConfig(),
        config_path=tmp_path / "config.json",
        backend=StaticTrayBackend(),
        speech_service=SpeechService(enabled=True, backend=_RecorderBackend()),
        create_tray_ui=False,
        register_hotkeys=False,
    )
    queued: list[str] = []
    monkeypatch.setattr("speak_sync.app.wx.CallAfter", lambda fn, *_a: queued.append(fn.__name__))
    try:
        worker = threading.Thread(target=ctrl._background_update_check_worker)
        worker.start()
        worker.join()
        assert queued == ["_on_update_detected", "_schedule_next_update_check"]

        queued.clear()
        ctrl.latest_update_info = info
        ctrl._background_update_check_worker()
        assert queued == ["_schedule_next_update_check"]
    finally:
        ctrl.shutdown()


@pytest.mark.skipif(sys.platform != "win32", reason="The instance check is Windows-only")
def test_second_instance_exits_with_message(wx_app: wx.App, monkeypatch: pytest.MonkeyPatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(wx, "App", lambda *_a: wx_app)
    monkeypatch.setattr(wx, "MessageBox", lambda text, *_a: messages.append(text))
    first = wx.SingleInstanceChecker("SpeakSync")

    assert main([]) == 0
    del first
    assert messages == ["SpeakSync is already running in the system tray."]


def test_update_check_reschedules_itself_on_the_main_thread(
    wx_app: wx.App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """wx timers only work on the main thread, so the worker must hand rescheduling back to it."""
    import threading
    import time

    ctrl = SpeakSyncController(
        config=AppConfig(),
        config_path=tmp_path / "config.json",
        backend=StaticTrayBackend([]),
        speech_service=SpeechService(enabled=False, backend=_RecorderBackend()),
        audio_service=AudioCueService(AppConfig(), player_fn=lambda p: True),
        create_tray_ui=False,
        register_hotkeys=False,
    )
    scheduled: list[int] = []
    monkeypatch.setattr("speak_sync.app.check_for_updates", lambda current_version: None)
    monkeypatch.setattr(wx, "CallLater", lambda ms, fn: scheduled.append(threading.get_ident()))
    try:
        worker = threading.Thread(target=ctrl._background_update_check_worker)
        worker.start()
        worker.join()
        for _ in range(30):
            wx.SafeYield()
            time.sleep(0.01)
    finally:
        ctrl.shutdown()

    assert scheduled == [threading.get_ident()]


def test_close_and_session_end_requests_shut_the_app_down_once(wx_app: wx.App) -> None:
    """The installer closes a running copy with these requests, so each must call shutdown, but only once."""
    from speak_sync.__main__ import bind_close_requests

    calls: list[int] = []
    frame = wx.Frame(None)
    try:
        bind_close_requests(wx_app, frame, lambda: calls.append(1))
        frame.GetEventHandler().ProcessEvent(wx.CloseEvent(wx.wxEVT_CLOSE_WINDOW, frame.GetId()))
        end = wx.CloseEvent(wx.wxEVT_END_SESSION, frame.GetId())
        frame.GetEventHandler().ProcessEvent(end)
    finally:
        frame.Destroy()

    assert len(calls) == 2


def test_shutdown_can_be_called_twice(wx_app: wx.App, tmp_path: Path) -> None:
    ctrl = SpeakSyncController(
        config=AppConfig(),
        config_path=tmp_path / "config.json",
        backend=StaticTrayBackend([]),
        speech_service=SpeechService(enabled=False, backend=_RecorderBackend()),
        create_tray_ui=False,
        register_hotkeys=False,
    )
    ctrl.shutdown()
    ctrl.shutdown()
