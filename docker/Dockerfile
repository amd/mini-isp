# SPDX-FileCopyrightText: Copyright (c) 2025-26 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-FileCopyrightText: Copyright (c) 2025-26 Timor Knudsen (AMD)

# SPDX-License-Identifier: MIT

###############################################################################
## Base image                                                                ##
###############################################################################
FROM ubuntu:26.04 AS base

# Rootless podman without subuid/subgid maps one user ID only: apt cannot drop privileges and chown to other IDs fails
RUN if [ "$(awk '{n += $3} END {print n}' /proc/self/uid_map)" = "1" ]; then \
        touch /etc/container-single-uid \
        && printf '%s\n' 'APT::Sandbox::User "root";' \
            'DPkg::Path "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin";' \
            > /etc/apt/apt.conf.d/99single-uid \
        && for tool in chown chgrp; do \
            printf '#!/bin/sh\n/usr/bin/%s "$@" || true\n' "$tool" > /usr/local/bin/$tool \
            && chmod +x /usr/local/bin/$tool; \
        done; \
    fi

###############################################################################
## Build Verilator                                                           ##
###############################################################################
FROM base AS build-verilator

ARG DEBIAN_FRONTEND=noninteractive

ARG VERILATOR_VERSION=v5.054

ENV TZ=Europe/Berlin

RUN apt-get update; apt-get --no-install-recommends -y install \
        autoconf \
        bison \
        build-essential \
        ca-certificates \
        ccache \
        curl \
        flex \
        g++ \
        git \
        help2man \
        libfl2 \
        libfl-dev \
        libgoogle-perftools-dev \
        mold \
        numactl \
        perl \
        perl-doc \
        python3 \
        zlib1g \
        zlib1g-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# build verilator from source
RUN git clone --branch "$VERILATOR_VERSION" --depth 1 https://github.com/verilator/verilator \
    && cd verilator \
    && autoconf \
    && ./configure \
    && make -j "$(nproc)" \
    && make DESTDIR=/tmp/verilator install

###############################################################################
## Final image                                                               ##
###############################################################################
FROM base

ARG USERNAME=vscode
ARG USER_UID=1000
ARG USER_GID=$USER_UID

ARG DEBIAN_FRONTEND=noninteractive

ENV TZ=Europe/Berlin
ENV TERM=xterm-256color

RUN apt-get update; apt-get --no-install-recommends -y install \
        build-essential \
        ca-certificates \
        ccache \
        curl \
        g++ \
        git \
        help2man \
        libfl2 \
        libfl-dev \
        libgoogle-perftools-dev \
        libllvm21 \
        locales \
        make \
        mold \
        numactl \
        openssh-client \
        perl \
        perl-doc \
        python3 \
        python3-dev \
        python3-pip \
        python-is-python3 \
        sudo \
        zlib1g \
        zlib1g-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# remove default user and add vscode user (an alias of root when only one user ID is mapped)
RUN userdel -r ubuntu || true \
    && if [ -e /etc/container-single-uid ]; then USER_UID=0; USER_GID=0; fi \
    && groupadd --non-unique --gid $USER_GID $USERNAME \
    && useradd --non-unique --uid $USER_UID --gid $USER_GID -s /bin/bash -m $USERNAME \
    && echo $USERNAME ALL=\(root\) NOPASSWD:ALL > /etc/sudoers.d/$USERNAME \
    && chmod 0440 /etc/sudoers.d/$USERNAME

# Install Verilator
COPY --from=build-verilator /tmp/verilator /

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

# set locale
RUN sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen \
    && locale-gen

ENV LANG en_US.UTF-8
ENV LANGUAGE en_US:en
ENV LC_ALL en_US.UTF-8

# create working directory
RUN mkdir -p /workspaces \
    && chown vscode:vscode /workspaces
WORKDIR /workspaces

# Change user
USER vscode

# Install dependencies
COPY pyproject.toml uv.lock /workspaces/

ENV UV_PROJECT_ENVIRONMENT="/workspaces/.venv"
RUN uv sync --frozen --no-install-project \
    && rm /workspaces/pyproject.toml /workspaces/uv.lock

# set colorful prompt
RUN echo "PS1='\e[92m\u\e[0m@\e[94m\h\e[0m:\e[35m\w\e[0m# '" >> ~/.bashrc
