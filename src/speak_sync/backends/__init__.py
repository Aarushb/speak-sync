# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Platform system tray backend factory and exports."""

from __future__ import annotations

import sys

from speak_sync.backends.base import StaticTrayBackend, TrayBackend
from speak_sync.backends.linux import LinuxTrayBackend
from speak_sync.backends.macos import MacOSTrayBackend
from speak_sync.backends.windows import WindowsTrayBackend


def create_tray_backend(platform_override: str | None = None) -> TrayBackend:
    """Create the appropriate TrayBackend for the current (or overridden) OS platform."""
    plat = (platform_override or sys.platform).lower()
    if plat.startswith("win"):
        return WindowsTrayBackend()
    if plat == "darwin":
        return MacOSTrayBackend()
    return LinuxTrayBackend()


__all__ = [
    "LinuxTrayBackend",
    "MacOSTrayBackend",
    "StaticTrayBackend",
    "TrayBackend",
    "WindowsTrayBackend",
    "create_tray_backend",
]
