#!/bin/sh
# Flash the LEAKCAM K230 image to the SPI NAND over USB-C 1: erase, then write.
#   firmware/k230_board/flash_nand.sh [SDK_DIR]
# The K230 is put into its ROM's USB boot (29f1:0230) and switched off afterwards by the BL616, product or test
# firmware alike (tools/power-bringup/k230_usb_boot.py; the product's `k230 usbboot`, 2026-11-05).
# The burn loader is ours (burn_loader.sh -> $SDK/output/leakcam_burn_loader/u-boot.bin): the one inside
# k230_flash_cli v0.0.8 fails on /bin and /sdcard, parts with spare bytes longer than one USB chunk ("write failed
# @ 128832", 2026-12-20, tests/test005 HISTORY).
# The whole image range (0 .. 248M) is erased first: blocks an image does not cover would stay, and UFFS rejects a
# partition with leftover blocks (rev 1, 2026-10-18).
# k230_flash_cli is x86-64 only: it runs in the K230 build container. --network host and /run/udev
# let libusb see the K230 re-enumerate as the loader (the VMware host passes it to Linux by itself since 2026-10-24).
set -e
SDK=${1:-$HOME/k230_rtos_sdk}
B=$SDK/tools/k230_flash/bin
O=$SDK/output/k230d_rtos_leakcam_defconfig
IMG=$O/LEAKCAM_K230D_rtsmart_local_nncase_v2.11.0.kdimg
LDR=$SDK/output/leakcam_burn_loader/u-boot.bin
[ -f "$LDR" ] || { echo "flash_nand.sh: no burn loader, run burn_loader.sh first" >&2; exit 1; }
# k230_flash_cli exits 0 when a write fails ("Write ... failed.", rev 1 2026-10-21: board lost power mid-write) and
# when it never finds the loader (it waits for it on the boot ROM's USB port path, "No devices found. Polling...",
# until the timeout: 2026-12-20 the erase was skipped that way and the script still said "flashed"). So each step
# must also show its own end: run <what the log must hold> <flasher arguments>.
# A "usb bulk read data failed ... TIMEOUT" during the long erase is normal: the erase still ends "done".
run() {
    need=$1; shift
    log=$(mktemp)
    docker run --rm --network host --privileged -v /dev/bus/usb:/dev/bus/usb -v /run/udev:/run/udev:ro \
        -v "$B:$B" -v "$O:$O" -v "$LDR:$LDR:ro" -w "$O" -e LD_LIBRARY_PATH="$B" k230-rtos-sdk-build:arm64-x86tc \
        timeout 200 "$B/k230_flash_cli" -m SPI_NAND --custom-loader --loader-file "$LDR" "$@" 2>&1 | tee "$log"
    if grep -q -E "^(Write|Erase) .* failed" "$log"; then rm -f "$log"; echo "flash_nand.sh: FAILED" >&2; exit 1; fi
    if ! tr '\r' '\n' < "$log" | grep -q -E "$need"; then
        n=$(tr '\r' '\n' < "$log" | grep -c "No devices found")
        rm -f "$log"
        echo "flash_nand.sh: FAILED: the step did not end with /$need/ ($n x \"No devices found\": the loader not seen)" >&2
        exit 1
    fi
    rm -f "$log"
}
python3 "$(dirname "$0")/check_pad_voltage.py" "$O/uboot/spl/u-boot-spl.bin" "$O/uboot/u-boot.bin"
PB=$(dirname "$0")/../../tools/power-bringup
# the ROM often does not show up on USB at the first try after a flash that failed (2026-12-20, tests/test003
# HISTORY): off and on again, 3 tries
n=0
until python3 "$PB/k230_usb_boot.py" on; do
    n=$((n + 1)); [ $n -lt 3 ] || { echo "flash_nand.sh: no K230 ROM on USB" >&2; exit 1; }
    python3 "$PB/k230_usb_boot.py" off || true
done
run "^Erase 0x00000000 to 0x0F800000 done" --erase-medium --erase-address 0 --erase-size 0xF800000
# the boot table is the last part written
run "\\[TOC\\]_0x000e0000.bin to 0x000E0000" -f "$IMG"
python3 "$PB/k230_usb_boot.py" off
echo "flashed $IMG; the K230 is off (it boots from NAND at the next session)"
