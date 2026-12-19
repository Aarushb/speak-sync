# Copyright (c) 2026 Aarush Bhat
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Unit tests for the Windows packaging script's bundle verification."""

from __future__ import annotations

import runpy
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_windows.py"


def test_find_missing_native_files(tmp_path: Path) -> None:
    find_missing = runpy.run_path(str(SCRIPT))["find_missing_native_files"]
    native_dir = tmp_path / "_internal" / "prism" / "_native"
    native_dir.mkdir(parents=True)
    (native_dir / "prism.dll").touch()
    (tmp_path / "_internal" / "_c_miniaudio.pyd").touch()

    assert find_missing(tmp_path) == ["_cffi_backend*.pyd", "prism/_native/_prism_cffi*.pyd"]

    (native_dir / "_prism_cffi.pyd").touch()
    (tmp_path / "_internal" / "_cffi_backend.cp313-win_amd64.pyd").touch()
    assert find_missing(tmp_path) == []
