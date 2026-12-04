# test137-k230-leak-job: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Superseded (2026-11-17, DESIGN.md 5.3.30): board-side design superseded

Board-side design superseded by DESIGN.md 5.3.30 (2026-11-17): the K230 no longer compares (no `cam<N>.hist`, no imgdiff, no verdicts); it uploads and waits for the answer. The runs below and these figures were measured on the board-side job and stay as its record (CHECK -> DONE 111-211 ms simulated, 0.7-0.8 s real cameras; no memory growth over 8 checks). The README as it stood before 2026-11-17:

```text
# test137: the K230 leak job with simulated cameras (product pair: the K230 program's job + its link frames)

Status: **pass on the real cameras** (2026-11-12 07:21 UTC, run.py 12/12, BL616 full and K230 0.6+g3c58c78-dirty):
every verdict on both cameras (new / same / light = same / object = changed), CHECK -> DONE 0.7-0.8 s (the LEDs on
until auto exposure is steady, 14-25 frames), no memory growth over 8 checks. The first real-camera run had every second
check `nocam` (the ISP cannot restart a stream; the streams now run while the cameras are open, vicap_cap.c). Earlier:
simulated cameras, 11/11 on 2026-11-07 (HISTORY.md).

The leak detection job of the one K230 program (DESIGN.md 5.3.8, 5.3.12; firmware/k230_app/job.c) until the cameras
arrive: both cameras simulated (a synthetic room per camera, the scene picked by /sdcard/leakcam/sim), each frame
compared with its history (imgdiff), the result sent to the BL616 as `DONE,<cam0>,<cam1>`. On USB power (the bench),
the K230 on the whole time: each check is the BL616's `CHECK` to the running K230 (`leak check` on the BL616 console,
as the RTC's), answered by the job's DONE; the result in the next check-in (`job=`, `jago=`), at once on a change.

## How it works

- The K230 program starts the job thread beside the USB relay: one check at the start, one per `CHECK,<reason>`.
- A check: per camera the native 2592x1936 luma of the real camera (the stored image changed by the scene token: same /
  light / object), compared with /sdcard/leakcam/cam<N>.hist: no history = `new` (written); imgdiff (blocks, gain-normalised)
  says `changed` or `same`. A change of the light level alone reads as `same` (gain normalisation; the change net's
  `light` verdict comes with the KPU step). The history is kept on `changed`.
- The scene file: the last `cam<N>=<scene>` counts (the K230 console's `echo` appends, it cannot create a file; the job
  creates it empty). `rm` it: every camera `same`.
- The BL616 (firmware/bl616_full/leak_check.c): `CHECK` to the running K230, `DONE` logged (`leak: DONE <r> <ms> ms
  after the ask`), kept for the check-in (metrics_job), a check-in at once when a camera `changed`; on USB the K230
  stays on.

## Setup

Product BL616 pair + product K230 image; USB-C 1 on the bench (USB power: the K230 on); the server on the Pi.

## Steps

1. **No history:** the histories and the scene file removed; `leak check` -> `DONE new,new`, both histories written
   (76800 B each).
2. **Same scene:** `leak check` -> `DONE same,same`.
3. **Light only:** cam0 40 % darker -> `same,same` (no change reported for light alone).
4. **An object (water on the floor) on cam0:** -> `changed,same`; the server has `job=changed,same` within 30 s
   (the check-in at once, not the next interval).
5. **Back and on the other camera:** cam0 same, cam1 object -> `same,changed`.
6. **History kept on a change:** cam1 same again -> `same,same` (the history was not overwritten by the change).
7. **Repeated checks, memory:** 8 checks in a row; the K230 program's heap growth (`job: done: ... heap +<B>`) and the
   BL616's free heap do not grow with the count.
8. **Speed:** the time from `CHECK` to `DONE` (the BL616's `leak: DONE ... ms after the ask`) and the job's own time
   (`job: check` -> `job: done` on the K230 console).

## Pass

Every scene gives its verdict on both cameras, the history only on `new`, the result reaches the server at once on a
change, no memory growth over repeated checks.

## Needs (build features and dependencies)

K230: job.c, imgdiff.c (from attic/firmware/k230_capture), the relay's CHECK/DONE. BL616 full: leak_check.c
(`leak check`, DONE, metrics_job), k230_session_check. Server: job/jago metrics.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | n/a: the K230 runs already (USB power); its boot is test045/test113's | test022 | |
| This part's boot share | the job thread's start, first check at t ~640 ms after the K230 start | - | |
| Test run time | 18 s automated (run.py, 2026-11-07), no setup | - | |
| Check: CHECK -> DONE | 111-211 ms (10 checks), median 111 ms | - | BL616 log |
| Job: capture + compare, both cameras | 48 ms per check, both cameras (simulated capture + 3x3 smoothing + imgdiff each) | - | K230 console steps |
| Current idle / during | n/a: on USB power, not metered | floor (test031) | |
| Memory BL616 / K230 (start / min / end), leak | BL616 free 183312 -> 184052 B, min 165024 over 8 checks; K230 program heap +0 B after every check: no leak | no leak | over 8 checks |
| Image (sizes) | BL616 full 1110800 B; K230 program /app/leakcam 71136 B (job + imgdiff in it) | minimal image (rule) | |
| Speed / rate against the top | CHECK -> DONE 111 ms: the job 48 ms, the rest the link and the relay loop's 100 ms poll (DONE waits for it); a first check (histories written) 211 ms | SPEEDS.txt | |
| Voltage under load (min) | n/a: on USB power | cutoff 3.10 V (bug-004) | |
| Power, energy per operation | n/a: on USB power, not metered | - | |
| Per day | n/a: not metered; the battery check is test132 | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | n/a: the job runs ~0.1 s, no heat change | K230 limit (datasheet) | |
| Compile flags | K230 program -Os -march=rv64imafdcv, sections + --gc-sections, strip; BL616 -Os -g | smallest code (rule) | |
| Features over the minimal image | job.c + imgdiff.c (K230), leak_check.c (BL616 full) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |
```

## Runs

### Automated run 2026-11-14 (run.py, 65 s): pass

12/12 checks pass.

2026-11-14 11:35 UTC: pass on the K230 image with the brightness target 105 (band 95-115) and the white balance
presets. Before it (11:34): 8 checks failed on right answers: the result line carries the cameras' focus scores
since 2026-11-13 (`same,same,-1,-1`) and the test compared the whole string; it compares the two verdicts now.


### Automated run 2026-11-14 (run.py, 82 s): **FAIL**

4/12 checks pass. Failed: no history: DONE new,new (new,new,-1,-1 in 5919 ms); same scene: same,same (same,same,-1,-1 in 2221 ms); light only on cam0: same,same (no change for the light alone) (same,same,-1,-1 in 2429 ms); an object on cam0: changed,same (changed,same,-1,-1 in 2327 ms); an object on cam0: the server has job=changed,same within 30 s (a check-in at once) (not in 30 s); an object on cam1: same,changed (same,changed,-1,-1 in 2328 ms); cam1 same again: same,same (the history was kept on the change) (same,same,-1,-1 in 2219 ms); 8 checks: all same,same ().


### Automated run 2026-11-12 (run.py, 29 s): pass

ad hoc


### Automated run 2026-11-12 (run.py, 96 s): **FAIL**

3/12 checks pass. Failed: no history: DONE new,new (None in ['k230: STATUS 0,0.6+g3c58c78-dirty-202611121141,469,6575168,6349248,28884992, battery 4136 mV kept'] ms); same scene: same,same (changed,changed in 2235 ms); light only on cam0: same,same (no change for the light alone) (changed,changed in 2821 ms); an object on cam0: changed,same (changed,changed in 7348 ms); an object on cam0: the server has job=changed,same within 30 s (a check-in at once) (not in 30 s); an object on cam1: same,changed (changed,changed in 2217 ms); cam1 same again: same,same (the history was kept on the change) (changed,changed in 2115 ms); 8 checks: all same,same (); 8 checks: the BL616's free heap does not shrink ((155008, 126128) -> (144516, 126128)).


### Automated run 2026-11-12 (run.py, 58 s): **FAIL**

8/12 checks pass. Failed: same scene: same,same (changed,changed in 2123 ms); light only on cam0: same,same (no change for the light alone) (same,changed in 2822 ms); an object on cam0: changed,same (changed,changed in 2725 ms); an object on cam1: same,changed (changed,changed in 7028 ms).


### Automated run 2026-11-12 (run.py, 55 s): **FAIL**

8/12 checks pass. Failed: an object on cam0: changed,same (changed,changed in 2222 ms); cam1 same again: same,same (the history was kept on the change) (changed,changed in 2124 ms); 8 checks: all same,same (); 8 checks: the BL616's free heap does not shrink ((144576, 126180) -> (130104, 126180)).


### Automated run 2026-11-12 (run.py, 47 s): pass

ad hoc


### Automated run 2026-11-12 (run.py, 31 s): pass

ad hoc


### Automated run 2026-11-12 (run.py, 75 s): pass

ad hoc


### Automated run 2026-11-12 (run.py, 44 s): pass

ad hoc


### Automated run 2026-11-12 (run.py, 34 s): pass

ad hoc


### Automated run 2026-11-12 (run.py, 72 s): **FAIL**

4/12 checks pass. Failed: no history: DONE new,new (None in ['k230: STATUS 0,0.6+g3c58c78-dirty-202611121119,454,6575168,6349248,28925952, battery 4136 mV kept'] ms); same scene: same,same (changed,same in 2133 ms); light only on cam0: same,same (no change for the light alone) (changed,same in 2826 ms); an object on cam0: changed,same (changed,changed in 7507 ms); an object on cam1: same,changed (changed,changed in 2325 ms); cam1 same again: same,same (the history was kept on the change) (changed,changed in 2117 ms); 8 checks: all same,same (); 8 checks: the BL616's free heap does not shrink ((155076, 126180) -> (144580, 126180)).


### Automated run 2026-11-12 (run.py, 63 s): **FAIL**

11/12 checks pass. Failed: 8 checks: all same,same ().


### Automated run 2026-11-12 (run.py, 68 s): **FAIL**

5/12 checks pass. Failed: same scene: same,same (changed,changed in 510 ms); light only on cam0: same,same (no change for the light alone) (changed,same in 411 ms); an object on cam0: changed,same (changed,changed in 815 ms); an object on cam0: the server has job=changed,same within 30 s (a check-in at once) (not in 30 s); an object on cam1: same,changed (changed,changed in 511 ms); cam1 same again: same,same (the history was kept on the change) (changed,changed in 710 ms); 8 checks: all same,same ().


### Automated run 2026-11-12 (run.py, 28 s): **FAIL**

8/12 checks pass. Failed: same scene: same,same (changed,same in 514 ms); light only on cam0: same,same (no change for the light alone) (same,changed in 675 ms); an object on cam1: same,changed (changed,changed in 513 ms); cam1 same again: same,same (the history was kept on the change) (changed,same in 512 ms).


### Automated run 2026-11-12 (run.py, 31 s): **FAIL**

6/12 checks pass. Failed: same scene: same,same (changed,changed in 708 ms); light only on cam0: same,same (no change for the light alone) (changed,same in 512 ms); an object on cam1: same,changed (changed,changed in 2148 ms); cam1 same again: same,same (the history was kept on the change) (changed,changed in 412 ms); 8 checks: all same,same (); 8 checks: the BL616's free heap does not shrink ((155068, 126192) -> (144532, 126192)).


### Automated run 2026-11-12 (run.py, 44 s): pass

12/12 checks pass.


### Automated run 2026-11-12 (run.py, 43 s): **FAIL**

9/12 checks pass. Failed: an object on cam1: same,changed (new,new in 1934 ms); 8 checks: all same,same (); 8 checks: the BL616's free heap does not shrink ((155832, 126216) -> (144580, 126216)).


### Automated run 2026-11-12 (run.py, 5 s): **FAIL**

not run: the board runs setup, not the full firmware


### Automated run 2026-11-12 (run.py, 26 s): pass

12/12 checks pass.


### Automated run 2026-11-12 (run.py, 30 s): pass

12/12 checks pass.


### Automated run 2026-11-12 (run.py, 33 s): **FAIL**

10/12 checks pass. Failed: 8 checks: all same,same (); every capture lit: each camera's mean brightness above 0 (the LEDs on for the shot) (9 captures, means [(83, 93), (0, 99), (82, 92), (86, 93)]...).


### Automated run 2026-11-12 (run.py, 29 s): pass

12/12 checks pass.


### Automated run 2026-11-12 (run.py, 109 s): **FAIL**

7/12 checks pass. Failed: same scene: same,same (changed,same in 2813 ms); an object on cam0: changed,same (changed,changed in 2814 ms); cam1 same again: same,same (the history was kept on the change) (changed,same in 2817 ms); 8 checks: all same,same (); 8 checks: the K230 program's heap does not grow (heap + [942080, 942080, 942080] B).


### Automated run 2026-11-12 (run.py, 118 s): **FAIL**

10/12 checks pass. Failed: 8 checks: all same,same (); 8 checks: the K230 program's heap does not grow (heap + [942080, 942080] B).


### Automated run 2026-11-12 (run.py, 104 s): **FAIL**

9/11 checks pass. Failed: 8 checks: all same,same (); 8 checks: the K230 program's heap does not grow (heap + [942080, 942080, 942080, 942080] B).


### Automated run 2026-11-12 (run.py, 83 s): **FAIL**

10/11 checks pass. Failed: 8 checks: the K230 program's heap does not grow (heap + [942080, 942080, 942080, 942080, 954368, 917504] B).


### Automated run 2026-11-12 (run.py, 19 s): pass

11/11 checks pass.


### Automated run 2026-11-11 (run.py, 21 s): pass

11/11 checks pass.


### Automated run 2026-11-10 (run.py, 21 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 19 s): pass

11/11 checks pass.


### Automated run 2026-11-09 (run.py, 19 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 22 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 22 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 18 s): **FAIL**

10/11 checks pass. Failed: no history: DONE new,new (same,new in 112 ms).


### Automated run 2026-11-07 (run.py, 18 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 11 s): **FAIL**

10/11 checks pass. Failed: 8 checks: the K230 program's heap does not grow (heap + none B).


## Obstacles

- **2026-11-07, the job's console lines lost:** `r.k("")` (board.cmd) drains the port for 0.3 s before it writes, so
  the job's lines that came meanwhile were thrown away and the heap check found none (FAIL without a fault). Read
  passively instead: `cmd(fd, None, secs)` sends nothing and keeps what arrives.
- **2026-11-07, the scene file:** the K230 shell's `echo text file` appends and cannot create a file ("open file
  failed"); the job creates /sdcard/leakcam/sim empty and takes the last `cam<N>=` token.
