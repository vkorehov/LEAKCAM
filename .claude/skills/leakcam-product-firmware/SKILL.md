---
name: leakcam-product-firmware
description: How to write the LEAKCAM product firmware (BL616 power manager + K230 RT-Smart apps) from scratch, using only what the rev 1 board tests proved - each test is one use case with a working recipe, its obstacles and the rules they taught. Use before writing, restructuring or reviewing any product firmware code (firmware/, the BL616 application, the K230 agent / wake / stream programs, the K230 image), when deciding how to implement a product function, and when planning which test proves a new piece. The first product firmware is in attic/firmware (reference only, never booted / partly unproven).
---

# Writing the LEAKCAM product firmware

The first product firmware (attic/firmware, moved 2026-10-31) was written before the board tests and much of it
never ran on the board: the BL616 product image never reached its USB console on rev 1 (test015/test040), its
slice/alarm/session logic and its copies of the sleep, comparator and Y3 fixes are unproven. Every test ran the
**test firmware** (tests/firmware/bl616_powertest) and the **K230 test image**
(tests/firmware/test_install.sh). The rewrite builds the product out of what those proved.

Use-case cards, one per test, with recipe / obstacles / rules / open: [USECASES.md](USECASES.md).
Related skills: leakcam-product-build (product rules by subsystem, rev 2), firmware-crash-recorder (in every
firmware), bl616-wifi-firmware, k230-kpu, k230-rtsmart-hangs, leakcam-test-metrics, board-bringup.

## 1. Method: every product function = a proven use case

1. **Pick the use case** (USECASES.md). Its test is the specification: the figures are the budget, the Pass is the
   acceptance, the obstacles are the traps.
2. **Start from the code that passed the test**, not from attic/: copy or link the test-proven module and its exact
   settings (cards name the files and functions). Where the product needs a variant, change the smallest thing.
3. **Keep every fix the obstacles taught** (patches, ordering rules, guards). A fix dropped "to simplify" brings the
   obstacle back; the cards say why each exists.
4. **Re-prove it in the product image** with the same test's run.py (the harness runs product images too); a
   product function is done when its test passes on the product build with the metrics (skill
   leakcam-test-metrics). Untested product code is not done.
5. **Unproven use cases** (cameras, leak pipeline, server, nn update, scheduler, TLS, battery-wake
   with stored credentials): write them only together with their test, and run that test first.
6. **attic/ is reference only and fully decoupled**: nothing builds from it, nothing is copied from it unproven.
   The proven K230 programs live in tests/firmware/k230_apps (the test image's copy); start the product's
   versions from there or from the BL616 test firmware, and keep the test copy building until the product
   replaces it.

## 0. Product application standard (user, 2026-11-05) - every product program and firmware, always

Every product program (K230 `leakcam`, every K230 program after it) and firmware (BL616 setup and full) meets all of
these from its first build; a change that drops one is not done:

1. **Instrumented.** Each step logs its time since boot (K230: `t <ms>` from CLOCK_MONOTONIC; BL616: the mtimer) so
   a test reads the startup and step speeds from the console without extra code. The speeds go into the test's
   metrics (skill leakcam-test-metrics).
2. **Memory and leaks measured.** The heap at the start, at each phase and every N repeated operations (K230: program
   break growth `heap +<B>`, musl has no mallinfo, plus the kernel's `free` read by the test; BL616: mem_stat). Every
   repeated operation gets a leak verdict in its test.
3. **Crash recorder on both chips.** Faults, watchdog hangs, asserts, stack overflows, allocation failures recorded
   with a backtrace in reset-surviving memory (BL616: crash_rec.c, skill firmware-crash-recorder; K230: to build, the
   same record). Records are sent to the server the next time Wi-Fi is up (BL616 directly, DESIGN.md 5.3.3; the K230's
   through its next session with Wi-Fi), and kept until the server has them.
4. **Fail fast, report at once, recorded.** A fatal error (a device that does not open, a protocol state that cannot
   happen, an allocation that fails) ends the program or resets the chip immediately with one log line naming it and
   **always the crash record written with its words** (BL616: `crash_rec_fatal("...")`, kind "fatal", never a bare
   vAssertCalled for a known cause; a K230 failure: the BL616 records it, `crash_rec_k230()`, kind "k230 fatal", from
   the K230's `FATAL: <words>` console line or the session's bad end - no heartbeat, link down - until the K230 has its
   own recorder): no silent retry loops, no limping on. Recoverable errors (a lost frame, a busy radio) are retried
   with a bound and logged. **A failure ends in power off** (battery, user 2026-11-05): a K230 program that ends
   stops the heartbeat and the BL616 cuts the K230's rails 2 s later, logging why (the K230 cannot switch its own
   rails); waits are short (READY: 3 tries, ~5 s, the BL616 is up before it powers the K230).
5. **Protocol keywords uppercase** (commands, answers, answer keywords such as OK, ERR; values such as the WAKE reasons stay lowercase: setup, leak); free data as
   is (memory uppercase-protocol-commands).
6. **Secrets never printed**: Wi-Fi credentials (also hex), the pairing PIN; frames that carry them are not logged.
7. **Only what is used** (section 1a): no dead modes, no test hooks in the product.

## 1a. Clean product rules (user, 2026-10-31)

- **Only what is used.** Product files hold no unused function, variable, macro, include, file, build option
  (CMakeLists / defconfig / Kconfig / FreeRTOSConfig) or script line. A pin the use case does not touch stays at its
  reset default unless the hardware needs it parked (a node between VIL and VIH, a back-feed path). Add a thing in
  the MR of the use case that uses it, not before. Shared modules also built by the test firmware may carry a
  function only the test firmware calls; the linker drops it (--gc-sections); split such a module when the product
  grows around it.
- **Product only.** Test firmware, test shell commands, bench programs and test build steps live with the tests
  (tests/firmware: bl616_powertest, k230_apps, k230_hello, test_install.sh), never in firmware/.
- **No firmware under tools/.** tools/ holds only host CLI tools (run_tests.py, harness, bl616_isp.py,
  crash_decode.py, MCP servers); anything that runs on the board or builds an image is firmware/ or tests/firmware. A product debug command exists only when a
  test runner needs it to check the product (e.g. `prov` prints the stored network as length + CRC).
- **Clean and clear.** One job per file; names say the use case (provision.c, usb_power.c, k230_power.c); comments
  name the test that proved a rule; no test-firmware wording ("pt_", "as the product") in product files.
- **One MR per use case** on the home Gitea (origin, http://192.168.1.131:3000/vkorehov/LEAKCAM): branch
  `product-vN-<use-case>`, the minimum code for that use case, its test re-run on the product image, results in the
  test's README/HISTORY; the user reviews and merges. Restructuring and documentation outside the product go to main
  first, then the MR branch starts from it.
- **Layout:** firmware/bl616_full + bl616_setup = the BL616 products (main.c, one file per use case or device,
  README.md listing the use cases); firmware/k230_board = K230 board support (and the link headers shared with the
  K230: k230_link.h, k230_linesplit.h); the K230 product programs come with their use cases.
- **firmware/bl616_common = only what BOTH the full and the setup firmware build** (user, 2026-11-02). A module one
  firmware uses goes into that firmware's folder (ble_pairing.c: bl616_setup); a module only tests use goes under
  tests/ (aht20.c: tests/firmware/bl616_powertest), never into firmware/. Decide from what each firmware compiles and
  includes (CMakeLists sources + the #include closure), not from mentions; when a firmware stops using a module, move it.

## 2. Architecture that the tests support

- **BL616 = power manager and radio.** HBN level 0 between wakes (35 uA); wakes on RTC (Y3), leak comparator
  (ACOMP1), USB plug (ACOMP0); powers the K230 only for a session; owns the session end (READY timeout, heartbeat,
  caps, back-off); radio: NetHub SDIO bridge for the K230 session, BLE provisioning only on USB power, own short
  Wi-Fi check / server poll; watchdog + isp + crash recorder.
- **K230 = the session.** RT-Smart from NAND (SPL boots RT-Smart directly), agent on /dev/link (link_mux on UART1,
  shared with the console), heartbeat on GPIO2, sets the clock from WAKE, reads VBAT, runs the wake program
  (capture -> imgdiff -> change net -> server -> clip), says SLEEP and stops the heartbeat.
- **One link** at 2 Mbaud set at boot on both chips from `LINK_BAUD` (firmware/k230_board/k230_link.h); frames
  `$seq,CMD,args*CRC8\n`, ACK/resend 300 ms x5; the console shares the wire via the same line splitter.
- **Proven code that stays in firmware/** (the rewrite builds on it): BL616 `wifi_link.c`, `wifi_check.c`,
  `ble_pairing.c`, `aht20.c`, `crash_rec.c`, `wdg_guard.c`, `mem_stat.c`, `usb_console2.c`, headers
  (`board_pins.h`, `k230_link.h`, `k230_linesplit.h`, ...), `bl616_leakcam.ld.in`, `host.mk`, `sdk_patch.py`,
  `lwipopts_user.h`; K230 `firmware/k230_board` (install.sh SDK patches, link_mux, bl616_nethub, dts, defconfigs,
  genimage, flash_nand.sh). Sleep / comparator / RTC code that passed lives in bl616_powertest main.c
  (`cmd_sleep`, `pt_hbn_enter`, `rtc_on_xtal`, `leak_acomp_init`, `usb_acomp_init`, `wake_reason_take`,
  `cmd_session`): move it into product modules, do not use attic/firmware/bl616 copies unproven.
- **K230 programs proven on hardware:** `leakcam_agent` (session without camera/server), `leakcam_stream -m`
  (microphone), `venctest` encoder settings, `change.cc` + `leakcam_kputest` (KPU). Host-tested only:
  `leakcam_wake` decision flow, `vicap_cap.c`, `netclient`, `nnstore`, `rtmp`, the VICAP->VENC bind.
  The test image builds them from its own copy, tests/firmware/k230_apps (test_install.sh); the attic is
  never read by any build (user, 2026-10-31).
- **On USB power the K230 is on the whole time** (user, 2026-11-06, DESIGN.md 5.3.11), in the setup firmware (the
  relay) and the full firmware (the normal job): no battery budget on USB, the battery read the moment USB is pulled
  (the K230 already up), session caps on battery only.

## 3. Cross-cutting rules (each from several tests; details in the cards)

**One K230 product image (user, 2026-11-05; DESIGN.md 5.3.8):** the BL616 picks the K230 program at each start with
the WAKE reason (the answer to READY): `setup` = the USB setup relay, anything else = the normal session. No image
switching, no extra pin or flag. The product kernel carries CherryUSB CDC ACM on USB0.

**Firmware upgrades (user, 2026-11-05; DESIGN.md 5.3.7, tests/test130):** the K230 image and the BL616 full firmware
upgrade over the air, started by the server (the check-in answer names the newest version), automatically: no prompt,
no app, no user step. Every image checksum-verified before the switch; any failure keeps the old one and the next
check-in retries. The setup firmware changes by wire only.

**Who uses a board, and setup (user, 2026-11-04; DESIGN.md 5.3.4, 5.3.5):**
- The setup channel is the most reliable one there: the phone app over a USB-C cable (phone = USB host) > BLE >
  Wi-Fi through the server (only to move a set-up board to another network).
- BLE pairs only with the board's PIN; a phone that has not paired 10 s after connecting, or whose pairing failed,
  is dropped (ble_pairing.c auth_task_fn; the HCI disconnect from a task, never the timer task: the host asserts).
- The server is the one source of truth; the app is only one client (a web interface may follow): users, boards and
  states live on the server, clients only use its API and keep nothing.
- The server holds the list, the app none: the app stores no boards (no devices.xml), it always asks the server for
  the boards registered to its phone (`GET /v1/phones/<phone id>/devices`, phone id = Android ID). A phone is
  registered when the server issues it the pairing PIN (every setup asks for it); a delete goes to the server, then
  the list is read again; a deleted board never comes back into the list by itself. With no
  phone left the server answers the check-in `410 Gone`: the full firmware switches to the setup firmware ("unused")
  and checks for leaks only every 24 h (tests/test111 step 7).
- Leak detection runs in the full firmware also without presence; a leak found then is stored in flash as ONE record
  (trigger type (probe, humidity, picture), the AHT20's humidity and temperature, probe voltage, picture reference id - the picture stays on the K230) and
  sent with the first check-in once presence is back, deleted only after the server confirmed it. Presence must not
  flap: lost only after several missed check-ins in a row (DESIGN.md 5.3.6).
- The app shows the link and power per board: a USB icon only for its own USB link, a plug for USB power without
  it, a battery otherwise; signal as bars, the dB value on a long press (tests/test129).

**Fail fast on serious issues (user, 2026-11-01):** malloc failure (FreeRTOS hook and wrapped malloc/calloc/realloc),
assert, stack overflow, corrupt state: the crash recorder records and the chip resets at once; no fallback paths for
"no memory" in product code (skill firmware-crash-recorder section 1). **Every return value is checked** (user,
2026-11-01: "always check return values"): serious failures (init, creation, registration) call vAssertCalled()
(recorded, reset); an expected harmless failure is handled explicitly, `(void)call(); /* why */`; nothing is
silently dropped. An init that fails (partition table, easyflash, RF calibration) calls vAssertCalled(). SDK wrappers that swallow
a result are bypassed: `bflb_mtd_init()` is void around `bflb_boot2_init()`, so call `bflb_boot2_init()` and check it.

**State, not events: reconciliation and eventual consistency (user, 2026-11-01; test106 stall):** every exchange
between devices (phone<->BL616 BLE, BL616<->K230 link, device<->server) keeps its truth as readable state on the side
that owns it; events and notifications are only the fast path. The other side re-reads the state (poll while waiting,
read after a reconnect or timeout), handles a read and an event the same way (idempotent), and resets the state at
session start so a read never returns an earlier session's result. A lost message may only delay the answer, never
lose it. A logical stall (a lost notification, an operation that never reports) is a design gap fixed this way, not a
crash-recorder case: the crash recorder is for faults and whole-system hangs only. Applied (tests/test110): COMMIT carries the
phone's attempt id, STATUS (state, detail, attempt) is the last commit's state kept across connections, the board
stores a passed check also with the phone gone; the app reads STATUS every second besides the notifications, after a
lost link or Bluetooth off reconnects and reads it for its attempt (20 s), retries a failed connect 3 times, and never
claims what the board did without having read it.

**Power and pins (001, 003, 033, 036):** reset asserted before K230_PWR is an output; then K230_PWR, wait 3V3
(~1.7 ms, >=4 of 5 SDIO pull-ups), BOOT1 driven low from start-up, release reset. Off: stop SDIO bridge and radio,
park every K230-side pin analog, reset, PWR low, 300 ms settle. Never drive K230-side pads with its 3V3 down.

**HBN (021, 031, 032, 034, 035, 038):** level 0 only (level 1 loses HBN RAM). At main(): clear HBN_SRAM RET/SLP
before any HBN-RAM access, read + clear wake IRQs (ACOMP1, ACOMP0, RTC). Before sleep: rails off, Y3 confirmed
counting (else RC32K), clear IRQs, arm the leak edge opposite its state, arm USB then check presence (arm first,
then look; present = no sleep), `HBN_Hw_Pu_Pd_Cfg(DISABLE)`, HBN-RAM writes, `HBN_Set_HRAM_Ret()` last, enter from
TCM noinline code. State only in linker-placed `.hbn_noinit`; never HBN_RSV2/RSV3.

**Comparators (034, 035):** reference = vio_sel x 50 mV, the scaling factor does nothing. Leak vio_sel 22 = 1.10 V,
30 mV hysteresis; PGOOD vio_sel 33 = 1.65 V, 50 mV; slowest bias; pads analog only. ADC after settle (50 / 250 ms),
calibration kept across HBN.

**Never block / never spin (015, 018, 039, 100, 027, 013):** no blocking in Wi-Fi event, NetHub vchan RX or BLE
host callbacks - queue to own tasks; nothing busy-loops above IDLE (mem "deleted > 0" = IDLE starved); BL616 UART RX
by interrupt into a ring; K230 waits `rt_thread_mdelay` with a deadline (20 s WDT feeder at prio 25), never
`rt_thread_yield`; every hardware/library wait bounded (KPU runtime, venc send_frame), every write checked.

**Radio (040, 100, 106, 042):** NetHub up before Wi-Fi; SDIO pads DRV_0; leave and wait idle before any connect;
remembered-AP join first; BL616 has no IP during a session; a BLE credential check wins the radio; BLE only on USB
power, gated at connect, LE Secure Connections, no bonds; empty PDS-reset hook (else USB dies); easyflash init once
after `bflb_mtd_init()`; Wi-Fi RAM at 99.6 %: budget every buffer; set the country code (SDK default CN).

**Secrets (040, 106):** `sdk_patch.py` before every build (ECC on, no LTK / key rows / `Exec psk`, WRAM >= 8 KB
guard, NetHub buffers); check every image's console for secrets; credentials never on a command line or in a log.

**K230 image (006, 007, 008, 017, 022, 025, 039):** plain SPL at 0 and 512K; SPL/U-Boot from source with the
LEAKCAM dts; DDR 3200 all-ODT; NAND 50 MHz RXSD 5 in SPL and kernel with ID retry; UART1 100 MHz + fractional
divisor in SPL/OpenSBI; all install.sh patches (UFFS mounts, spinand busy-wait, OOB 64 B, poll re-arm, pipe
POLLHUP, AI2D log off, KPU ioremap, SDIO card IRQ + FUNCE, no DHCP ARP check, UTC, one ISP set,
RT_USING_REGULATOR); kernel -O1; fewer bytes on /bin and /sdcard = faster boot (UFFS mount ~65 us per used page).

**Storage (005, 011, 028):** erase the whole range before writing UFFS images; never trust the flash tool's exit
code; data + fsync, then a small commit record in two alternating slots + fsync; check free space before and every
write (a full /sdcard stalled the encoder); /sdcard is 32 MiB.

**MPP / memory (012, 013, 016, 025, 027, 105):** each MPP user vb_set_config + vb_init + its own pools (AI pool,
VENC attached stream pool, VICAP `VB_INVALID_POOLID`); one process owns MPP at a time; tear down in reverse +
vb_exit; read driver-shared buffers through a cached map + flush; kmodel loaded through a stream, int8 only; kernel
heap 8 MB (big buffers to MMZ 70 MB / user); never `rt_free_align(NULL)`; plan KPU + encoder + capture to fit.

**Session (024, 036, 101, 102):** watch the heartbeat only after READY (JTAG_TCK toggles at 239-249 ms); READY
timeout 10 s; heartbeat stop 2 s; 15 min cap; 2 restarts; 3 retries then back-off; every exit cuts the rails. Energy
= session seconds x ~228 mA; LEDs +0.73 A only for the grab.

**Battery (023, 038, 105):** VBAT only from the K230 ADC while it runs: 64-read mean, 5329 mV full scale; on USB it
is the charger rail, not the cell. No firmware cutoff and no lockout since 2026-12-09 (DESIGN.md 5.3.1; before: a cut
at 3.10 V under load, unlock with USB and >= 3.50 V): the board runs until the cell's protection cuts (~2.4 V; rev 1
has no hardware cutoff, bug-004); the BL616 with U5 works down to 2.0 V on the battery plug (cat-feeder's board,
2026-12-13).

**Every firmware:** watchdog (8 s, top-priority feeder), `isp` command, crash recorder + breadcrumbs (skill
firmware-crash-recorder), memory statistics; leak-check every repeated operation.

**Speeds (SPEEDS.txt):** the fastest step stable in every test, proven by >= 32 cold boots and checksums: SDIO
50 MHz 4-bit, NAND 50 MHz, DDR 3200 all-ODT, link 2 Mbaud, CPU 1.6 GHz, I2C 400 kHz.

**No automatic switch under a phone's setup (cat-feeder test104, 2026-12-03; both products).** A set-up board sent to
its setup firmware for a NEW setup still has the old network stored, so every automatic "stored network works ->
back to the main / full firmware" path (the start check-in, the periodic one on USB, the 6 h way back, a plug check)
succeeds and resets the board in the middle of the phone's setup; the app then reports a pulled cable or a lost link.
Rule: every such path first asks "is a phone setting this board up?" and waits: BLE connected, PIN given on the cable
(`usb_setup_authed()`), or sent here by the phone itself (`setup_why` "cable" in the feeder: own check-ins held until
the phone's credentials are checked, the cable leaves, an explicit `switch_to_main now`, or 120 s; "wake" in LEAKCAM:
the start is not a plug, no check). A new automatic switch path gets this guard and a test that sets up an
already-set-up board again over each channel (feeder test104 step 10). When the app says "unplugged" or "lost" and
nobody touched the cable, read the board's switch log first.

## 3a. Device <-> server: synchronised, acknowledged, reconciled (user 2026-11-27, cat-feeder; the rule for LEAKCAM too)

"board should ack all commands and eventually consistent state should be achieved", "device should sync its state with
server always if sync misses presence check should reconcile", "so maximum reliability". Worked out in cat-feeder
DESIGN.md 11.1; the checklist for any device protocol:

- **Ownership:** the server owns what should be (schedule, orders, intervals, alarm open); the device owns what is
  (what it did, its condition). Each tells the other ALL it owns at EVERY contact; nothing is sent only once.
- **Numbered log in flash on the device** for what it did (seq counted by the device: no clock needed), a record at
  the START of a job and at its end; a record still "started" at the next boot is closed as `reset` and reported.
- **Reports repeat until acknowledged by number:** the server's every answer carries `ack` (the highest number it
  holds); the device resends every record above it, oldest first; the server stores a number once.
- **The check-in reconciles:** it carries the device's newest number and the last order executed, so a lost report or
  a lost acknowledgement is found at the next presence check.
- **Orders:** an id, told in every answer until acknowledged, executed exactly once: the device looks the id up in
  its log before acting and only resends the report when it is there.
- **The app is drawn from the server's state machine** (one state per device, the actions offered in it): cards,
  enabled buttons and notifications; a command accepted by the server changes the state at once (skill leakcam-app-ux 2g).
- **State is recomputed from facts, not moved by events,** so a restart or a lost message cannot leave it wrong; what
  the server keeps only in memory is a gap to name.
- **Test the faults, not only the good path:** a report lost on purpose arrives once, an order told twice is done once,
  a reset in the job is reported.

## 4. Build order for the rewrite (each step closes with its test on the product image)

1. BL616 skeleton: board init, pins (033), watchdog + isp + crash recorder, two-port USB console, mem stats (002).
2. K230 power + session supervision without the link (003, 024, 036), then the link and READY/WAKE/SLEEP (010, 018,
   039, 101).
3. HBN sleep with RTC / leak / USB wakes and the slice state in HBN RAM (021, 031, 032, 034, 035).
4. Battery cut-off and lockout (023, 038).
5. Wi-Fi: bridge for the session (014, 015, 100), BLE provisioning and the check (040, 106), then test106 step 2
   (battery wake with stored credentials).
6. K230 image floor (008, 022) with the product programs: agent, battery, RTC set from WAKE (037), heartbeat.
7. K230 functions: microphone (012), KPU change net (013), encoder (027), LEDs (009); then with the cameras
   capture (020, 030), the leak pipeline (103), server check / nn update / schedule / TLS (107, 108, 109),
   the humidity: climate.c (restored 2026-11-10, DESIGN.md 5.3.15; tests 041, 140); the leak thresholds (probe mV,
   humidity %RH) from the check-in answer into flash only when changed: thresholds.c (DESIGN.md 5.3.16, test142).
8. Energy audit over days (104); temperature in the enclosure (026); RF at the install distance (042, 100 step 5).

## 5. Known gaps and doc conflicts to fix while rewriting

- BL616 product link receive in attic polled UART0 with 5 ms sleeps: must be interrupt + ring (018, 039).
- `nn_get` in attic does not fall back to the older slot / factory net when a saved kmodel fails to load (107).
- One unexplained BL616 watchdog reset at BLE start with Wi-Fi up (042): recorder armed; treat as suspect.
- Docs: DESIGN.md 5.6 says int16 / 372 KB / 0.44 (proven: int8 / 211 KB / 0.43); firmware/CONSOLE.md says
  4 Mbaud (2 Mbaud); test022 README 0.320 s (0.402 s at NAND 50 MHz); test011 README 80 MHz figures; defconfig
  comment says regulators removed (required); test102 status line says planned (passed on USB).
- Decided, not built: full camera resolution 2592x1944 (pools, ISP set, /sdcard, boot time change); program flags
  -O3 -flto -march=rv64imafdcv for the product build (not in test compiles).
