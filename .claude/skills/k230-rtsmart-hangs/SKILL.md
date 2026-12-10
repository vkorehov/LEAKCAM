---
name: k230-rtsmart-hangs
description: Trace a K230 (RT-Smart) that resets, hangs or loses a device during a test - tell a watchdog reset from a crash or a power dip, record the console lines before a reset, and write kernel/shell test code that cannot starve the watchdog. Use when the K230 reboots unexpectedly (U-Boot SPL appears mid-test), a msh command never returns, an SDIO/driver test stalls, or before writing any wait loop in a kernel driver or MSH command on LEAKCAM.
---

# K230 RT-Smart: resets and hangs

## 1. Which kind of reset

| Console just before U-Boot SPL | Cause | Next step |
|---|---|---|
| a trap dump (`mcause`, `Unhandled`, register list, backtrace) | kernel crash | decode the PC with the kernel elf (`riscv64-...-addr2line -e rtthread.elf`) |
| `assert` / `panic` text | kernel assert | the file and line are printed |
| **nothing at all**, ~20 s after the last activity | **hardware watchdog** (section 2) | find what spun or stalled |
| nothing, at once, together with rails or USB changes | supply dip or BL616 reset line | measure the rails; `pt_status` on the BL616 |

A reset that leaves no text is never a software crash: RT-Smart prints a trap before it dies.

## 2. The watchdog (LEAKCAM image)

- `CONFIG_RT_USING_WDT=y`; `drv_wdt.c` (`bsp/maix3/drivers/interdrv/wdt`) **enables it at boot**, timeout
  `KD_WDT_DEFAULT_TIMEOUT_SEC` = **20 s**, fed by the thread `wdt_feed1` every 10 s at **priority 25** (low; the
  shell and most drivers run higher).
- Anything at a higher priority that runs for 20 s without sleeping starves the feeder: the K230 resets silently.
- `rt_thread_yield()` only gives the CPU to threads of the **same** priority: a loop waiting with yield is a busy loop
  for the feeder. Wait with `rt_thread_mdelay(1)` (or an event/semaphore with a timeout).
- Every wait gets a **deadline**: on timeout print the state that explains the stall (registers, counters) and
  return an error. A test that hangs then reports instead of resetting.
- Found 2026-10-21 (tests/test015): the SDIO bench waited for a stalled transfer with yield; three "crashes" were this.

## 3. Record the lines before a reset

A read-after-each-command loop loses the end: the reset text arrives while it waits for the next prompt. Record
the console continuously with timestamps instead:

```
scripts/console_record.py /dev/ttyACM1 12 "bl616_bench 2000 1514" "bl616_bench 2000 512"   # cmds in turn every 5 s
```

It stops 20 s after the first boot banner or trap text, so the lines before the reset are in the file.
Run it in the background (`> file`). Port permissions: /etc/udev/rules.d/99-leakcam.rules (LEAKCAM
tools/power-bringup/99-leakcam.rules) opens the board's USB devices on every re-enumeration; no setfacl.

## 4. Test code in the kernel (MSH commands, temporary driver hooks)

- In the SDK copy only (`~/k230_rtos_sdk`), never the repo; mark it `TEMPORARY (testNNN)`; `install.sh` restores the
  repo's files. Keep the diff in the test folder (`tests/testNNN-.../*.patch`) so the measurement can be repeated.
- `rdtime` counts at 27 MHz (`bsp/maix3/c908/tick.h`, `TIMER_CLK_FREQ`) for timing; divide by 27 for us.
- Watch the build: the image is rebuilt in ~25 s after a driver change; check the new command is in it
  (`strings output/<cfg>/images/rtsmart/rtthread.bin | grep <name>`) before flashing.
- Flashing the NAND needs the K230 in USB boot (BL616 test firmware: `pt_boot1 high`, `pt_on`, `pt_run`) and two
  "connect to Linux" clicks (boot device, then loader); afterwards `pt_off`, `pt_boot1 low`, `pt_on`, `pt_run`.
