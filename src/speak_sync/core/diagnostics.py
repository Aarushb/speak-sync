# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Plain text reports that help users inspect and share what SpeakSync sees and how it classifies it."""

from __future__ import annotations

import json
from collections.abc import Sequence

from speak_sync.core.monitor import TrayMonitorService
from speak_sync.core.profiles import STATE_PRIORITY, ProfileSet


def effective_strings_text(profiles: ProfileSet, source_id: str) -> str:
    """Return the merged strings in use for one source as JSON, with the layer each phrase came from."""
    layers = profiles.layers_for(source_id)
    data: dict[str, object] = {
        "id": source_id,
        "layers": [profiles.layer_name(layer, source_id) for layer in layers],
        "keywords": profiles.keywords_for(source_id),
    }
    states: dict[str, list[dict[str, object]]] = {}
    for state in STATE_PRIORITY:
        entries: list[dict[str, object]] = []
        for layer in layers:
            name = profiles.layer_name(layer, source_id)
            for entry in layer.states.get(state, ()):
                entries.append(
                    {
                        "text": entry.text,
                        "layer": name,
                        "source": entry.source,
                        "verified": entry.verified,
                    }
                )
        if entries:
            states[state.value] = entries
    data["states"] = states
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _visible(text: str) -> str:
    """Show line breaks and tabs as escapes so the exact tooltip text can be reported."""
    return text.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")


def build_diagnostics_report(
    monitor: TrayMonitorService,
    *,
    version: str,
    platform_name: str,
    problems: Sequence[str],
) -> str:
    """Build a plain text report of every tray icon SpeakSync sees and how each was classified."""
    lines: list[str] = [
        f"SpeakSync {version} diagnostics",
        f"Backend: {platform_name}",
        "",
        "Review before sharing: tooltips can include account names, email addresses or file names.",
        "",
    ]

    slots = monitor.get_active_slots()
    lines.append("Monitored sources")
    if not slots:
        lines.append("  No monitored sources are running.")
    for status in slots:
        state, layer, phrase = monitor.profiles.explain(status.cleaned_tooltip, status.source_id)
        lines.append(f"  Slot {status.slot}: {status.display_name} ({status.location.display_label})")
        lines.append(f"    raw text: {_visible(status.raw_tooltip)}")
        lines.append(f"    cleaned text: {_visible(status.cleaned_tooltip)}")
        lines.append(f"    state: {state.display_label.lower()}")
        if layer:
            lines.append(f'    decided by: {layer}, phrase "{phrase}"')
        else:
            lines.append("    decided by: nothing matched, so the status is unavailable")
    lines.append("")

    others = monitor.get_unmonitored_icons()
    lines.append("Other tray icons")
    if not others:
        lines.append("  No other tray icons.")
    for item in others:
        lines.append(f"  {item.location.display_label}: {_visible(item.raw_tooltip)}")
    lines.append("")

    lines.append("Status string file problems")
    if problems:
        lines.extend(f"  {problem}" for problem in problems)
    else:
        lines.append("  None.")
    return "\n".join(lines) + "\n"
