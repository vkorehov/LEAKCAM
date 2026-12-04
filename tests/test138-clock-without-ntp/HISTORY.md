# test138-clock-without-ntp: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

### Automated run 2026-11-20 (run.py, 39 s): pass

11/11 checks pass.


### Automated run 2026-11-20 (run.py, 55 s): **FAIL**

9/11 checks pass. Failed: the BL616 30 s ahead: the K230 steps to its next frame (logged about -30 s off) (no clock line); the K230 follows back (about +30 s off before) (clock: 1795158938 from the BL616 (was -31 s off)).


### Automated run 2026-11-19 (run.py, 100 s): **FAIL**

9/11 checks pass. Failed: the BL616 30 s ahead: the K230 steps to its next frame (logged about -30 s off) (no clock line); the K230 follows back (about +30 s off before) (clock: 1795119884 from the BL616 (was -30 s off)).


### Automated run 2026-11-14 (run.py, 36 s): pass

11/11 checks pass.


### Automated run 2026-11-14 (run.py, 50 s): pass

11/11 checks pass.


### Automated run 2026-11-14 (run.py, 49 s): pass

11/11 checks pass.


### Automated run 2026-11-14 (run.py, 53 s): **FAIL**

9/11 checks pass. Failed: the BL616 30 s ahead: the K230 steps to its next frame (logged about -30 s off) (no clock line); the K230 follows back (about +30 s off before) (clock: 1794649288 from the BL616 (was -58959688 s off)).


### Automated run 2026-11-14 (run.py, 46 s): **FAIL**

10/11 checks pass. Failed: the K230 follows back (about +30 s off before) (clock: 1794645047 from the BL616 (was -58955447 s off)).


### Automated run 2026-11-14 (run.py, 42 s): pass

11/11 checks pass.


### Automated run 2026-11-14 (run.py, 54 s): **FAIL**

9/11 checks pass. Failed: the BL616 30 s ahead: the K230 steps to its next frame (logged about -30 s off) (no clock line); the K230 follows back (about +30 s off before) (clock: 1794638871 from the BL616 (was -58949271 s off)).


### Automated run 2026-11-12 (run.py, 37 s): pass

11/11 checks pass.


### Automated run 2026-11-12 (run.py, 34 s): pass

11/11 checks pass.


### Automated run 2026-11-12 (run.py, 33 s): pass

11/11 checks pass.


### Automated run 2026-11-11 (run.py, 33 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 42 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 35 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 33 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 36 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 35 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 33 s): **FAIL**

10/11 checks pass. Failed: the BL616's clock: within 5 s of UTC, set from the server (off +1.5 s, set 0 times).


### Automated run 2026-11-10 (run.py, 89 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 89 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 92 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 94 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 91 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 89 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 89 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 88 s): pass

11/11 checks pass.


### Automated run 2026-11-08 (run.py, 86 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 87 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 271 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 271 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 321 s): **FAIL**

8/11 checks pass. Failed: the BL616 30 s ahead: the K230 steps to its next frame (logged about -30 s off) (no clock line); the BL616 30 s off: the next check-in's X-Time sets it back (within 2 s of UTC) (check-in 58 s later, set 2 -> 2, off -1.6 s); the K230 follows back (about +30 s off before) (no clock line).


### Automated run 2026-11-07 (run.py, 168 s): **FAIL**

7/8 checks pass. Failed: the K230 30 s behind: the next BL616 frame sets it (logged), within 2 s of UTC (no clock line, off -31 s).


## Obstacles

- 2026-11-20 07:15 UTC: step 6 "no clock line", step 7 got step 6's line (was -31 s off), the same pattern since
  2026-11-1x -> bl616_frame() waited 5 s for the check's DONE, a check takes ~14 s (mocked answer): the next
  `leak check` found one running and sent no frame -> it waits up to 40 s for the DONE. (The earlier
  "late clock line from the slow real net" reading was only part of it.)
- **2026-11-07, the K230 shell's `date` is not the program's clock:** set there 30 s behind, `date` read -31 s but the
  running program saw no difference and stepped nothing (step 6 FAIL). The rule is driven from the BL616's clock
  instead (`clock <unix s>`).
- **2026-11-07, runner timing:** the K230's `clock:` line reached the bench more than 1 s after the BL616's DONE (read
  3 s now); the bench's 60 s check-in landed between steps 6 and 7 and set the BL616 back early (step 7 moves it again
  right before its wait).
