---
name: firmware-crash-recorder
description: Build, prove and check the LEAKCAM firmware crash recorder. Every complex-test firmware and the product (BL616 test and product, later the K230 side) carries a crash recorder - exceptions, watchdog hangs, asserts, stack overflows, malloc failures, each with a stack backtrace kept in reset-surviving RAM - and every test checks the record before and after it runs. Use before building or flashing any firmware for a test, before and after every test run (by hand or run_tests.py), whenever a board reset unexpectedly, and when writing new firmware or a new test runner.
---

# Firmware crash recorder: always in, always checked

User rule (2026-10-31): "we can always get hard to reproduce issues, only backtraces can help"; "complex tests should
always have some handler ready like that"; "always check it before and after tests". Trigger: a BL616 watchdog reset
in test042 that left only Wi-Fi breadcrumbs and never reproduced.

## 1. What the BL616 recorder does (firmware/bl616_common/crash_rec.c)

| Event | How it is caught | Recorded |
|---|---|---|
| Exception (load/store fault, illegal instruction, ...) | `-Wl,--wrap=exception_entry` around the SDK's trap entry (two callers, see section 5) | mcause, mepc (CSR), mtval, ra, sp, task, stack |
| Hang (the watchdog feeder starved) | `vApplicationTickHook` (configUSE_TICK_HOOK 1): no feed for WDG_GUARD_MS - 2 s | the interrupted task's saved mepc / ra (FreeRTOS frame, portContext.h: top[0] mepc, top[2] ra), its stack |
| Assert | `vAssertCalled` (FreeRTOSConfig.h configASSERT) | ra, sp, stack |
| Stack overflow | `-Wl,--wrap=vApplicationStackOverflowHook` (the Wi-Fi library's rtos_al.c defines one that spins forever) | the overflowing task's name, stack |
| malloc failure | `vApplicationMallocFailedHook` (FreeRTOS pvPortMalloc, heap_3 -> kmalloc) and `-Wl,--wrap=malloc,calloc,realloc` in crash_rec.c (picolibc's malloc returned NULL without any hook) | ra, sp, stack |
| A known fatal error (user, 2026-11-05) | `crash_rec_fatal("<words>")` at the failing check, then the reset; kind "fatal" | its words (msg, 40 B), ra, sp, stack |
| A K230 failure (user, 2026-11-05) | the BL616 records it, no reset: `crash_rec_k230()` from the K230's `FATAL: <words>` console line (k230_session.c link_text) or a session that ended badly (no heartbeat, WAKE or a USB line not answered, 3V3 not up); kind "k230 fatal", task "k230". A kept BL616 record is not overwritten by it | its words |

**Every fatal error is recorded (user, 2026-11-05):** a known cause gets `crash_rec_fatal("why")`, not a bare
vAssertCalled(); the K230's failures go into the BL616's record until the K230 has its own recorder. The words travel
to the server (`m=` in api.c's form, "crash message:" in the record text).

**Cleared only after the server's 200 (user, 2026-11-05):** wifi_check.c send_crash() calls crash_rec_sent() only when
the POST answered 200 (the target's expected status); any other answer, a timeout or no Wi-Fi keeps the record for the
next contact. Never clear it on a send attempt.

**Fail fast on serious issues (user, 2026-11-01):** a malloc failure, an assert, a stack overflow, corrupt state:
record and reset at once, never limp on. No "no memory" fallbacks that limp on; **every return value is checked**
(user, 2026-11-01): `if (xTaskCreate(...) != pdPASS) vAssertCalled();`, an init that fails calls vAssertCalled(), an
expected harmless failure (disconnect on a gone link) is handled explicitly with a reason. SDK wrappers that drop a
result are bypassed (`bflb_mtd_init()` -> `bflb_boot2_init()`). The other side of the rule: a logical or protocol stall (a lost
notification, a dropped link) is not a crash: fix the protocol with readable state and reconciliation (skill
leakcam-product-firmware section 3), never a detector here.

- The record sits in `.hbn_noinit` (HBN RAM, survives the watchdog and software resets; 1 KB section shared with
  the Wi-Fi breadcrumbs `pt_trace`). Magic written last: a record cut short is not trusted.
- Backtrace: no frame pointers in these builds, so the stack is scanned (1 KB) for words inside the code
  (`__rom_text_*` flash XIP, `__tcm_text_*` RAM code); the host decodes them. Most are the real call chain.
- Printed at every boot while kept; `crash` shows it, `crash clear` drops it, `crash test` runs an illegal
  instruction (the exception path), `crash hang` suspends the scheduler and spins (the hang path).
- A hang with interrupts disabled never reaches the tick hook: then only the breadcrumbs (`pt_trace`) and the
  watchdog-reset flag remain. Add `wl_trace()` marks around new risky code (BLE start: 0x70-0x75, 0x7e/0x7f).

## 2. In every firmware

- Test firmware (tests/firmware/bl616_powertest/CMakeLists.txt): `crash_rec.c` in the sources, the two
  `--wrap` link options via `sdk_add_link_options`, configUSE_TICK_HOOK 1, `crash_rec_report()` in the banner,
  `crash_rec_fed()` in wdg_guard.c's feeder.
- Product firmwares (firmware/bl616_full, bl616_setup; shared modules in firmware/bl616_common): the same (in since 2026-10-31: CMakeLists.txt sources + `--wrap` options,
  FreeRTOSConfig.h tick hook, `crash_rec_report()` after `wdg_guard_start()` in main.c). The release build has no
  console: the rewrite must also send the record to the K230 / server (evlog), or a field crash stays unseen.
- K230 (RT-Smart) later: the same idea - the trap handler and the watchdog's pre-timeout writing a record into
  memory the next boot keeps (the PMU RAM or a reserved DDR page), printed at boot.
- A CMakeLists.txt change forces a full SDK rebuild (10+ min): build in the background (short tool calls rule).

## 3. Check it before and after every test

- `run_tests.py` does it: `crash_check()` before the batch and after each test. A record is decoded, logged and
  cleared, and **stops the batch**; a firmware without `crash` stops it too.
- By hand: before a test `crash` must say `crash: no record` (else read and clear it first: an old crash is not this
  test's); after the test `crash` again. Any record = stop and investigate (skill board-bringup, stop-on-any-issue).
- **Two firmwares share one record** (full + setup, DESIGN.md 5.3.1, tests/test126): `rec` is at the same HBN RAM
  address in both (0x20010c00, the only .hbn_noinit member: keep it that way), so the firmware running after a slot
  switch prints the other one's crash. The record names its image (`LEAKCAM_IMAGE`, set in each CMakeLists.txt;
  magic "CRA2"): decode with THAT image's ELF; the other ELF gives wrong but plausible functions (cmd_crash vs cmd_ble,
  2026-11-02). Every new firmware sets its own LEAKCAM_IMAGE.
- **To the server over Wi-Fi only, as soon as Wi-Fi reaches the API** (user, 2026-11-02; DESIGN.md 5.3.3,
  tests/test128): sent by whichever firmware gets there first, kept per (device, build, count) on the server, cleared
  on the board only after the server confirmed. Not over BLE or USB (the console prints it as before).
- Decode against the exact ELF that was flashed (rebuilding moves addresses):
  `tools/power-bringup/crash_decode.py --board` (reads `crash` itself) or
  `crash_decode.py <elf> < console.txt`. On an arm64 host addr2line runs in the K230 build container.
- Put the decoded record in the test's HISTORY.md Obstacles (raw lines + decoded functions), and the cause, once
  found, in skill leakcam-product-build.

## 4. Proving the recorder after any change to it (passed 2026-10-31)

1. `crash clear`, `crash test` -> watchdog/soft reset -> `crash_decode.py --board`: `exception ... mcause 0x38000002`
   (2 = illegal instruction), mepc -> cmd_crash (the `.word 0` line), backtrace cmd_crash <- shell_exec <-
   shell_handler <- shell_task.
2. `crash clear`, `crash hang` -> ~8 s -> `watchdog hang in task 'shell_task'`, mepc -> the spin loop, same chain.
3. `crash clear` -> `crash: no record`. Never leave a test record behind: run_tests.py stops on it.

## 5. Building one: pitfalls met (BL616, 2026-10-31)

- **Two trap callers.** Before the scheduler the SDK's vector.S calls `exception_entry(regs)` with the saved
  registers; once FreeRTOS runs, portASM.S calls it with **a0 = mcause** and the context on the task's stack
  (pxTopOfStack). Reading a0 as a pointer read address 0x380000xx and stalled the bus: the record stopped half-way.
  Read mepc / mtval from the CSRs; take ra / sp from regs only when a0 points into RAM, else from the TCB.
- **A bad access stalls, it does not trap.** A store to 0 (and an unbounded stack read past the RAM) hangs the bus
  until the watchdog: no exception, no tick, no record. Test the exception path with an illegal instruction; bound
  every read the recorder does to the RAM (`__ram_start__` .. `__HeapLimit`) and the code ranges
  (`__rom_text_*`, `__tcm_text_*`).
- **Write the record in stages with compiler barriers** (`STAGE(n)`: magic first, then a stage number, `asm volatile
  ("" ::: "memory")` around it). Without barriers the compiler kept the register stores in registers and a recorder
  that hung looked like "stage 2, all zero": the stages are how the bugs above were found.
- **No console from a trap.** The console is USB CDC (interrupts and tasks): nothing printed in the handler reaches
  the host. The record in HBN RAM is the only output; the SDK's own exception print is lost too.
- **Library hooks.** The Wi-Fi library (rtos_al.c) defines a strong vApplicationStackOverflowHook that spins
  forever (a silent watchdog reset): wrap it (`--wrap=vApplicationStackOverflowHook`, define `__wrap_...`). The SDK's
  vAssertCalled / malloc / tick hooks are weak: plain definitions override them.
- `--wrap` goes through `sdk_add_link_options()` (the executable is linked outside `app`); check the result with
  `objdump -d | grep __wrap_exception_entry` (both call sites must point at the wrapper).
- The FreeRTOS frame layout differs per port: here [0] mepc (+4 for synchronous traps), [1] mstatus, [2] ra.
