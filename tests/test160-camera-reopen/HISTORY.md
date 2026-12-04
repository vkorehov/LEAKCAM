# test160 history

Runs and obstacles, newest first.

## Runs

- 2026-11-19 11:00-11:15 UTC: the heap tracers (kernel: kleak in the SDK copy's leakcam_kwrap.c; program: wraps on
  the pthread/sem init and destroy, exp_mtx.c, both removed after): the 4.3 KB a cycle are RT-Smart's futex and
  implicit pmutex objects; user space destroys everything it initialises.
- 2026-11-19 10:10-10:20 UTC: the kernel wraps: 12 reopens without a kernel crash, 8 with pictures (VPU out of memory
  from check 9), the program's threads not created at the end; a fresh boot: the microphone threads at 32 KB (3-5 %
  used), the cameras open with 1 845 440 B of the kernel heap free.
- 2026-11-19 09:35-09:50 UTC: fixes 1-3 in; 6 reopens passed (reopen8: check 6 failed; multi1: 7/7); 12 checks
  (multi2): checks 1-2 without pictures (the VPU: no memory), check 3 the audio crash, more failures after the reboot.
- 2026-11-19 09:20-09:30 UTC: the microphone first: no audio crash, then the page fault in CamerIcIspWbSetGains (cam3).
- 2026-11-19 09:00-09:15 UTC: experiments: 2 s wait after the close (crash stays); close only + measure (heap
  7 456 896, threads back to 5 + Wi-Fi/VPU kernel threads, pages 9427: nothing exhausted); the microphone alone
  reopened (fine, twice); log lines around the user thread create (the crash came before it: the kernel driver).
- 2026-11-19 08:45-08:55 UTC: the JPEG encoder closed before the VB exit: the VB exit succeeds; the crash shows at
  the microphone's reopen (reopen5).
- 2026-11-19 08:35-08:45 UTC: the token `reopen`: the VB exit fails (pool 8 occupied), no camera ever again (reopen3).

## Obstacles

- 2026-11-19 ~11:10 UTC, my own mistake: the program's tracer was not in the first image: the program builds from
  the SDK's copy of the sources (install.sh copies them; SRC_ROOT), and I had skipped install.sh to keep the kernel
  tracer -> the changed sources copied by hand, rebuilt.
- 2026-11-19, my own mistake: the probes "reset" the sim file with `cp /sdcard/revision.txt` over it; msh's cp does
  not truncate, the old tail (`reopen`, `reopenmic`, `closeonly`) stayed -> `rm` first, then `cp` (the reopenmic run
  that looked like a camera reopen was the microphone-only case again).
- 2026-11-19, the probe's first heap readout was wrong (my regex), and `list thread` is not a command here (`ps`).
- 2026-11-19 ~08:35 UTC: flash_nand.sh "no ROM in 15 s" after the BL616 change for bug-008 -> the session's own late
  off() cut the next `k230 usbboot` -> `k230 off` asks a running session to end itself (k230_power.c; bugs/bug-008).
