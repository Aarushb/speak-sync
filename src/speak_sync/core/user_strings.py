# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Safe editing of the user's status string files: add or remove one phrase without disturbing the rest."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from speak_sync.core.profiles import STATE_PRIORITY
from speak_sync.models import SyncState

# The plain language name written to files. Reading accepts either name.
_FILE_KEYS: dict[SyncState, str] = {state: state.value for state in STATE_PRIORITY}
_FILE_KEYS[SyncState.SYNCING] = "active"
_KEY_TO_STATE: dict[str, SyncState] = {state.value: state for state in STATE_PRIORITY}
_KEY_TO_STATE["active"] = SyncState.SYNCING

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class UserStringsError(Exception):
    """Raised with a readable message when a strings file cannot be safely changed."""


def _file_for(folder: Path, source_id: str) -> Path:
    """Return the path of a source's file, refusing ids that could point outside the folder."""
    if not source_id or not _SAFE_ID_RE.match(source_id) or source_id.startswith("."):
        raise UserStringsError(f'"{source_id}" cannot be used as a file name.')
    return folder / f"{source_id}.json"


def _read(path: Path) -> dict[str, Any]:
    """Read an existing file as an object, or an empty one if it does not exist yet."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UserStringsError(
            f"{path.name} could not be read ({exc}). Fix or delete it first, so nothing you wrote is lost."
        ) from exc
    if not isinstance(data, dict):
        raise UserStringsError(f"{path.name} must contain a JSON object. Fix or delete it first.")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    """Write the file atomically so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _entry_text(entry: Any) -> str:
    """Return the phrase text of a plain string or an object entry."""
    if isinstance(entry, dict):
        return str(entry.get("text", "")).strip()
    return str(entry).strip()


def _state_list(data: dict[str, Any], state: SyncState, *, create: bool) -> list[Any] | None:
    """Find the list for a state under either of its accepted names, creating it when asked."""
    states = data.get("states")
    if not isinstance(states, dict):
        if not create:
            return None
        states = {}
        data["states"] = states
    for key, value in states.items():
        if _KEY_TO_STATE.get(str(key).strip().lower()) == state and isinstance(value, list):
            return value
    if not create:
        return None
    created: list[Any] = []
    states[_FILE_KEYS[state]] = created
    return created


def add_phrase(folder: Path, source_id: str, state: SyncState, phrase: str) -> bool:
    """Add a phrase for a state. Returns False if it was already there, ignoring capitals."""
    phrase = phrase.strip()
    if not phrase:
        raise UserStringsError("The phrase is empty.")
    path = _file_for(folder, source_id)
    data = _read(path)
    entries = _state_list(data, state, create=True)
    assert entries is not None
    if any(_entry_text(e).lower() == phrase.lower() for e in entries):
        return False
    entries.append(phrase)
    data.setdefault("schema", 1)
    data.setdefault("id", source_id)
    _write(path, data)
    return True


def remove_phrase(folder: Path, source_id: str, state: SyncState, phrase: str) -> bool:
    """Remove a phrase for a state. Returns False if it was not found."""
    path = _file_for(folder, source_id)
    data = _read(path)
    entries = _state_list(data, state, create=False)
    if entries is None:
        return False
    wanted = phrase.strip().lower()
    for index, entry in enumerate(entries):
        if _entry_text(entry).lower() == wanted:
            del entries[index]
            _write(path, data)
            return True
    return False


def list_user_phrases(folder: Path, source_id: str) -> dict[SyncState, list[str]]:
    """Return the phrases in a source's user file by state, or an empty result if there is none."""
    path = _file_for(folder, source_id)
    data = _read(path)
    result: dict[SyncState, list[str]] = {}
    states = data.get("states")
    if isinstance(states, dict):
        for key, value in states.items():
            state = _KEY_TO_STATE.get(str(key).strip().lower())
            if state is None or not isinstance(value, list):
                continue
            texts = [t for t in (_entry_text(e) for e in value) if t]
            if texts:
                result.setdefault(state, []).extend(texts)
    return result
