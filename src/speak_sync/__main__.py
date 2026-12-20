# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""CLI and GUI entrypoint for SpeakSync (`python -m speak_sync`)."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from speak_sync import __version__
from speak_sync.buildinfo import COMMIT
from speak_sync.backends import TrayBackend, create_tray_backend
from speak_sync.config import AppConfig, get_strings_dir
from speak_sync.core.profiles import load_default_profiles
from speak_sync.core.monitor import TrayMonitorService
from speak_sync.services.speech import SpeechService


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="speak-sync",
        description=(
            "Accessible multi-source system tray and hidden overflow sync monitor "
            "with Prism screen reader speech, 3-stage sync audio cues, and global slot hotkeys."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"speak-sync {__version__}",
    )
    parser.add_argument(
        "-s",
        "--status",
        action="store_true",
        help="Query all active monitored sources once, speak and print their status, and exit.",
    )
    parser.add_argument(
        "--slot",
        type=int,
        choices=range(1, 10),
        metavar="1-9",
        help="Query a specific monitored slot (1-9) once, speak and print its status, and exit.",
    )
    parser.add_argument(
        "--list-tray",
        action="store_true",
        help="List all discovered visible and hidden overflow system tray icons and exit.",
    )
    parser.add_argument(
        "--manage",
        action="store_true",
        help="Open the Manage Sources & Settings dialog immediately on startup.",
    )
    parser.add_argument(
        "--no-speak",
        action="store_true",
        help="Suppress Prism screen reader output when running one-shot CLI queries.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to a custom config.json file.",
    )
    return parser


def run_cli_one_shot(
    args: argparse.Namespace,
    *,
    backend: TrayBackend | None = None,
    speech: SpeechService | None = None,
) -> int:
    """Execute one-shot CLI inspection commands (--status, --slot, --list-tray)."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:
        pass

    config = AppConfig.load(args.config)
    active_backend = backend or create_tray_backend()
    profiles, string_problems = load_default_profiles(get_strings_dir(args.config))
    for problem in string_problems:
        print(f"Status strings: {problem}", file=sys.stderr)
    monitor = TrayMonitorService(active_backend, config, profiles)

    try:
        monitor.poll()
        if args.list_tray:
            icons = monitor.get_all_discovered_icons()
            print(f"Backend: {active_backend.platform_name}")
            if not icons:
                problem = getattr(active_backend, "scan_problem", "")
                print(problem or "No system tray icons discovered.")
                return 0
            for idx, item in enumerate(icons, 1):
                print(f"{idx}. [{item.location.display_label}] {item.cleaned_tooltip}")
            return 0

        if args.slot is not None:
            text = monitor.format_slot_announcement(args.slot, refresh=False)
            print(text)
            if not args.no_speak:
                svc = speech or SpeechService(enabled=True)
                svc.output(text, interrupt=True, force=True)
            return 0

        if args.status:
            summary = monitor.format_summary_announcement(refresh=False)
            print(summary)
            if not args.no_speak:
                svc = speech or SpeechService(enabled=True)
                svc.output(summary, interrupt=True, force=True)
            return 0
    finally:
        if backend is None:
            active_backend.close()

    return 0


def bind_close_requests(app, host_frame, shutdown) -> None:
    """Make the app exit when Windows asks it to close.

    The installer uses the Windows Restart Manager to close a running copy before an update. It sends
    close and session end requests to the app's windows, and the hidden host frame ignored them, so
    Setup waited half a minute and then showed an error dialog.
    """
    import wx

    def on_request(event) -> None:
        shutdown()

    host_frame.Bind(wx.EVT_CLOSE, on_request)
    host_frame.Bind(wx.EVT_END_SESSION, on_request)
    app.Bind(wx.EVT_END_SESSION, on_request)


def create_host_frame():
    """Create the hidden top-level frame that keeps the wx main loop running with no visible windows.

    wx ends MainLoop as soon as the app has no top-level window. On Windows the hotkey service happens
    to own one, but on macOS and Linux nothing does, so the process used to quit right after creating
    the tray icon. The frame is never shown.
    """
    import wx

    return wx.Frame(None, -1, "SpeakSyncHost")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.list_tray or args.status or args.slot is not None:
        return run_cli_one_shot(args)

    if sys.platform == "win32":
        from speak_sync.backends.windows import ensure_default_desktop

        ensure_default_desktop()

    from speak_sync.macos_support import setup_macos_file_logging

    log_path = setup_macos_file_logging()

    import wx
    from speak_sync.app import SpeakSyncController

    app = wx.App(False)
    app.SetAppName("SpeakSync")

    if sys.platform == "win32":
        # A second copy would speak and play every cue twice
        instance_checker = wx.SingleInstanceChecker("SpeakSync")
        if instance_checker.IsAnotherRunning():
            wx.MessageBox(
                "SpeakSync is already running in the system tray.",
                "SpeakSync",
                wx.OK | wx.ICON_INFORMATION,
            )
            return 0

    host_frame = create_host_frame()
    if log_path is not None:
        logging.getLogger(__name__).info("SpeakSync %s (build %s) started, log at %s", __version__, COMMIT, log_path)

    try:
        controller = SpeakSyncController(config_path=args.config)
        bind_close_requests(app, host_frame, controller.shutdown)
        if args.manage:
            wx.CallAfter(controller.open_manage_dialog)
        app.MainLoop()
        host_frame.Destroy()
    except Exception as exc:
        import traceback

        tb = traceback.format_exc()
        crash_log = Path.home() / ".speak_sync_crash.log"
        try:
            crash_log.write_text(tb, encoding="utf-8")
        except Exception:
            pass
        try:
            wx.MessageBox(
                f"SpeakSync encountered an error on startup:\n\n{tb}",
                "SpeakSync Error",
                wx.ICON_ERROR,
            )
        except Exception:
            pass
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
