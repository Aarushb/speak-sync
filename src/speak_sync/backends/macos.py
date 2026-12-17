# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""macOS menu bar extra backend using AXExtrasMenuBar through the Accessibility API."""

from __future__ import annotations

import contextlib
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

from speak_sync.backends.base import TrayBackend
from speak_sync.core.classifier import normalize_tooltip_text
from speak_sync.models import TrayIconItem, TrayLocation

logger = logging.getLogger(__name__)

# Hung apps would otherwise stall a poll for the default AX timeout (6 seconds) each.
AX_MESSAGING_TIMEOUT_SECONDS = 0.5

ITEM_TEXT_ATTRIBUTES = ("AXTitle", "AXDescription", "AXHelp", "AXValue")
ACTIVATION_POLICY_PROHIBITED = 2


class ScanStatus(Enum):
    OK = "ok"
    DENIED = "denied"
    UNAVAILABLE = "unavailable"


@dataclass
class MenuExtraEntry:
    """Text attributes of one status item, in ITEM_TEXT_ATTRIBUTES order."""

    process_name: str
    texts: list[str]


@dataclass
class ScanResult:
    """Outcome of one scan; OK with no entries means nothing was found."""

    status: ScanStatus
    entries: list[MenuExtraEntry] = field(default_factory=list)
    timed_out: list[str] = field(default_factory=list)
    message: str = ""


def scan_menu_bar_extras() -> ScanResult:
    """Read every running app's AXExtrasMenuBar children without opening a menu."""
    try:
        import AppKit
        from ApplicationServices import (
            AXIsProcessTrusted,
            AXUIElementCopyAttributeValue,
            AXUIElementCreateApplication,
            AXUIElementSetMessagingTimeout,
            kAXErrorAPIDisabled,
            kAXErrorCannotComplete,
            kAXErrorSuccess,
        )
    except ImportError as exc:
        return ScanResult(ScanStatus.UNAVAILABLE, message=f"PyObjC is unavailable: {exc}")

    if not AXIsProcessTrusted():
        return ScanResult(
            ScanStatus.DENIED,
            message="Accessibility permission is not granted. Enable SpeakSync in "
            "System Settings > Privacy & Security > Accessibility.",
        )

    try:
        import objc

        pool = objc.autorelease_pool()
    except ImportError:
        pool = contextlib.nullcontext()

    own_pid = os.getpid()
    result = ScanResult(ScanStatus.OK)
    with pool:
        for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications():
            if app.activationPolicy() == ACTIVATION_POLICY_PROHIBITED:
                continue
            pid = app.processIdentifier()
            if pid == own_pid:
                continue
            name = str(app.localizedName() or "")
            element = AXUIElementCreateApplication(pid)
            AXUIElementSetMessagingTimeout(element, AX_MESSAGING_TIMEOUT_SECONDS)

            err, bar = AXUIElementCopyAttributeValue(element, "AXExtrasMenuBar", None)
            if err == kAXErrorAPIDisabled:
                return ScanResult(
                    ScanStatus.DENIED, message="Accessibility permission was revoked."
                )
            if err == kAXErrorCannotComplete:
                result.timed_out.append(name)
                continue
            if err != kAXErrorSuccess or bar is None:
                continue

            err, children = AXUIElementCopyAttributeValue(bar, "AXChildren", None)
            if err == kAXErrorCannotComplete:
                result.timed_out.append(name)
                continue
            if err != kAXErrorSuccess:
                continue
            for child in children or []:
                texts = []
                for attribute in ITEM_TEXT_ATTRIBUTES:
                    err, value = AXUIElementCopyAttributeValue(child, attribute, None)
                    texts.append(str(value) if err == kAXErrorSuccess and value is not None else "")
                result.entries.append(MenuExtraEntry(name, texts))
    return result


def entries_to_icons(
    entries: list[MenuExtraEntry],
    *,
    strip_unread_notifications: bool = False,
) -> list[TrayIconItem]:
    """Turn scanned entries into TrayIconItems, reusing the shared tooltip normalization."""
    items: list[TrayIconItem] = []
    seen: set[str] = set()
    for entry in entries:
        fields = [t.strip() for t in dict.fromkeys(entry.texts) if t.strip()]
        raw = "\n".join(fields)
        if entry.process_name and entry.process_name.lower() not in raw.lower():
            raw = f"{entry.process_name}\n{raw}" if raw else entry.process_name
        cleaned = normalize_tooltip_text(raw, strip_unread_notifications=strip_unread_notifications)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            items.append(
                TrayIconItem(
                    raw_tooltip=raw,
                    cleaned_tooltip=cleaned,
                    location=TrayLocation.VISIBLE,
                    process_name=entry.process_name,
                )
            )
    return items


class MacOSTrayBackend(TrayBackend):
    """Discovers macOS menu bar extras (NSStatusItem) via the Accessibility API."""

    def __init__(self, *, scanner: Callable[[], ScanResult] | None = None) -> None:
        self._scanner = scanner or scan_menu_bar_extras
        self.last_scan: ScanResult | None = None

    @property
    def platform_name(self) -> str:
        return "macOS AXExtrasMenuBar (Accessibility API)"

    @property
    def scan_problem(self) -> str:
        """Why the last scan could not read the menu bar, or an empty string when it could."""
        scan = self.last_scan
        return scan.message if scan is not None and scan.status is not ScanStatus.OK else ""

    @property
    def accessibility_denied(self) -> bool:
        return self.last_scan is not None and self.last_scan.status is ScanStatus.DENIED

    def get_tray_icons(self, *, strip_unread_notifications: bool = False) -> list[TrayIconItem]:
        scan = self._scanner()
        previous = self.last_scan
        self.last_scan = scan
        if previous is None or previous.status is not scan.status:
            if scan.status is ScanStatus.OK:
                logger.info("macOS menu bar scan is working")
            else:
                logger.warning("macOS menu bar scan %s: %s", scan.status.value, scan.message)
        if scan.timed_out:
            logger.debug("AX requests timed out for: %s", ", ".join(scan.timed_out))
        return entries_to_icons(scan.entries, strip_unread_notifications=strip_unread_notifications)
