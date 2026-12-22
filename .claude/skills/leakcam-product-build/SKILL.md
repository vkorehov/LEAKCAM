---
name: leakcam-product-build
description: Rules for building (rewriting) the LEAKCAM product firmware and the next board revision, distilled from every rev 1 board test's obstacles and findings - BL616 power manager (boot, watchdog, ISP, HBN sleep/RAM, comparators, Wi-Fi/NetHub, BLE provisioning, SDK patches, secrets on the console), the BL616<->K230 UART/SDIO link, the K230 boot chain (SPL, DDR, NAND, U-Boot, OpenSBI), RT-Smart kernel patches, UFFS, KPU, audio, VPU, memory, thermal, charging and rev 2 hardware fixes. Use before writing or changing any product code in ~/k230d-hw/LEAKCAM/firmware (bl616/, k230_agent, k230_capture, k230_nn), the K230 kernel/U-Boot config, or the rev 2 schematic; and when a test finds a new product-relevant obstacle (add its rule here).
---

# LEAKCAM product build

The product firmware in `firmware/` is preliminary and gets rewritten from the proven test code after all board
tests (memory: leakcam-firmware-rewrite-after-tests); tests run on the test firmware only - a product behaviour a
test needs becomes a firmware/bl616_common module built into the test firmware first (wifi_check.c, ble_pairing.c,
wifi_link.c), so the rewrite starts from modules already proven there. Every rule below came from
a rev 1 board test: `(testNNN)` points at `tests/testNNN-*/` (README.md = current result, HISTORY.md = the run and
obstacle it came from). `(maybe)` = plausible, not proven. Detail skills: bl616-wifi-firmware (Wi-Fi/bridge code),
k230-rtsmart-hangs (watchdog, wait loops), k230-kpu (nncase), verify-power-sequence.

New product-relevant obstacle in a test: add its rule here, in its section, with the test number.


**Every return value is checked; fail fast on serious issues** (user, 2026-11-01): init/creation/registration failures
and malloc failures record a crash and reset (vAssertCalled, the malloc hook and wraps); expected harmless failures are
handled explicitly with a reason; SDK wrappers that drop results are bypassed (`bflb_mtd_init()` ->
`bflb_boot2_init()`). Logical stalls are protocol gaps, fixed with readable state and reconciliation (skill
leakcam-product-firmware section 3).
## 0. Read the low-level tests first (user, 2026-11-12)

Before tuning or debugging a product path (a rate, buffer, timeout, protocol), read what the low-level tests measured
and how they got there: `grep -l <subsystem> tests/*/README.md`, SPEEDS.txt, and the patches they introduced
(sdk_patch.py, install.sh); check those patches are still applied in the product build; compare the product's numbers
with the test's top. Learned on the video upload: test100 had already made the Wi-Fi bridge fast and measured it
(below), while the product work guessed at lwIP; the real limit was the bench server on 2.4 GHz Wi-Fi.

Measured tops to keep in mind (details in the tests):
- Wi-Fi bridge up (test100, to a wired PC, channel 11 -47 dBm): TCP **27.5 Mbit/s** (peaks 32; sags to ~16 in long
  runs), TCP down 22.1, UDP up **35.4**. Needs: BL616 NetHub download buffers 26 + netdev credits 23 (sdk_patch.py),
  K230 bridge driver TX_WAIT_MS 20 (bl616_msg.c), BL616 lwIP heap 6 KB (bl616_full/lwipopts_user.h, BLE coexistence).
- K230 lwIP heap: MEM_SIZE 256 KB (install.sh; the SDK left lwIP's 1600 B default).
- **K230 lwIP: ports and sequence numbers random per boot** (install.sh's lwipopts.h patch + rtsmart/net/
  leakcam_net_rand.c; test147 2026-12-21). The SDK's LWIP_RAND is an unseeded rand() and lwIP's first sequence number
  is 6510 at every boot, so every K230 start asked from the same ports (64023, 64024, ...). The server (Windows) keeps a
  cleanly closed connection 120 s (TIME_WAIT) and refuses a new one from that port: a video within 2 minutes of a leak
  check or an image download got "no connection" after 37 s per upload. A K230 that restarts per use case makes this the
  normal case, not a rare one. Debug it with `netstat -ano` on the server polled every second (the ports and states).
- **In the capture order: the video image is asked for BEFORE the SHOOT is handed to the session** (capture.c; test147
  2026-12-21): the session task wakes at each call and sent the SHOOT to the running normal image, which was then
  switched off. A new image given a job needs a log line saying it waits for it ("waiting for the SHOOT").
- **The server keeps every PPS the encoder sends** (video.go; test147 2026-12-21): the K230's H.265 frames use two (ids 0
  and 1, by ffmpeg's "PPS id out of range: 1"); with one kept, 120 of 225 stored frames decoded.
- Cameras: native 2592x1944 15 fps per sensor; both at 15 needs 3 raw buffers each, packed (k230_app/common/rawpack.c,
  firmware/VIDEO.txt, skill k230-vicap-isp-patch).
- Never trust the ISP's AWB under our LEDs alone: it learnt red 1056 / blue 2331 and every lit picture was cyan (R/G
  0.3, 2026-11-18, test154). The dark profile's preset is corrected from the lit pictures (wb.c `wb_measure`, DESIGN.md
  5.3.21 "The dark room"); test the dark room separately, daylight hides it.
- White balance per light kind and per block (2026-11-19, DESIGN.md 5.3.21 "As built"): one preset per kind (dark,
  dim, daylight, warm, cold; `wb.kinds`), the "70 % dark" and the 100 % dark room need different LED presets (dim vs
  dark). A new LED preset is calibrated before the picture (small lit frames, each LIT_FRAMES after the last one
  measured: a frame from the queue still shows the old gains and a double step overshoots); every moved preset is
  pushed to both ISPs at once. The per-block colour goes on the NV12 UV plane of the held frame (mapped uncached: the
  encoder reads those bytes, a cached copy would not reach it).
- Dark pictures match the reference (user 2026-11-19: "target best achieved setting as yesterday", "always tune cameras
  to match"): tests/test154-dark-room-led-picture/reference, 66 ms x gain 8 (cam0), the default again (cap.h
  CAP_T_LONG 0.066). The long exposure at low gain (decided 2026-11-18; 528 ms by default until 2026-11-19) made the
  next morning's pictures blurred next to the reference: only by the `tmax=` token until a dark-room comparison shows it
  at least as sharp (pictures.py `edge`, not `sharp`: grain counts as detail there). The driver patch stays: the SDK's
  ov5647 2592x1944 mode never stretched its frame and capped exposure at 2039 lines (66 ms); install.sh patches it
  (rtsmart/patches/ov5647_long_exposure.py: VTS follows the exposure up to 32000 lines, 0x3500 written for > 4095).
  Every frame wait follows the exposure (CAP_FRAME_TIMEOUT_MS): a fixed 1000 ms timeout fails at long frames.
- The KPU is the photographer (DESIGN.md 5.3.21; user 2026-11-19: "KPU decision is to adjust picture taking
  settings", "with lights into camera we should do best job on KPU side"): capture settings come from the scene, never
  one fixed rule. Step 1, on the board now: the probe's lamp mask (vicap_cap.c `lamp_mask`: a block clipping AND
  within CAP_LAMP_NEAR of the brightest) left out of metering, the main kind and the server's judgement. Step 2: a
  bench sweep per scene (tests/test158, every setting a sim token: `tmax=`, `target=`, `ledpct=`, `lit=`), pictures
  scored on the room's blocks (edge, contrast, noise, grey, brightness, the lamp's halo), the winner the label.
  Step 3: the net on the KPU replaces the rules where it scores better on held-out scenes. A new capture setting
  always gets its sim token, so the sweep can try it. Judge with pictures.py `edge`, never `sharp` (grain).
  A light into the camera, as a photographer handles it (user: "very good points"): meter on the room, not the lamp;
  fill light (our LEDs raise the room, the exposure gets shorter, the lamp's halo and flare shrink); gain low enough
  that the room is not grainy; a very strong lamp: two exposures (bracketing). Which wins per scene: the sweep's answer.
- Every situation is swept and matched to its reference (user 2026-11-19: "always have a sweep of settings in each
  sittuation and collect best results matching in sharpness and noise level to our references"): dark, dim,
  daylight, warm / cold lamp, a lamp facing a camera, mixed. Best = closest to the situation's reference in `edge`
  and noise. No reference yet: the sweep's best is a PROPOSED reference, shown to the user (the pictures + edge,
  noise, grey, the settings) and kept as the reference only on their approval ("show to me please so i can approve");
  references live in tests/<test>/reference/<situation>-cam<N>.jpg (git LFS).
- Open the cameras before any encoder pool (`job_cams()`): the cameras' open (cap_open_all: vb_set_config, 64 pools)
  sets up the video-buffer pool table; an H.265 pool made before it fails with "__vb_create_pool: too many pools!"
  (no pools allowed yet). Every video and live session right after a K230 start had no H.265 channel (test150
  2026-11-19). The white balance learns nothing before a probe has named the light (wb.c `named`), and an LED kind
  that did not settle in its learning frames is taken from the automatic's last gains and calibrated (`wb_take`).
- The light probe runs under the LAST shot's white balance: judge its colour with those gains divided out (lightmap.c
  `warm_rb`, job.c `probe_gains` from `wb_now()` before `cap_ambient`). Judged as seen, the kind flapped shot to shot
  in one lamp's light (the warm preset made the lamp look grey -> daylight -> warm again; R/G 0.98 / 1.30, test155
  2026-11-19).
- On USB a check without DONE must still end (75 s): it kept the BL616 "running" for good once (2026-11-18).
- Every check's picture goes up with how it was taken (`X-Cam<N>-Shot`: profile, exposure time + gain, LED time and
  power, the probe's room light, white-balance gains, the measured colour; DESIGN.md 5.3.21): the server judges light,
  lens and change with them; a new capture setting is added there too. The change net's `unreliable` is not a lens
  check (0.74 on clean night pictures): a dirty lens is judged per region against the camera's own clean picture.
- The bench server must be wired: the Pi 3B on 2.4 GHz Wi-Fi gave ~10 Mbit/s in all (photo bursts 9-12 Mbit/s).

## 1. Board rev 1 facts and rev 2 changes (bugs/bugs.txt, bugs/v2.txt)

- **Charger**: BQ24072RGTR (plain), not BQ24072T: the T has no internal TS bias and never charges; rev 1 carries a 47 k
  VUSB -> TS (TS 0.88 V, window 0.65-1.3 V) (bug-001, test001).
- **USB back-feed (bug-002)**: CH340X D+ back-feeds VUSB through D3 to ~2.2 V while the K230 rails are on, so a USB-C
  source never switches VBUS on (waits for < 0.8 V): no power/charge until the rails go off. Rev 1: U2 1-2-3 bridge.
  Rev 2: U2 from USBC2 VBUS, D3's VCC off VUSB (v2.txt 3/5) (test003, test035, test051).
- **PMU INT4 (bug-003)**: R45 must be bridged (INT4 at 1.8 V); 100 k against the pad's ~20 k pull-down leaves 0.3 V,
  the PMU never wakes, the kernel hangs at RTC init. Fix in the rev 2 schematic (test007, test037).
- **The battery's lowest voltage is the cell's protection board, ~2.4 V (bug-004, accepted 2026-11-01)**: the BQ24072
  has no discharge cutoff (datasheet: UVLO only on IN, OUT connected to VBAT on battery); the BL616's brown-out
  (2.40 V, reset, SDK startup) handles the collapse. No battery divider on the BL616, not in rev 2 either. The full
  firmware's 3.10 V cutoff on the K230's reading stays the gentler stop in sessions; the setup firmware has none.
- **BOOT1 (BL616 IO27)** floated at 0.5 V (1.8 V bank VIL): drive it low in `k230_power_init()` before the K230 leaves
  reset; rev 2 pull-down (v2.txt 7) (test006, test033).
- **Battery joint**: JB1 cracked twice under the wire's load (D1 2 Hz, resets on every VBUS dip): strain-relieved wire
  or a connector (test001).
- **VBUS path impedance**: in ILIM mode (EN2 high) the BQ24072 has no VIN-DPM; a few tenths of an ohm in VBUS make it
  drop out and restart at the ~1 A charge start (v2.txt 9) (test001).
- **Sleep floor is hardware**: TPS63802 11 uA + its divider 5.5 uA, BQ24072 4.3 uA, probe divider 1.65 uA; rev 2: a
  nano-amp regulator for 3V3_SLEEP (~-16 uA) (test031).
- **Camera cable**: the RPi 15-to-22 variant puts camera 3V3 on J4 pin 1 = GND and holds the K230 3V3 down: never use
  it (bug-005, test017).
- (maybe) Y3 32.768 kHz accuracy not proven (+17 +-35 ppm host-timed; -110 ppm once awake): check its load caps
  against CL (test032). PG_1V8 has no probe point: add one (test003). J1 pin 2 solder joint opened once (test009).
- (maybe) The BL616 USB device (PR1) left the bus when USB-C 1 + 2 were unplugged under ~1.3 A while the BL616 kept
  running: USB-C 2 / D3 path or a D+ transient (test051, open).

## 2. Power, charging, battery
- D1 (/CHG) lights only for the first charge cycle after USB is plugged in; a top-up charge (cell below ~4.1 V)
  runs with it dark (BQ2407x). After a heavy discharge the cell at 4.15 V does not charge until it falls below the
  restart threshold. LEDs + everything else draw ~1.13 A; the 1.0 A ILIM leaves the cell supplying the rest even on
  USB (test051, 2026-10-30).

- Charge design: 0.89 A (ISET 1 k), 1.0 A input limit, 6.3 h timer, CV 4.20 V, recharge ~4.10 V; the board adds
  ~51 mA while charging with the K230 off. NTC is B3435, not B3950 (EXTERNAL_PARTS.md). (maybe) a dip to 350 mA after
  ~1 h of charging was seen once (test001).
- The cell carries every camera-free load (~1.25-1.3 A from 4.1 V; both LED chains + K230 ~1.1-1.2 A) through a USB ->
  cell handover without a brownout; not yet proven: no K230 reset on the cell, a low cell, cameras on (test051, test009).
- VBAT on the K230 ADC reads the BQ24072 OUT rail (~4.4 V) on USB, not the cell: never report it as battery level on
  USB; the cutoff applies on battery only. Average 64 conversions (sd 52 -> ~6 mV); calibration meter = ADC x 0.9868
  (BAT_FULL_SCALE_MV 5329); re-fit at ~3.4 V (test023).
- No cutoff and no lockout since 2026-12-09 (user: "remove this mechanism"; DESIGN.md 5.3.1): the board runs until
  the cell's protection cuts (~2.4 V, bug-004). The BL616 with U5 works down to 2.0 V on the battery plug (measured
  2026-12-13 on the cat-feeder's board, the same circuit; cat-feeder bugs/bug-001). The 3.10 V cutoff with a 3.50 V
  unlock was the rule before; its runs are in tests/test038 HISTORY.md.
- (maybe) A short on the cell latches the pack PCM (BAT ~1.5 V) until USB is plugged (test023).
- 3V3 rises 1.69-1.70 ms after K230_PWR; after the K230 ran it falls in 10-12 ms (56-82 ms through RD1/RD2 with the
  K230 in reset): don't rely on the slow decay for restart gaps (test003, test024).
- Wi-Fi on the BL616 draws 80 mA joined without power save (radio up 64, scan 85-88): DTIM power save for long
  sessions. A BL616 server check costs ~0.036 mAh (1.71 s: radio up 642, assoc 240, DHCP 747, HTTP 49 ms); (maybe) a
  remembered lease / static IP cuts the 81 % in radio up + DHCP (test100).

## 3. BL616: boot, watchdog, ISP, recovery

- **Watchdog in every image**: 8 s reset mode, fed every 1 s by a top-priority task (wdg_guard.c); a hang otherwise
  needed EN; recovery 12.9 s, boot reports "reset by the watchdog" (test038).
- **`isp` command in every image**: watchdog off, USB detached (`usbd_deinitialize`, 0.5 s), then `reboot uart` / ROM.
  With the watchdog running the ROM is reset every 8 s before it enumerates: the board cannot be flashed until a 3V3
  cut (test002, test100).
- After an ISP flash clear the user-boot field HBN_RSV2 (0x2000F108) = 0 over ISP cmd 0x50, then reset with 0x21 (as
  `clear_boot_status()`): it survives every reset but EN, so every reset lands in the ROM. The ROM ISP session closes
  ~2 s after the last command: re-handshake (0x55 until "OK"); `BLFlashCommand --reset` does not restart (test002).
- **The early boot must be observable**: the product firmware of 7ccef2f hung at boot (no USB, no BLE, 45 mA) at -O2
  and -O3 + LTO; its log went to UART0 (the K230 link) and its evlog to HBN RAM, which BOOT + EN wipes. The rewrite
  needs an early boot log that reaches USB or survives a recovery, and must bring up the USB console before radio/BLE
  (test040). Same symptom on 2026-10-21 with only `board_init()` + scheduler (test015).
- `SHELL_CMD_EXPORT_ALIAS` help text must not contain commas (the macro splits on them) (test021). The SDK printf has
  no `%llu` (maybe) (test031).

- **Crash recorder in the product** (user 2026-10-31; skill firmware-crash-recorder): firmware/bl616_common/crash_rec.c
  records exceptions, watchdog hangs, asserts, stack overflows, malloc failures with a backtrace in .hbn_noinit;
  keep it in every build, and make the rewrite send the record to the K230 / server (the release build has no
  console). The K230 firmware gets the same.

## 4. BL616: HBN sleep, RTC, HBN RAM, GPIO

- **HBN level 0 only** (level 1 saves 3 uA but loses HBN RAM: clock, flags, schedule). HBN LDO 900 mV and RC32K off
  save nothing. Wake comparators ~3 uA each: leak required, USB-plug kept (BLE at once on plug). Product sleep
  ~32-35 uA = 0.84 mAh/day (test031).
- Before HBN: `HBN_Hw_Pu_Pd_Cfg(DISABLE)` - `pm_hbn_mode_enter()` leaves pulls on GPIO16-19 (IO16/17 = Y3) that stop
  the 32 kHz crystal: no RTC wake (test031, test032).
- Cold start: select Y3 and wait until the HBN counter moves (up to 3 s, ~1 s typical), else fall back to RC32K. Y3
  selected before it oscillates stops the counter. The SDK's HBN_Power_On_Xtal_32K waits only 1.1 ms (test031).
  RC32K runs +0.44 % fast: correct against the 40 MHz crystal while awake if it is ever used (test031).
- The HBN-entry function: `noinline` and in TCM - inlined into flash code it powered the flash down under itself and
  hung awake at 52 mA (test031).
- **Set the K230 pins again before every K230 power-on**: after the setup firmware's PDS sleep (lpfw pad setup)
  K230_PWR (IO30) drove nothing and the plug's wake failed "3V3 did not come up" (test113, 2026-11-06);
  `k230_power_on()` calls `k230_power_init()` first.
- **USB wake before sleeping**: arm the PGOOD ACOMP0 wake first, then read PGOOD; if USB is in, don't sleep (checking
  first then arming ~50 ms later slept plugged in until EN). `usb_arm_hbn_wake()` arms + returns presence; both sleep
  paths (test038). Arm the edge matching the state (plug = falling, unplug = rising). Clear all HBN interrupt states at
  boot and before each sleep (they survive a reset as stale wake reasons) (test035).
- After `k230_off()` wait up to 300 ms more for PGOOD before deciding battery vs USB mode, or a plug during a session
  is missed for up to 10 min (bug-002 timing: PGOOD +113 ms) (test035).
- **HBN RAM retention**: clear HBN_SRAM RET (bit 6) / SLP (bit 7) at boot before the first HBN RAM access;
  `HBN_Set_HRAM_Ret()` only as the very last step before `pm_hbn_mode_enter()`. With RET/SLP set an HBN RAM access right
  after an AON write is corrupted 4-12 % of the time (test021). Retained data in the linker's `.hbn_noinit` (top 1 KB,
  NOLOAD, ASSERTs), above the SDK's users (+000 stub, +300 boot2, +400 low power). No state in HBN_RSV3 (ROM patch code
  uses it; read a stray 132); any AON marker < 2 s old only (test021).
- RTC wake -> main() 12-17 ms, core reset -> main() 5-8 ms (slower on 10-25 than 10-22, unexplained) (test021).
- GPIO: reading an output needs the pad's input buffer on for that read (`bflb_gpio_read()` reads the input buffer,
  off on outputs -> 0). UART signal for a pin = pin % 12 in GLB_UART_CFG1/2 (0x154/0x158), not the BL602 layout. Park
  K230-side pins (SDIO IO10-15, UART IO21/22) analog/high-Z while K230 3V3 is off; UART0 with pull-up only while the
  rails are up: no back-feed (test033).

## 5. BL616: leak probe, USB comparator, ADC, AHT20, storage

- ACOMP reference = vio_sel x 50 mV; the scale factor does nothing. Leak: vio_sel 17 = 0.85 V (K230 PROBE_WET_MV 850;
  wet below ~430 kohm). vio_sel 33 x 0.5 "0.825 V" was 1.65 V = the dry level: every wake a leak, battery drained.
  USB: vio_sel 33 = 1.65 V (scale 1) (test034).
- Read LEAK_SENS after it settles: 50 ms after a wet edge, 250 ms after a dry edge (C109 tau 8.6 ms; 2 ms read gave
  692 mV for a hard short instead of ~250). (maybe) A hand contact bounces several edges in ~1 s at 30 mV hysteresis,
  both edges wake: debounce, one session. Leak -> main() ~22 ms (estimated) (test034).
- ADC: keep the SDK's calibration globals (`coe`, `os1`, `os2`, `tsen_offset`, `adc_cali_complete`) in HBN RAM across
  HBN, re-store only after a real calibration (first call 31.2 -> 2.6 ms). Poll conversions every 10 us (not 1 ms
  sleeps), drop the first 5 of 6 (stale) (test021).
- AHT20: first read 35 ms after the trigger, then poll busy every 1 ms (ready at 36.7 ms; saves 12.3 ms) (test021).
- **Temperature and humidity (user, 2026-11-10; DESIGN.md 5.3.15, climate.c, tests/test140, test041).** The AHT20
  stays on the board. The K230 (~1 W) and the charger U1 (~1.1 W on USB) warm it (42.6 C in a 21 C room on USB,
  test048), so: **the room's temperature and humidity only from a board cool for 3 h or more** (no K230 rails, no USB
  power since; the BL616 keeps when the last heat ended), **read first thing at the wake** (before any rail, the K230
  or the radio); shorter windows give no room value, the last one stays with its age. **The 85 %RH alarm needs no
  window:** a warm board only reads LOWER relative humidity (warmer air at the sensor, the same water), so 85 %RH or
  more at ANY reading is real: a check-in at once (server leak `humidity high`) and a K230 leak check `humid`, at
  every reading while it lasts; Not a leak keeps it quiet until below 85 %RH. Read every 10 min (~0.02 mAh/day).
  Never move the sensor off the board for this, never judge the room from a warm reading.
- **HBN sleep in the full firmware (2026-11-10, hbn_sleep.c, tests/test141: pass).** Everything that must go on
  through a wake lives in HBN RAM against the RTC (rtc_clock.c: 32768 Hz, runs through HBN, wakes and resets; the
  core timer restarts at every wake): the dues, the probe state, missed check-ins, the climate window, the wall clock,
  the metrics' ages. A wake is not a boot (metrics_hbn_wake: `hbnw`). Static RAM state (counters, `climate sim`) is
  lost at every wake: put it in HBN RAM or accept it. Arm ACOMP1 on the probe's next edge and ACOMP0 on the plug,
  check nothing changed while arming, `HBN_Hw_Pu_Pd_Cfg(DISABLE)` (Y3 on IO16/17), the HBN RAM retention bit LAST.
- **HBN RAM is full:** LEAKCAM's 1 KB (.hbn_noinit, top of HBN RAM) is at ~1020 B; the SDK's fixed blocks
  (IOT2BOOT2 0x20010300, the LP firmware's 0x20010400) lie below, so it cannot grow. New HBN state costs something
  else (2026-11-10: the event log 48 -> 44 entries; dead fields removed). Shared records (both firmwares) are placed
  by name: a one-firmware record is named to sort LAST (`.hbn_noinit.zz...`) so the shared addresses stay equal;
  check both maps after a change.
- **Shell command names:** the SDK shell has its own `sleep` (a delay): a second definition fails at link
  (`multiple definition of __fsym_sleep`); same for a test firmware command that the product then adds
  (`switch_to_full`, renamed `lp_switch` in bl616_setup_test). No apostrophe in a SHELL_CMD_EXPORT_ALIAS help text.
- **Nothing allocates before board_init()** (2026-11-10, tests/test140 HISTORY): the heap is set up there; main()
  code before it (metrics_boot(): boots, reset cause) may only use static memory (xSemaphoreCreateMutexStatic, not
  xSemaphoreCreateMutex). A NULL there asserts before the USB console and the watchdog: no console, no `isp`, no
  reset on battery - BOOT + EN by hand.
- easyflash/littlefs: first mount on an empty PSM 63 ms (reformat), a set occasionally 20-24 ms (compaction); ~29 KB
  code (test021).

- **Salt residue keeps a probe wet** (test034, 2026-10-31): a probe that met salt water read wet again 2 h later with
  dry tips (the salt in the probe conducts; board clean). Leak threshold 1.10 V (a pressed wet towel 0.95 V wet, a
  dried salt film 1.17 V dry). The product must not just repeat the leak alarm on a probe that stays wet: report it
  as "probe still wet after N h, clean the probe" and back off.
  Where the salt sat: across the narrow trace gap on the probe PCB at the wire joints (rewired to wider-gap pads:
  dry). Probe design (the probe is v1, in development: EXTERNAL_PARTS.md section 5): **at least 4-5 mm between the probe's
  traces** everywhere (user, 2026-10-31), only the tips exposed, coating / potting at the wire joints.

## 6. BL616: Wi-Fi and the NetHub bridge (skill bl616-wifi-firmware)

- Never send or block in the Wi-Fi manager event callback (scheduler suspended): queue to a task (`wl_ev`, depth 8) -
  a watchdog reset on the first scan item. Never connect or block in the NetHub virtual-channel task (`ctrl_rx`):
  credits stop, K230 scans fail "scan sync fail" (test100).
- **Never connect into a busy supplicant**: before any connect `wifi_link_sta_leave()` - disconnect every second until
  the state is idle (<= 2; at most 10 s, else no connect), ignore own late DISCONNECTs 5 s. After a join to a missing
  network the supplicant keeps scanning and the next `wifi_mgmr_sta_connect()` never returns (hung the shell). Leave
  takes 2.2-2.5 s after a missing network, 5.1 s after a changed password (test040).
- `nethub_vchan_user_send()` waits only 100 ms for one of 5 upload slots: retry up to 2 s, one scan at a time, or scan
  items 6+ and DONE are lost and the K230 join waits 10 s (test100).
- No task busy-polls above IDLE (IDLE frees deleted tasks; the Wi-Fi manager's per-connect tasks piled up and
  connects hung); watch `mem` `deleted` > 0 (test100, test039).
- Bridge buffers: NetHub download buffers 26, netdev credits 23 (sdk_patch.py); K230 driver waits for a TX slot
  (TX_WAIT_MS 20), ring 16, no drop: TCP up 17.1 -> 27.5, UDP up 35.4 Mbit/s (10796 of 15227 frames were dropped)
  (test100).
- Re-send link status ~1 s after connect (RSSI reads 0 dBm at the connect event). Disable autoconnect and take the
  bridge fully down when the K230 goes off (it kept scanning with the rails off; a leftover bridge flooded "Device not
  in RUN state" and hung the shell - open) (test100, test017). Still so: `wifi_link_stop()` (k230_off()) only stops
  the SDIO; the radio stays associated with autoconnect on. On USB power (BL616 awake) a test BL616 left that way
  retried every ~8 s for 11 h, deaf (0 APs in a scan, also after a leave; 27 after a reboot), and its USB left the
  bus (2026-10-30, not reproduced; test010 HISTORY): at session end call wifi_link_sta_leave() unless a kept
  association is a measured win.
- Build needs 32 FreeRTOS priorities, 100 KB heap, timer stack 1024, TLS, or lwIP's port fails to link (test100).
- Set the country code (SDK default CN) (test100).
- The K230 must never call `rt_wlan_connect()` (WLAN manager scans every channel first, 2.94 s): the BL616 joins from
  stored credentials + the remembered AP (0.24-0.47 s), the K230 rescans the bridge (test100).
- BLE first: a credential check takes the radio from a K230 session (no BUSY) and hands it back: session back 0.1 s
  after the check or after SAVED; new credentials restart the session (END_NEW_WIFI); 3.4-4.0 s back after a failed
  join (test040).
- **The bridge only for the K230's upload, never beside the BL616's own TLS check-in:** both on one radio and one MAC
  (the router gave them two DHCP leases) lost the check-in's frames: 3-8 s handshakes, tls -0x004e, 2 of 7 failed
  (3 in a row = the setup firmware). The full firmware's check-in waits while a capture runs; the session ends after
  SENT (on USB the K230 back at once, no retry hold) (test143, 2026-11-12).
- Never wifi_link_start() on a running bridge (a second WIFI in the same session): its SDIO restore resets both NetHub
  channels and the data channel stays down ("NETDEV_STA Device not in RUN state"). The K230's /dev/bl616 may not exist
  ~1 s after its boot: retry the rescan by time (test143).
- A K230 session's end (wifi_link_stop + the station's leave) marks the association gone: `rejoin` set, state DOWN.
  The leave's own DISCONNECT is filtered as not a loss, so without it the next session (the retry after a K230
  FATAL, no check-in in between) got a stale UP and no join: DHCP lost for 20-35 s, DONE noserver (test161,
  2026-11-20).

## 7. BL616: BLE provisioning, SDK patches, secrets (firmware/bl616_common/sdk_patch.py)

- Keep `ble_pairing.c`'s empty `btblecontroller_software_pds_reset()`: the SDK's PDS reset kills the USB device for good
  at BLE start (A/B, test040).
- ECC on for the ble1m0s1bredr0 profile (sdk_patch.py), else LE Secure Connections fails ("Unhandled SMP code 0x0c");
  never legacy pairing (the passphrase crosses the link) (test040).
- USB-power gate in `on_connected` (refuse before any security request): `auth_pairing_confirm` is skipped after the
  board's own Security Request and the board paired on battery. BLE only in USB mode, stopped on unplug (a held link
  dropped 0.1 s after the unplug) (test040).
- **No secrets on the console**: sdk_patch.py removes the LTK prints (conn.c, hci_core.c), blanks the prebuilt
  libfhost's `Exec %s` (it printed `psk "<passphrase>"` on every join) and drops mm_sec_keydump()'s PTK/GTK rows in
  wifi_syslog ("%s" lines between "Keyram Dump" and "MAC Address"; `--wrap` cannot reach it: the caller is inside an LTO
  library). Check every build's console for the passphrase (measure_build.py) (test040).
- ATT refuses every zero-length write (0x13): the board clears SSID/passphrase on each connection, the app skips an
  empty passphrase. SAVED is notified inside the commit write, before the write response (test040).
- No bonds kept (CONFIG_BT_SETTINGS off, user): the phone pairs after every reset/HBN; the app removes its stale bond
  itself (test040, test106).
- Memory: Wi-Fi RAM 99.6 % (BLE 32 KB exchange + 26 NetHub buffers ~22 KB): BL616 lwIP heap 6 KB (LWIP_HEAP_SIZE);
  link-check every image (it once silently failed to link, 11712 B over). Leftover "WRAM" TLSF heap only from 8 KB up
  (sdk_patch.py): with 576 B TLSF wrote over the BLE exchange memory, `mem` hung (test040, test100).
- Cost: BLE 182 KB flash, 14.2 KB static RAM, 18.8 KB heap, 5 tasks; start -> advertising 0.29 s (rfparam 0.19 s);
  +3.4 mA advertising on USB; a Wi-Fi check peaks at 86 mA (test040).
- **Setup speed** (app opened -> Done 28.5 -> 6.3 s, measured per step by tests/test106 timeline.py; keep every one):
  - the credential check's scan: 40 TU per channel first (0.6 s; the SDK's 220 TU took 2.9 s), the full dwell only
    before reporting "not seen"; then connect to the scanned AP (`bssid_str` + `freq1` + `quick_connect`), else the
    supplicant scans every channel a second time (2.9 s).
  - Wi-Fi starts when a phone connects over BLE (`wifi_link_warm()`, in local mode with its events dropped so the
    stored network is not joined), not at the commit (1.3 s); the check waits for a running warm-up.
  - lwIP `DHCP_DOES_ARP_CHECK 0` (the probe held the lease 0.74-0.9 s).
  - The address: accept the GOT_IP event OR a non-zero `wifi_sta_ip4_addr_get()`. For a second check in one boot the
    SDK bound the lease and sent no GOT_IP; the check waited 20 s and said "no address" (2 of 10 repeats).
  - Wrong passphrase: the connect indication holds status 0 / reason 0; the SDK's own status
    (`wifi_mgmr_sta_info_status_code_get()`, macsw.h WLAN_FW_*) says it: 33 no EAPOL 3/4, also 8, 27, 29, 30 -> WRONG
    PASSWORD (it showed as "router did not let it join, code 0").
  - App: Find starts on opening and the first board leads on at once, Find goes on behind (10 s fixed, then 1.7 s);
    `CONNECTION_PRIORITY_HIGH` on connect (at the phone's 45 ms interval each step waited); discovery during pairing;
    the phone starts the bond (`createBond()` right after `connectGatt`): Samsung asks once instead of twice for the
    board's Security Request (2.3 -> 1.2 s); the bond receiver registered EXPORTED (a NOT_EXPORTED one never got
    ACTION_BOND_STATE_CHANGED on Android 13).
  - Both firmwares carry the speed settings: the setup firmware lacked the full one's `DHCP_DOES_ARP_CHECK 0` (1.0 s,
    test106 2026-11-02). Any speed change goes into every firmware that runs a setup.
  - Setup firmware advertising: every 100 ms while awake (USB power, a phone's wake), 2 s asleep on battery (user,
    2026-11-02): the phone connects only at an advert it catches and gives up after 5 s (status 133); at 2 s that
    happens now and then (16-23 s setups), accepted once no dialog came with it.
- **Fewest system dialogs (user, 2026-11-02): the user should see as few phone dialogs as possible, ideally none.**
  Every design choice that can make Android show a dialog is decided for the path without one; any dialog left is
  a bug to chase, with the phone's logcat (bt_smp, BluetoothBondStateMachine) beside the board's console.
  - The app enters the PIN itself (`setPin` on PAIRING_VARIANT_PIN, `abortBroadcast`): no PIN prompt.
  - Samsung's "Pair" consent dialog comes when the board's Security Request arrives with no `createBond()` of the
    app pending; no app may answer it. So the app calls `createBond()` with EVERY connect (retries and reconnects
    too: a timed-out connect ends the pending bond with it). 10/10 without a dialog at 2 s adverts (test106).
  - The board's Security Request must stay: Android's own pairing request (createBond) has no MITM flag, and the
    board refuses pairing without the PIN ("pairing without the PIN refused"); the request makes it passkey.

### 7a. Setup mode: BLE in low power (skill bl616-ble-low-power, tests/test120)

- Never enter the low-power sleep path while BLE is up but idle (no advertising, no connection): the SDK asks the
  controller for its deadline first, and with none the BLE core wedged until an EN reset - no software reset clears
  it. The idle hook checks `ble_pairing_sleep_ok()`; setup mode always advertises.
- Setup and operational are two firmwares in the two flash slots (lpfw's 30 KB of Wi-Fi RAM does not fit next to
  NetHub); the setup firmware's Wi-Fi is `wifi_setup.c` (the wifi_link.h interface, no bridge).
- With CONFIG_LPAPP the board init gates USB (unless CONFIG_BSP_USB) and the watchdog clock; re-enable both after each
  wake. USB detached once per sleep window; the watchdog's feeding held in it (`wdg_guard_feed_hold`).
- A test firmware sharing the product folder: its own folder first on the include path (FreeRTOSConfig.h and
  lwipopts_user.h exist in both; the product's has no tickless idle).

## 8. BL616 <-> K230 link

- UART: one fixed rate LINK_BAUD 2 000 000 set at boot on both ends; never switch at runtime (a fallback to 115200
  broke later runs). 4 Mbaud was clean for bulk but lost ~0.5 % of short writes after an idle gap (console commands,
  link frames): 2 Mbaud for stability (test039, 2026-10-30); 6 Mbaud corrupts bulk. 2 Mbaud: 1 MB echo 181 KB/s
  (90 %), 0 lost on a fresh BL616 (test018). Pick rates both ends make exactly: BL616 UART clock 40 MHz (XCLK) /
  integer, K230 100 MHz / 16 with a 1/16 fraction: 2, 2.5, 2.857, 3.333, 4 Mbaud are exact on both; 3 (1.5 %) and
  3.25 (3.3 %) are not.
- K230 UART1 at the link rate from SPL on: UART1 clock divider 1/1 (100 MHz; sysctl 0x9110002c bits 5:3, bit 31
  write enable), DesignWare fractional divisor (DLF 0xC0: 2 Mbaud = 3 + 2/16), OpenSBI UART_CLK 100 MHz and the SDK's
  `CONFIG_RTT_CONSOLE_BAUD`, dts `uart1` alias, `stdout-path = "uart1:2000000n8"`, serial1 on def_100mhz,
  `CONFIG_BAUDRATE=2000000` (U-Boot ignores the rate in stdout-path); the kernel driver's rate from k230_link.h
  (install.sh). Change the rate in all of them at once and rebuild: a run-time switch skips the fraction (test039).
- K230 UART config change: copy the open device's config, change only the baud, check the return
  (RT_DEVICE_CTRL_CONFIG -> RT_EBUSY when bufsz differs; the rate silently stays). RX ring 64 B (RT_SERIAL_RB_BUFSZ):
  <= 48 B in flight without flow control, or raise it (test018).
- BL616 side: link RX in the UART RX interrupt into a 4 KB ring, task blocking on it (32-byte FIFO lasts 160 us at
  2 Mbaud; idle-priority polling overran under Wi-Fi load, priority-1 polling starved IDLE) (test018, test039).
  Under Wi-Fi bridge traffic the ISR still keeps up: FIFO at most 24 of 32 at ISR entry, 0 overflows in 10 MB
  (2026-10-31). Error/overflow status: `bflb_uart_get_intstatus()` returns the status AND NOT the interrupt mask, so
  a masked RX FIFO error never shows: read UART_FIFO_CONFIG_0 bit RX_FIFO_OVERFLOW (sticky, cleared with the FIFO).
- Anything that takes UART1 raw (a bench, a firmware transfer) must keep every other writer out of it: kernel console
  lines (the NTP line ~25 s after Wi-Fi up) and link frames went into uart_bench's echo stream and looked like a
  lossy link (test010/018, 2026-10-31; the 2026-10-30 "BL616 heap" explanation was wrong). link_mux_pause holds
  console output (1 KB, written after) and drops link frames (resent by the sender); link_stat counts both.
- Console and link share UART1 (also see the raw-UART rule above): split symmetrically (`$...*XX\n` frames -> link, rest -> console: K230 link_mux,
  BL616 k230_linesplit); one owner of the link (the agent's READY frames corrupted 40 of 200 of another user); keep
  READY resent until ACK; keep link retries (LINK_TRIES 5): ~0.7 % of typed lines are lost (open: link_mux writes
  kcon_rb without a space check, or BL616 USB OUT drops) (test018, test039, test010).
- Read back every power/boot command's answer before the next (blind commands after a flash were lost: rails off,
  BOOT1 still high) (test019).
- SDIO: 50 MHz 4-bit high speed is the top (BL616 SDIO 2.0): bus 21.4/21.5 MB/s, 0 CRC errors in 109 MB. Build with
  `-D SDIO2_MAX_PORT_NUM=4` (bflb_sdio2 defaults to 16). Nothing scans MMC0 at boot: rescan before first use. Arm the
  SDHCI card interrupt at the first SDIO IRQ attach (install.sh patch; RT-Thread never arms it: address 5.05 s instead
  of 0.33-0.59 s). lwIP DHCP ARP check off. bl616_nethub 7.8 KB code + 28 KB RAM; "no card" probe costs ~35 ms of boot
  (test015, test014, test100). MMC0 pads are dedicated (levels in 0x91580000 + 0x24) (test014).

## 9. Session supervision (BL616 power manager)

- **Time: no NTP, both clocks tuned on every exchange** (user, 2026-11-07, DESIGN.md 5.3.12): every server answer
  carries `X-Time: <unix s>` (server withTime), the BL616 sets its clock from any exchange (wifi_check.c take_time ->
  wall_clock_set); every BL616 link frame carries `;t=<unix s>` (k230_link.c), the K230 strips it in read_frame and
  sets CLOCK_REALTIME. **A clock is changed only when it is more than 5 s off** (or not set yet): no stepping for
  small drift. The BL616's HBN RTC keeps the time through the sleep.
- **The server drives the intervals** (user, 2026-11-07): the check-in answer's `"checkin"` (5 s - 1 h, default
  3600) and `"leakcheck"` (60 s - 7 d, default 86400), per device by `PUT /v1/devices/<id>/intervals`; the firmware
  keeps its defaults until an answer says otherwise.
- **mTLS and time (design decision, user 2026-11-10; DESIGN.md 5.3.12, test109):** the check-in goes over mTLS with
  the server key pinned (current + next). Certificate dates are ignored ONLY on the first check while the board has
  no clock (battery loss, first boot): pin, chain and host still checked; that verified answer's `X-Time` sets the
  clock; from then on dates are checked. Time only from a verified answer, never plain, no plain fallback; before it
  the clock floors at the build time. Device certs long-lived (~20 y), the server checks their dates.
  Built 2026-11-10: one CA (tools/pki/leakcam_pki.py) signs server + devices; CA cert, device cert and key in the
  board's FLASH (easyflash tls_ca/tls_crt/tls_key, written by provision_tls.py at make flash, chunks CRC-checked,
  never printed); tls_link.c (mbedTLS 3.6, TLS 1.3 + 1.2, server name `leakcam-server`, own date check in the verify
  callback - MBEDTLS_HAVE_TIME_DATE is off); server :8443 mTLS, CN must equal the device ID. Traps: (1) TLS 1.3 in
  this SDK needs PSA, and the SDK never sources mbedtls/Kconfig.psa.auto (components/crypto/Kconfig reads only
  Kconfig.tls-generic): sdk_patch.py adds it, then CONFIG_PSA_WANT_* in the defconfig take; (2) the SDK default
  MBEDTLS_SSL_MAX_CONTENT_LEN is 16384 = 32 KB heap per session: 4096 is enough (the server's flight ~1.5 KB);
  (3) the shell line is 120 chars (CONFIG_SHELL_CMD_SIZE): credentials go in 48-byte hex chunks.
- **The server drives the leak thresholds too** (user, 2026-11-10; DESIGN.md 5.3.16, thresholds.c, tests/test142):
  the probe's comparator reference (`"probe_mv"`, 500-1600 mV in 50 mV steps: ACOMP vio_sel x 50 mV) and the humidity
  alarm (`"humid"`, 50-99 %RH) are **attributes of every check-in (presence) answer**, per device by
  `PUT /v1/devices/<id>/thresholds` (kept in the server's thresholds.json). Rules: (1) **kept in FLASH** (easyflash
  blob `thr`, bl616_common/thresholds.c), not HBN RAM: a cell swap, a reset, an HBN wake and the setup firmware keep
  them; load right after easyflash_init(), before the probe and climate use them; (2) **write only when different
  from the stored values** (an hourly check-in must not wear the flash; one write per change); (3) applied at once
  (a new probe value re-arms ACOMP1: leak_check_probe()); (4) out-of-range values ignored on the board AND refused by
  the server; (5) the values in use reported back (`thmv`, `thrh`), the server judges `probe`/`rh` with the device's
  own values. Defaults until the server ever sent any: 1100 mV, 85 %RH. Any new per-device setting follows the same
  path: an answer attribute, flash on change, reported back.

- **On USB power the K230 runs all the time** (user, 2026-11-06, DESIGN.md 5.3.11): both firmwares hold it on while
  PGOOD is high; SESSION_MAX_MS and the session caps below apply on battery only (the heartbeat watch and the restart
  back-off stay). A firmware switch ends the session first (counted, switch_to_full.c switch_now). At the unplug
  (PGOOD falls) the running K230 reads the cell at once (STATUS or a read command), the BL616 keeps that reading
  (5.3.9: the USB-power reading is the charger's rail, never kept), then the battery rules switch it off.

- BOOT_TIMEOUT_MS 10 s (first heartbeat 0.9-1.53 s after power-on), 3 attempts, then 5 min / 1 h back-off (test036).
- **No power-on within 2 s of a slow (fed) off** (bugs/bug-008, 2026-11-19): an off while the K230's USB is up (the
  ROM's USB boot after a flash) falls in ~14 ms (D5 back-feed, bug-002) instead of 14-30 us; a power-on 300 ms later
  gave a dead K230 (no SPL, no heartbeat). k230_power.c: a fall over FED_FALL_US 1 ms (or none) arms FED_SETTLE_MS 2 s,
  and **the wait sits in k230_power_on(), not in the off** (any caller); `rails_on` is cleared only at the off's end
  (cleared at its start, the watch task powered on during the off and the off's pin parking broke the power-on).
- SESSION_MAX_MS 15 min (above the agent's 10 min hook limit), SESSION_MAX_RESTARTS 2 (a second READY = restart): a K230
  restart (1.015 s gap) and a hung agent with a live heartbeat thread are invisible to the 2 s heartbeat watch (test036).
- Heartbeat GPIO2 every 500 ms, HEARTBEAT_STOP_MS 2 s. Ignore K230_ALIVE until READY / the first 400 ms (it is JTAG_TCK
  at reset, toggles 239-249 ms after power-on). After rails off K230_ALIVE reads low, 0 of 5 pull-ups high (test036,
  test024).

## 10. K230 boot chain, DDR, NAND

- NAND offset 0: the plain `fn_u-boot-spl.bin`, not the EVB's `swap_fn_...` (ROM "exit code 13") (test006).
- **The slot writer (drivers/ota_nand) is tested on the host before any board** (2026-12-21, test130 HISTORY): its
  begin erases before it writes, and a block number 0 used for "no block" erased the SPL's first block on the bench
  board (the SPL's part starts at the chip's block 0; every part before started at block 8 or later) and then refused
  the write. `python3 tests/test130-ota-upgrade/slot_cases.py` (the real driver source on a NAND in memory, 18 cases,
  the SPL at block 0 among them) after ANY change there; a new part gets its cases first. No sentinel that is a valid
  value (block 0, offset 0, slot 0). Whatever erases the only copy of something is taken whole into memory and
  checked first (ota.c `part_update` for the SPL), and a failed READ of a place is a stop sign for the write that
  follows (the SPL's sum failed for the same reason one step before the erase).
- DDR: `K230D_SIP_LPDDR4_3200_ALLODT` (+50 % write, +18 % read, +49 % copy over 2667; 8 h 0 errors); never 3200 HW-ODT
  (flipped a bit in kernel text). 2D training needs `xxd` in the build container; the build wrapper runs make under
  pipefail (a failed build exited 0). DDR retrains on every cold boot, 399/399 after cuts (test025, test016, test028).
  Open: >= 5 cold starts at 3200 and the load with KPU + encoder busy (test025).
- SPI NAND 50 MHz, RX sample delay 5 in kernel and U-Boot/SPL (`CONFIG_SPI_NAND_SPI_FREQ=50000000`,
  `CONFIG_RT_SPI0_RXSD=5`, dts `spi-max-frequency=<50000000>`, `rx-sample-delay-ns=<6>`), for stability: faster clocks
  misread the NAND ID on the kernel's first read after reset (one byte late, 2 of 32 boots) and lost /bin and /sdcard
  (test017, SPEEDS.txt). The kernel re-reads the ID up to 3 times after a reset and logs `ID retry` (install.sh): one
  bad read must never cost the file systems. 20/20 boots clean at 50 MHz, raw read 15.7 MB/s, boot +0.06 s. Keep the U-Boot patch computing the DW SPI delay step in ps (Canaan's whole-ns gives
  1 ns instead of 1.25 ns). Verify clock/delay changes by checksum, never by driver status (ECC inside the W25N02KV
  hides mis-sampling as zeros with "0 errors") (test017).
- NAND program 4.6-5.0 MB/s and erase 2.46 ms/128 KiB are chip-limited; UFFS tops out ~2.1 MB/s write, 12.7-14.4 MB/s
  read (test011, test017).
- **K230 flashing uses our own burn loader** (firmware/k230_board/burn_loader.sh, flash_nand.sh; test005 HISTORY
  2026-12-20, a day lost). Rules from it: (1) a U-Boot gadget that replaces another USB device (the ROM's) must stay
  off the bus long enough for the host to see it (300 ms; U-Boot's 20 us made the loader enumerate at FULL speed on
  the bench host, which cut spare-area records mid-way and hid the loader from the flasher on another virtual hub);
  check `journalctl -k` for "not running at top speed" when a USB tool misbehaves; (2) UFFS tags go into the
  KERNEL's spare layout (W25N02KV: 12 bytes from offset 4 of each 16), not U-Boot's (offset 2), else both file
  systems mount empty; (3) the flasher sends the part's flag only to a loader that answers version 1; (4) a burn
  loader has no DDR: memory from the device tree; (5) every flash step must show its own end in the log (the flasher
  exits 0 when it never finds the loader), and the loader reads every written page back; (6) the BL616 forwards the
  K230's UART1 in `k230 usbboot` too (k230_session_listen), so the loader's console is on /dev/ttyACM1: read it
  first when a flash fails. Whole image 30 s (erase 8, write 20).
- Flashing: erase 0..248 MB before writing (the loader leaves stale blocks that break UFFS); `k230_flash_cli` exits 0
  on failure - match `^(Write|Erase) .* failed`. Whole K230 image ~25 s, BL616 4 s; production ~45 s/board (test005,
  test007, test019).
- (maybe, SPL-level code only) the ROM leaves UART/GPIO clocks gated: enable at CMU 0x91100024; raw binary at
  0x80360000 (test004).

## 11. K230 RT-Smart kernel and build (install.sh patches)

- A driver's own `dfs_file_ops`: set `dev->fops` (and anything in `wait_queue`) **after** `rt_device_register()`,
  which sets `fops = RT_NULL` and re-inits the wait queue. Set before it, devfs used its generic ops: `poll()` always
  0, so a program never saw a frame on `/dev/link` while `read()` worked (link_mux, 2026-11-05: no K230 program had
  ever received a link frame). Print `fops` in the driver's stat command; prove a device path with a user program
  that polls and reads it, not with the driver's own counters (test045).
- Kernel stays -O1: -O2 faults in the LWP signal return (trampoline 0xfffffffffffff000, latent bug) (test008).
- Keep: RT-Thread `poll.c` (re-arm the wake flag, remaining timeout) + `pipe.c` (POLLHUP without writer) - else poll()
  busy-loops (NAND reads 26 KB/s instead of 12.7 MB/s, idle thread starved) (test012, test011); `spinand_isbusy.c`
  (20 ms limit, two ready reads; the original returns -1 = "ECC corrected", stale buffers, good blocks marked bad) and
  install.sh must replace it on every run, not skip on a marker (test007, test012); "KPU bandwidth mapped"
  (`gnne_setup_kpu_bandwidth()` writes physical 0x91301d8c) (test008); SDHCI card interrupt (section 8); musl time zone
  0 = UTC (default +8 h) (test037).
- `CONFIG_RT_USING_REGULATOR=y` (without dummy regulators `pm_core_init()` fails, the KPU stays off, the first
  inference hangs in poll() forever) (test013). UFFS mounts nand0 /bin, nand1 /sdcard (the SDK mounts none). Canaan's
  `ai_2d_log()` off (faults at boot). Config with `board=leakcam`. Keep the camera-LED init when editing pins.py output
  (test007).
- Cannot turn off: RT_DEBUG, RT_USING_PROC + DFS_PROCFS, RT_USING_USAGE (SDK uses them). Off: VG_LITE, UART2/3/4,
  I2C_BITOPS, AF_UNIX, lwIP IGMP/RAW/loopback/ping, NETDEV/WLAN msh commands, OVERFLOW_CHECK, MPP FFmpeg,
  MPP_DSI_ENABLE_VIRT (app init 0.506 -> 0.49 s) (test008). (maybe) ISP set installed twice
  (MPP_ISP_CONFIG_INSTALL_BIN + _JSON_XML); FAST_BOOT_CONFIGURATION a boot lever (test008).
- Build: a full SDK build wipes `images/sdcard/app` - the app Makefile installs every file it needs; every folder in
  src/applications needs a Kconfig (test008). genimage overfills /sdcard (50 MB) silently: check contents against the
  partition (test013). ISP tuning trim pattern `ov5647-1280x960*` (test022).
- No wait loop spins: `rt_thread_mdelay(1)` + timeout, never `rt_thread_yield()` (the shell starved the 20 s watchdog
  feeder: silent resets) (test015; skill k230-rtsmart-hangs). `rt_free_align(NULL)` faults; kernel heap 8 MB (test016).

- The K230 shell's `date` reads the clock, but setting it there does not reach a running user program's
  CLOCK_REALTIME: drive a program's clock from its own input (the BL616's `;t=`), test it by moving the BL616's clock
  (`clock <unix s>`) (test138). The shell's `echo <text> <file>` appends and cannot create a file: a control file a
  test writes from the shell must exist (the program creates it) and the program reads its last token (test137).
- Bench reading of the K230 console: board.cmd() drains the port 0.3 s before it writes a command, so lines a
  program printed meanwhile are lost; read passively (`cmd(fd, None, secs)`) to keep them, and give lines that pass
  through the BL616's second CDC >1 s (test137, test138). The first BL616 console command after the port opens can
  go unanswered: check the answer and ask again (phone.erase, phone.creds; test113, test136).

## 12. K230 storage, boot time, memory

- UFFS mount time goes with used pages (~65 us per page with data): /bin one ISP set (1280x960, 0.68 MB), /sdcard
  32 MiB or mounted only when a session needs it; ship only what the product reads. Boot to app init 0.32 s (test022,
  test008).
- Power-cut safe writes: fsync each file, then a commit record in two slots, fsynced: 520 cuts, 0 committed files
  lost; app init after an unclean cut 0.33-0.52 s (test028). A full disk fails `Write file data failed` and keeps the
  other files; the clip store handles a partial file (UFFS keeps the last 128 KB block) (test011).
- 128 MB DDR = RT-Smart 58 MB (kernel heap 8 MB) + MMZ 70 MB; budget user memory so leakcam_wake always loads ("ELF
  loading failed" with 109 of 128 MB taken; "not use fast load, out of memory") (test025, test051, test039).
- Parse `chip_temp` by its "chip temperature: x C" line (test026). (maybe) Boot noise (SPL banner) reaching msh must
  not be interpreted (test025).
- Time: the PMU RTC starts at 2025-01-01 on every power-up: set it from the BL616 `WAKE` time; Y1 +27 ppm vs the 27 MHz
  timer; the driver registers at 0.255 s, no boot cost (test037). UTC everywhere.

## 13. K230 KPU, audio, video, camera, LEDs
- MMZ (69 MB) is shared by the KPU (nncase), the encoder (29.5 MB frame pool for 2 channels) and anything else:
  a program that takes it all (test memtest) makes the KPU and the encoder fail at start (`mmz alloc failed`). Budget
  MMZ per user and check every allocation at start (test051, 2026-10-30).
- Every write to /sdcard is checked: on a full /sdcard every fwrite of the encoder's drain stalled, the encoder input
  queue filled and both channels stopped (`out 0 fps`) with no error (test027, 2026-10-30). Check free space before a
  clip and stop saving, not encoding, on a short write. /sdcard is small (~20 MB free on the test image).

- KPU: change net int8 (whole net on the KPU, 0.5 ms/inference, 211 KB; int16 PTQ leaves 40 convs on the CPU: 6.3 s).
  Load kmodels through a stream (read-only streambuf), never a memory span (garbage/NaN output). nncase compile options
  set `input_shape` (+ `swapRB`) as compile_embed.py. `change_distance()` returns -1 (change) on a non-finite
  distance. CHANGE_THRESHOLD 0.43; one check 2.9 ms (test013; skill k230-kpu).
- Programs: -O3 -flto -march=rv64imafdcv (cpubench 314.6 vs 344.5 ms at -Os; +11.7 KB leakcam_wake, +127 KB
  leakcam_stream) (test008).
- Audio: VB pool for audio input (`vb_setup()`) before the AI (else the read hangs); map frames cached + flush
  (`frame_map()`; the non-cached view gave clicks on 64 B boundaries); drop ~2 s after codec power-up; gain 54 dB clips
  claps, (maybe) PGA 20 dB for 10 dB headroom; MIC_BIAS 1.4 V is enough. Open: 16 vs 48 kHz (test012).
- VPU: `kd_mpi_venc_send_frame(..., -1)` fails at once on a full queue: <= 3 frames in flight, back off ~2 ms, never
  spin. H.265 1280x960 2 x 15 fps CBR 500 kbit/s GOP 150 within 2 %; top 76-84 fps (1 ch), 82 (2 ch); +15 mA for 2
  channels; ~363 KB in the first second. Stream buffers come from the VB pool (`k_venc_attr` has no stream_buf_*).
  (maybe) Never run capture and another VB-pool owner at once (test027).
- Camera: GPIO62/63 (CAM_IO1) end up with both pull-up and pull-down at run time: something re-configures them after
  pin init (open) (test029).
- Camera streams: **init + start_stream once, never stop in a running program** (the closed VICAP/ISP library: a
  start after stop fails "VsiCamDeviceGetPathStreaming stream failed(12)"; stop + deinit then init fails "sensor open
  failed"; a full close (deinit + vb_exit) and open per shot works but leaks ~1.6 kernel threads + ~240 KB kernel heap
  each, the job hung after ~20). A shot takes frames from the running streams; the session's power ends them. The
  running pipeline holds ~33 threads and ~5 MB kernel heap, flat (test143, test137, 2026-11-12).
- **Native 2592x1944 needs a memory split and no frame copies** (2026-11-12): RT-Smart 48 MB / MMZ 80 MB (sdk
  defconfig). MMZ: 2 raw (10.1 MB) + 2 NV12 (7.6 MB) per camera ~71 MB, the sample's 3 + 3 = 106 MB does not fit. The
  video encoder takes its page tables from RT-Smart's **page allocator** ("mvx_mmu_alloc_page: fail" at 32 MB with
  2.9 MB pages free; the kernel heap is not it). Frames are read in their video buffers (cap_release_all callback).
- **JPEG on the VPU, never in software:** MJPEG channel fed the held VICAP frame (kd_mpi_venc_send_frame), EXIF APP1
  spliced after SOI; the VICAP channel needs `alignment = 12` and a height of whole 16-row blocks (1944 -> 1936
  cropped). 2 native pictures in 0.4 s (software: 1.4 s each). Keep the channel open (no create/destroy per picture).
- **The leak check sends the NATIVE frame, never a reduced one** (user 2026-11-12: "low resolution will not see any
  leak"; since 2026-11-18, DESIGN.md 5.3.30: nothing is compared on the board): both cameras' native frames as JPEGs
  (quality 90, the VPU) in one `POST /v1/devices/<id>/check`, the server's answer waited for, then
  `DONE,<cam0>,<cam1>,n=,c=`. Channel 1 (ISP-scaled 320x240) is only for the light probe and the exposure.
- **A leak check holds the radio like a capture:** the BL616's own check-in waits for `leak_check_busy()` (presence.c)
  as for `capture_busy()`; a check-in in the middle took the radio and cut the K230's upload connection while it
  waited for the judgement (2026-11-18, tests/test153).
- **The test harness must keep the K230's background lines:** board.cmd() drains the port before its command; Run.k
  reads what is waiting first (the job's verdicts were silently lost from console.log until 2026-11-12).
- **Focus is judged on the server, not in the leak check (DESIGN.md 5.3.30, 2026-11-18):** the board no longer
  scores focus in checks; the focus session still streams and scores on the board until the server scores its key
  frames (5.3.17). The session (`FOCUS,<cam>` over the cable) locks the exposure and keeps the LEDs on, so only the
  lens moves the score; FIMG lines stay under UsbLink's 160 characters.
- **Video (DESIGN.md 5.3.14, test147):** H.265 on VENC 1/2 fed the running native streams; each channel ~14 MB of
  RT-Smart pages (close the JPEG channel first); 2 Mbit/s per camera (4 overran the bridge: lwIP ENOMEM); send the
  frames' own pts (the rate is 7.5 fps with two native cameras: ~80 MP/s through the ISP, clock already 400 MHz);
  `send()` ENOMEM/EAGAIN is retried, never taken as a dead link; after a failed send close the socket without the
  chunked end marker (the server would read it as data).
 drain (dump with timeout 0) before a probe; judge "lit" frames by pts
  (>= probe pts + 1.5 periods), not by frame counts (a part-lit frame passes the brightness band), **and by the moment the
  LEDs were on** (`cap_lit()`: read out and exposed wholly after it; test166, 2026-12-22: the net and the presets between
  the probe and the LEDs let half-lit pictures pass). A check for it: each picture's rows against a wholly lit one.
- **No second native frame while one is held** (tests/test159, test163): the channel's 2 NV12 output buffers = one
  held + one the ISP's; a dump then times out. Work on a second frame = copy the held one to plain memory (7.6 MB),
  release it, take the next, write the result into a fresh dumped frame (vicap_cap.c cap_focus_begin / add / end).
- **Sim tokens: no key may end in another** (`afstack=3` was read as `stack=3` by job.c's strstr and the runner's
  regex, 2026-12-20): the merge token is `afmerge=`.
- **Search loops written on the host are 30-50 times slower on the K230** (afmerge's fit: 0.1 s host, 4.4 s board):
  time every new image-wide loop on the board, in the step's log line, before calling it done.
- **IR LEDs add nothing through the IR-cut lenses** (same exposure: room 67 / IR 68 / white+IR 96): IR off.
- **Bridge end = station leaves:** wifi_link_stop() alone left the station associated for a gone K230 ("sdio2 not
  ready"); the next own check-in got a stale lease and no TCP (0x15), 3 = setup firmware. wifi_link_sta_leave() with it.
- Auto exposure moves in 3-frame steps: keep the frame once 7 frames are within 2 levels (one step's plateau is not
  steady), black frames never count (a just-started stream gives ~14 black frames, then a ramp to frame ~40); warm,
  with the LEDs just on: 14-25 frames, LEDs ~0.5-0.7 s per shot (was a fixed 20 frames, wrong for cold starts).
- **LED dimming needs CTRL low for 2.5 ms before each start** (test166, 2026-12-22): the TPS61161 picks its dimming mode at
  start-up and keeps it; without the pause (`led_set()` LED_SHUTDOWN_US 5 ms) it ignored the duty and ran at full. Prove a
  power setting by the light in the picture, never by the shot line. 50 % = 0.60, 75 % = 0.85 of full.
- **After an update cut the K230's power (`k230 off` on the BL616), never the K230's own `reboot`:** it came back without a
  network interface (test166, 2026-12-22). Open: whether a K230 crash or watchdog restart does the same.
- LEDs: PWM0..2 share one counter, a never-configured channel outputs high: disable all off channels first
  (`led_set()`). 100 % duty ~1.7-1.9 W per chain; short lit shots (< 1 s) within the cell's 2C (test009).

- **Camera close and reopen inside one program run (tests/test160, 2026-11-19):** (1) close every VB user before
  the cameras' VB exit (the microphone, the JPEG encoder, then the cameras: job.c cams_close), else "Blk in this pool
  occupied" and no camera ever again; (2) Canaan's kernel audio driver (libaudio.a ai_dev_i2s.o) starts two threads with
  320 KB stacks and never checks the create: the kernel wraps (firmware/k230_board/rtsmart/kwrap/leakcam_kwrap.c,
  `-Wl,--wrap=rt_thread_create,--wrap=rt_thread_startup`) give them 32 KB (measured peak 1.6 KB) and refuse
  rt_thread_startup(NULL); the microphone opens right after the VB init, before the camera pipelines (cap_vb_up);
  (3) anything that keeps an ISP context pointer (wb.c handle[]) forgets it at the close (wb_cams_closed); (4) every
  close and reopen still loses ~4.3 KB of the 9 MB kernel heap and breaks it up: after ~9 cycles the VPU finds no
  memory: no reopen loop in the product.
- **Prebuilt kernel libraries are wrapped like the user-space ones:** a fix for a Canaan kernel library (no source)
  is a `__wrap_` in leakcam_kwrap.c plus the symbol in rtconfig.py's LFLAGS (install.sh), after reading the call site
  in the disassembly (the T-Head objdump in the build container).

## 14. Thermal

- Open board: die 44.7 C idle, 52.7 C CPU+DDR, 60.5 C sustained DDR, 60.2 C full camera-free load (~5 min); ~9.5 C
  above the board; cools in ~20 s. Open: the die limit, the closed enclosure, KPU/encoder/camera load (test026,
  test025, test051).

## 15. Build flags (user, 2026-10-29)

- Product: BL616 -O3 + LTO (remembered-AP join 168 vs 272 ms at -O2; image 1637200 vs 1330080 B); E907 -march already
  full. K230 kernel -O1, programs -O3 -flto. Test firmware: SDK default flags for fast builds; -O3/LTO only in
  optimisation tests (test040, test008).

## 16. The phone app's UI rules (user, 2026-11-07; full set: skill leakcam-app-ux)

- **Every user-facing step well under 15 s, with a spinner** and a line saying what happens (DESIGN.md 5.3.4); a
  person closes the app after 15 s. Board periods (check-in, leak check) are not user-facing: the app never makes a
  person wait for one (a Wi-Fi change goes to the server and the app is done: 5.3.13).
- **List rows: the board and its icons only.** Rare actions (Delete, later rename/reset) in a three-dots PopupMenu at
  the row's end, after the icons; never a text button in a row (it broke every row's layout). Rows vertically centred;
  check a row change with a screenshot (`adb exec-out screencap -p`).
- **Battery-friendly polling** in the product (presence 10 s, scans 30 s); the bench's faster periods only through
  the debug build's `leakcam_fast_timing` switch.
- **The leak alert** is the most important use case: full screen over the lock screen, the bundled attention-signal
  tone (res/raw/leak_alert.wav) on the alarm stream, repeating until "I see it", through silent and priority DND; the
  sound URI by resource name (a channel keeps the URI it was made with). The alert names the board by its network
  ("Leak — LEAKCAM on <SSID>"), then what found it, the time, the serial and the signal bars.
- **Take photo / Take video** are the main actions (DESIGN.md 5.3.14): over BLE when in range, else at the next
  check-in (the server's `capture` in the answer); a 15 s video, uploaded to the media server, played in the app.
- **Every leak is recorded: 4 pictures + one 15 s video** (user, 2026-11-07; DESIGN.md 5.3.13): the board starts them
  itself right after the leak check that found the leak (the K230 is on), uploads them, reports them; the server's
  answer to the leak's check-in also asks for the set (`capture` kind `leak`, photos 4, secs 15) as the fallback; the
  leak alert opens them in the app.
- **After the leak alert** the app opens on that board's leak panel with its pictures and video (DESIGN.md 5.3.13).
- **Media IDs** `<device>-<unix s>-p1..p4|v1`: the server makes them per capture, the board uploads under them, the
  push lists them, the app's gallery fetches `GET /v1/media/<id>` (DESIGN.md 5.3.13).

## 17. OTA of the BL616 full firmware (tests/test130, 2026-12-20)

- The server sends the image in TLS records of 2048 B at most (server/main.go `SmallWrites`): the boards' mbedTLS
  receive buffer is 4096 B and Go sends up to 16 KB a record. Without it the board is offered the image at every
  check-in and never takes it, with nothing in the server's log. The cat feeder's server has the same cap.
- The image for the server: `xz -k --check=crc32 --lzma2=dict=32KiB bl616_full.bin` (the setup firmware's unpacker
  has a 32 KiB dictionary), copied under temporary names and renamed when whole. The running image plus the .xz
  must fit slot 0's 2 MB (1236352 + 679024 B fitted).
- An offered image that is not taken within two check-ins is a fault to look into at once, not something to wait on.

## 18. K230 image over the air and the held check-in (2026-12-20, tests/test130, test165; DESIGN.md 5.3.7, 5.3.12)

- Our NAND slot writer is `/dev/otaslot`: Canaan's SDK registers its own `ota` device first, and a second
  registration of the name fails silently. A kernel device's name is checked against `list_device` of the stock image.
- The slot's commit ioctl verifies the image itself (length, read-back SHA-256 against the K230 header): no caller
  can switch to an image the SPL refuses.
- The K230 asks for its image at the end of every leak check, before the last `DONE` (the BL616 ends the bridge
  with it); the server's image is the SDK's `images/opensbi/opensbi_rtt_system.bin` as `k230_rtt.bin`.
- Only a power-up boots a new slot: on USB the K230 asks the BL616 with `RESTART`.
- Server code that waits (a held check-in) never calls a function that takes the server's lock while holding it
  (`image()` does): the first held check-in of a real board locked the whole server; the Go tests had no image file.
- A held check-in has its own deadline on the board (the hold + 10 s), else a dead server is never a missed check-in.
- The app Makefile of the K230 program tracks no header dependencies: install.sh copies every source, so all
  objects rebuild; never build it from an SDK tree edited in place.

- **RT-Smart's page pool, measured 2026-12-20 (the program's `memory:` lines, /dev/sysstat; firmware/VIDEO.txt 6b):**
  33.8 MB in all, 27.9 MB free at the program's start, 21.3 MB with the cameras open (their open: 6.5 MB of pages,
  5.8 MB of kernel heap); one native H.265 channel 12.9 MB. Everything in the slot's ROMFS (the program, the net:
  8.1 MB) is RAM twice: in the kernel image and as the program's own pages. Two channels do not fit beside the
  normal program: the video gets its own light image (`rtt_v`, DESIGN.md 5.3.14 "The video image"), chosen by the
  BL616 with `V` on the link at power-on, read by the SPL. Before adding anything to the K230 image, add its bytes
  to this budget and run a video of both cameras.
- **Memory readings on the K230:** `/dev/sysstat` (our driver, sys_stat.h: pages and kernel heap). There is no
  `/proc/meminfo` and no `/dev/canmv_misc` on the product image.

## 19. Working without the cable (2026-12-20; DESIGN.md 5.3.11, tests/test164, test165)

- The bench works over Wi-Fi: BL616 and K230 images over the air, commands by the held check-in (a setting on the
  board ~2 s after the server took it), the K230's console at the server (`GET /v1/devices/<id>/klog?tail=N` on the
  bench server's 8090). Read the forwarded console before asking for the cable.
- The forwarded console is output only and comes after a capture, not during it (one radio). A fault that needs
  shell commands on the K230 still needs the cable, or a line the program prints itself: put the figure into the
  program's log (`mem_note`, `step`) instead.
- A capture ends with the K230's session: anything that holds the check-ins (capture_busy, leak_check_busy) must end
  when the K230 dies, not at a guard timer, or the board is silent for minutes exactly when its log is wanted.
- RT-Smart memory is a budget of its own beside the MMZ: the program is copied from the slot's ROMFS into pages
  (twice in RAM), each H.265 channel takes ~12-14 MB of pages for its page tables (`mvx_mmu_alloc_page: fail`,
  `MMU ABORT` when short). Data the program only reads (a kmodel) is a ROMFS file read through a stream, never
  `.incbin` in the program. A feature's test includes the leak record's video.
- `git apply` of several files is all or nothing, and a `tail` of its output hides the failed file: apply file by
  file and grep the result (the feeder's first held-check-in build lacked half the change, 2026-12-20).
