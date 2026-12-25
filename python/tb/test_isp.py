# SPDX-FileCopyrightText: Copyright (c) 2025 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2025 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

import itertools
import logging
import random
import tomllib
from pathlib import Path

import cocotb
import cv2 as cv2
import numpy as np
import pytest
from axis_video import pack_buffer, unpack_buffer
from cocotb.clock import Clock
from cocotb.handle import Immediate
from cocotb.triggers import RisingEdge, Timer
from cocotbext.axi import (
    AxiLiteBus,
    AxiLiteMaster,
    AxiStreamBus,
    AxiStreamFrame,
    AxiStreamSink,
    AxiStreamSource,
)
from mini_isp.camera import TUNING_FILE, Camera
from mini_isp.config import ParamSet, get_param, get_rtl_path
from mini_isp.decompand import Decompand
from mini_isp.rtl import Rtl

# Illuminant of the rendered scene [K]
COLOR_TEMPERATURE = 6504

# Decompand table of the default parameters: 12 bit to 24 bit
DECOMPAND_LUT_FILE = get_rtl_path() / "decompand_12x24.mem"

toplevel = "isp"
sources = [
    get_rtl_path() / "axi_lite_register.sv",
    get_rtl_path() / "skidbuffer.sv",
    get_rtl_path() / "decompand.sv",
    get_rtl_path() / "colorgain.sv",
    get_rtl_path() / "simple_dual_ported_ram.sv",
    get_rtl_path() / "linebuffer.sv",
    get_rtl_path() / "demosaic.sv",
    get_rtl_path() / "ccm.sv",
    get_rtl_path() / "simple_dual_ported_rom.sv",
    get_rtl_path() / "lut.sv",
    get_rtl_path() / "gamma.sv",
    get_rtl_path() / "blc.sv",
    get_rtl_path() / "isp.sv",
]


class TB(object):
    def __init__(self, dut):
        self.dut = dut

        cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

        self.axi_master = AxiLiteMaster(
            AxiLiteBus.from_prefix(dut, "s_axi"),
            dut.clk,
            dut.rstn,
            reset_active_level=False,
        )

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


def load_tuning(color_temperature: float) -> tuple[float, float, list[float]]:
    """Red gain, blue gain and row-major CCM, interpolated at the colour temperature."""
    with open(TUNING_FILE, "rb") as handle:
        data = tomllib.load(handle)
    ct, r, b = np.reshape(data["awb"]["ct_curve"], (-1, 3)).T
    ccm_ct = [entry["ct"] for entry in data["ccms"]]
    ccms = np.array([entry["ccm"] for entry in data["ccms"]])
    return (
        1 / np.interp(color_temperature, ct, r),
        1 / np.interp(color_temperature, ct, b),
        [np.interp(color_temperature, ccm_ct, coefficient) for coefficient in ccms.T],
    )


@cocotb.test()
@pytest.mark.sim
async def test_isp(dut):
    """Try accessing the design."""

    tb = TB(dut)

    tb.set_idle_generator(generator=tb.random_pause)
    tb.set_backpressure_generator(generator=tb.random_pause)

    await tb.reset()

    # gains (r, b, g0, g1) and CCM are consecutive 16 bit Q4.12 fields from address 0
    rgain, bgain, ccm = load_tuning(COLOR_TEMPERATURE)
    for i, value in enumerate([rgain, bgain, 1.0, 1.0, *ccm]):
        await tb.axi_master.write(
            2 * i, (round(value * 4096) & 0xFFFF).to_bytes(2, byteorder="little")
        )

    # CFA orientation. CFA_BG=0, CFA_GB=1, CFA_GR=2, CFA_RG=3
    match int(dut.CFA_ORIENTATION.value):
        case 0:
            code = cv2.COLOR_BayerBGGR2BGR
        case 1:
            code = cv2.COLOR_BayerGBRG2BGR
        case 2:
            code = cv2.COLOR_BayerGRBG2BGR
        case _:
            code = cv2.COLOR_BayerRGGB2BGR

    pixel_bit_width = int(dut.PIXEL_BIT_WIDTH.value)
    decompand = int(dut.DECOMPAND_ENABLE.value)
    linear_bit_width = pixel_bit_width
    if decompand:
        linear_bit_width = int(dut.DECOMPAND_PIXEL_BIT_WIDTH.value)

    cam = Camera(
        width=128,
        height=128,
        bitwidth=linear_bit_width,
        color_temperature=COLOR_TEMPERATURE,
        code=code,
    )
    cfa = cam.reference()

    if linear_bit_width > 12:
        entries = [int(e, 16) for e in DECOMPAND_LUT_FILE.read_text().split()]
        linear = Decompand.decode(
            np.arange(2**12),
            entries,
            int(dut.DECOMPAND_BIN_SHIFT.value),
            linear_bit_width,
        )
        companded = np.searchsorted(linear, cfa, side="right") - 1
        cfa = companded if decompand else linear[companded]

    for img in range(0, 1):
        h = cfa.shape[0]
        w = cfa.shape[1]

        # loop over the image
        tuser = [1] * tb.axis_source.byte_lanes + [0]
        for y in range(0, h):
            frame = AxiStreamFrame(
                pack_buffer(
                    cfa[y, :].astype(np.uint32),
                    int(dut.PIXEL_PER_CYCLE.value),
                    pixel_bit_width,
                ),
                tuser=tuser,
            )
            await tb.axis_source.send(frame)
            # tuser should only be set for first line (signals start of frame)
            tuser = 0

        result = np.zeros((h - 4, 3 * (w - 4)), dtype=np.uint32)
        for y in range(0, h - 4):
            frame = await tb.axis_sink.recv()
            result[y, :] = unpack_buffer(
                frame.tdata,
                int(dut.PIXEL_PER_CYCLE.value),
                int(dut.COMPONENT_BIT_WIDTH.value),
                3,
            )
            print(
                "Completed frame " + str(img) + ", line " + str(y) + " of " + str(h - 4)
            )

        rgb = np.reshape(result, (h - 4, w - 4, 3))
        g = rgb[:, :, 0]
        b = rgb[:, :, 1]
        r = rgb[:, :, 2]
        rgb2 = np.zeros(rgb.shape)
        rgb2[:, :, 0] = b
        rgb2[:, :, 1] = g
        rgb2[:, :, 2] = r

        # TODO: check against reference implementation!

        cv2.imwrite("full_isp_" + str(img) + ".png", rgb2.astype(np.uint8))

    await Timer(20 * 10, unit="ns")


@pytest.mark.synth
def test_isp_synth(paramset: ParamSet):
    params: list[tuple[str, list[str | int]]] = [
        get_param("CFA_ORIENTATION", ParamSet.SIMFAST),
        get_param("MAX_RESOLUTION", paramset),
        get_param("PIXEL_PER_CYCLE", paramset),
        ("GAMMA_LUT_FILE", [str(get_rtl_path() / "lut.mem")]),
    ]

    rtl = Rtl(
        toplevel,
        sources,
        dict(params + [get_param("PIXEL_BIT_WIDTH", ParamSet.DEFAULT)]),
    )
    results = rtl.synthesize_all(family="xc7")

    rtl = Rtl(
        toplevel,
        sources,
        dict(
            params
            + [
                ("PIXEL_BIT_WIDTH", [12]),
                ("DECOMPAND_ENABLE", [1]),
                ("DECOMPAND_LUT_FILE", [str(DECOMPAND_LUT_FILE)]),
            ]
        ),
    )
    results |= rtl.synthesize_all(family="xc7")

    rtl.export_markdown_report("ISP", results)


@pytest.mark.sim
def test_isp_sim(paramset: ParamSet):
    pictures = []
    # without decompand, with it, and with the decompanded frame as input
    for pixel_bit_width, decompand_enable in [(12, 0), (12, 1), (24, 0)]:
        rtl = Rtl(
            toplevel,
            sources,
            dict(
                [
                    # get_param("CFA_ORIENTATION", ParamSet.SIMFAST),
                    ("CFA_ORIENTATION", [3]),
                    get_param("MAX_RESOLUTION", paramset),
                    get_param("PIXEL_PER_CYCLE", paramset),
                    ("PIXEL_BIT_WIDTH", [pixel_bit_width]),
                    ("DECOMPAND_ENABLE", [decompand_enable]),
                    (
                        "DECOMPAND_LUT_FILE",
                        ['"' + str(DECOMPAND_LUT_FILE) + '"'],
                    ),
                    ("GAMMA_LUT_FILE", ['"' + str(get_rtl_path() / "lut.mem") + '"']),
                ]
            ),
        )

        rtl.simulate_all("tb.test_isp, ", waves=False)

        pictures.append(
            [
                cv2.imread(str(Path(rtl.get_build_dir(params)) / "full_isp_0.png"))
                for params in rtl.get_all_param_combinations()
            ]
        )

    np.testing.assert_array_equal(pictures[1], pictures[2])
