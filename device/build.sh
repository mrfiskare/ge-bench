#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds the device helpers into target/device with installed VitaSDK and PSPDEV toolchains.
set -eu
cd "$(dirname "$0")/.."
export VITASDK="${VITASDK:-/usr/local/vitasdk}" PSPDEV="${PSPDEV:-/usr/local/pspdev}"
export PATH="$VITASDK/bin:$PSPDEV/bin:$PATH"
OUT="$PWD/target/device"
mkdir -p "$OUT/env" "$OUT/psp"

arm-vita-eabi-gcc -std=c11 -O2 -Wall -Wextra -Werror device/envprobe/main.c -Wl,-q -o "$OUT/env/probe.elf" \
    -ltaihen_stub -lSceGxm_stub -lSceSysmem_stub -lScePower_stub -lSceLibKernel_stub -lSceKernelModulemgr_stub \
    -lSceKernelThreadMgr_stub -lSceProcessmgr_stub -lSceIofilemgr_stub
vita-elf-create "$OUT/env/probe.elf" "$OUT/env/probe.velf"
vita-make-fself -c "$OUT/env/probe.velf" "$OUT/env/eboot.bin"
vita-mksfoex -s TITLE_ID=VITACT001 -s APP_VER=01.00 'ge-bench env' "$OUT/env/param.sfo"
vita-pack-vpk -s "$OUT/env/param.sfo" -b "$OUT/env/eboot.bin" "$OUT/envprobe.vpk"

for part in scene autoboot; do
    rm -rf "$OUT/psp/$part"
    cp -r "device/$part" "$OUT/psp/$part"
    make -s -C "$OUT/psp/$part"
done
cp "$OUT/psp/scene/EBOOT.PBP" "$OUT/psp/autoboot/gebench_boot.prx" "$OUT/"
ls -l "$OUT"/*.vpk "$OUT"/*.PBP "$OUT"/*.prx
