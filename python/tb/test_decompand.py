# SPDX-FileCopyrightText: Copyright (c) 2025 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2025 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

import itertools
import logging
import random
from pathlib import Path

import cocotb
import numpy as np
import pytest
from axis_video import pack_buffer, unpack_buffer
from cocotb.clock import Clock
from cocotb.handle import Immediate
from cocotb.triggers import RisingEdge, Timer
from cocotbext.axi import AxiStreamBus, AxiStreamFrame, AxiStreamSink, AxiStreamSource
from mini_isp.config import ParamSet, get_build_path, get_param, get_rtl_path
from mini_isp.decompand import Decompand
from mini_isp.rtl import Rtl

toplevel = "decompand"
sources = [get_rtl_path() / "decompand.sv"]

# table of the default parameters: 12 bit to 24 bit
LUT_FILE = get_rtl_path() / "decompand_12x24.mem"
# random tables per simulation run
RANDOM_LUTS = 3


class TB(object):
    def __init__(self, dut):
        self.dut = dut

        cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

        self.axis_source = AxiStreamSource(
            AxiStreamBus.from_prefix(dut, "s_axis"),
            dut.clk,
            dut.rstn,
            reset_active_level=False,
        )
        self.axis_sink = AxiStreamSink(
            AxiStreamBus.from_prefix(dut, "m_axis"),
            dut.clk,
            dut.rstn,
            reset_active_level=False,
        )

        # set log level
        self.axis_source.log.setLevel(logging.WARNING)
        self.axis_sink.log.setLevel(logging.WARNING)

    def random_pause(self):
        return itertools.cycle(random.choices([0, 1], k=random.randint(7, 1023)))

    def set_idle_generator(self, generator=None):
        if generator:
            self.axis_source.set_pause_generator(generator())

    def set_backpressure_generator(self, generator=None):
        if generator:
            self.axis_sink.set_pause_generator(generator())

    async def reset(self):
        self.dut.rstn.set(Immediate(1))
        await RisingEdge(self.dut.clk)
        await RisingEdge(self.dut.clk)
        self.dut.rstn.value = 0
        await RisingEdge(self.dut.clk)
        await RisingEdge(self.dut.clk)
        self.dut.rstn.value = 1
        await RisingEdge(self.dut.clk)
        await RisingEdge(self.dut.clk)


async def decompand(tb, cfa):
    """Send a frame through the DUT and compare it with the Python model of its table."""
    dut = tb.dut
    pixel_per_cycle = int(dut.PIXEL_PER_CYCLE.value)
    bit_width_out = int(dut.PIXEL_BIT_WIDTH_OUT.value)

    await tb.reset()

    # loop over the image
    tuser = [1] * tb.axis_source.byte_lanes + [0]
    for line in cfa:
        frame = AxiStreamFrame(
            pack_buffer(line, pixel_per_cycle, int(dut.PIXEL_BIT_WIDTH_IN.value)),
            tuser=tuser,
        )
        await tb.axis_source.send(frame)
        # tuser should only be set for first line (signals start of frame)
        tuser = 0

    result = np.zeros(cfa.shape, dtype=np.uint32)
    for y in range(cfa.shape[0]):
        frame = await tb.axis_sink.recv()
        result[y, :] = unpack_buffer(frame.tdata, pixel_per_cycle, bit_width_out)
        # tuser of a frame is one value, or one value per byte
        assert np.ravel(frame.tuser)[0] == (y == 0)

    lut_file = Path(dut.LUT_FILE.value.to_bytes(byteorder="big").decode())
    entries = [int(entry, 16) for entry in lut_file.read_text().split()]
    ref = Decompand.decode(cfa, entries, int(dut.BIN_SHIFT.value), bit_width_out)

    np.testing.assert_array_equal(result, ref)

    await Timer(20 * 10, unit="ns")


@cocotb.test()
@pytest.mark.sim
async def test_decompand_ramp(dut):
    """Every pixel value of the input range, in rising order."""

    tb = TB(dut)

    cfa = np.arange(2 ** int(dut.PIXEL_BIT_WIDTH_IN.value), dtype=np.uint32)

    await decompand(tb, cfa.reshape(-1, 256))


@cocotb.test()
@pytest.mark.sim
async def test_decompand_random(dut):
    """Random pixel values of the whole input range, with stalls on both sides."""

    tb = TB(dut)

    tb.set_idle_generator(generator=tb.random_pause)
    tb.set_backpressure_generator(generator=tb.random_pause)

    cfa = np.random.randint(
        0, 2 ** int(dut.PIXEL_BIT_WIDTH_IN.value), (64, 64), dtype=np.uint32
    )

    await decompand(tb, cfa)


def random_lut(lut_file: Path) -> dict[str, list[str | int]]:
    """Write the table of a random curve and return the parameters that belong to it."""
    rng = np.random.default_rng()
    bit_width = int(rng.choice([8, 10, 12, 14, 16]))
    bit_width_out = int(rng.choice([16, 18, 20, 22, 24, 26, 28, 32]))

    # up to 16 knee points, half of the curves leave the output range and saturate
    knees = rng.integers(1, 17)
    xp = np.sort(rng.choice(np.arange(1, 2**bit_width), knees, replace=False))
    fp = np.sort(rng.integers(0, 2 ** (bit_width_out + 1), knees))
    bin_shift, top_width, entries = Decompand(np.append(0, xp), np.append(0, fp)).lut(
        bit_width, int(rng.integers(0, bit_width)), bit_width_out
    )
    lut_file.write_text("".join(f"{entry:X}\n" for entry in entries))

    return {
        "PIXEL_BIT_WIDTH_IN": [bit_width],
        "PIXEL_BIT_WIDTH_OUT": [bit_width_out],
        "BIN_SHIFT": [bin_shift],
        "TOP_WIDTH": [top_width],
        "LUT_FILE": ['"' + str(lut_file) + '"'],
    }


@pytest.mark.synth
def test_decompand_synth(paramset: ParamSet):
    rtl = Rtl(
        toplevel,
        sources,
        dict(
            [
                get_param("PIXEL_PER_CYCLE", paramset),
                ("LUT_FILE", [str(LUT_FILE)]),
            ]
        ),
    )

    rtl.export_markdown_report("Decompand", rtl.synthesize_all(family="xc7"))


@pytest.mark.sim
def test_decompand_sim(paramset: ParamSet):
    luts: list[dict[str, list[str | int]]] = [{"LUT_FILE": ['"' + str(LUT_FILE) + '"']}]
    for i in range(RANDOM_LUTS):
        luts.append(random_lut(get_build_path() / f"decompand_random_{i}.mem"))

    for lut in luts:
        rtl = Rtl(
            toplevel, sources, dict([get_param("PIXEL_PER_CYCLE", paramset)]) | lut
        )
        rtl.simulate_all("tb.test_decompand, ", waves=False)
