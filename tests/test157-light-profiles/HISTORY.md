# test157: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

- 2026-11-19 06:49-07:04 UTC, the first start after a NAND flash, root cause found and fixed (bugs/bug-008): both
  consoles recorded (no-wait recorder, the leak check asked at once): the flash's `k230 off` from the ROM's USB boot
  falls in 14.3-14.5 ms (D5 back-feed, bug-002), usb_full re-powered it 300 ms later -> dead K230; the fix (no power-on
  within 2 s of such an off, k230_power.c) took three BL616 builds (two races, bug-008); final: image's USB device up
  6 s after the off, one session, no crash record. The "open: why the first boot does not start" above is answered.
  Then the bench changed (window light from one side, the board's view moved, user 07:0x UTC): the probe read
  brightest block 0-1 at 10 ms (room mean 37 at 339 ms: the window light at the cameras is weak; LEDs were right).
- 2026-11-19 06:23 UTC, the first start after a NAND flash measured with the BL616's allowance at 20 s (built 06:18 UTC):
  no heartbeat in 20.3 s either (3V3 cut), the retry's program up in 788 ms: the first boot after a flash does not run
  the program at all, a longer wait does not help -> FIRST_EDGE_MS back to 5 s in the source (the board still has 20 s
  until the next BL616 flash); the leak check of that start failed (no DONE in 75 s: the 20 s failure and the retry).
  Open: why the first boot does not start the program (its console is not forwarded, test146 2026-11-13).
- 2026-11-19 06:08 UTC, board, the bench's ceiling lamp facing camera 0 (image 06:07 UTC with the lamp mask, DESIGN.md
  5.3.21 "The KPU is the photographer" step 1): one leak check: cam0 `lamp=440` (the two blocks holding the lamp,
  probe levels 79 / 76), cam1 `lamp=020` (one block, 63); the rest metered to mean 108 / 107, LEDs on (profile dim:
  the room without the lamp is dim). The ceiling around the lamp came out grey where the frame of 05:39 UTC (no mask)
  had it dark brown; the lamp itself stays clipped with a starburst (one exposure cannot hold it: bracketing, later).
  Obstacle: the first K230 start after the NAND flash failed again (`kfail=1 kon=5006`: no heartbeat within the
  BL616's FIRST_EDGE_MS 5 s; the BL616's retry started it, the check went through in 7.8 s) and left a crash record
  that stops run_tests.py -> record read (06:08:05 UTC = BL616 up 1754.6 s), cleared; open: the first-boot allowance.
- 2026-11-19 06:00 UTC, host 19/19: the warm judgment on the probe's colour with its gains divided out (lightmap.h
  LK_WARM_RB 1.6, the probe's `gain_r`/`gain_b`): test155's room-light checks had flapped warm, daylight, warm (R/G
  0.98 / 1.30) because the probe runs under the last shot's preset; the bench lamp reads 2.35-2.6 under either preset.
  The made warm colours are now the sensor's (gains 1.0); three cases from the bench's numbers added. Obstacle: the
  shot line's `wbr`/`wbb` are the shot's own gains, the probe ran under the previous shot's (my first computation used
  the wrong ones and showed no agreement).
- 2026-11-18 ~22:30 UTC: built (lightmap.c, wb.c 5 kinds, job.c main kind + calibration rounds + per-block shift); host 16/16 with the letters LK_LETTERS (dark, dim and daylight all began with "d": the first-letter map was ambiguous, fixed before any run). Board not run: the PC (server) shut down for the night.
- 2026-11-19: written (the cases before the code); not built.

## Obstacles

- 2026-11-19 06:59 UTC, my own mistake: the recording script (scratch firstboot2.py) ran real leak checks without the
  tests' mocked answer (`phone.check_answer`): the moved view and new light read "changed", the water judge said 0.55
  on camera 0 and a real leak alarm went to the phone (09:00:32 local, cleared 09:03) -> the script mocks the answer
  (check_answer before, cleared after), as every test does.
- 2026-11-19 06:55 UTC, k230_usb_boot.py: no ROM in 15 s after the first fix's BL616 flash -> `k230 off` then took 3 s
  (the settle inside the off) and the script's `usbboot` 1.5 s later met a busy shell -> the settle moved to the
  power-on (bug-008); the off is back to 300 ms.
- 2026-11-19 07:00 UTC, the leak check's log line `probe 10.0 ms (rc -1)` read like a failed probe: the `rc` there is
  the flicker probe's (-1 = skipped, the probe dark), not the light probe's -> the line says `flicker rc` (job.c, the next K230 build).
- none yet.
