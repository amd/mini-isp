# SPDX-FileCopyrightText: Copyright (c) 2025-26 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2025-26 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

import numpy as np


class Decompand:
    """
    Decompand applies a LUT to decompand an companded RAW image.
    """

    def __init__(self, xp: np.ndarray, fp: np.ndarray):
        super().__init__()
        # LUT shall be ordered. X values first, Y values second.
        self.xp = xp
        self.fp = fp

    def reference(self, raw: np.ndarray) -> np.ndarray:
        """
        Decompand input raw image (should be integer)
        """
        # Formula:
        # P_o = P_y0 + (P_y1 - P_y0) * (P_i - P_x0) / (P_x1 - P_x0)

        # Find the two closest values in the LUT
        # Use numpy
        return np.interp(raw, self.xp, self.fp)

    def _fit(
        self, bit_width: int, bin_shift: int, bit_width_out: int
    ) -> tuple[np.ndarray, bool]:
        """
        Closest table entries for bins of 2**bin_shift input values, and if they are exact
        """
        saturated = 2**bit_width_out - 1
        raw = np.arange(2**bit_width)
        out = np.minimum(self.reference(raw).astype(np.int64), saturated)
        bins = out.reshape(-1, 2**bin_shift)
        # from the last knee point or full scale on a bin saturates as a whole or follows
        # its other values
        valid = ((raw < self.xp[-1]) & (out < saturated)).reshape(bins.shape)
        is_saturated = ~valid.any(axis=1)

        low = raw[: 2**bin_shift]
        shift = np.arange(28)[:, None]
        scale = shift + bin_shift
        # what the upper mantissa bits have to add, for every shift
        rest = bins - (low << shift[:, None])
        # largest upper mantissa bits that do not overflow the output
        limit = (saturated >> shift) - low[-1] >> bin_shift
        lowest = np.where(valid, rest, 2**40).min(axis=2)
        highest = np.where(valid, rest, -(2**40)).max(axis=2)
        top = np.clip(
            lowest + highest + (1 << scale) >> scale + 1, 0, np.maximum(limit, 0)
        )
        error = np.where(valid, np.abs((top << scale)[:, :, None] - rest), 0).max(
            axis=2
        )
        # the RTL decodes no larger shift
        error[shift[:, 0] > bit_width_out - bin_shift] = saturated + 1

        # largest shift of the closest ones keeps the mantissa short
        best = 27 - np.argmin(error[::-1], axis=0)
        index = np.arange(bins.shape[0])
        entries = np.where(is_saturated, 31, top[best, index] << 5 | best)
        exact = not error[best, index].any() and bool(
            np.all(is_saturated | valid.all(axis=1))
        )
        return entries, exact

    def lut(
        self, bit_width: int, bin_shift: int | None = None, bit_width_out: int = 24
    ) -> tuple[int, int, list[int]]:
        """
        An entry covers 2**BIN_SHIFT input values, which decompand to
        {entry >> 5, lower input bits} << (entry & 31). Shift 31 saturates.
        The entries are the closest fit to the reference. Without bin_shift
        the bins are the largest ones that fit exactly.
        """
        if bin_shift is not None:
            entries, _ = self._fit(bit_width, bin_shift, bit_width_out)
        else:
            bin_shift = bit_width
            exact = False
            while not exact:
                bin_shift -= 1
                entries, exact = self._fit(bit_width, bin_shift, bit_width_out)

        top_width = max(1, int(entries.max() >> 5).bit_length())
        return bin_shift, top_width, entries.tolist()

    @staticmethod
    def decode(
        raw: np.ndarray, entries: list[int], bin_shift: int, bit_width_out: int = 24
    ) -> np.ndarray:
        """
        Decompand input raw image (should be integer) with a table
        """
        entry = np.array(entries)[raw >> bin_shift]
        shift = entry & 31
        mantissa = entry >> 5 << bin_shift | raw & (2**bin_shift - 1)
        return np.where(shift == 31, 2**bit_width_out - 1, mantissa << shift)

    def hardware(
        self,
        raw: np.ndarray,
        bit_width: int,
        bin_shift: int | None = None,
        bit_width_out: int = 24,
    ) -> np.ndarray:
        """
        Decompand input raw image (should be integer) with the table of lut()
        """
        bin_shift, _, entries = self.lut(bit_width, bin_shift, bit_width_out)
        return self.decode(raw, entries, bin_shift, bit_width_out)
