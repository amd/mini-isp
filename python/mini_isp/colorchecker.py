# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

"""
X-Rite / Calibrite ColorChecker Classic chart data for the test scenes.
"""

import tomllib
from pathlib import Path

_SPECTRA_FILE = Path(__file__).resolve().parent / "colorchecker.toml"


def _load_spectra(
    path: Path = _SPECTRA_FILE,
) -> tuple[list[int], list[tuple[str, list[float]]]]:
    with open(path, "rb") as handle:
        data = tomllib.load(handle)
    wavelengths = data["wavelengths"]
    patches = [(patch["name"], patch["reflectance"]) for patch in data["patches"]]
    return wavelengths, patches


# Wavelengths [nm] and the 24 canonical patches, loaded from colorchecker.toml.
WAVELENGTHS, PATCHES = _load_spectra()

# ColorChecker Classic grid.
NUM_COLUMNS = 6
NUM_ROWS = 4

# A4 sheet in landscape orientation [m].
A4_LONG_SIDE = 0.297
A4_SHORT_SIDE = 0.210


def patch_centers(
    patch_size: float = 0.040, gap: float = 0.006
) -> list[tuple[float, float]]:
    """Patch centres (x, y) in the chart's local frame, in the order of PATCHES."""
    pitch = patch_size + gap
    return [
        ((col - (NUM_COLUMNS - 1) / 2) * pitch, ((NUM_ROWS - 1) / 2 - row) * pitch)
        for row in range(NUM_ROWS)
        for col in range(NUM_COLUMNS)
    ]
