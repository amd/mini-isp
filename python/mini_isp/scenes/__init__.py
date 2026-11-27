# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

"""
Provides virtual scenes for testing the mini-isp.
"""

from pathlib import Path

import colour
import mitsuba as mi
import numpy as np

mi.set_variant("llvm_ad_spectral")

SCENE_DIR = Path(__file__).resolve().parent


def illuminant(color_temperature: float, wavelengths: np.ndarray) -> np.ndarray:
    """CIE daylight from 4000 K, black body below; normalised to 1 at 560 nm."""
    if color_temperature < 4000:
        sd = colour.sd_blackbody(color_temperature)
    else:
        xy = colour.temperature.CCT_to_xy_CIE_D(color_temperature)
        sd = colour.sd_CIE_illuminant_D_series(xy)
    return sd[wavelengths] / sd[560]


def load_scene(
    name: str,
    width: int,
    height: int,
    pixel_samples: int,
    color_temperature: float,
    wavelengths: np.ndarray,
    srf_red: np.ndarray,
    srf_green: np.ndarray,
    srf_blue: np.ndarray,
) -> mi.Scene:
    """
    Load the scene <name>.xml. All scenes take the same parameters: the image size, the
    rays per pixel, and the illuminant and sensor response sampled at the wavelengths.
    """

    def table(values: np.ndarray) -> str:
        return ", ".join(f"{value:.6g}" for value in values)

    return mi.load_file(
        str(SCENE_DIR / f"{name}.xml"),
        resx=width,
        resy=height,
        spp=pixel_samples,
        wavelengths=table(wavelengths),
        srf_red=table(srf_red),
        srf_green=table(srf_green),
        srf_blue=table(srf_blue),
        illuminant=table(illuminant(color_temperature, wavelengths)),
    )
