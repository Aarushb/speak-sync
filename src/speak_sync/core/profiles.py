# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Status string profiles: per-app lists of tooltip phrases for each sync state, layered user over built-in."""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from speak_sync.models import SyncState

logger = logging.getLogger(__name__)

# Highest priority first. A tooltip that matches both an error phrase and an idle
# phrase is reported as an error, never as idle.
STATE_PRIORITY: tuple[SyncState, ...] = (
    SyncState.ERROR,
    SyncState.DISCONNECTED,
    SyncState.PAUSED,
    SyncState.INDEXING,
    SyncState.SYNCING,
    SyncState.IDLE,
)

# Names accepted in profile files. "active" is the plain-language name for syncing.
_STATE_NAMES: dict[str, SyncState] = {state.value: state for state in STATE_PRIORITY}
_STATE_NAMES["active"] = SyncState.SYNCING

GENERIC_ID = "generic"

_QUOTED_TEXT_RE = re.compile(r'"[^"\r\n]*"|\u201c[^\u201d\r\n]*\u201d')


def strip_quoted_text(text: str) -> str:
    """Remove quoted segments, which apps use for file names, so they never act as status words."""
    return " ".join(_QUOTED_TEXT_RE.sub(" ", text).split())


@dataclass(frozen=True)
class StringEntry:
    """One phrase that identifies a state, with where it came from and whether it was confirmed."""

    text: str
    source: str = ""
    verified: bool = False


@dataclass
class StringProfile:
    """The phrases for one app (or the generic fallback), grouped by sync state."""

    id: str
    states: dict[SyncState, list[StringEntry]] = field(default_factory=dict)
    replace: bool = False
    keywords: list[str] = field(default_factory=list)

    def find(self, text: str) -> tuple[SyncState, str] | None:
        """Return the highest priority state and the phrase that matched, or None."""
        lower = text.lower()
        for state in STATE_PRIORITY:
            for entry in self.states.get(state, ()):
                if phrase_in_text(entry.text.lower(), lower):
                    return state, entry.text
        return None

    def match(self, text: str) -> SyncState | None:
        """Return the highest priority state with a phrase found in the text, or None."""
        found = self.find(text)
        return found[0] if found else None


def phrase_in_text(phrase: str, lower_text: str) -> bool:
    """Return True if the phrase occurs in the text starting at a word boundary.

    The start must not sit inside a longer word, so "loading..." does not match "Downloading...".
    """
    start = lower_text.find(phrase)
    while start != -1:
        if start == 0 or not lower_text[start - 1].isalnum() or not phrase[:1].isalnum():
            return True
        start = lower_text.find(phrase, start + 1)
    return False


def _parse_entry(raw: Any) -> StringEntry | None:
    """Turn a plain string or an object with text, source and verified into an entry."""
    if isinstance(raw, str):
        text = raw.strip()
        return StringEntry(text=text) if text else None
    if isinstance(raw, dict):
        text = str(raw.get("text", "")).strip()
        if not text:
            return None
        return StringEntry(
            text=text,
            source=str(raw.get("source", "")).strip(),
            verified=bool(raw.get("verified", False)),
        )
    return None


def parse_profile(data: Any, default_id: str = "") -> tuple[StringProfile, list[str]]:
    """Build a profile from decoded JSON, collecting readable problems instead of raising."""
    problems: list[str] = []
    if not isinstance(data, dict):
        problems.append("The file must contain a JSON object.")
        return StringProfile(id=default_id), problems

    profile_id = str(data.get("id", "")).strip() or default_id
    profile = StringProfile(id=profile_id, replace=bool(data.get("replace", False)))

    raw_keywords = data.get("keywords", [])
    if isinstance(raw_keywords, list):
        profile.keywords = [str(k).strip() for k in raw_keywords if str(k).strip()]
    else:
        problems.append('"keywords" must be a list of phrases.')

    raw_states = data.get("states", {})
    if not isinstance(raw_states, dict):
        problems.append('"states" must be an object of state names to lists of phrases.')
        return profile, problems

    for name, raw_list in raw_states.items():
        state = _STATE_NAMES.get(str(name).strip().lower())
        if state is None:
            valid = ", ".join(sorted(_STATE_NAMES))
            problems.append(f'Unknown state "{name}". Valid names: {valid}.')
            continue
        if not isinstance(raw_list, list):
            problems.append(f'State "{name}" must be a list of phrases.')
            continue
        entries = [e for e in (_parse_entry(item) for item in raw_list) if e is not None]
        profile.states.setdefault(state, []).extend(entries)
    return profile, problems


def load_profile_file(path: Path) -> tuple[StringProfile | None, list[str]]:
    """Read one profile file, returning None and a readable problem if it cannot be used."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, [f"{path.name}: could not be read ({exc})."]
    profile, problems = parse_profile(data, default_id=path.stem)
    return profile, [f"{path.name}: {p}" for p in problems]


def load_profiles_dir(directory: Path) -> tuple[dict[str, StringProfile], list[str]]:
    """Load every .json profile in a directory, keyed by the profile id (file name by default)."""
    profiles: dict[str, StringProfile] = {}
    problems: list[str] = []
    if not directory.is_dir():
        return profiles, problems
    for path in sorted(directory.glob("*.json")):
        profile, file_problems = load_profile_file(path)
        problems.extend(file_problems)
        if profile is not None:
            profiles[profile.id or path.stem] = profile
    return profiles, problems


def builtin_strings_dir() -> Path:
    """Return the folder holding the profile files that ship with the app."""
    return Path(__file__).resolve().parent.parent / "data" / "strings"


def load_default_profiles(user_dir: Path | None = None) -> tuple[ProfileSet, list[str]]:
    """Load the shipped profiles and the user's overrides into one layered set."""
    builtin, problems = load_profiles_dir(builtin_strings_dir())
    generic = builtin.pop(GENERIC_ID, StringProfile(id=GENERIC_ID))
    user: dict[str, StringProfile] = {}
    if user_dir is not None:
        user, user_problems = load_user_profiles(user_dir)
        problems.extend(user_problems)
    return ProfileSet(builtin=builtin, generic=generic, user=user), problems


def load_user_profiles(directory: Path) -> tuple[dict[str, StringProfile], list[str]]:
    """Load the user's override profiles from the config strings folder."""
    return load_profiles_dir(directory)


class ProfileSet:
    """Layered lookup: the user's file first, then the built-in app file, then the generic file."""

    def __init__(
        self,
        builtin: Mapping[str, StringProfile],
        generic: StringProfile,
        user: Mapping[str, StringProfile] | None = None,
    ) -> None:
        self._builtin = dict(builtin)
        self._generic = generic
        self._user = dict(user or {})

    def layers_for(self, source_id: str) -> list[StringProfile]:
        """Return the profiles to consult for a source, highest priority first."""
        layers: list[StringProfile] = []
        user = self._user.get(source_id)
        if user is not None:
            layers.append(user)
            if user.replace:
                return layers
        builtin = self._builtin.get(source_id)
        if builtin is not None:
            layers.append(builtin)
        layers.append(self._generic)
        return layers

    def keywords_for(self, source_id: str) -> list[str]:
        """Return the extra match keywords for a source from its user and built-in files."""
        keywords: list[str] = []
        for layer in self.layers_for(source_id):
            if layer.id != GENERIC_ID:
                keywords.extend(layer.keywords)
        return keywords

    def layer_name(self, layer: StringProfile, source_id: str) -> str:
        """Return a plain name for where a profile layer came from."""
        if layer.id == GENERIC_ID and layer is self._generic:
            return "generic"
        if layer is self._user.get(source_id):
            return "your file"
        return "built-in"

    def explain(self, text: str, source_id: str) -> tuple[SyncState, str, str]:
        """Return the state, the layer name and the phrase that decided, or UNKNOWN with blanks."""
        if not text or not text.strip():
            return SyncState.UNKNOWN, "", ""
        # File names appear in quotes and must never be read as status words.
        cleaned = strip_quoted_text(text)
        for layer in self.layers_for(source_id):
            found = layer.find(cleaned)
            if found is not None:
                return found[0], self.layer_name(layer, source_id), found[1]
        return SyncState.UNKNOWN, "", ""

    def classify(self, text: str, source_id: str) -> SyncState:
        """Classify a tooltip for a source. The first layer that recognises it decides."""
        return self.explain(text, source_id)[0]


@lru_cache(maxsize=1)
def default_profile_set() -> ProfileSet:
    """Return the shipped profiles alone, loaded once, for callers that have no user folder."""
    profile_set, problems = load_default_profiles()
    for problem in problems:
        logger.warning("Shipped status strings: %s", problem)
    return profile_set
