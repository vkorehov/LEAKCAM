---
name: k230-vicap-isp-patch
description: Change the K230's closed camera libraries (VICAP + VeriSilicon ISP, libvicap.a / libisp.a in k230_rtos_sdk mpp) without their sources - disassemble on this arm64 host, map registers with the open vvcam headers, intercept the library's register writes at link time (--wrap), poke/read ISP registers from the console - and the LEAKCAM video-memory work it was learned on (raw frames 10-bit packed so two native 2592x1944 cameras stream at 15 fps). Use before touching VICAP/ISP behaviour the SDK API does not expose (raw format, buffers, frame drops, ISP registers), when a camera frame rate, buffer or media-memory problem points into the closed libraries, or when changing firmware/k230_app/common/rawpack.c, vicap_cap.c, or firmware/VIDEO.txt.
---

# Patching the K230's closed VICAP / ISP libraries

Learned 2026-11-12 on LEAKCAM (firmware/VIDEO.txt = the findings and the design; tests/test147-video-h265 HISTORY.md
= every run). Rule from the user: "lets try patch first" - patch the vendor library, port an own ISP only as the last
resort (the 3A / colour / noise tuning would be ours to redo).

## 1. Where the code is

- `~/k230_rtos_sdk/src/rtsmart/mpp/userapps/lib/libisp.a` (VeriSilicon CamEngine, ~840 objects) and `libvicap.a`
  (mpi_vicap.o): **user space, linked statically into our program** (k230_app). Most per-frame ISP register writes
  happen HERE: the ISP registers are mmap'ed into our process (`fpga_regs_mmap`, global in altera_fpga.o).
- `.../mpp/kernel/lib/libvicap.a` (isp_mcm.o, isp_dev.o, vicap_*.o, dw200*): the kernel side; links into RT-Smart.
- Register map: the K230 ISP is VeriSilicon's; NXP's open vvcam driver has the same map:
  `https://raw.githubusercontent.com/nxp-imx/isp-vvcam/lf-6.6.36_2.1.0/vvcam/isp/{mrv_all_regs.h,mrv_all_bits.h,isp_miv2.c,isp_ioctl.c}`.
  ISP base 0x90000000 (`rtsmart/kernel/bsp/maix3/board/board.h ISP_BASE_ADDR`).

## 2. Disassembling here (aarch64 host)

- The SDK's riscv objdump is an x86 binary: does not run. The system `objdump` reads elf64-littleriscv:
  `mkdir d && cd d && ar x <lib.a> && objdump -d -r <obj.o>` (always `-r`: calls and globals are relocations).
- Work in the session scratchpad, one directory per library (never in the SDK tree).
- Find a function: `objdump -t *.o | grep " F .*<name>$"` (g = global, l = local). Who calls it:
  `grep -l "R_RISCV_CALL\s*<name>$" *.s`. Register offsets show as `addi aN,aM,<dec> # <hex>`: grep the hex.
- Initialised data (tables): `objdump -s -j .data.<sym> <obj.o>`.
- Field writes in libisp often go by field ID through a table (`REG_SET_SLICE`-style, `mcm_set_slice`, `li a1,<id>`),
  not by address: grep for the address finds only part of them - trace at runtime (section 3) instead.

## 3. Intercepting the library (no binary edits)

- `-Wl,--wrap=<sym>` in k230_app/rtsmart/Makefile, then `__wrap_<sym>` / `__real_<sym>` in our code. Works only for
  a GLOBAL symbol called from ANOTHER object file (references inside the defining object are already resolved).
- The funnels found: `VirtualHalWriteReg(hal, addr, value)` (isp_write_reg's, all isp_ioc_* writes: read DMA per
  frame) and `SwitchUpdateCommonRegister(handle, addr, value)` (registers the two cameras share: 0x1200, 0x1600-0x160c,
  0x16c0, 0x5004.., merged per camera; 0x1604 keeps mask 0x3cff0). NOT reachable: `VIHalWriteReg` in isp_mcm.o is
  local - its direct stores of non-common registers need writing again after the library through `fpga_regs_mmap`.
- Always build with `-Wl,-Map=$(BUILD)/leakcam.map` while tracing: the program is stripped; the map resolves the
  `__builtin_return_address(0)` a trace logs.
- Trace before patching: log each write to the registers of interest only when its value changes (per frame writes
  flood the console otherwise), with the caller.

## 4. Reading / writing ISP registers on the board

- Kernel msh command `ispreg <off hex> [count | =value hex]` (k230_board/rtsmart/drivers/sys_stat/sys_stat.c,
  experiment): reads 0x90000000 + off. A write from the console does NOT hold for registers the library writes
  per frame (0x1604: 0x111 written, 0x154 read back at once) and can stop the stream: the cameras then fail to close
  ("vb exit failed"), only a board reboot (BL616 `reboot`) recovers.
- The program cannot map the ISP itself: `kd_mpi_sys_mmap(0x9000xxxx)` returns NULL. Use the library's own
  `fpga_regs_mmap` from inside our process.
- The sensor: `i2c_transfer i2c0|i2c4 w2@0x36 <reg hi> <reg lo> r<n>` (OV5647; PLL 0x3034.., HTS 0x380c, VTS 0x380e).

## 5. Measuring a camera's frame rate

- The pts span of the frames we got gives OUR rate; `time_ref` (the frame sequence) tells WHO drops: +1 per frame
  = VICAP itself put out that rate; +2 = frames existed and our loop missed them. cap_stream logs both
  ("vicap: dev N video: K frames over X ms of pts = F fps, sequence a..b").
- Test tokens (job.c, /sdcard/leakcam/sim; `echo <token> /sdcard/leakcam/sim` - the console's echo takes the file as
  its 2nd argument, no `>>`; a NAND flash erases the file; `rm` then echo cannot create it): cams=1,
  vmode=online|mixed|offline, inbuf=N, rawpack=0|1|2. Read when the cameras open (the boot's first check): write
  them, then reboot the BL616 (`reboot`). One round: scratchpad fps_try.py pattern = tokens, reboot, test147 run.py 1,
  grep tests/test147-video-h265/console.log for the vicap lines, ffmpeg one frame of v1_J4.mp4 to look at.

## 6. What the 15 fps work found (details: firmware/VIDEO.txt)

- OV5647 native = 15 fps (87.5 MHz, HTS 2844, VTS 2051). VICAP offline mode with 2 raw buffers drops every other
  frame (7.5); 3 raw buffers = 15.0 fps (one camera proven). Two cameras need ~93 MB media memory (raw is 16-bit
  words, 9.8 MB a frame) of 75 MB; RT-Smart cannot give more (2 H.265 channels need ~28 MB kernel pages).
- Packed 10-bit raw (6.3 MB a frame) makes both fit (~72 MB): miv2_mcm_fmt 0x1604 raw bit 4 -> 1, alignment 0,
  line lengths 5184 -> 3240, sizes 5184 x 1944 -> 3240 x 1944 (0x1620, 0x164c, 0x1674, 0x1690 / 0x162c, 0x1658,
  0x1678). Patch: k230_app/common/rawpack.c (token rawpack=1; 2 = trace).
- Online mode: one sensor only; mixed (one online + one offline) opens but breaks the probe channel and the encoder.

## 6b. What it took (2026-11-12, packing works: both cameras native 15 fps)

- `SwitchUpdateCommonRegister` merges into a per-handle shadow with an OR (0x1604 at handle + 0x9000 - 1476): a
  value once set cannot be cleared through it - patch the shadow too.
- `VIHalWriteReg` (local) stores the caller's value directly after the merge: replace it whole. Make the copy of
  libisp.a with `objcopy --globalize-symbol` and `--weaken-symbol` in TWO calls (one call left it strong:
  "multiple definition"); the replacement must return 0 like the original (void broke its callers).
- Packed rows are padded to 16 B (3248 for 2592 px): 3240 gives a picture sheared 8 B a row.
- `kd_mpi_isp_init` checks VICAP's buffer_size against `VsiCamDeviceGetBufferSize(dev, 5, &size)`: wrap it.
  An own VB pool of small blocks does not work: the kernel takes blocks of buffer_size from the pool.
- Read the replaced function's disassembly twice: `lui a5,0x1` + `addi a5,a5,273` is 0x1111, not 0x111.
- "dump dev(N)chn(1) failed" is harmless when the caller drains with timeout 0; "room 0" at night is the dark
  room: bisect before blaming the patch.
- The code is firmware/k230_app/common/rawpack.c; the experiment helpers (ispreg, tokens) were removed - git history.

## 7. Rules

- One build + flash per experiment (~10 min): change one thing, keep the 16-bit buffers until a packed picture is
  proven identical, then shrink them.
- Every run into test147 HISTORY.md; state into VIDEO.txt and test147 README (memory: document every obstacle).
- Experiment code is marked EXPERIMENT and removed when the decision is made (memory: eliminate unused code);
  VIDEO.txt section 6 lists it.
- Board restore after experiments: tokens back to defaults (cams=2 vmode=offline inbuf=0 rawpack=0), BL616 reboot,
  check "job: captured ... (got 1 1)".

## 8. Exposure and white balance: keep what was found, never keep a frame too early (2026-11-13/14)

- **Persist every setting a camera finds by itself** (user: "persist settings so it find faster next time"): the next
  shot starts from it instead of searching (frames = LED time = battery). Exposure: `/sdcard/leakcam/exposure`.
- **White balance = two kept presets, never the free-running AWB** (user 2026-11-14; firmware/k230_app/common/wb.c): the
  AWB's three setters in libisp.a are wrapped at link time (`CamerIcIspWbSetGains` 4 gains,
  `CamerIcIspSetCrossTalkCoefficients` 9, `CamerIcIspSetCrossTalkOffset` 3; `-Wl,--wrap=` in rtsmart/Makefile), and
  every round gets the lighting's preset: the LEDs' (fixed once learnt) or the room's (follows the AWB by 1/512 per
  round), one preset for both cameras, in `/sdcard/leakcam/wb.presets`. Why: the AWB judges each camera's own scene
  (one camera warm, the other cold in the same room), changes from shot to shot, and runs only every 3rd-4th frame
  (a short lit shot is over before its first round). The gains alone are not the state: the matrix belongs to them.
- **Exposure follows in every stream** (`cap_stream`: every 5th frame of each camera measured, one gentle step when
  outside the band), also in a video and on a session's hidden camera. The white balance does not.
- **Test such logic on the host first** (tests/test150 host/wb_host.c): wb.c built with stand-ins for the wrapped
  functions; it found the two cameras' gains differing by a count within a round and wrong expectations before any
  flash. On the board a light change is made without a hand by the test token `kick=<n>` (the exposure set to a
  quarter at stream frame n): the same loop as a real light step, in any room light.
- **Two faults from keeping the 2nd-3rd frame after the LEDs go on:** at the exposure limit the grab kept a frame from
  before the light (dark, green: mean 15 for 105); and the ISP's AWB was still the room's (LED shots blue on the camera
  the LEDs dominate, its room shots and streams neutral). Fixes: measure once more at the limit; `CAP_LIGHT_FRAMES`
  frames after a light change before a frame is kept.
- **How to tell AWB from optics from the data path:** compare red/blue of a white surface in a room-light shot, an LED
  shot and frame by frame in a stream (ffmpeg + PIL means); read both sensors' registers (`i2c_transfer`); compare the
  pixel noise's neighbour correlation between the cameras (same = same processing: a blur is then optical: a dirty
  lens was the J5 "fault" of 2026-11-13: wipe it first).
- The sensors' tuning: `ov5647-2592x1944_auto.json` (both CSI entries use the same); install.sh patches it (AWB damping
  off).

