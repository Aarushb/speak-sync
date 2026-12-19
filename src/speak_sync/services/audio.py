# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Three-stage sync earcon audio cue service (start.flac -> loopty.flac -> finish.flac)."""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path

from speak_sync.config import AppConfig

logger = logging.getLogger(__name__)

_SOUNDOBJ_MODULE: Any = None
_SOUNDOBJ_INITIALIZED: bool = False


def _has_output_device() -> bool:
    """Return False if Windows has no audio output device, which crashes soundobj on import."""
    if sys.platform != "win32":
        return True
    return ctypes.WinDLL("winmm").waveOutGetNumDevs() > 0


def _get_soundobj() -> Any:
    global _SOUNDOBJ_MODULE, _SOUNDOBJ_INITIALIZED
    if _SOUNDOBJ_INITIALIZED:
        return _SOUNDOBJ_MODULE
    if not _has_output_device():
        # Not cached, so cues start working once a device is connected
        logger.debug("No audio output device is available; skipping sound cue.")
        return None
    _SOUNDOBJ_INITIALIZED = True
    try:
        import soundobj

        _SOUNDOBJ_MODULE = soundobj
    except Exception as exc:
        logger.debug("soundobj is not available or failed to initialize: %s", exc)
        _SOUNDOBJ_MODULE = None
    return _SOUNDOBJ_MODULE


def get_assets_dir() -> Path:
    """Locate the bundled assets directory containing start.flac, loopty.flac, and finish.flac."""
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            meipass_assets = Path(getattr(sys, "_MEIPASS")) / "assets"
            if meipass_assets.is_dir():
                return meipass_assets
        exe_assets = Path(sys.executable).resolve().parent / "assets"
        if exe_assets.is_dir():
            return exe_assets
        internal_assets = Path(sys.executable).resolve().parent / "_internal" / "assets"
        if internal_assets.is_dir():
            return internal_assets

    # Package source tree: src/speak_sync/services/audio.py -> repo_root/assets
    repo_root = Path(__file__).resolve().parents[3]
    assets_dir = repo_root / "assets"
    if assets_dir.exists():
        return assets_dir
    return repo_root


def resolve_cue_file(custom_path: str, default_filename: str) -> Path | None:
    """Resolve a user-configured sound file or fall back to bundled assets (.ogg, .flac, .wav)."""
    if custom_path and custom_path.strip():
        candidate = Path(custom_path.strip()).expanduser()
        if candidate.is_file():
            return candidate

    assets_dir = get_assets_dir()
    exact = assets_dir / default_filename
    if exact.is_file():
        return exact

    stem = Path(default_filename).stem
    for ext in (".ogg", ".flac", ".wav"):
        candidate = assets_dir / f"{stem}{ext}"
        if candidate.is_file():
            return candidate

    fallback_root = Path(__file__).resolve().parents[3]
    exact_fallback = fallback_root / default_filename
    if exact_fallback.is_file():
        return exact_fallback

    for ext in (".ogg", ".flac", ".wav"):
        candidate = fallback_root / f"{stem}{ext}"
        if candidate.is_file():
            return candidate

    return None


class AudioCueService:
    """Manages the three-stage sync audio state machine (start -> loopty -> finish)."""

    def __init__(
        self,
        config: AppConfig,
        *,
        player_fn: Callable[[Path], bool] | None = None,
    ) -> None:
        self.config = config
        self._player_fn = player_fn or self._default_play_file
        self._is_sync_active: bool = False
        self._last_cue_timestamp: float = 0.0
        self.played_history: list[str] = []

    @property
    def is_sync_active(self) -> bool:
        """Return True if the sustain sync loop state is currently active."""
        return self._is_sync_active

    @staticmethod
    def _default_play_file(sound_path: Path) -> bool:
        so = _get_soundobj()
        if so is None:
            return False
        try:
            so.play_sound(str(sound_path))
            return True
        except Exception as exc:
            logger.debug("soundobj.play_sound(%s) failed: %s", sound_path, exc)
            return False

    def _play_resolved(self, cue_name: str, custom_path: str, default_filename: str) -> bool:
        if not self.config.enable_sounds:
            return False
        path = resolve_cue_file(custom_path, default_filename)
        if path is None:
            logger.debug("Audio cue file %s not found.", default_filename)
            return False
        if self._player_fn(path):
            self.played_history.append(cue_name)
            return True
        return False

    def play_start(self) -> bool:
        """Play the sync start earcon (start.ogg / start.flac)."""
        return self._play_resolved("start", self.config.start_sound_path, "start.ogg")

    def play_loop(self) -> bool:
        """Play the sync sustain loop earcon (loopty.ogg / loopty.flac)."""
        if not self.config.enable_loop_sound:
            return False
        return self._play_resolved("loop", self.config.loop_sound_path, "loopty.ogg")

    def play_finish(self) -> bool:
        """Play the sync completion earcon (finish.ogg / finish.flac)."""
        return self._play_resolved("finish", self.config.finish_sound_path, "finish.ogg")

    def update_sync_activity(
        self,
        has_active_transfer: bool,
        *,
        now: float | None = None,
    ) -> str | None:
        """Advance the 3-stage audio state machine based on whether any source is actively syncing.

        Returns 'start', 'loop', 'finish', or None.
        """
        current_time = now if now is not None else time.monotonic()

        if has_active_transfer:
            if not self._is_sync_active:
                self._is_sync_active = True
                self._last_cue_timestamp = current_time
                if self.play_start():
                    return "start"
                return None

            elapsed = current_time - self._last_cue_timestamp
            if self.config.enable_loop_sound and elapsed >= self.config.loop_interval_seconds:
                self._last_cue_timestamp = current_time
                if self.play_loop():
                    return "loop"
            return None

        if self._is_sync_active:
            self._is_sync_active = False
            self._last_cue_timestamp = current_time
            if self.play_finish():
                return "finish"

        return None

    def reset(self) -> None:
        """Reset active sync loop state without playing a finish sound."""
        self._is_sync_active = False
        self._last_cue_timestamp = 0.0
