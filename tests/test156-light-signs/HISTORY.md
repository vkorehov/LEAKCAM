# test156: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

### Automated run 2026-11-19 (run.py, 24 s): **FAIL**

board, the dark room: 2/4 checks pass. Failed: the dark room: the flicker probe says too dark to tell (flk=dark) ([['steady', 'steady'], ['steady', 'steady'], ['steady', 'steady']]); the flicker probe within 0.4 s ([414, 414, 414]).


### Automated run 2026-11-19 (run.py, 101 s): **FAIL**

board, the dark room: 2/4 checks pass. Failed: every check sent its pictures ([0, 0, 0]); the flicker probe within 0.4 s ([445, 383, 389]).


### Automated run 2026-11-18 (run.py, 28 s): pass

board, the dark room: 4/4 checks pass.


### Automated run 2026-11-18 (run.py, 116 s): **FAIL**

board, the dark room: 0/3 checks pass. Failed: every shot line carries the light fields (flk, fhz, blk) (); the dark room: the flicker probe says too dark to tell (flk=dark) ([[None, None], ['dark', 'dark'], ['dark', 'dark']]); the flicker probe within 0.4 s ([332, 628]).


- 2026-11-19: written with flicker.c (the cases before the code); host part 12/12 at once.

## Obstacles

- 2026-11-19 05:37 UTC: "every check sent its pictures [0, 0, 0]" while "flk=dark" and "the light fields" passed:
  all() over no shot lines is true -> both checks now need the pictures; the fetch waits up to 15 s for this check's
  pictures to land (they may come after DONE). The run's console log was empty (the runner read only 2 s per check).
- 2026-11-19 06:16 UTC: run with the bench's lamp on (not the dark room the test needs): flk=steady (right), the
  flicker probe 414 ms against the 0.4 s budget (also 383-445 ms at 05:37 UTC) -> open: the budget or the probe.

- 2026-11-19, design limit found by the made 120 Hz case: at 15 fps a 120 Hz flicker makes 8 whole cycles a frame,
  so the two frames' bands are in the same place and their ratio cancels them with the scene -> 60 Hz mains needs a
  probe frame time other than 1/15 s (open; Latvia and the bench are 50 Hz).
