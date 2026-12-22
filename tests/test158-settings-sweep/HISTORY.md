# test158 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-11-19 (run.py, 287 s): pass

window-side: best lit=led target=105 tmax=264 ledpct=100 stack=1 (proposed/window-side-cam*.jpg, for the user's approval); 1/1 checks pass.


### Automated run 2026-11-19 (run.py, 394 s): pass

window-side: best lit=room target=105 tmax=66 ledpct=100 stack=8 (proposed/window-side-cam*.jpg, for the user's approval); 1/1 checks pass.

- 2026-11-19 13:33-13:40 UTC, `window-side` retaken with nobody in view (user: "retake now"): 22 settings, 18
  scored (the 4 stack settings left out: not applied), no person in the picked pair. Best `lit=led target=105
  tmax=264` (the window light lower than at 12:10: room level 36); proposed for approval.
- 2026-11-19 12:10-12:16 UTC, `window-side` retaken (user: "one camera was blocked by strip, retake pics"): 22/22
  settings, 6.5 min. The "winner" stack=8 is NOT valid: the shot lines say stack=1 (no frame averaging on the board,
  test159) and cam0's picture has a person in view (top left). Proposal not shown for approval; retake with nobody
  in view. Valid best by score: `lit=room target=125 tmax=264` (1.68) and `target=105 tmax=264` (1.73): cam0 edge
  4.8-5.7 (was 3.5 behind the strip), R/G still 0.94-0.95 (a faint green cast stays), cam1 edge 10-13.


- 2026-11-19 09:23-09:25 local (07:23 UTC), scene `window-side` (window light from one side, the board's view moved
  since the dark-room reference), 18/18 settings with both pictures, 2.5 min: best `lit=room target=105 tmax=264`
  (no LEDs, 264 ms x gain 1.9 / 3.0): cam1 edge 9.0 (LEDs at most 3.8), cam0 edge 3.5 (the view is a bare ceiling:
  every setting 2.2-3.5) but cam0 R/G 0.89 (a green-cyan cast: the daylight preset on cold window light). Proposed
  for the user's approval. Room light at 66 ms reached gain 8 and noise 0.45-0.51 (the worst); the LEDs' best was
  264 ms at 1 x gain (noise 0.02-0.03, but edge 3.1 / 3.8).
### Automated run 2026-11-19 (run.py, 178 s): pass

window-side: best lit=room target=105 tmax=264 ledpct=100 (proposed/window-side-cam*.jpg, for the user's approval); 1/1 checks pass.


- 2026-11-19: written (run.py, the sim tokens target= and ledpct= in job.c, pictures.py's room mask and halo); not run.

## Obstacles

- **Every `ledpct=` setting of these sweeps ran at full power** (found 2026-12-22, test166 HISTORY: the LED driver
  ignored the duty at each start; fixed in led.h LED_SHUTDOWN_US). The sweeps' comparisons of LED power say nothing; the
  other settings (target, tmax, stack, lit) are not touched by it. To be swept again where the power matters.
- 2026-11-20 13:54 UTC (the LED sweep for the photographer net, not a test158 run): pictures.sim_tokens raised "the
  sim file does not hold" -> /sdcard/leakcam/sim was gone and its `cp` from exposure had not taken (the first command
  after opening the console) -> a hand `cp` made it from revision.txt, which holds a NUL that the flashed image's
  job.c stops at (the fix is built, not flashed) -> removed and made again from `exposure` (36 bytes, no NUL); then
  the tokens held. Flash the K230 image with the sim NUL fix next bench session.

- 2026-11-19 12:16 UTC, the scoring picked `stack=8`, a setting the board did not apply (shot lines stack=1): a
  light change between shots made the plain setting look better -> run.py leaves out every setting whose shot
  lines do not show it applied.
- 2026-11-19 07:23 UTC run: an LED strip covered part of cam0's view (user, 12:05 UTC) -> that run's cam0 numbers
  (edge 3.5, R/G 0.89) are not the scene's; retaken.
- 2026-11-19 12:16 UTC, a person in cam0's view in the winning shot -> no reference made from it.
- 2026-11-19 07:23 UTC, setting 1 (`lit=room`) ran with the LEDs (profile dim, led 2466): the NAND flash had erased
  the sim file and the first `echo` failed before its "open file" came back -> run.py reads the file back after
  writing and rewrites any token that is not the last of its key (raises after two tries).
- 2026-11-19, writing it: `shot_fields()` reads `lamp=440` as the number 440.0, which loses the hex mask -> run.py
  reads `lamp=` from the shot line's text (`lamp_bits`).
