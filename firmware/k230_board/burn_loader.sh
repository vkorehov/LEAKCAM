#!/bin/sh
# Build the LEAKCAM burn loader: the U-Boot that k230_flash_cli sends to the K230's boot ROM to write the SPI NAND.
#   firmware/k230_board/burn_loader.sh [SDK_DIR]      -> $SDK/output/leakcam_burn_loader/u-boot.bin
# Why our own: the loader inside k230_flash_cli v0.0.8 cannot write a part with spare bytes longer than one USB
# chunk (uboot/kburn_oob.py, tests/test005 HISTORY 2026-12-20), and it prints on UART0, which rev 1 cannot read.
# U-Boot's USB start also leaves the bus for only 20 us, which the bench host (Mac M3 + VM) answers with a full-speed
# loader that fails in two ways (uboot/burn_board.py part 3: 300 ms).
# Needs install.sh run first (the ns16550 UART1 clock patch and the SPI delay step patch are in the same tree).
set -e
SDK=${1:-$HOME/k230_rtos_sdk}
HERE=$(cd "$(dirname "$0")" && pwd)
UB=$SDK/src/uboot/uboot
OUT=$SDK/output/leakcam_burn_loader
TC=${SDK_TOOLCHAIN_DIR:-$HOME/.kendryte/k230_toolchains}
grep -q 'LEAKCAM: UART1 clock' "$UB/drivers/serial/ns16550.c" || { echo "burn_loader.sh: run install.sh first" >&2; exit 1; }
cp "$HERE/uboot/configs/k230d_leakcam_burn_defconfig" "$UB/configs/"
cp "$HERE/uboot/dts/k230d_leakcam_burn.dts" "$UB/arch/riscv/dts/"
grep -q 'k230d_leakcam_burn.dtb' "$UB/arch/riscv/dts/Makefile" || \
    sed -i 's|^dtb-$(CONFIG_TARGET_K230_BURNTOOL) += k230_burntool_spi_nand.dtb.*|&\ndtb-$(CONFIG_TARGET_K230_BURNTOOL) += k230d_leakcam_burn.dtb # LEAKCAM burn loader|' "$UB/arch/riscv/dts/Makefile"
grep -q 'k230d_leakcam_burn.dtb' "$UB/arch/riscv/dts/Makefile" || { echo "burn_loader.sh: dts Makefile not patched" >&2; exit 1; }
python3 "$HERE/uboot/kburn_oob.py" "$UB"
python3 "$HERE/uboot/burn_board.py" "$UB"
CC=$TC/Xuantie-900-gcc-linux-5.10.4-glibc-x86_64-V2.6.0/bin/riscv64-unknown-linux-gnu-
mkdir -p "$OUT"
docker run --rm --name leakcam_burn_loader --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$SDK:$SDK" -v "$TC:$TC" -w "$UB" \
    k230-rtos-sdk-build:arm64-x86tc sh -c "set -e
        make k230d_leakcam_burn_defconfig ARCH=riscv CROSS_COMPILE=$CC O=$OUT
        make -C $OUT ARCH=riscv CROSS_COMPILE=$CC -j${NCPUS:-4}" > "$OUT/build.log" 2>&1 || { tail -30 "$OUT/build.log" >&2; echo "burn_loader.sh: build FAILED" >&2; exit 1; }
ls -l "$OUT/u-boot.bin"
