# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

"""
Derives the camera tuning: the white balance curve and a colour correction matrix per
illuminant, written to mini_isp/camera_tuning.toml.

The ColorChecker patch responses are computed from the sensor, illuminant and patch
spectra. With --render they are measured in renders of the booth scene instead.
"""

import argparse

import colour
import cv2
import numpy as np
from mini_isp.camera import SPECTRAL_GRID, TUNING_FILE, Camera, load_filters
from mini_isp.colorchecker import PATCHES, WAVELENGTHS
from mini_isp.scenes import illuminant
from scipy.optimize import least_squares

# Illuminants [K]
COLOR_TEMPERATURES = [*range(2000, 3601, 200), *range(4100, 8601, 500)]
# Render quality (--render only)
WIDTH = 320
HEIGHT = 240
PIXEL_SAMPLES = 1000
BLACK_LEVEL = 256
# White to black patches of the ColorChecker
NEUTRAL = slice(18, 24)


def reference_srgb() -> np.ndarray:
    """Linear sRGB of the patches under D65, from their reflectance spectra."""
    d65 = colour.SDS_ILLUMINANTS["D65"]
    xyz = [
        colour.sd_to_XYZ(
            colour.SpectralDistribution(reflectance, WAVELENGTHS), illuminant=d65
        )
        for _name, reflectance in PATCHES
    ]
    return colour.XYZ_to_RGB(np.array(xyz) / 100, "sRGB")


def computed_patches(color_temperature: float) -> np.ndarray:
    """R, G, B of the evenly lit patches, summed over the camera's spectral range."""
    # 1 nm steps; like the renderer, interpolate the spectra linearly
    fine = np.arange(SPECTRAL_GRID[0], SPECTRAL_GRID[-1] + 1)
    wavelengths, *filters = load_filters()
    response = [np.interp(fine, wavelengths, f) for f in filters]
    light = np.interp(fine, SPECTRAL_GRID, illuminant(color_temperature, SPECTRAL_GRID))
    reflectance = [np.interp(fine, WAVELENGTHS, r) for _name, r in PATCHES]
    return (np.array(reflectance) * light) @ np.transpose(response)


def rendered_patches(color_temperature: float) -> np.ndarray:
    """Mean R, G, B above the black level in the interior of each rendered patch."""
    camera = Camera(WIDTH, HEIGHT, BLACK_LEVEL, 16, color_temperature, PIXEL_SAMPLES)
    raw = camera.reference()
    rgb_planes = np.full((*raw.shape, 3), np.nan)
    rgb_planes[0::2, 0::2, 0] = raw[0::2, 0::2]
    rgb_planes[0::2, 1::2, 1] = raw[0::2, 1::2]
    rgb_planes[1::2, 0::2, 1] = raw[1::2, 0::2]
    rgb_planes[1::2, 1::2, 2] = raw[1::2, 1::2]
    means = []
    for index in range(len(PATCHES)):
        mask = camera.shape_mask(f"patch_{index:02d}").astype(np.uint8)
        # keep the central 70 %, clear of the patch edges
        margin = int(0.15 * np.sqrt(mask.sum()))
        interior = cv2.erode(mask, np.ones((2 * margin + 1, 2 * margin + 1), np.uint8))
        means.append(np.nanmean(rgb_planes[interior > 0], axis=0) - BLACK_LEVEL)
    return np.array(means)


def fit_ccm(camera_rgb: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Matrix with unit row sums (neutrals stay neutral) matching the patch colours."""

    def to_ccm(partial: np.ndarray) -> np.ndarray:
        partial = partial.reshape(3, 2)
        return np.column_stack([partial, 1 - partial.sum(axis=1)])

    def residuals(partial: np.ndarray) -> np.ndarray:
        mapped = camera_rgb @ to_ccm(partial).T
        # the chart is not evenly lit: fit the brightness of every patch
        scale = (mapped * reference).sum(axis=1) / (mapped**2).sum(axis=1)
        return (mapped * scale[:, None] - reference).ravel()

    return to_ccm(least_squares(residuals, [1, 0, 0, 1, 0, 0]).x)


def write_tuning(ct_curve: list[tuple[int, float, float]], ccms: list) -> None:
    lines = [
        "[awb]",
        "# Triplets of colour temperature [K], R/G and B/G of the neutral patches.",
        "ct_curve = [",
        *(f"    {ct}, {r:.4f}, {b:.4f}," for ct, r, b in ct_curve),
        "]",
        "",
        "# Row-major matrix from white-balanced camera RGB to linear sRGB.",
    ]
    for (ct, _r, _b), ccm in zip(ct_curve, ccms):
        rows = (
            "    " + ", ".join(f"{value:.4f}" for value in row) + "," for row in ccm
        )
        lines += ["[[ccms]]", f"ct = {ct}", "ccm = [", *rows, "]", ""]
    TUNING_FILE.write_text("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--render",
        action="store_true",
        help="measure the patches in renders of the booth scene",
    )
    patches = rendered_patches if parser.parse_args().render else computed_patches
    reference = reference_srgb()
    ct_curve, ccms = [], []
    for color_temperature in COLOR_TEMPERATURES:
        rgb = patches(color_temperature)
        neutral = rgb[NEUTRAL].sum(axis=0)
        r, b = neutral[0] / neutral[1], neutral[2] / neutral[1]
        print(f"{color_temperature} K: R/G = {r:.4f}, B/G = {b:.4f}")
        ct_curve.append((color_temperature, r, b))
        ccms.append(fit_ccm(rgb / [r, 1, b], reference))
    write_tuning(ct_curve, ccms)


if __name__ == "__main__":
    main()
