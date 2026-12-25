# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

import numpy as np
import pytest
from mini_isp.config import get_rtl_path
from mini_isp.decompand import Decompand

SATURATED = 2**24 - 1

# 12 bit to 24 bit, the table of this curve is rtl/decompand_12x24.mem
KNEES_12_BIT = (
    [0, 0x200, 0x400, 0x600, 0x700, 0x800, 0x900, 0x980, 0xA00]
    + [0xB00, 0xB80, 0xC00, 0xC80, 0xD00, 0xE00, 0xE80, 0xF00],
    [0] + [2**n for n in range(9, 25)],
)
# 16 bit to 24 bit with three gains
KNEES_16_BIT = (
    [0, 0x200, 0x400, 0x800, 0x1000, 0x2000, 0x4000, 0x8000, 0x8200]
    + [0x8600, 0x8E00, 0x9E00, 0xBE00, 0xC200, 0xCA00, 0xDA00, 0xFA00],
    [0] + [2**n for n in range(9, 25)],
)
# gains that are no power of two: 2, 60 and about 1246.6
KNEES_ARBITRARY = ([0, 0x800, 0xC00, 0xEE0], [0, 0x1000, 0x10000, 0xF0000])
# 12 bit to 32 bit: doubles every 128 pixel values, up to a gain of 2**24
KNEES_32_BIT_OUT = ([128 * n for n in range(27)], [0] + [2**n for n in range(7, 33)])


def test_reference():
    """
    The reference interpolates between the knee points and holds the last one
    """
    decompand = Decompand(*KNEES_12_BIT)
    raw = np.array([[0, 0x100, 0x200], [0x500, 0x600, 0x680], [0xEFF, 0xF00, 0xFFF]])

    expected = [[0, 0x100, 0x200], [0x600, 0x800, 0xC00], [0xFF0000, 2**24, 2**24]]
    np.testing.assert_array_equal(decompand.reference(raw), expected)


def test_decode():
    """
    An entry is {mantissa bits above the lower pixel bits, shift}, shift 31 saturates
    """
    raw = np.arange(16)

    # four pixel values per entry: {0, pixel[1:0]}, {1, pixel[1:0]} << 1, {3, pixel[1:0]} << 4
    output = Decompand.decode(raw, [0x00, 0x21, 0x64, 0x1F], 2, 8)
    expected = [0, 1, 2, 3, 8, 10, 12, 14, 192, 208, 224, 240, 255, 255, 255, 255]
    np.testing.assert_array_equal(output, expected)

    # one pixel value per entry: the mantissa is the entry alone
    output = Decompand.decode(raw[:3], [0x05, 0x62, 0x1F], 0, 8)
    np.testing.assert_array_equal(output, [0, 12, 255])


def test_hardware():
    """
    An exact table decompands an image as the reference does, saturated at full scale
    """
    decompand = Decompand(*KNEES_12_BIT)
    raw = np.random.default_rng(0).integers(0, 2**12, (16, 16))

    expected = np.minimum(decompand.reference(raw), SATURATED)
    np.testing.assert_array_equal(decompand.hardware(raw, 12), expected)


def test_lut_file():
    """
    The table of the RTL defaults belongs to the 12 bit knee points
    """
    file = get_rtl_path() / "decompand_12x24.mem"
    entries = [int(entry, 16) for entry in file.read_text().split()]

    assert Decompand(*KNEES_12_BIT).lut(12) == (7, 3, entries)


@pytest.mark.parametrize(
    "knees, bit_width, bin_shift, top_width",
    [
        (KNEES_12_BIT, 12, 7, 3),
        (KNEES_16_BIT, 16, 9, 6),
        (KNEES_ARBITRARY, 12, 0, 20),
    ],
)
def test_lut(knees, bit_width, bin_shift, top_width):
    """
    The table decodes to the reference, saturated from the last knee point on
    """
    decompand = Decompand(*knees)
    raw = np.arange(2**bit_width)
    expected = np.minimum(decompand.reference(raw).astype(np.int64), SATURATED)
    expected[raw >= knees[0][-1]] = SATURATED

    lut = decompand.lut(bit_width)

    assert lut[:2] == (bin_shift, top_width)
    assert len(lut[2]) == 2 ** (bit_width - bin_shift)
    np.testing.assert_array_equal(Decompand.decode(raw, lut[2], lut[0]), expected)
    np.testing.assert_array_equal(decompand.hardware(raw, bit_width), expected)


@pytest.mark.parametrize("bin_shift", [7, 4, 0])
def test_lut_smaller_bins(bin_shift):
    """
    Bins that are smaller than necessary keep the table exact
    """
    decompand = Decompand(*KNEES_12_BIT)
    raw = np.arange(2**12)

    lut = decompand.lut(12, bin_shift)

    assert lut[0] == bin_shift
    np.testing.assert_array_equal(
        Decompand.decode(raw, lut[2], lut[0]), decompand.hardware(raw, 12)
    )


def test_lut_approximation():
    """
    Gains that are no power of two are approximated, closer with smaller bins
    """
    decompand = Decompand(*KNEES_ARBITRARY)
    raw = np.arange(2**12)
    exact = decompand.hardware(raw, 12)
    # a bin that is only partly saturated is fitted to its pixels below the last knee point
    below = raw < KNEES_ARBITRARY[0][-1]

    errors = []
    for bin_shift in (6, 4, 2, 0):
        lut = decompand.lut(12, bin_shift)
        output = Decompand.decode(raw, lut[2], lut[0])

        assert len(lut[2]) == 2 ** (12 - bin_shift)
        assert output.max() <= SATURATED
        np.testing.assert_array_equal(decompand.hardware(raw, 12, bin_shift), output)
        errors.append(np.abs(output - exact)[below].max())

    assert errors == sorted(errors, reverse=True)
    # gain 1246.6 as 1024: half the deviation in a bin plus half a step of its start
    assert errors[0] <= (1246.7 - 1024) * 63 / 2 + 2**15
    assert errors[2] <= (1246.7 - 1024) * 3 / 2 + 2**11
    assert errors[3] == 0


@pytest.mark.parametrize(
    "knees, bit_width_out, bin_shift, top_width",
    [
        (KNEES_12_BIT, 16, 7, 3),
        (KNEES_32_BIT_OUT, 32, 7, 1),
        (KNEES_ARBITRARY, 16, 0, 14),
    ],
)
def test_lut_output_width(knees, bit_width_out, bin_shift, top_width):
    """
    The table saturates at full scale of the output and from the last knee point on
    """
    saturated = 2**bit_width_out - 1
    decompand = Decompand(*knees)
    raw = np.arange(2**12)
    expected = np.minimum(decompand.reference(raw).astype(np.int64), saturated)
    expected[raw >= knees[0][-1]] = saturated

    lut = decompand.lut(12, bit_width_out=bit_width_out)
    shift = np.array(lut[2]) & 31

    assert lut[:2] == (bin_shift, top_width)
    assert shift[shift != 31].max() <= min(27, bit_width_out - bin_shift)
    np.testing.assert_array_equal(
        decompand.hardware(raw, 12, bit_width_out=bit_width_out), expected
    )
