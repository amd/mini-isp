# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

"""
Exports the table of rtl/decompand.sv and prints the parameters that belong to it.

The transfer function comes from the knee points of a piecewise linear curve or from a
file with the decompanded value of every pixel value:

  --knees 0x800:0x1000 0xC00:0x10000 0xEE0:0xF0000
  --lut curve.txt

Without --bin-shift the table is exact and as small as possible. With --bin-shift it
has one entry for 2**BIN_SHIFT pixel values and is the closest fit: larger bins need
fewer resources and have a larger error.
"""

import argparse
from pathlib import Path

import numpy as np
from mini_isp.decompand import Decompand


def transfer_function(args: argparse.Namespace) -> tuple[np.ndarray, np.ndarray]:
    """
    Companded and decompanded values of the points that define the transfer function
    """
    xp: np.ndarray
    fp: np.ndarray
    if args.lut:
        values = args.lut.read_text().replace(",", " ").split()
        fp = np.array([int(value, 0) for value in values])
        if len(fp) != 2**args.bit_width:
            raise ValueError(f"the LUT needs {2**args.bit_width} values")
        # one point more than pixel values, because the last point saturates
        xp, fp = np.arange(len(fp) + 1), np.append(fp, fp[-1])
    else:
        points = [[int(value, 0) for value in knee.split(":")] for knee in args.knees]
        if any(len(point) != 2 for point in points):
            raise ValueError("a knee point is COMPANDED:DECOMPANDED")
        xp, fp = (np.array(values) for values in zip(*points))
        if xp[0] != 0:
            xp, fp = np.append(0, xp), np.append(0, fp)
        if np.any(np.diff(xp) <= 0):
            raise ValueError("the companded knee points have to increase")
    if np.any(fp < 0):
        raise ValueError("the decompanded values must not be negative")
    return xp, fp


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--knees",
        nargs="+",
        metavar="COMPANDED:DECOMPANDED",
        help="knee points after 0:0; from the last one on the output saturates",
    )
    source.add_argument(
        "--lut",
        type=Path,
        help="file with the decompanded value of every pixel value, decimal or 0x hex, "
        "separated by spaces, commas or line breaks",
    )
    parser.add_argument(
        "--bit-width", type=int, default=12, help="bit width of a companded pixel"
    )
    parser.add_argument(
        "--bit-width-out",
        type=int,
        default=24,
        help="bit width of a decompanded pixel, larger values saturate",
    )
    parser.add_argument(
        "--bin-shift",
        type=int,
        help="2**BIN_SHIFT pixel values share a table entry; default: largest exact",
    )
    parser.add_argument("--output", type=Path, required=True, help="mem file to write")
    args = parser.parse_args()

    if args.bin_shift is not None and not 0 <= args.bin_shift < args.bit_width:
        parser.error("--bin-shift has to be at least 0 and less than --bit-width")
    try:
        decompand = Decompand(*transfer_function(args))
    except (ValueError, OSError) as error:
        parser.error(str(error))

    raw = np.arange(2**args.bit_width)
    bin_shift, top_width, entries = decompand.lut(
        args.bit_width, args.bin_shift, args.bit_width_out
    )
    digits = (top_width + 5 + 3) // 4
    args.output.write_text("".join(f"{entry:0{digits}X}\n" for entry in entries))

    exact = np.minimum(
        decompand.reference(raw).astype(np.int64), 2**args.bit_width_out - 1
    )
    output = decompand.hardware(raw, args.bit_width, bin_shift, args.bit_width_out)
    # a bin that is only partly saturated follows its pixels below the last knee point
    deviation = np.where(raw < decompand.xp[-1], np.abs(output - exact), 0)
    relative = deviation / np.maximum(exact, 1)
    worst = int(np.argmax(deviation))
    worst_relative = int(np.argmax(relative))

    print(f"{args.output}: {len(entries)} entries of {top_width + 5} bit")
    print(
        f"parameters: PIXEL_BIT_WIDTH_IN={args.bit_width}, "
        f"PIXEL_BIT_WIDTH_OUT={args.bit_width_out}, BIN_SHIFT={bin_shift}, "
        f"TOP_WIDTH={top_width}"
    )
    if deviation[worst]:
        for name, pixel in (("error", worst), ("relative error", worst_relative)):
            print(
                f"largest {name}: {deviation[pixel]} ({100 * relative[pixel]:.2f} %) "
                f"at pixel {pixel}, exact {exact[pixel]}"
            )
        falling = np.count_nonzero(np.diff(output) < 0)
        if falling:
            print(f"the output falls at {falling} pixel values")
    else:
        print("exact")


if __name__ == "__main__":
    main()
