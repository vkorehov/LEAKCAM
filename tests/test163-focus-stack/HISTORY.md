# test163 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-12-20 (run.py, 227 s): pass

15/15 checks pass; cam1: positions [0, 416, 464], 83 blocks taken; against the rest shot 65 blocks sharper, 8 less sharp, of 275 with detail; cam0: one position ([0]), no merge; cam1: positions [0, 448, 464], sharp blocks single {0: 78, 448: 51, 464: 71}, merged 125 of 155, far blocks keep 1.00.


### Automated run 2026-12-20 (run.py, 237 s): pass

15/15 checks pass; cam1: positions [0, 416, 464], 89 blocks taken; against the rest shot 71 blocks sharper, 13 less sharp, of 274 with detail; cam0: one position ([0]), no merge; cam1: positions [0, 416, 448], sharp blocks single {0: 77, 416: 44, 448: 57}, merged 123 of 152, far blocks keep 1.00.


### Automated run 2026-12-20 (run.py, 246 s): **FAIL**

14/19 checks pass; cam1: positions [0, 464, 448], 0 blocks taken; against the rest shot 3 blocks sharper, 4 less sharp, of 249 with detail; cam0: positions [0, 384], sharp blocks single {0: 28, 384: 0}, merged 28 of 28, far blocks keep 1.00; cam1: positions [0, 432, 448], sharp blocks single {0: 80, 432: 50, 448: 65}, merged 119 of 152, far blocks keep 1.00. Failed: cam0: the merged picture has more sharp blocks than any single shot (single {0: 28, 384: 0}, merged 28 of 28); the board chose the host rule's positions from its own sweep (board {0: [0], 1: [0, 464, 448]}, host {0: [0], 1: [0, 432, 448]}); every merge step fitted and none failed (cam1 code 464: 0 blocks, scale 0.0000, 1132 ms; cam1 code 448: 0 blocks, scale 0.0000, 1133 ms); each merge step's size fit is the lens's (within 1.5 % of 1 + 0.00025 (code - 230)) (code 464: 0.0000; code 448: 0.0000); cam1: the board's merged picture is sharper than the rest shot where it took blocks, nowhere worse (cam1: positions [0, 464, 448], 0 blocks taken; against the rest shot 3 blocks sharper, 4 less sharp, of 249 with detail).


### Automated run 2026-12-20 (run.py, 87 s): pass

9/9 checks pass; cam0: one position ([0]), no merge; cam1: positions [0, 320, 512], sharp blocks single {0: 52, 320: 13, 512: 80}, merged 116 of 139, far blocks keep 0.99.


### Automated run 2026-12-20 (run.py, 103 s): **FAIL**

12/13 checks pass; cam0: positions [0, 144], sharp blocks single {0: 24, 144: 14}, merged 20 of 38, far blocks keep 0.92; cam1: positions [0, 480, 544], sharp blocks single {0: 38, 480: 95, 544: 61}, merged 98 of 170, far blocks keep 0.94. Failed: cam0: the merged picture has more sharp blocks than any single shot (single {0: 24, 144: 14}, merged 20 of 38).


- 2026-12-20, host part (stack_cases.py with leakcam-ml step1-change-real/board-2026-12-20-focus, cam1): 12 of 12
  rule cases, 4 of 4 merge checks; positions 0 / 448 / 512, sharp blocks 21 / 68 / 89 single, 120 merged of 165.

## Obstacles

- **A merge step took 5.3 s on the K230** (2026-12-20, the first passing run of the board's merge; 0.1 s on the
  host): the coarse fit tried 31 scales x 81 shifts on every second pixel of the 1/8 copies, 70 M pixel pairs in
  float. Fix: the scale within 2 % of the lens's law (it holds within 0.3 %), shifts in steps of 2, every third
  pixel (afmerge.c): 1.65 s a step with the lens move; the same fits and blocks on the recorded views (111 + 50
  blocks against 115 + 51).
- **The board's merge got no frame after the rest frame** (2026-12-20, the second run of the board's own merge: FAIL,
  `vicap: dev 1: no frame for focus shot 1`, each merge step ended after the frame timeout, 1132 ms, 0 blocks):
  the merge worked on the held rest frame and asked the camera for the next one, but the channel has two output
  buffers and with one held the ISP gives no second frame. Known since tests/test159 (2026-11-19: "no stacking - the
  media memory holds no second frame"); I modelled cap_focus_all on cap_stack_all without reading that test's
  result. Fix: the rest frame is copied to plain memory (7.6 MB) and given back, the further positions are merged
  into the copy, the copy goes into a fresh frame for the JPEG encoder (vicap_cap.c cap_focus_begin / add / end; a
  camera at a time in job.c).
- **The board and the host rule chose different positions from one sweep** (the same run: board 0 / 464 / 448, host
  0 / 432 / 448): the board decided on the full numbers, the host on the log's one decimal. Fix: the board keeps the
  scores as logged (af.c af_add rounds to tenths) and both sides count a tie as reached (af.c `at_least`,
  focus_sweep.py EPS; tenths make ties common: 4.5 against 0.9 x 5.0).
- **A second position for one tile** (the same run, cam0: positions 0 / 384, the shot at 384 had no sharp block and
  the merged picture gained none): 1 of its 9 tiles with detail peaked at 384, which is over "a tenth". Fix: a
  further position needs at least 2 tiles (focus_sweep.stack, af.c af_stack, a case in stack_cases.py).
- **The merge token read as "average 3 frames"** (2026-12-20, the first run of the board's own merge: the run ended
  with `the sim file does not hold {'stack': 1, 'afstack': 3}`): the token was `afstack=<n>`, and both readers find a
  key anywhere in the text, so `afstack=3` was also `stack=3` (job.c `strstr("stack=")`, pictures.py `sim_tokens`'
  regex, which did not know the new key either). Fix: the token is `afmerge=<n>` (job.c, run.py), pictures.py
  SIM_KEYS has it with the rule "no key may end in another". Cost: one K230 build and flash.
- **A second shot where the lens had not moved** (2026-12-20, the first board run: FAIL): cam0 (the ceiling alone) got
  positions 0 and 144, and the merged picture had fewer sharp blocks (20) than the rest shot (24). The lens does not
  leave its rest below about code 256, so the picture at 144 is the rest picture; grain alone made some tiles score
  higher there, and merging two copies of one picture only mixed their noise -> `focus_sweep.stack()` takes no
  position among the codes at which the median of the tiles sharp at rest is still within 10 % of its rest score
  (two new cases in stack_cases.py). My first form of it (the median over every tile with detail) took real near
  groups for "not moved" and failed 4 cases; the tiles sharp at rest are the ones that show a moved lens first.

- **The first cover left the room out** (2026-12-20): the positions chosen from the tile scores were 496 / 320 / 448
  for cam1, all on the wires -> the ceiling behind them is plain, none of its tiles counts as "with detail" on the
  board's 70-tile grid, so no position was chosen for it -> `focus_sweep.stack()` always takes the lens at rest
  first.
- **Merged pictures had double edges** (2026-12-20): the picture grows with the lens code (+0.7 % at 256, +3.7 % at
  384, +7.1 % at 512 against rest, shifted up to 90 pixels) -> `focus_sweep.align()` warps each shot onto the rest
  shot (ECC on quarter-size blurred pictures) and cuts all to the area they share; without the cut the border showed
  streaks of repeated edge pixels.
- **A count of sharp blocks that said the stack was worse than one shot** (2026-12-20, 66 against 90) while the
  picture was plainly better: it compared the unaligned merge with unaligned shots block by block, so shifted
  content fell into other blocks -> the checks measure the aligned shots and the merge of the same area.
- **`tests/test162-autofocus/run.py --help` started a real run** (2026-12-20, my mistake: the runner takes no
  arguments and ignores them): one more failed run in test162's history, the bench not still.
