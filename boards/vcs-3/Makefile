# SPDX-FileCopyrightText: Copyright (c) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2026 Brian Wiec (AMD)
# SPDX-FileCopyrightText: Copyright (c) 2026 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

########### User Options ############
export BOARD ?= vcs3_camera
export PLNX_TMPDIR ?=
#####################################

export VIVADO_PROJ_NAME = proj_$(BOARD)_$(TOPOLOGY)
PLATFORM = vcs3
VERSION  = 2026_2
VER      = 2026.2
TOPOLOGY := baseline

.PHONY: all
all: sw ## Builds entire firmware package

.PHONY: check_env
check_env:
ifneq ($(TOPOLOGY), $(filter $(TOPOLOGY), baseline))
	$(error TOPOLOGY is $(TOPOLOGY) but must be one of: baseline)
endif

ifneq ($(BOARD), $(filter $(BOARD), vcs3_camera))
	$(error BOARD is $(BOARD) but must be one of: vcs3_camera)
endif

.PHONY: hw
hw: check_env ## Generate Vivado project
	$(MAKE) -C hw project

.PHONY: bitstream
bitstream: check_env ## Run Vivado implementation to generate bitstream
	$(MAKE) -C hw bitstream

.PHONY: xsa
xsa: check_env ## Export hardware to generate XSA file
	$(MAKE) -C hw xsa

.PHONY: sw
sw: xsa ## Build Yocto image from the exported XSA
	$(MAKE) -C sw build BOARD=$(BOARD) TOPOLOGY=$(TOPOLOGY) VIVADO_PROJ_NAME=$(VIVADO_PROJ_NAME)

.PHONY: open_hw_gui
open_hw_gui: hw ## Open Vivado project GUI for debugging
	$(MAKE) -C hw open_proj_gui

.PHONY: clean_hw
clean_hw: ## Clean Vivado build
	$(MAKE) -C hw clean

.PHONY: clean_sw
clean_sw: ## Clean Yocto image build (skipped if Yocto not initialised)
	if [ -f sw/yocto/edf-init-build-env ]; then $(MAKE) -C sw clean; fi

.PHONY: clean
clean: clean_hw clean_sw ## Clean everything

DATE := $(shell date +%Y_%m_%d)
.PHONY: archive
archive: clean ## Create a .zip of this project
	$(eval HASH=$(shell git rev-parse --short=7 HEAD))
	cd ..
	zip -r $(DATE)_$(PLATFORM).$(HASH).zip $(PLATFORM) \
		-x $(shell basename $(CURDIR))/.vscode/\*

.PHONY: help
help: ## Print this message
	echo ""
	echo "vcs3_camera - Sundance VCS-3 reference platform enabling MIPI cameras"
	echo ""
	echo "Environment Variables"
	printf "\033[31m%44s\033[0m - %s\n" "baseline" "Baseline camera display"

	echo ""
	echo "Targets"
	grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-30s\033[0m %s\n", $$1, $$2}'
	echo ""
