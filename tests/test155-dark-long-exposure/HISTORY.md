# test155: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

### Automated run 2026-11-19 (run.py, 104 s): **FAIL**

6/9 checks pass. Failed: dark room: every check took the dark profile (); colour grey at every limit (R/G, B/G 0.90-1.10) (); camera 0's noise falls with the long exposure (the longest <= 0.6 x at 66 ms) (0.08 -> 0.07).


### Automated run 2026-11-18 (run.py, 53 s): pass

8/8 checks pass.


### Automated run 2026-11-18 (run.py, 6 s): **FAIL**

not run: tmax=66 is not the last token in /sdcard/leakcam/sim


### Automated run 2026-11-18 (run.py, 193 s): **FAIL**

8/9 checks pass. Failed: camera 0's noise falls with the long exposure (the longest <= 0.6 x at 66 ms) (0.03 -> 0.02).


### Automated run 2026-11-18 (run.py, 121 s): **FAIL**

not run: /sdcard/leakcam/sim cannot be written (tmax=264 /sdcard/leakcam/sim
open file:/sdcard/leakcam/sim failed!
msh />
msh />)


- 2026-11-18: written (run.py) with the ov5647 long exposure patch and `tmax=`; not run.

## Obstacles

- 2026-11-18 21:51 UTC, product bug found by the rerun: with `tmax=66` the shot line said 66 ms x 5.13 but the LED
  time (1579 ms) and the noise (0.023) were those of 338 ms x 1: set_exposure wrote the sensor only when time x gain
  changed, and 66 x 5.13 = 338 x 1, so the old split stayed -> written when the time or the gain changes
  (vicap_cap.c cur_t / cur_g). Without it a lower `cap_t_max` would never take effect on a camera already exposed.

- 2026-11-18 21:50 UTC, own mistake in run.py: the K230's token file /sdcard/leakcam/sim was gone after the NAND flash
  and the console's `echo` only appends (`open file ... failed`); I assumed a job makes it (test150's comment said so:
  wrong, job.c only reads it) -> every `tmax=` lost: the "66 ms" row ran at the default 528 (338 ms x 1 on camera 0,
  noise 0.024 against 0.45 at 66 ms x 8 in test154; LEDs 1577 ms), the run stopped at 264 -> the file made by `cp
  /sdcard/leakcam/exposure` when missing (run.py; test150's scene() too).

- 2026-11-18, found while building it (test154's history): the BL616 kept a check without DONE as running for good
  on USB (the 75 s end was battery-only): the first check after a K230 NAND flash blocked every later one -> the end
  on USB too, the K230 left on (leak_check.c).
