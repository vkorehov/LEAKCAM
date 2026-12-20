# LEAKCAM firmware: build and flash, from an empty machine

The board carries two independent firmwares:

| Chip | Firmware | Source here | SDK | Flashed through |
|---|---|---|---|---|
| K230D (U3) | SPL + RT-Smart kernel + `leakcam_agent` / `leakcam_wake` / `leakcam_hist` / `leakcam_stream`, one `.kdimg` for the SPI NAND (U16 W25N02KV) | `k230_board/`, `k230_agent/`, `k230_capture/` | `kendryte/k230_rtos_sdk` (CanMV manifest) | USB-C 1, K230 boot ROM USB mode, `k230_flash` |
| BL616 (U11 Ai-M62-CBS) | power manager, leak/humidity wake, Wi-Fi bridge to the K230 (SDIO), BLE provisioning | `bl616/` | `bouffalolab/bouffalo_sdk` | PR1 pads (USB D+/D-, BOOT, EN), `BLFlashCommand` |

Flash the BL616 first: it owns the K230's power (K230_PWR, K230_RSTN), and a blank BL616 keeps the
K230 off.

There is one build of each, with no variants. The K230 image boots in one way (ROM -> SPL ->
RT-Smart, described below).

## 1. Host

The build host is Linux on **arm64** (the reference machine: Ubuntu 24.04 aarch64, 5 cores). An
x86-64 Linux host also works, with the same steps.

- **Docker**, with your user in the `docker` group.
- **qemu binfmt for x86-64**, arm64 hosts only: `sudo apt install qemu-user-static binfmt-support`.
  Check that `/proc/sys/fs/binfmt_misc/qemu-x86_64` exists and its flags include `F`. The SDK's RISC-V
  toolchains and prebuilt host tools exist only as x86-64 binaries.
- **git, python3, curl.**
- **About 25 GB of disk**: SDK checkout 9 GB, toolchains 3 GB, one build output 10 GB.

## 2. K230: RT-Smart image

### 2.1 Get the SDK (once)

```
mkdir -p ~/k230_rtos_sdk && cd ~/k230_rtos_sdk
curl -fsSL https://raw.githubusercontent.com/canmv-k230/git-repo/main/repo -o ~/bin/repo && chmod +x ~/bin/repo
repo init -u https://github.com/canmv-k230/manifest -b master --repo-url=https://github.com/canmv-k230/git-repo.git \
     -g sdk_super,sdk,sdk-common,sdk-special --depth=1 --no-clone-bundle
repo sync -c --no-tags -j4
```

Tested revisions (2026-09-24):

| Tree | Revision |
|---|---|
| k230_rtos_sdk | 4162ec7 |
| rtsmart | 6cb12a8 |
| u-boot | c096dae |
| mpp | 2db9fbf |

A newer sync can move files that `install.sh` patches. If it complains, check out these
revisions.

### 2.2 Build container (once)

```
LEAKCAM=~/k230d-hw/LEAKCAM            # this repository
cp $LEAKCAM/firmware/k230_board/docker/leakcam_docker_build.sh ~/k230_rtos_sdk/
mkdir -p ~/k230_rtos_sdk/leakcam_docker && cp $LEAKCAM/firmware/k230_board/docker/Dockerfile ~/k230_rtos_sdk/leakcam_docker/
cd ~/k230_rtos_sdk
./leakcam_docker_build.sh dl_toolchain      # builds the image on first use, then installs the toolchains
```

- **The image.** `k230-rtos-sdk-build:arm64-x86tc` is native arm64 Debian with amd64 runtime
  libraries. make, python, scons and bison run natively; the x86-64 toolchains run through qemu.
  A plain `linux/amd64` container does not work under qemu-user: bison/m4 crash.
- **The toolchains.** They go to `~/.kendryte/k230_toolchains` on the host, which is bind-mounted
  into the container, so they survive image rebuilds.
- **Running commands.** `./leakcam_docker_build.sh --shell` opens a shell in the container, and
  `--rebuild-image` rebuilds the image.

### 2.3 Install the LEAKCAM board into the SDK

```
$LEAKCAM/firmware/k230_board/install.sh ~/k230_rtos_sdk
```

**Rerun it after every change in `k230_board/`.** It is idempotent. It does
the following:

1. **Pin files.** Runs `pins.py`, which regenerates the RT-Smart pin mux and the U-Boot pin
   `.dtsi` from the one pin table.
2. **Board files.** Copies the board folder, the defconfigs and the U-Boot device tree.
3. **Board registration.** Adds the board to `boards/Kconfig` and the dtb to U-Boot's dts Makefile.
4. **UFFS patch.** Patches the RT-Smart NAND glue so UFFS gets 64 spare bytes; see
   `k230_board/README.md`.
5. **Stale object.** Deletes the stale `pinmux.o`, which scons does not rebuild when the pin table
   changes.

### 2.4 Build

The programs on /sdcard/app come from test_install.sh, which runs install.sh first and also builds the BL616 test
firmware (the first product's apps are in attic/firmware and are not built; the test image carries its own copy in
tests/firmware/k230_apps):

```
$LEAKCAM/tests/firmware/test_install.sh ~/k230_rtos_sdk    # install.sh, apps + test tools, the full build, BL616 test firmware
```

Or by hand:

```
cd ~/k230_rtos_sdk
./leakcam_docker_build.sh k230d_rtos_leakcam_defconfig     # select the board (once, or after install.sh changed the defconfig)
./leakcam_docker_build.sh log                              # full build, log in log.txt
```

- **Time.** A clean build takes about 4 minutes on the 5-core arm64 host; a rebuild after an app
  change takes about 1 minute.
- **Exit status.** `log` exits with make's status, unlike the SDK's own `make log`, which always
  exits 0.

Output in `output/k230d_rtos_leakcam_defconfig/`:

| File | What |
|---|---|
| `LEAKCAM_K230D_rtsmart_local_nncase_v2.11.0.kdimg` (78 MB) | the image to flash |
| `...kdimg.gz` | same, compressed |
| `uboot/spl/u-boot-spl.bin`, `uboot/u-boot.bin` | SPL and U-Boot, for the pad check |
| `opensbi/opensbi_rtt_system.bin` | OpenSBI + RT-Smart kernel, what slots A and B hold |
| `bin.uffs`, `sdcard.uffs` | the two UFFS filesystems |

### 2.5 Check the image before flashing

```
python3 $LEAKCAM/firmware/k230_board/check_pad_voltage.py \
    output/k230d_rtos_leakcam_defconfig/uboot/spl/u-boot-spl.bin output/k230d_rtos_leakcam_defconfig/uboot/u-boot.bin
```

**Both must say `64 pads checked, OK`.** The check decodes the pad registers (MSC = 1.8 V/3.3 V
mode) from the device trees inside the binaries and compares them with the bank voltages of the
board.

**Never flash an SPL that fails this check.** Every LEAKCAM bank is 3.3 V except the fixed 1.8 V
IO0/IO1, and a pad set to 1.8 V mode on a 3.3 V bank can damage the chip. Canaan's prebuilt EVB
SPI-NAND SPL fails it on 50 of 64 pads, which is why the port builds SPL and U-Boot from source.

### 2.6 What is in the image (NAND layout, 256 MiB)

| Offset | Size | Partition | Contents |
|---|---|---|---|
| 0 | 512K | spl_a | SPL, read by the boot ROM |
| 512K | 384K | spl_b | SPL copy; the ROM tries it if spl_a is bad |
| 896K (0xe0000) | 128K | TOC | partition table the SPL reads (below) |
| 1M | 256K | ota_meta | A/B slot records, two copies (empty = boot slot A) |
| 2M | 2M | uboot | U-Boot, fallback only |
| 4M | 512K | uboot_env | U-Boot environment |
| 5M | 20M | rtt_a | OpenSBI + RT-Smart, slot A |
| 25M | 20M | rtt_b | the same, slot B |
| 48M | 8M | bin | UFFS `/bin`: ISP tuning files (3.3 MB) |
| 56M | 16M | (free) | unused |
| 72M | 32M | sdcard | UFFS `/sdcard`: `/sdcard/app/leakcam_*`, image history (`/sdcard/leakcam`) |
| 104M | 152M | (free) | bad-block reserve |

**Boot:**
1. **Boot ROM.** Straps BOOT0 = 1, BOOT1 = 0 select SPI NAND. The ROM loads the SPL into SRAM.
2. **SPL.** Trains DDR, sets the pad mux and voltages, then reads the TOC. It picks the slot from
   `ota_meta` (A when that is empty), loads the image from `rtt_a` or `rtt_b`, and starts it on
   the big core. If that slot does not load, it tries the other one.
3. **OpenSBI, then RT-Smart.** The kernel mounts `/bin` and `/sdcard`.
4. **U-Boot fallback.** U-Boot runs only if the TOC is missing or neither slot loads; it then
   boots slot A.

**TOC entries.** Each is 64 bytes: name, offset, size, `load`, `boot`. rtt_a and rtt_b carry
`load = 1`, `boot = 0x3` (bit 0 = boot this, bits 1-2 = core 1, the big core). The load address
comes from the image header inside the slot.

## 3. K230: flashing over USB

### 3.1 Tool and burn loader

`k230_flash_cli` (SDK `tools/k230_flash/bin`, x86-64 only) sends a loader to the K230's boot ROM over USB; the loader
is a U-Boot that runs in the chip's SRAM and writes the NAND. [k230_board/flash_nand.sh](k230_board/flash_nand.sh)
runs the tool in the build container (qemu on the arm64 bench host), with `--network host` and `/run/udev` so libusb
sees the K230 come back as the loader. USB access: `/etc/udev/rules.d/99-leakcam.rules` (copy in
tools/power-bringup).

**The loader is ours**, built once per SDK tree after install.sh:

```
$LEAKCAM/firmware/k230_board/burn_loader.sh ~/k230_rtos_sdk     # -> output/leakcam_burn_loader/u-boot.bin
```

It is the SDK U-Boot's burn tool (`k230d_leakcam_burn_defconfig`, `k230d_leakcam_burn.dts`) with two patch scripts.
Why each change exists (all found 2026-12-20, tests/test005 HISTORY.md; the loader inside `k230_flash_cli` v0.0.8
could not flash this image on the bench host any more):

| Change | Script | Without it |
|---|---|---|
| 300 ms off the USB bus before the loader's device appears | burn_board.py | U-Boot's 20 us is no disconnect for the host after the ROM's device: the loader enumerated at **full speed**. Then records of /bin and /sdcard arrive cut mid-way, and the VM puts the loader on another virtual hub than the ROM, where the flasher does not look for it |
| Memory from the device tree, no DDR probe | burn_board.py | the SDK's `dram_init()` writes to untrained DDR: the loader never starts |
| UART1 clocks on, console `uart1:2000000n8` | burn_board.py, dts | no console: the ROM leaves the clocks gated, and rev 1 cannot read UART0 |
| Loader version 1 answered, 32-byte write command taken | kburn_oob.py | the flasher sends the part's flag (spare bytes) only to version 1 |
| A record cut by a USB chunk's end is kept for the next chunk | kburn_oob.py | a spare-area part longer than one chunk fails (also at full speed) |
| UFFS tags placed in the kernel's spare layout (12 bytes from offset 4 of each 16) | kburn_oob.py | U-Boot's layout starts at offset 2: files written, both file systems mount empty |
| Block erased when the write reaches it, bad blocks skipped and named | kburn_oob.py | stale blocks; a silent skip |
| Every written page read back; blocks marked bad listed (twice) | kburn_oob.py | a marginal read or write path goes unseen |

The loader's console (each part's request, totals, every skipped block, failed erase or wrong read-back) is on
`/dev/ttyACM1`: the BL616 forwards the K230's UART1 in `k230 usbboot` too (k230_session_listen). Read it first when a
flash fails; the flasher's log shows the loader's error code (`WRITE ERROR, 0xE1..0xE8`, kburn_oob.py).

### 3.2 Getting the K230 into USB mode

USB mode comes from the boot ROM itself: with BOOT1 high it tries an SD card, finds none and waits on USB
(`29f1:0230`, "K230 USB Boot Device"). **Only USB-C 1 carries the K230 USB data lines.**

`tools/power-bringup/k230_usb_boot.py on|off` does it through whichever BL616 firmware runs (the product's
`k230 usbboot | off`, the test firmware's `pt_boot1 high` + `pt_on` + `pt_run`); flash_nand.sh calls it. By hand on a
board without BL616 firmware: short B1_P/B1_N while the K230 powers up.

**The K230 has power only when the BL616 turns it on.** A board whose BL616 is blank keeps the
K230 off and in reset (R19 pulls K230_PWR low, Q4 holds RSTN). So flash the BL616 first (section 4).

### 3.3 Flash

```
$LEAKCAM/firmware/k230_board/flash_nand.sh ~/k230_rtos_sdk
```

- **What it does.** The pad check, the K230 into USB boot, then two flasher runs: erase 0 .. 248M, and write every
  partition of the `.kdimg` at its offset (the boot table last). 30 s in all (erase 8 s, write 20 s). Then `k230 off`.
- **Each step must show its end** (the erase's "done", the boot table's write): the flasher exits 0 when a write
  fails and when it never finds the loader, so the script checks the log and fails otherwise.
- **Why the erase.** Blocks an image does not cover would stay; UFFS then finds leftover blocks and refuses the
  partition (rev 1, `tests/test007-rtsmart-boot`).
- **Afterwards.** On USB power the product BL616 firmware starts the K230 again by itself (from NAND); with the
  test firmware: `pt_boot1 low`, `pt_on`, `pt_run`.
- **If a USB tool misbehaves on a new host:** `journalctl -k | grep "top speed"` (a device at full speed that should
  be high speed) and the device's port path first. The bench Mac changed between 2026-11-20 and 2026-12-20.

### 3.4 First boot, on the console

The K230 console is the BL616's second USB port ([CONSOLE.md](CONSOLE.md)): PR1 gives `/dev/ttyACM0` (BL616 shell) and `/dev/ttyACM1` (K230
console, `/dev/serial/by-id/...-if02`), one VMware click for both; it stays while the K230 is power-cycled. The K230's
console runs on UART1 at 2 Mbaud from the first SPL line (SPL, OpenSBI and the kernel's link_mux, shared with the
link frames), the BL616 forwards it. Only the BootROM's own lines (errors, USB boot) stay on UART0 (USB-C 2, CH340X
`/dev/ttyUSB0`, 115200). Expect this order:

1. SPL banner and DDR training.
2. `k230_read_toc`, then slot A loading.
3. The OpenSBI banner.
4. The RT-Smart `msh />` prompt.
5. `ls /sdcard/app` (test image, tests/firmware/test_install.sh) lists `leakcam_agent`, `leakcam_wake`,
   `leakcam_hist`, `leakcam_stream`, `leakcam_change.kmodel` and the test tools.

**Not yet verified on hardware:**
- that the ROM reads the NAND on the 3.3 V bank;
- DDR training on this board;
- that the loader recognises the W25N02KV (JEDEC EF AA 22). If `k230_flash` stops at the NAND
  probe, the loader must be rebuilt from our U-Boot.

## 4. BL616 firmware

### 4.1 SDK and toolchain (once)

```
cd ~/k230d-hw                                            # next to LEAKCAM: the Makefile expects ../../../bouffalo_sdk
git clone --depth 1 https://github.com/bouffalolab/bouffalo_sdk.git
git clone --depth 1 https://github.com/bouffalolab/toolchain_gcc_t-head_linux.git
export PATH=$PWD/toolchain_gcc_t-head_linux/bin:$PATH    # riscv64-unknown-elf-gcc
```

The T-Head toolchain is x86-64 only. On the arm64 host it runs through qemu, but it needs the
amd64 runtime libraries, so build inside the K230 build container (section 2.2):

```
cd ~/k230d-hw/LEAKCAM/tests/firmware/bl616_powertest
docker run --rm --user $(id -u):$(id -g) -e HOME=/tmp \
    -e PATH=$HOME/k230d-hw/toolchain_gcc_t-head_linux/bin:/usr/bin:/bin \
    -v $HOME/k230d-hw:$HOME/k230d-hw -w $PWD k230-rtos-sdk-build:arm64-x86tc make -j5
```

### 4.2 Build

The firmware built today is the BL616 **test firmware** (tests/firmware/bl616_powertest; the first product
application is in attic/firmware and is not built). `make` runs the build in the container by itself on an arm64 host
([bl616/host.mk](bl616/host.mk)); CHIP=bl616 BOARD=bl616dk are the defaults. The firmware lands in
`build/build_out/bl616_powertest_bl616.bin`. `defconfig` moves the SDK
console to USB CDC, because GPIO21/22 are the K230 link. That option needs the SDK shell,
FreeRTOS and CherryUSB's CDC-ACM class; if any is missing Kconfig drops it without a word and
the console falls back to UART0 on the link pins. Check `build/generated/autoconfig.h` for
`CONFIG_BSP_CONSOLE_USB_CDC 1` after changing the defconfig.

### 4.3 Flash through PR1

PR1 is on the bottom side: pad 1 D+, pad 2 D-, pad 3 GND, pad 4 AI_BOOT, pad 5 AI_EN, pad 6 3V3_SLEEP.

1. Power the board from the battery or USB-C 1; PR1's 3V3_SLEEP is an output, not a supply input.
2. Wire a USB cable's D+/D-/GND to pads 1-3.
3. `make flash` (arm64 host: in the build container, [bl616/host.mk](bl616/host.mk)). While a firmware's USB console
   (ffff:ffff) runs, [bl616_isp.py](../tools/power-bringup/bl616_isp.py) sends it `reboot uart` (HBN user-boot 1 +
   power-on reset): the ROM enumerates as `Bouffalo CDC` (349b:6160) with no BOOT link or EN touch. The flasher
   (`BLFlashCommand --interface=uart --baudrate=2000000 --chipname=bl616`) runs on that port. The ROM then stays in
   download mode (`--reset` does not restart it): tap **AI_EN** (pad 5 to pad 3) once; the script waits for the new
   firmware's console.
4. Only without a running console (blank chip, a firmware that hangs before USB): hold **AI_BOOT high** (pad 4 to
   pad 6), pulse **AI_EN low** (pad 5 to pad 3), `make flash`, then release BOOT and pulse EN.

### 4.4 Debugging

Consoles, the retained event log (`evlog` on the BL616 console) and the JTAG debug build
(`LEAKCAM_JTAG=1`, JTAG on IO12-IO15 instead of Wi-Fi) are in [DEBUG.txt](DEBUG.txt).

## 5. Host tests (no hardware)

The first product's host tests (wake algorithm, link protocol, agent) are in attic/firmware and are not built; the
rewrite brings its own (skill leakcam-product-firmware).

```
make -C firmware/k230_board/rtsmart/drivers/bl616_nethub/test   # K230 Wi-Fi driver on a simulated BL616 SDU
make -C firmware/k230_board/rtsmart/drivers/bl616_nethub/test clean
```

The driver and `wifi_link.c` are compiled unchanged against small stand-ins for the SDK headers
(`test/stub/`); `install.sh` copies only the driver's own files, not its `test/` folder. The
NetHub test runs the driver's worker thread in lockstep with the test on a virtual clock, so it
is deterministic. All pass as of 2026-09-27. Run them before every firmware commit.

## 6. Everyday loop

| Changed | Do |
|---|---|
| `k230_capture/*.c`, `k230_agent/leakcam_agent.c` | `install.sh`, `./leakcam_docker_build.sh log`, flash (or copy the programs to `/sdcard/app` once networking works) |
| pin table (`k230_board/pins.py`) | the same; check `check_pad_voltage.py` again |
| kernel config (`k230_board/rtsmart/configs/`) | `install.sh`, `./leakcam_docker_build.sh k230d_rtos_leakcam_defconfig`, `log` |
| NAND layout | edit `genimage-spinand.cfg`, `spinand_parts.h` and the U-Boot dts partitions together: they must agree |
| BL616 | `make && make flash` |
| K230 Wi-Fi driver (`k230_board/rtsmart/drivers/bl616_nethub/`), `bl616/wifi_ctrl_proto.h` or `bl616/k230_link.h` | `install.sh`, `./leakcam_docker_build.sh log`, and rebuild the BL616 for a protocol change |

## 7. Known build problems and their fixes

| Symptom | Cause | Fix (already in the port) |
|---|---|---|
| `mkuffs: Invalid spare size` | spare 128 in the layout; mkuffs accepts at most 64 | layout uses `spare-size = 64`, kernel patched to 64 |
| `#error "RTC PMU is not supported"` (drv_fpioa.h) | neither the PMU RTC nor `BOARD_NOT_SUPPORT_HW_RTC` selected | kernel config enables `RT_USING_RTC_PMU` |
| undefined `board_specific_pin_init_sequence` | stale `pinmux.o` after a pin-table change | `install.sh` deletes it |
| missing `opensbi_fw_jump.bin` | prebuilt OpenSBI selected | OpenSBI built from source |
| undefined `RT_SYSTEM_WORKQUEUE_PRIORITY`, `tsensor_*`, `rt_adc_*` | SDIO/network or ADC/TS stripped from the kernel | kept on: the SDK's pm and audio code need them, Wi-Fi needs SDIO |
| `repo: command not found` during `gen_image.sh` | image lacks the repo launcher | Dockerfile installs it |
| bison / m4 `QEMU internal SIGSEGV` | amd64 container under qemu | native arm64 container |
