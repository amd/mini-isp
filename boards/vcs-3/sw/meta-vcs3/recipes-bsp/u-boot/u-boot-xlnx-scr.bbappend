# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI:append = " file://edf-linux-full-cmdline-mmc-boot.cmd"
UBOOT_XLNX_BOOT_SCR = "edf-linux-full-cmdline-mmc-boot.cmd"
