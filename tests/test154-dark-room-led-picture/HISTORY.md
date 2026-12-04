# test154: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

### Automated run 2026-11-19 (run.py, 54 s): pass

6/6 checks pass.


### Automated run 2026-11-18 (run.py, 58 s): **FAIL**

5/6 checks pass. Failed: noise <= 0.2 grey levels between neighbour pixels (last check) (0.45 0.18).


- 2026-11-18: written (run.py) with wb.c `wb_measure`; not run.

## Obstacles

- 2026-11-18 21:22-21:30 UTC, bench: camera 1's haze, low contrast and soft look (sharpness 3.2-3.5 against camera 0's
  9.8 on the same lattice) was **dirt on its lens** (user); the orange edge and the rainbow streak were the board
  facing the light (turned: gone). Wiping with water left droplets (camera 0 9.8 -> 3.4) and a dried film that splits
  our LED light into rainbow streaks (camera 1) -> clean with isopropyl alcohol and a lens cloth, polish dry; camera 0
  back to 9.7 once dry. Judge a lens by the two cameras on the same view (sharpness, contrast), not by one picture.

- 2026-11-18 21:16 UTC, product bug found by the first run (stopped after 5 checks): `wb_measure` moved the gains by
  the full G/R, G/B from each camera, and the picture's colour answers ~3x the gain's change (the colour matrix after
  the gains): R/G 0.82 -> 1.23 -> 0.61 -> 2.31 -> 0.29 (cam0) -> the step is the ratio^0.2, at most 0.87-1.15 per
  camera (wb.c, DESIGN.md 5.3.21). After the NAND flash the AWB learnt a new LEDs' preset from nothing (1672 ms of LEDs
  once), already near grey (R/G 0.82 / 0.92): the old cyan preset had been a bad learning, not the AWB's normal result.
- 2026-11-18, own mistake in run.py: the noise was the mean neighbour difference below its own median, which is 0
  (whole grey levels) -> 0.0 / nan; now the flat half by the 8x8 blocks' gradient (0.61 / 0.43 dark, 0.06 / 0.09
  lamp-lit on the earlier pictures).

- 2026-11-18, product finding (before the test): the LEDs' white-balance preset was the ISP's AWB guess, learnt once
  and never again (wb.presets line 2: red 1056, blue 2331): every lit picture cyan (R/G 0.29-0.32). The AWB has no
  grey under our narrow LED light to judge by -> the lit pictures themselves correct the LEDs' preset (wb.c
  `wb_measure`, DESIGN.md 5.3.21 "The dark room").
- 2026-11-18, own reading: the first look at small pictures called it "noise"; at 100 % the grain was low (0.5-0.7)
  and the cast, camera 1's haze and soft focus were the faults. Judge pictures at full size, measured.
