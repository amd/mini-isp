/*
 * SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
 * SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)
 *
 * SPDX-License-Identifier: GPL-2.0-only
 *
 * Mini-ISP V4L2 controls, for the driver and for applications
 *
 */

#ifndef MINI_ISP_H
#define MINI_ISP_H

#include <linux/v4l2-controls.h>

/*
 * The controls of the Mini-ISP sub-device. All are integer controls in the
 * units of the registers. Controls set with one VIDIOC_S_EXT_CTRLS call are
 * written to the registers together; the hardware applies its registers at the
 * start of the next frame.
 *
 * Black level: subtracted from the raw pixels, 0 to 65535.
 *
 * Gains: applied to the raw pixels after the black level, one per colour of
 * the Bayer pattern. Green-red is the green on the lines with red pixels,
 * green-blue the green on the lines with blue pixels. Unsigned fixed point
 * with 12 fractional bits, 0 to 65535: MINI_ISP_GAIN_ONE is 1.0.
 *
 * Colour correction matrix: applied after demosaicing. MINI_ISP_CID_CCM_xy is
 * the weight of input component y in output component x, so
 *
 *   R' = (RR * R + RG * G + RB * B) / MINI_ISP_CCM_ONE
 *   G' = (GR * R + GG * G + GB * B) / MINI_ISP_CCM_ONE
 *   B' = (BR * R + BG * G + BB * B) / MINI_ISP_CCM_ONE
 *
 * Signed fixed point with 12 fractional bits, -32768 to 32767.
 */
#define MINI_ISP_CID_BASE (V4L2_CID_USER_BASE + 0x1f00)

#define MINI_ISP_CID_BLACK_LEVEL (MINI_ISP_CID_BASE + 0)
#define MINI_ISP_CID_GAIN_RED (MINI_ISP_CID_BASE + 1)
#define MINI_ISP_CID_GAIN_GREEN_RED (MINI_ISP_CID_BASE + 2)
#define MINI_ISP_CID_GAIN_GREEN_BLUE (MINI_ISP_CID_BASE + 3)
#define MINI_ISP_CID_GAIN_BLUE (MINI_ISP_CID_BASE + 4)
#define MINI_ISP_CID_CCM_RR (MINI_ISP_CID_BASE + 5)
#define MINI_ISP_CID_CCM_RG (MINI_ISP_CID_BASE + 6)
#define MINI_ISP_CID_CCM_RB (MINI_ISP_CID_BASE + 7)
#define MINI_ISP_CID_CCM_GR (MINI_ISP_CID_BASE + 8)
#define MINI_ISP_CID_CCM_GG (MINI_ISP_CID_BASE + 9)
#define MINI_ISP_CID_CCM_GB (MINI_ISP_CID_BASE + 10)
#define MINI_ISP_CID_CCM_BR (MINI_ISP_CID_BASE + 11)
#define MINI_ISP_CID_CCM_BG (MINI_ISP_CID_BASE + 12)
#define MINI_ISP_CID_CCM_BB (MINI_ISP_CID_BASE + 13)

#define MINI_ISP_GAIN_ONE 4096
#define MINI_ISP_CCM_ONE 4096

#endif /* MINI_ISP_H */
