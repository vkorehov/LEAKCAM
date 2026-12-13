---
name: leakcam-test-metrics
description: Collect the standard metrics during ANY LEAKCAM board test run, every time - boot time breakdown (power-on to READY per step), the test's own run time, performance and speeds against the top achievable (SPEEDS.txt), the battery budget (current -> power -> energy per operation, per day), memory (heap free / min / live allocations on the BL616 and the K230, with a leak verdict for every repeated operation) - and record them in the test's README, SPEEDS.txt and ENERGY.txt. Use whenever a test on the LEAKCAM board is executed or re-run, together with skill board-bringup; never report a test result without these metrics (or the reason one could not be taken).
---

# LEAKCAM test metrics: collected on every test run

User rule (2026-10-21): every test execution collects these five (temperature added 2026-10-21), no exceptions.
**Always the maximum** (user rule, 2026-10-21: "measure maximum metrics in each test"): every metric at its worst
case in that test - peak current (and its floor), peak die and board temperature, longest step, slowest run -
next to the typical value; every row of the record table filled, none skipped because another metric was the focus. A metric that cannot be taken is
written as `not measured: <reason>`, never left out. Low-level tests measure their own part, so a bottleneck shows
where it is; the 100+ tests only add the parts up.

## 0. Automated runs first (2026-10-25)

Write a test's run as `tests/testNNN-*/run.py` on `tools/test-runner/harness.py` (Run: `boot()`, `sample()`,
`meter(state, busy=...)`, `energy()`, `set()`, `finish()`) and run it with `tools/test-runner/run_tests.py testNNN`:
the harness collects boot, run time, temperature, VBAT, memory + leak verdict, image, flags by itself and writes only
cells still MISSING. Lessons from the first day of automation:
- Parse what the tool really prints (read its printf once): wrong patterns gave false FAILs (pt_alive "edges N",
  link frames CRC-8 not XOR) and a false PASS (memtest lines eaten by the sampler: judge from `r.console`).
- A meter reading needs the load running while it is read: `meter(..., busy=fn)` loops the load until it arrives.
- K230 boots/day = sessions (4), not the BL616's 15-min checks; mAh = A x s / 3.6.
- Never run anything on the board by hand while run_tests.py runs; USB boots pass `expect_msh=False`.
- No absolute paths in README results.

## 1. Boot time breakdown

The K230 boots on every wake; its boot is battery. Each run that powers the K230 records the breakdown:

K230 side (works on rev 1): the bench image's `boot_times` (tests/test017-nand-raw-speed/leakcam_bench.c in the SDK
copy) prints `rdtime` (counts from reset release) at the end of each RT-Thread init level. Per cold boot: `pt_off`,
3 s, `pt_on`, `pt_run`, then `boot_times` on the K230 console /dev/ttyACM1 (the BL616's port: it stays up across
the K230's power cycles; before 2026-10-22 the CH340 re-enumerated every cold boot, ~10 s in the VM). Read
the console for a fixed time: the agent's repeated `READY not answered` lines end prompt-based reads early.

```
scripts/boot_time.py 5 --log /tmp/.../boot.log      # host timing: K230 console /dev/ttyACM1 stays up across cold boots
```

Milestones after the reset is released: SPL banner, DDR trained, OpenSBI, RT-Smart banner, /bin + /sdcard mounted,
media stack up, msh prompt, agent READY; min / median / max over 5 cold boots and the step times. Needs NAND boot
(`pt_boot1 low`) and both ports writable (the udev rule 99-leakcam.rules does it on every plug). The test's own
part: what its driver, mount, probe or load adds (README section "Boot time"). After a change that touches the boot
(clocks, image, drivers), always re-run it.

## 2. Test run time

Wall clock of the test and of each of its steps (start/end timestamps from the console recordings, skill
k230-rtsmart-hangs `console_record.py`), and the time spent on setup (flashing, plug order, waiting for the user):
it shows what slows bring-up down.

## 3. Performance against the top

Every speed or rate the test produces goes next to the top achievable from [SPEEDS.txt](~/k230d-hw/LEAKCAM/SPEEDS.txt)
with the ratio: e.g. "NAND read 12.7 MB/s at 50 MHz = 51 % of the 25 MB/s quad-SPI bus". A setting below its top
gets the next step tried, under the top-speed-if-stable rule (SPEEDS.txt section 3); the highest clean step is
adopted in the product at once, both ends (skill board-bringup, "Top stable speed"). Update SPEEDS.txt with every new
figure (measured, configured, top, test).

## 4. Battery budget

Current -> power -> energy, for the tested activity, every time:

1. Current: one cable carries power (both USB-C ports feed VUSB), the meter in its red VBUS wire, never in GND, on
   the **10 A jack and range, locked** (the mA range's 2-5 ohm reset the board, 2026-10-21; check the mA fuse);
   cell charged: the input back at the BL616-only level (~61-83 mA) with the K230 off - D1 lights only for the first
   charge after plug-in, a top-up charge (~0.44 A) runs dark (BQ2407x, 2026-10-30); 0.001 A; the meter path cannot carry the
   charger's ~1 A start (D1 blinks, no charge): plug USB with the meter leads shorted, open the short once the
   board runs; sleep currents in the battery lead with USB
   out. Readings: idle baseline (same state without the activity) and through the activity: **minimum, average and
   peak** each (meter min/max hold; an event shorter than ~1 s: the meter's average over a loop of many, minus the floor - no scope, user 2026-10-30).
   **No battery-side readings** (user, 2026-10-30): no meter in the cell lead, no runs on the cell for readings;
   loads on USB with the USB-C 1 meter, battery figures from test031 / test023's recorded values or the circuit,
   else `n/a: no battery measurements`. A state read once is never read again (reuse it, name the source). The state floors (sleep, rails
   in reset, msh idle, lowest clocks) come from test031; an activity's cost is its rise above its floor.
2. VBAT at C15 pad 1 (tests/test023 probe sheet), once per run.
3. Power and energy (`scripts/energy.py` does not exist yet, 2026-10-21: compute by hand, or write it):
   ```
   scripts/energy.py --ma 300,320,310 --s 2.5 --vbat 3.8 --idle-ma 20 --per-day 4 [--usb]
   ```
   P = I x VBAT (mW; at USB never x 5 V: the linear charger's drop is not paid on battery), E = P x t (mJ),
   Q = I x t (uAh); the activity's own cost over idle; per day and as a share of a 1000 mAh cell per month.
4. Record in the test README (section "Battery energy") and the matching line of
   [ENERGY.txt](~/k230d-hw/LEAKCAM/ENERGY.txt).

**Ask for the current at every step, unprompted** (user rule, 2026-10-21: "next test and ask me current"). Before
each state change or activity, name the state and ask: "Reading N, now: <state>, how many mA?" - rails off, rails on
in reset, ROM, flashing, boot (peak), msh idle, each bench while it runs, back to idle. Loop a short activity
(>= 10-20 s) so the meter can settle; match the user's message time to the console timestamps. Record every reading
with its state at once (test README Metrics, ENERGY.txt). A meter reading is the user's, never assumed; one taken in
an unknown state is marked so, not used.

Meter sessions with a runner (2026-10-30): the prompt sits only in the runner's log; relay it in chat as **"Read now:
<state>"** and write the user's value to the FIFO only for the prompt that is open. A number sent without a prompt
open is never assigned by guess: ask which state it belongs to. Before each reading check the load really runs
(test051's start check: failed / not found / out of memory stops the run; MMZ taken by one program made the next
fail at start). A cached reading of a state that did not run (a void run) is deleted from
~/.leakcam_meter_cache.json at once. A USB meter's shunt and leads cap the input near 0.6 A (VBUS sags until the
charger's input regulation cuts the current, the cell supplies the rest): above that, the reading is the input, not
the board's draw - derive the draw from per-load deltas.

## 5. Temperature (user rule, 2026-10-21)

Every run that powers the K230 records the temperature at the start (idle), the peak during the activity and the
end: the K230 die from msh `chip_temp` (TS driver, ~0.1 C steps; runs while a program is in the background, `prog &`),
and the board/ambient from the BL616's AHT20 (`pt_status` / `pt_mon`, 3V3_SLEEP side). Read every 10 s during
activities longer than a minute; the rise over idle goes next to the current (self-heating follows power). BL616-only
tests: the AHT20 only. Reference idle after boot, 2026-10-21: die 48.5 C with the board at ~37 C (AHT20).

## 5b. Memory and leaks (user rule, 2026-10-24)

Every run records memory on both chips, at the start, after the activity and at the end:
- BL616: shell `mem` (firmware/bl616_common/mem_stat.c, in both firmwares): `free`, `largest` (fragmentation), `min`
  (lowest since boot), `blocks`/`used` (live allocations), `tasks`, `deleted` (deleted tasks not yet freed).
- K230: msh `free` (kernel heap: pool, max used, available); user programs report their own peak if they allocate.
- **Any operation a test repeats** (sessions, joins, scans, power cycles, captures, uploads) is a leak test: a snapshot
  before the first cycle and after every cycle, then `tools/power-bringup/mem_leak.py report <log>` (verdict: steady
  fall of free bytes, rising live allocations or deleted tasks). A leak is a FAIL of the test, whatever else passed.
  At least 8 cycles; a test that runs an operation once states that no leak verdict was possible. The verdict runs
  only over the repeated phase: set `Run.leak_from = len(r.samples)` where it starts (programs starting take memory
  once; test051's false leak, 2026-10-30).
- `deleted` above 0 for more than a second means IDLE is starved: a busy task at priority >= 1 that only yields
  (tests/test100, 2026-10-24: the Wi-Fi manager's per-connect tasks were never freed until a connect hung).
- Detector test cases: `tools/power-bringup/test_mem_leak.py` (run it after changing mem_leak.py).
- **Leaked TCP connections, not only memory** (user rule, 2026-11-13). A connection that outlives its operation holds
  memory in a small, separate pool that the heap figures above do not show. Every test that touches the network
  checks it after each network operation (check-in, upload, capture, OTA) and at the end:
  - BL616: `mem` also prints `lwip: heap used/max/avail/err, tcp seg used/max/err` and one `lwip: tcp <state> <local> ->
    <remote>, unsent/unacked, retries, idle` line per open connection. Once the operation is done there must be **no
    `lwip: tcp` line**, the lwIP heap must be back at its idle value (60 B), and `err` must not rise. A connection in
    LAST_ACK / FIN_WAIT / CLOSE_WAIT, or a growing `err`, FAILS the test.
  - K230: msh `list_fd` (a socket left open by the program after its upload) and `list_memheap` (the kernel heap that
    lwIP and socket sends use: its minimum during the run).
  - Why: tests/test148 (2026-11-13): each BL616 check-in left its mTLS connection in LAST_ACK, its FIN never acked once
    the station left. Two held ~4.8 KB of the 6 KB lwIP heap, so the next check-in's TLS hello failed (0x15), and 3 in a
    row sent the board to the setup firmware. The BL616's `mem` free heap stayed steady the whole time. Fixed in
    bl616_common/wifi_check.c `leave()`, which aborts the BL616's own TCP before it leaves the network.

## 5c. No MISSING after a run (user rule, 2026-10-24)

Every test README has the same sections and the same metric rows (the standard is
`tools/test-runner/check_tests.py`); anything not measured is written `**MISSING**` (never "to fill", "not measured
yet" or an empty cell), anything that cannot apply to that test is `n/a: <reason>`. **A run of a test fills every
MISSING of its Metrics**: before reporting the run, `python3 tools/test-runner/check_tests.py testNNN` must print
"every metric filled" (it exits 1 and lists what is left otherwise). A metric that truly cannot be taken on this run
gets `n/a: <reason>` with the reason (no meter, no camera, ...), never stays MISSING. `check_tests.py` alone lists
the MISSING count per test; `--fix` brings a new or edited README up to the standard.

## 6. The record (in the test README, every run)

Every test README carries this block as placeholders ("to fill"; before 2026-10-21 runs: "not measured: run
before the metrics rule"), with a `Probes:` line naming where current and voltage are measured for that test. Fill
every row at its maximum; never delete a row.

```
## Metrics (<date>, <firmware/image commit>)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median of 5) | x.xx s | target (test022) | longest step: <name> +x.xx s |
| This part's boot share | +x.xx s | - | <driver/mount/probe> |
| Test run time | mm:ss (setup mm:ss) | - | |
| <speed> | x MB/s | y MB/s (SPEEDS.txt) | z % of the top |
| Current idle / during (min / avg / peak) | x / y / z mA (USB VBUS, D1 off) | floor (test031) | VBAT z.zz V |
| Voltage under load (min) | x.xx V at C15.1 (+ the test's rails) | cell protection ~2.4 V (bug-004) | probe points named |
| Image (sizes) | kdimg / kernel / /bin / /sdcard programs; BL616 .bin | minimal image (rule) | the image this run used |
| Compile flags | kernel, programs, BL616 (-O level, sections, LTO) | smallest code (rule) | |
| Features over the minimal image | this test's Needs on test008's floor | test008 floor | bytes, boot ms, RAM, current |
| Optimised build (-O3, LTO, -march) | speed / size / boot / current vs the current flags | the faster one stays | |
| Power, energy per operation | x mW, y mJ (z uAh) | - | |
| Per day | x mAh/day | ENERGY.txt line | n per day |
| Temperature die / board (start / peak / end) | x / y / z C, board a / b C | K230 limit (datasheet) | rise over idle |
| Memory BL616 / K230 (start / min / end), leak | free x / min y B, blocks n; heap used a / max b B; leak verdict | no leak; budget (DESIGN.md) | `mem`, `free`, mem_leak.py over N cycles |
```

## 7. Image, flags and dependencies (user rule, 2026-10-22)

**Always the minimal image, speed first** (skill board-bringup): no feature removed that slows anything, the fastest
flags. **Test builds use the default flags** (user, 2026-10-29: "for tests we need fast build except tests for
optimizations"; an LTO relink cost ~7 min per one-file change): -O3 / LTO / -march only in a test about optimisation
(test008 for the K230, test040's measure_build.py for the BL616), which records both side by side. Every other test
writes `n/a: not an optimisation test` in the Optimised build row (check_tests.py --fix fills it so).

Every run records the **image it ran on** (sizes: kdimg, rtthread.bin, /bin, /sdcard programs; BL616 .bin) and the
**compile flags** (kernel: rtconfig.py, 2026-10-22 `-O1 -g`; programs: the leakcam Makefile `-Os`, sections, `--gc-sections`, strip, no LTO;
BL616: SDK `-Os -g`, sections, `--gc-sections`, `-flto`). Each test README also lists in `## Needs` the build
features and dependencies the test uses (kernel options, drivers, SDK components, libraries, programs): their union
is the feature set the minimal image keeps; anything no test needs is a candidate to remove. After the optimisation the
affected tests run again with full metrics.
