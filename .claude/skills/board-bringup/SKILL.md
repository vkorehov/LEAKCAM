---
name: board-bringup
description: Bring up a new board revision (LEAKCAM: power, BL616, K230 boot, NAND, RT-Smart) and ALWAYS document every test concisely in tests/testNNN-<meaning>/ (README.md = current state only, HISTORY.md = earlier runs + obstacles; product lessons into skill leakcam-product-build) as you go. Use whenever testing, flashing or debugging real hardware, or when a build/flash process has to change to get past a problem.
---

# Board bring-up

## Always document (user rule, 2026-10-18)

Every test goes into the repo's `tests/`, **as it happens**, not at the end:
- one folder per test, numbered with its meaning: `tests/test014-camera-capture/`, listed in
  `tests/README.md` (index + status table). **The number's range says the level** (user, 2026-11-05):
  **001-099 low level** (one interface, chip or link; the test image is fine), **100+ high level** (a whole
  product flow end to end, on the product firmware). Take the next free number in the right range; decide the
  level before creating the folder. A "high level" test asked for = the full use case on product firmware
  (test113), not a link check (test043/test044 were first numbered 115/131 by mistake);
- the folder's `README.md` holds **only what is current** (user rule, 2026-10-29: "record only current findings"):
  Status line, Setup, Needs, Steps, Pass, `## Result` (the findings that hold now + `Open:`), Metrics (current
  values), Boot time, Battery energy. No run log, no superseded numbers, no obstacles: after a run, rewrite Result
  and Status from it, don't append;
- the folder's `HISTORY.md`: earlier runs, superseded findings (moved verbatim when a newer run replaces them) and
  `## Obstacles`, newest first; the harness appends automated runs there;
- an obstacle that the **product build** must respect (a chip quirk, SDK patch, order, timing, value) also becomes
  a rule in skill `leakcam-product-build`; bench/host/tool/own-mistake obstacles stay in HISTORY.md only;
  the test's own probe sheets and recordings live in the same folder;
- **concise**: one bullet per obstacle, `problem -> cause -> fix`; link the bug record instead of repeating it;
- include **build/flash process changes** (new flags, container options, install.sh patches) in the same bullet;
- board defects get a `bugs/bug-NNN/README.md` + a line in `bugs/bugs.txt`; next-revision changes go to `bugs/v2.txt`;
- **Short tests (user, 2026-11-01: "it takes too much time to rerun"):** no fixed sleeps where a state can be polled
  (wait until the board says it, with a deadline); repeats only as many as the verdict needs (8 for a leak verdict);
  test state set up through a test-firmware command (`pt_ble decoy`), not a slow app flow; a recovery step only where
  the case did not already prove the flow; after a change run only the tests it touches, the full batch before merge.
- `tools/` holds only host CLI tools (user rule, 2026-11-01): no firmware (test firmware and test_install.sh are in
  tests/firmware, product in firmware/) and no images: probe and wiring pictures live in the test that uses them
  (`render_testpoints.py` writes them there: test001 top/zoom/hookup_top/battery, test002 hookup_bottom/debug,
  test009 led_wiring).

### Every obstacle, always (user rule, 2026-10-21)

An obstacle is anything that cost time or a wrong result, not only board faults. Each one gets its bullet under
`## Obstacles` of HISTORY.md in the test where it happened, **when it happens** (before the next step, not at the end of the session):
- measurement setup: meter range, jack, fuse, which wire, which cable carries power, auto power-off;
- host and VM: USB devices not attaching, VMware clicks, permissions, a port that re-enumerates;
- tools and scripts: a false success, a misleading message, a reader that stops early, a build that used old
  settings - also when the fix is in the script (a script comment alone is not documentation);
- my own mistakes: a wrong command, a wrong assumption, a bench bug that crashed the board;
- unexplained events (a reset, a drop-out): written as **open** with time and circumstances, never left out;
- normal-looking noise that misled once (e.g. an `[E]` line that is harmless): one line saying so.

Before reporting a test result, go through the session's events and check each obstacle has its bullet; the user
asked "are you documenting all obstacles?" on 2026-10-21 because some were only in setup text and script comments.

**Every test, every run, three places** (user rule, 2026-10-24: "document obstacles in every test" + "in design
comments and test"):
1. The test's HISTORY.md `## Obstacles`: `problem -> how it was found -> cause -> fix -> where the fix lives`; the
   same bullet (short, with a pointer) in every other test the obstacle touches (e.g. a console fault found in
   test100 also goes to test039). A product-relevant one also goes to skill leakcam-product-build.
2. The code of the fix: a comment at the changed lines naming what broke, the date and the test
   (`/* ... (2026-10-24, tests/test100) */`), so the reason survives a refactor.
3. A rule that follows from it (a context that must not block, a loop that must not poll, ...): the design doc
   (DESIGN.md / firmware/*.md) and the matching skill, in the same commit.
`python3 tools/test-runner/check_tests.py testNNN` fails without HISTORY.md (Runs + Obstacles sections).
After a run: rewrite the test's Status/Result, then `check_tests.py --index` (the tests/README.md table is generated
from every Status line, never edited by hand).

## Always the minimal image - speed first (user rules, 2026-10-22)

**Speed has priority, never sacrificed.** Every build for the board, K230 and BL616, product and test images alike,
is the **minimal image** in features: only what some test's `## Needs` names - but **no feature is removed that makes
anything slower** (DMA, caches, vector/FPU, hardware drivers, fast paths), and **the compiler flags are the
fastest that work**; smaller is welcome only at equal speed. A standing practice in every test, not a test group;
tests/test008 finds the floor (first after board bring-up), each test builds its `## Needs` on it.

**Test builds use the default flags** (user, 2026-10-29: "for tests we need fast build except tests for
optimizations"; supersedes the 2026-10-22 rule that every test also runs an optimised build). Only a test about
optimisation builds `-O3` (and `-O2` for comparison), LTO, `-march`/`-mtune` for the core (K230 C908 rv64gcv, BL616
E907) against the current flags, with speed, size, boot, current and temperature side by side in its Metrics
("Optimised build (-O3 ...)"): test008 (K230), test040 measure_build.py (BL616). The faster build goes into the
product (the same result twice); the slower or broken one is written down with why. Every other test: `n/a: not an
optimisation test`.

Sections + `--gc-sections` and stripping cost no speed and stay. Known gaps (2026-10-22): K230 kernel `-O1 -g`
(rtconfig.py), the leakcam programs `-Os` (sections, `--gc-sections`, strip; no LTO), leakcam_wake 5.18 MB static.

How, step by step (each step measured: sizes, boot_times, free RAM, the speeds it touches, current; the tests whose
part changed run again):
1. Inventory: every enabled kernel option (rtconfig.h / .config: 145 `=y`, 47 in k230d_leakcam_defconfig on
   2026-10-22) and BL616 `CONFIG_`, every driver/component/library linked (map files), each with the test whose
   `## Needs` uses it, or unused -> off.
2. Flags: kernel `-O1 -g` -> `-O2`/`-O3` (rtconfig.py), measured; programs `-O2`/`-O3` + `-ffunction-sections
   -fdata-sections`, LTO, strip (the fastest that works); nncase/MPP only where used; leakcam_wake (5.18 MB): map file, split or trim.
3. Test programs (memtest, venctest, bench commands) never in the product image.
4. **Floor + features** (user, 2026-10-22): tests/test008, **the first test after board bring-up** (after the first
   RT-Smart boot, test007; on a new revision likewise), finds the minimal image (the fewest bits that boot); every
   test then builds only its `## Needs` on that floor and records the difference (bytes, boot ms, RAM, current) in
   its Metrics row "Features over the minimal image". The product image = floor + the product tests' needs.
Baseline 2026-10-22: kdimg 45.4 MB, rtthread.bin 3.75 MB, /bin 0.68 MB, /sdcard programs 6.76 MB, boot to app init
0.506 s; BL616 product 1.27 MB (2026-10-21), test firmware 121 KB.

## Top stable speed, adopted at once (user rules, 2026-10-21 and 2026-10-22)

Every interface and clock runs at the **top setting its stability test passed** (SPEEDS.txt section 3): step up
until a step fails, keep the highest clean one (2026-10-22: UART link 4 Mbaud, 6 fails; NAND 80 MHz, 100 fails).
When a test finds it, **adopt it in the product right away** ("move to top stable speeds"): both ends changed
together (e.g. bl616/k230_link.h LINK_BAUD + the K230 driver via install.sh), never a slower default left
behind; then SPEEDS.txt (configured + "adopted" note), DESIGN.md and the test README. Product code only while the
rewrite is pending (no image build); the test reruns on the rebuilt images.

## Fewest hand actions and VMware clicks (user rule, 2026-10-22)

Before every test, plan it so the user touches as little as possible, and say up front what is left:
- **Unattended by default** (2026-10-24: VMware USB popups off, devices attach to Linux by themselves): flashes of
  both chips, K230 power cycles and soak / leak loops run as background runners that log, judge from counters (not
  console text) and recover by themselves. Ask the user only for physical events (USB-C 1, probes, meter), batched.
- **One USB device, many ports.** Every console and data path goes through the BL616's USB (PR1), one device
  (ffff:ffff) with several CDC ports: one VMware click covers them all, the udev rule opens them all. The K230's
  console goes over the K230 <-> BL616 UART into the BL616's second port (/dev/ttyACM1), not the CH340 (USB-C 2:
  powered from the switched 3V3, re-enumerates with every K230 power cycle, VMware stops offering it, bug-002).
- **The BL616 makes the events.** Hangs, reboots, no-boot, power cuts, BOOT1, rails: the test firmware drives them
  (pt_session hang/reboot/noboot, pt_off, pt_boot1) instead of asking the user; automatic cycles in the background.
- **No re-enumeration where avoidable**: keep the same firmware between runs, `make flash` only when the code changed;
  batch firmware changes into one flash; prefer commands over resets.
- **What only the user can do** (unplug, short a probe, a meter reading, a VMware click): one short message naming
  each action and its moment, before the command that waits for it; never two clicks where one would do.
- Review every test plan with this before starting; record the clicks a run cost in its Metrics ("setup").

## Always clean up after tests (user rule, 2026-11-19: "why you are leaving so many images on pc?", "keep only few",
"always cleanup")

Nothing a test made is left around: 2015 files, 4.8 GB of test photos, videos and check pictures had piled up in the
PC server's `media` folder.
- **The PC:** `server/windows/clean_media.ps1` (next to restart.ps1 on the PC) keeps the 2 newest checks, photo pairs
  and video pairs, and `media\base` whole (the server judges against it). The harness runs it at every test's end
  (`Run.finish` -> `phone.media_cleanup()`), `run_tests.py` after every batch; a runner without `harness.Run` calls
  `media_cleanup()` itself. Fetch what a test measures before its finish.
- **Worth keeping** (a reference, a finding the README cites): copy it into the test's folder in git (LFS), then the
  PC copy may go.
- **My own copies** (scratchpad pictures, fetched logs), deploy leftovers (`new-leakcam-server.exe`: restart.ps1
  removes it) and cloud-machine outputs that lost: deleted in the same piece of work, as soon as the comparison is done.
- **Camera changes are judged against the reference pictures** (user 2026-11-19: "store them in git and always tune
  cameras to match"): `tests/test154-dark-room-led-picture/reference/` (the best so far, 2026-11-18 21:20 UTC). Softer
  or less grey than the reference = a regression, not a trade-off, unless the user approves it.
- **Every lighting situation gets a settings sweep** (user 2026-11-19): tests/test158 tries the capture settings (sim
  tokens) and keeps the best result by sharpness (`edge`) and noise against that situation's reference. A situation
  with no reference: show the user the sweep's best as a proposed reference (pictures + measures + settings) and store
  it in git only after they approve.

## Fast tests, no pauses (user rule, 2026-11-07: "very long pauses between tests ... as short as possible")

Test time is the user's time at the bench. Design every runner and every session for the shortest wall clock:
- **Queue, never one by one.** Unattended tests go into ONE `tools/test-runner/run_tests.py testA testB ...` run in
  the background; never start a test, wait for its report, then start the next. Hand tests go last, batched, with
  the user told every action of the whole batch at once.
- **Wait for the event, never a fixed time.** `wait(pred, max)` that returns the moment the condition holds, the max
  only as a fail bound (2-3x measured, memory leakcam-short-test-timeouts). A `time.sleep(N)` over 3 s needs a
  comment saying why no event can end it. Bad: test136 `sleep(190)` for three STATUS lines (now: two lines, the
  period from their uptimes); test138 `sleep(130)` for two check-ins (now: `presence now` twice).
- **Make the event happen instead of waiting for its timer.** Every periodic thing the test needs has a console
  trigger: `presence now` (a check-in: a new interval taken at once; phone.intervals() sends it for the bench board),
  `leak check` (a leak check), `clock <s>` (a clock step). Missing one: add it to the firmware (a one-line
  console command is cheaper than a minute in every run).
- **Short intervals for the run, set per device** (PUT intervals, then `presence now`), back to the default at the end.
  Offline/missed-check-in cases: 3 x a 5-10 s interval, not 3 x 60 s.
- **Read from before the ask.** A console reader starts BEFORE the hand step or the trigger (a thread), so a fast
  event (a 2 s leak check) is not over before the reader opens (test132 2026-11-07: whole session missed).
- **One reader per port for the whole run** (board.py `cmd(fd, None, ...)` passive reads), not open/close per command:
  each open costs the drain and risks the lost-first-command quirk, which then costs a retry.
- **No state rebuilt that the next test needs again**: order the queue so tests sharing a state run together
  (full firmware ones, then the setup test bed ones, one flash between groups); no flash when the code is unchanged.
- **Check the firmware first, fail in a second**: a runner that drives test-firmware commands starts with
  `r.needs("pt_session", ...)` (harness: one `help`, else "not run" at once); never a full loop on the wrong firmware
  (test101 ran 10 doomed sessions against the product pair: 17 min, 2026-11-07).
- **Measure it**: every run's "Test run time" row; a run slower than its last by > 20 % is a finding.
- **No periodic wait, ever** (user: "no need to wait 1h for periodic stuff", "make no waits"): the board's periods
  come from the server (PUT intervals) and console triggers; the app's periods run 3x faster on the bench
  (phone.ready() sets `settings put global leakcam_fast_timing 1`, debug builds: presence 3.3 s, scan 10 s, unseen 15 s).
- **The user's 15 s** (user rules, 2026-11-07: "all user facing activity 15 second rule applies. user will close app
  if waiting more", "always add spinning icon"): every user-facing step of the app (find, wake, pair, save, switch,
  change Wi-Fi, delete) ends well under 15 s, target 10 s, with a spinner and a "what is happening" line on screen.
  A runner times each user-facing step and FAILS it above 15 s (a product finding, never a longer timeout), and
  checks the spinner shows during it (the app logs it). The board's own periods (check-in, leak check) are not
  user-facing: the product keeps them, the test shortens them (intervals per device + `presence now`) only so the
  test time stays reasonable. Memory leakcam-user-wait-15s.
- **The app's polling stays battery-friendly**; the tests' faster periods come only from the debug build's bench
  switch (`leakcam_fast_timing`), skill android-bench-phone section 4.
- **Regular runs are one pass; stress is separate** (user, 2026-11-07: "stress tests under separate runs"): repeat
  loops, soaks and N rounds run only with `run_tests.py --stress` (each run.py that takes `--stress` gets it;
  `STRESS_ONLY = True` tests run only there). A new test: one pass by default, its repeats behind `--stress`.
- **After every change: the essential suite** (user, 2026-11-08: "a test suite to run always"): `run_tests.py
  --essential` = the server's Go tests + the automatic product tests in ESSENTIAL (tests/README.md "Essential suite"
  says why each), one pass each, no hands, no 001-099 bring-up tests. Hand tests (cable to the phone, battery, meter)
  are grouped and run together when the user is at the bench; everything automatic runs first.
- **After a change, only the touched tests** (user: "rerunning all of them is impossible now"): `run_tests.py --changed
  <ref>` picks the tests whose README "## Needs" names a changed file (by base name) or whose folder changed. So
  every README's Needs section lists the source files the test exercises, by name; the full set runs rarely.

## A fault found: measure, fix at once, undo wrong guesses (user rules, 2026-11-27, cat-feeder)

- **Understand before explaining.** An unexplained event on a board is measured and reproduced before a cause is
  named; a guess is checked against earlier observations that contradict it ("find out what is happening").
- **Fix without waiting for a go.** A fault with a clear fix is fixed and tested at once; one or two lines on what is
  wrong and what will move, no proposal that waits ("always fix everything without go"). Stop when told to.
- **A change made for a wrong hypothesis is taken back at once** - code, documents, tests - and that is said, never
  left "because it does no harm" ("always restore wrong hypothesis"). Case: the bar hit a rib, the emptying move was
  shortened on a guess about margin; the real cause was the home search after a restart, and the margin went back.
- **A hand step verified once is not asked again**: batches skip such a test (the feeder's run_tests.py), the part
  stays covered by the higher-level tests ("tested once electronics work well, no need to retest manually").
- **Short essential suite, long ones apart**: `--essential` a few minutes after every change, `--full` before a
  release, repeats only as `--stress` ("dont run long tests anymore", "stability runs should be separate").

## Oscilloscope: scale it first (user rule, 2026-12-13: "always scale scope before taking picture or even before working with boards if scope connected")

- Whenever the scope is connected (Rigol at 10.0.0.2, `~/cat-feeder/tools/scope.py`): **fit its channels before any
  work on the board and again before every picture or reading**: `scope.py fit` (each shown channel in its own band,
  its whole trace with the spikes on the screen), and `scope.py shot` fits by itself. Fit with the signal as it will
  be measured (in the load, not at idle). In a script: `scope.fit(sc)` before `:MEAS:...?` and `:DISP:DATA?`.
- Why: a trace that leaves the screen is clipped and the scope's own Avg / Min / Max are then wrong. On 2026-12-13 a
  13-point boost sweep was taken with VMOT's spikes off the top of the screen and had to be taken again.
- Fit changes V/div and the offset only, never the timebase, trigger or probe ratio: those stay the user's unless
  asked. Write the scales used next to every recorded reading.
- Check the channels at a known voltage first (idle against the supply's setting): at 2 V/div this scope read
  0.15-0.2 V high.

## Metrics on every test run (user rule, 2026-10-21)

Every test execution also follows skill **leakcam-test-metrics**: boot time breakdown, the test's run time, speeds
against the top (SPEEDS.txt), the temperature (K230 die `chip_temp`, board AHT20) and the battery budget (current -> power -> energy per operation and per day,
ENERGY.txt). A metric not taken is written with its reason.

## LEAKCAM specifics learned (rev 1)

- **Port permissions are permanent** (user, 2026-10-22: "remember already permissions"): /etc/udev/rules.d/99-leakcam.rules
  (copy in tools/power-bringup/) sets mode 0666 for the CH340 1a86:7523, BL616 console ffff:ffff, BL616 ROM 349b:6160
  and K230 boot device 29f1:0230 on every enumeration. Never setfacl per plug; on a new host install the rule.
- Build host is a VMware VM on the Mac: each re-enumerated USB device needs "connect to Linux"; ask the user,
  keep USB-boot entries few.
- Vendor tools are x86-64/armhf: run them in `k230-rtos-sdk-build:arm64-x86tc`; `timeout` *inside* the
  container; K230 flasher needs `--network host -v /run/udev:/run/udev:ro`.
- K230: `pt_boot1 high` + `pt_hold` + `pt_run` = USB boot; `pt_boot1 low` = NAND boot. Pad check before every flash.
- **A USB device that re-enumerates: check its speed first** (2026-12-20, tests/test005 HISTORY). A flash that got
  slow (25 -> 75 s), cut data or "No devices found" after a host change (the bench Mac became an M3) was one cause:
  U-Boot's gadget start leaves the bus for 20 us, the new host then enumerated the K230 burn loader at FULL speed
  (64-byte packets, and the VM puts it on another virtual hub = another port path than the tool waits on).
  `journalctl -k | grep -B1 -A4 "not running at top speed"` and the `new high-speed / full-speed USB device` lines
  show it in a second. Fix in the device (off the bus >= 300 ms before reconnecting: uboot/burn_board.py; the BL616's
  `isp` already waits 500 ms), never in the host. A flash script must fail a step whose end is not in the tool's log
  (k230_flash_cli exits 0 with a step skipped), and is never edited while it runs. The loader's console is on
  /dev/ttyACM1 during a flash (BL616 `k230 usbboot` listens): read it before guessing.
- **K230 USB boot device (29f1:0230) not reaching the VM, no VMware popup** (rev 1, 2026-10-19; bug-002):
  1. the CH340 (USB-C 2) is not needed any more (the console is on /dev/ttyACM1); if it is plugged, its D+ pull-up
     back-feeds VUSB through D3 once the rails are on (bug-002): unplug it when the boot device never shows up;
  2. PR1 (BL616) and USB-C 1 to the Mac (data cable, not the charger); `pt_status` shows `USB cable: detected`;
  3. rails only after USB is in: `pt_boot1 high`, `pt_on`, `pt_run` (a re-plugged BL616 restarts with the rails
     off, so `pt_run` alone does nothing); the popup comes, "connect to Linux", flash;
  4. (2026-11-11) let `tools/power-bringup/k230_usb_boot.py on` decide: with no ROM in 15 s it boots the NAND image and
     waits for its CDC device (1209:abd1) on the same USB-C 1 path: no CDC = cable half in / relay box not on the bench
     / host; CDC there but no ROM = the BOOT1/ROM side. Never conclude a cause from one try: run
     `tests/test003-k230-rails-and-usb-boot/usb_boot_cases.py` (plain / park / after_nand / after_reboot / script);
     a script that gives up in under a second has not tried (test firmware answer `k230: command not found.`).
  The ROM's own line `boot failed with exit code 19` (UART0 only, the CH340) means the K230 is in USB boot: the
  problem is then the host side (cable, plug order), not the board. Don't ask to replug USB-C 1 with the rails on.
- **The test image's agent runs `leakcam_wake cold` ~23-28 s after every boot** (its READY to the BL616 test
  firmware goes unanswered): it uses the cameras, VB and /sdcard. Any test or tool that uses cameras, mic, encoder or
  writes /sdcard calls `r.media_quiet()` (harness) / `board.media_quiet(fd)` after the boot (stops the agent, waits
  for the hook). Without it: "VB is initialized" / "pools failed", short /sdcard writes (test011/012, vb_cases.py,
  2026-11-12).
- **K230 console = /dev/ttyACM1** (since 2026-10-22): the BL616's second USB port. The K230 kernel's link_mux sends
  its console (kprintf, msh, programs) and the link frames on UART1 (4 Mbaud); the BL616 (k230_linesplit.h) sends
  frames to its link code and the text to /dev/ttyACM1, and what is typed there to msh. One VMware click with the
  BL616, no re-enumeration when the K230 is power-cycled. SPL and OpenSBI too (U-Boot ns16550 patch for the
  100 MHz clock + DLF, OpenSBI UART_CLK, tests/test039): the whole boot is there; only the BootROM stays on UART0.
- A `timeout` around a `docker run` that hangs (qemu crash) leaves the container running: give long containers
  a `--name` and `docker stop <name>`.
- **BL616 firmware build and flash** (the T-Head toolchain is x86-64; this host is arm64):
  - Never run the SDK build itself on the host (`LEAKCAM_IN_CONTAINER=1 make` outside the container): it fails at CMake `enable_language` and leaves a broken
    cache in `build/`, which turns the next container build into a full rebuild (~10 min under qemu instead of
    seconds). Both Makefiles start the container by themselves (shared `firmware/bl616_common/host.mk`): `make` builds,
    `make flash` flashes (product build ~5 min: background it).
  - **Flash with ISP, never by hand first** (user rule, 2026-10-21): `make flash` runs
    `tools/power-bringup/bl616_isp.py`, which sends `reboot uart` to the running firmware's USB console (ffff:ffff;
    SDK board bl616dk shell: HBN user-boot 1 + POR), waits for the ROM `Bouffalo CDC` (349b:6160), flashes in the
    container, then `bl616_isp.py --boot` (ISP write HBN_RSV2 = 0 to clear the user-boot field `reboot uart` set, a
    reset keeps it; then ISP reset) and waits for the new console. Verified 2026-10-22: no BOOT link, **no EN tap**;
    the user only clicks "connect to Linux" for the ROM and again for the console (ask before `make flash`). The BOOT link (pad 4 to pad 6) only
    when no firmware console comes up (blank chip, firmware hanging before USB).
  - **ISP details** (for changing bl616_isp.py or a new chip): the ROM ISP frame is `cmd, checksum, len (2 B LE),
    data`; answer `OK` or `FL` + 2-byte error. 0x50 memory write (addr 4 B + value 4 B), 0x51 memory read, 0x21
    reset. On BL616 BLFlashCommand talks to the ROM directly (log "Bootrom load", no RAM eflash_loader) and leaves
    the session open: after it exits, `--boot` sends its commands with no new handshake - unless more than ~2 s
    passed (the ROM's idle timeout): then it hand-shakes again (0x55 bytes until "OK"), built in since 2026-10-22. BLFlashCommand never
    clears HBN_RSV2 (0x2000F108), so its `--reset` alone lands in the ROM again; the reference for such ROM
    tricks is the vendor's open Python bflb-mcu-tool (`pip download --no-binary :all: bflb-mcu-tool`, read
    `libs/bflb_eflash_loader.py`: `clear_boot_status`, `reset_cpu`). Only EN clears the HBN domain by hand.
  - The product firmware (after the rewrite) will replace the `pt_*` test commands; no test ever flashes or runs it.
- **One README standard, no MISSING after a run** (user rule, 2026-10-24): `tools/test-runner/check_tests.py`
  defines the sections and metric rows; gaps are `**MISSING**`; a test run is reported only after `check_tests.py
  testNNN` prints "every metric filled" (or the gap is `n/a: <reason>`). New test: write its README, then `--fix`.
- **Memory in every test, leaks fail it** (user rule, 2026-10-24): BL616 `mem` + K230 `free` at start / after /
  end; every repeated operation snapshotted per cycle and judged by `tools/power-bringup/mem_leak.py` (skill
  leakcam-test-metrics 5b). New firmware: link firmware/bl616_common/mem_stat.c (`mem`) like wdg_guard.c.
- **No task may starve IDLE** (2026-10-24, tests/test100): FreeRTOS frees deleted tasks only in IDLE (priority 0). A
  loop waiting for data must block (interrupt + task notify, or vTaskDelay), never busy-poll: at priority 1 the K230
  console bridge starved IDLE whenever the K230 was on (the Wi-Fi manager's per-connect tasks never freed, a later
  connect hung); moved to idle priority it lost UART bytes under Wi-Fi load. Now: UART RX interrupt into a ring.
  Symptom of starvation: `mem` shows `deleted` > 0 that stays, `free` falling.
- **Every BL616 firmware has `isp`** (user rule, 2026-10-23): link firmware/bl616_common/wdg_guard.c (watchdog + `isp`) into
  every BL616 build. `isp` stops the watchdog, then resets into the ROM; `bl616_isp.py` sends it. The SDK's `reboot
  uart` left the watchdog running: it reset the ROM every 8 s before USB came up, and the kept user-boot field sent
  every reset back to the ROM - no device until a 3V3 cut. Never reset into the ROM with the watchdog on.
- **The BL616 must never sleep with no wake left** (2026-10-23, tests/test038): arm every edge wake first, then read
  the level, and do not enter HBN if the event already happened (USB in: USB mode; `usb_arm_hbn_wake()` returns it).
  Checking first and arming after left a gap: VBUS arrived just after the rails went off, the board slept plugged
  in and only EN brought it back. A BL616 missing from USB after a session: first suspect a sleep, read the capture.
- **BL616 HBN RAM rule** (tests/test021, 2026-10-22): while HBN_SRAM has RET (bit 6) or SLP (bit 7) set, an HBN RAM
  access right after any AON register write is corrupted (4-12 %, reads and writes; 0 with both clear; `pt_time
  hstress`). The bits survive wakes and resets. Always: both bits off before the first HBN RAM access at boot
  (product `aon_init()`), `HBN_Set_HRAM_Ret()` only as the very last step before `pm_hbn_mode_enter()`, after the
  last HBN RAM write. HBN RAM data are linker-placed (`.hbn_noinit` in firmware/bl616_common/bl616_leakcam.ld.in, top 1 KB),
  never at hand-picked addresses (user); the SDK uses +000 (hbn_ram), +300, +400 by fixed address (bl616_lp.h).
  HBN_RSV0/1/3 are taken (pm, wake callback, ROM patch code). When state "randomly" vanishes, log the value at each
  boot step before theorising (2 h of wrong leads, see test021).
- **SDIO bus speed, synthetic** (tests/test015): BL616 test firmware `pt_sdu on` = the SDK's `sdio2_test` echo device
  (4 ports x 2 KB, `-D SDIO2_MAX_PORT_NUM=4`; `bflb_sdio2_init()` sets what the K230 driver checks at attach). K230:
  `tests/test015-sdio-speed/k230_bench.patch` applied to the SDK copy (`bl616_scan`, `bl616_clk`, `bl616_bench`,
  `bl616_dump`). Order: `pt_off`, `pt_boot1 low`, `pt_on`, `pt_sdu on`, `pt_run`, then on the K230 `bl616_scan`,
  `bl616_bench 2000`. Rev 1: 50 MHz 4-bit, bus 21 MB/s. A silent K230 reset during it = the watchdog (skill
  k230-rtsmart-hangs).
- **Product BL616 firmware does not reach its USB console on rev 1** (2026-10-21, open): bring its parts up by adding
  them to the working test firmware one at a time, flashing after each (user rule: never build the whole thing at once).
- SDK changes only through `firmware/k230_board/install.sh` (idempotent, asserted patches); temporary
  diagnostic edits in the SDK are backed up and reverted.
- Commands: small, short timeouts; long jobs (build, flash) in the background.
- **Long K230 runs on a Mac port drain the cell** (2026-10-23, bug-002): a Mac (any USB-C source that checks VBUS)
  plugged while the K230 rails are on never turns VBUS on, and a loop that keeps the K230 on never lets it. For long
  runs (test028 cycles, soaks): the plain USB charger on USB-C 1, or a full cell; the Mac only for K230 flashing.
- **One reader per console tty** (2026-10-21, hit three times): every `cat /dev/ttyACM1` (before: /dev/ttyUSB0) left running (a `timeout N
  cat` from an earlier step) takes part of the output. Before each capture list readers (`ps -eo pid,cmd | grep 'cat
  /dev/tty'`) and kill them by PID; record the new reader's PID. Use `stdbuf -oL` in pipes (`tr` block-buffers).
- **Files off the K230 without network:** msh `hexdump <file>` over the console (~2.3 KB/s of data), rebuilt with
  tools/k230-console/unhexdump.py from two dumps (it rejects lines whose ASCII column does not match).
- **Test programs build on proven test code, not the product firmware** (user rule, 2026-10-21): the product
  firmware (k230_capture, k230_agent, bl616/) was a preliminary write, made before any board existed; it will be
  rewritten after all tests are done, from the test code that proved each part. Start from what already ran on this board: tests/*/ programs (memtest
  test025, leakcam_bench.c test016/017/022, the BL616 test firmware), then the SDK examples
  (src/rtsmart/examples/mpp/...). Read the product sources (firmware/k230_capture, k230_agent, bl616/) only for a
  setting the product will use (resolution, fps, bit rate), never as the code base of a test. A test that proves a
  part becomes the proven code the rewrite starts from.
- **No test runs, or is planned, on the product firmware** (user, 2026-10-29 and again 2026-10-30): every step,
  Status, Setup and Open item names the test firmware. When a test needs product behaviour (a wake decision, the link
  protocol, a scheduler, the humidity alarm), that code is written as a module in firmware/bl616_common and built into the
  test firmware (as wifi_check.c, ble_pairing.c, wifi_link.c already are); the test proves it there. Never write "with
  the product firmware" / "after the rewrite" as a run condition; grep a new plan for "product" before committing.
- **Ask for every hand action explicitly, before the command that waits for it** (user rule, 2026-10-21: "WHY SO
  LONG???"). Anything that needs the user (EN tap, BOOT link, "connect to Linux", plug/unplug, a meter reading):
  first a message naming exactly what to do and when ("now: tap EN once", "then: connect to Linux"), then run the
  waiting step. Never start a command that silently blocks on the user; never pipe it through `tail` (output and
  failures stay hidden). `make flash` = ROM connect + flash (~4 s) + console connect: say so up front.
