# test162 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-12-20 (run.py, 126 s): **FAIL**

18/19 checks pass; picks {0: (0, 9, 10), 1: (512, 14, 45)}. Failed: cam1: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 512) edge 9.43; fixed 0: 9.70, 341: 11.66, 682: 8.74, 1023: 6.54).


### Automated run 2026-12-20 (run.py, 126 s): **FAIL**

18/19 checks pass; picks {0: (0, 6, 9), 1: (512, 19, 40)}. Failed: cam1: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 512) edge 10.33; fixed 0: 8.58, 341: 12.57, 682: 8.73, 1023: 6.34).


### Automated run 2026-12-20 (run.py, 142 s): **FAIL**

17/19 checks pass; picks {0: (256, 12, 31), 1: (448, 14, 56)}. Failed: cam0: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 256 then 0, edge 10.67 then 6.68; 66.0 ms x 2.44 dim then 66.0 ms x 2.39 dim); cam1: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 448 then 496, edge 11.41 then 9.93; 66.0 ms x 3.76 dim then 66.0 ms x 3.4 dim).


### Automated run 2026-12-20 (run.py, 135 s): **FAIL**

17/19 checks pass; picks {0: (0, 10, 11), 1: (480, 14, 42)}. Failed: cam0: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 0 then 256, edge 11.88 then 6.86; 66.0 ms x 2.44 dim then 66.0 ms x 2.44 dim); cam1: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 480) edge 11.17; fixed 0: 10.97, 341: 13.40, 682: 11.85, 1023: 8.23).


### Automated run 2026-12-20 (run.py, 149 s): **FAIL**

15/19 checks pass; picks {0: (0, 10, 11), 1: (512, 14, 42)}. Failed: cam0: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 0 then 0, edge 8.91 then 12.05; 66.0 ms x 2.2 dim then 66.0 ms x 2.44 dim); cam1: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 512 then 480, edge 9.06 then 10.98; 66.0 ms x 3.48 dim then 66.0 ms x 3.67 dim); cam0: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 0) edge 8.91; fixed 0: 11.66, 341: 6.40, 682: 1.39, 1023: 1.45); cam1: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 512) edge 9.06; fixed 0: 9.60, 341: 12.65, 682: 12.05, 1023: 8.21).


### Automated run 2026-12-20 (run.py, 133 s): **FAIL**

17/19 checks pass; picks {0: (0, 10, 11), 1: (512, 14, 40)}. Failed: cam0: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 0 then 0, edge 6.83 then 11.97; 66.0 ms x 2.5 dim then 66.0 ms x 2.44 dim); cam0: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 0) edge 6.83; fixed 0: 11.97, 341: 5.96, 682: 1.43, 1023: 1.46).


### Automated run 2026-12-20 (run.py, 141 s): **FAIL**

17/19 checks pass; picks {0: (0, 10, 11), 1: (496, 15, 40)}. Failed: cam0: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 0 then 0, edge 8.91 then 11.83); cam0: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 0) edge 8.91; fixed 0: 11.94, 341: 5.81, 682: 1.42, 1023: 1.46).


### Automated run 2026-12-20 (run.py, 122 s): **FAIL**

17/19 checks pass; picks {0: (192, 10, 11), 1: (528, 14, 41)}. Failed: cam0: a second sweep gives the same sharpness (edge within 10 %, the pick within 128) (code 192 then 320, edge 6.87 then 5.26); cam0: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %) (autofocus (code 192) edge 6.87; fixed 0: 11.89, 341: 6.02, 682: 1.43, 1023: 1.47).


### Automated run 2026-12-20 (run.py, 133 s): pass

15/15 checks pass; picks {0: (352, 2, 3), 1: (448, 8, 17)}.


### Automated run 2026-12-20 (run.py, 142 s): **FAIL**

13/16 checks pass; picks {0: (0, 1, 2), 1: (448, 9, 19)}. Failed: both focus motors answer (vcm: focus motors on cameras 0 1) (); every lens position scored for both cameras (22: the range in steps of 64, then 6 fine ones) ({0: 19, 1: 22}); cam0: the board's pick is the logged scores' pick (within one fine step, tiles within 2) (board (0, 1, 2), host (384, 1, 2)).


### Automated run 2026-12-20 (run.py, 156 s): pass

16/16 checks pass; picks {0: (48, 2, 3), 1: (448, 10, 19)}.


## Obstacles

- **The "one code, two edges" failure did not come back on a still bench** (2026-12-20 16:44 UTC): both repeat checks
  pass (cam0 edge 7.09 then 7.01, cam1 9.43 then 9.45), so the earlier failure was the view changing while the bench
  was worked at. Superseded figures from the runs before: cam1 picks 480-528 with edge about 14, cam0 edge about 12
  at rest (11.88 in the sweep's shot, 5.87 in the fixed shot of the failed run), a check with the sweep 16.4 s the
  first and 9.3 s the second; a first stacking trial at 512 / 448 / 464 without alignment gave no gain (edge 7.2
  against 7.8-8.2), replaced by test163's aligned merge.
- **One position is not the best picture of a view with two distances** (2026-12-20, the same run): cam1's pick 512
  (the wires) has edge 9.43, the fixed 341 has 11.66 -> not a fault of the pick's rule; the view needs 2-3 positions
  (test163). The check stays failing until the user decides its scope.

- **A "focus fault" on camera 0 that was the measure's own** (2026-12-20): the autofocus picture read edge 6.9
  against 12.0 for the lens held at the same code; blamed first on lens hysteresis, then on heat -> the two shots'
  lamp masks differed by one block (0x300 against 0x200) and `pictures.py measure()` leaves lamp blocks out, so
  `edge` covered different areas (one picture reads 12.03 / 6.85 / 8.84 under masks 0x200 / 0x300 / 0); heat ruled
  out (sharp right after 30 s at code 1023) -> run.py compares a camera's pictures under one common mask
  (`skip[c]`); the comments in vcm.c and job.c that cited the false evidence corrected.
- **The pick wandered where the view is sharp over a range** (2026-12-20): cam0's scores are flat from code 0 to
  320, three sweeps picked 128 / 192 / 320 -> af.c: of positions as good (same tiles, sum within 2 %, `AF_SAME`)
  the lowest code; cam0 picks 0 in every sweep since. Host case added (the same sharpness from 0 to 320).
- **Lens positions reached from either side** (2026-12-20): vcm_set() now always arrives from below (0, 60 ms,
  the code) and the frames after such a move wait longer (`AF_REST`, `AF_REST_MS`); usual practice, the hysteresis
  itself not measured on these modules (open).
- **The protective film was still on both lenses** in the first three runs (user, 2026-12-20): cam1's edge about
  8.3 with it, about 14 without; the film-on figures are kept in the runs above, not in the README.
- **Open: one lens code, two edges** (2026-12-20, last run, the film off, the common mask): cam0 at `af=0` read
  11.88 in the sweep's shot and 5.87 in the fixed shot. The bench was being worked at during the run, so the view
  most likely changed (user: "yes, it is likely view changed"); to run again on a still bench before any other
  cause is looked for. The rerun at 17:33 UTC failed only the two repeat checks, again with a moving scene: between
  the two sweeps (23 s apart) the tiles with detail fell from 31 to 10 (cam0) and 56 to 37 (cam1) and the gain from
  3.76 to 3.4 (cam1), so the light changed (somebody at the bench, the printer running beside it). The autofocus
  pictures beat every fixed position (cam0 10.67 against 6.91 at best, cam1 11.41 against 11.07).

- **The second run failed three checks that were the test's own mistakes** (2026-12-20): (1) `vcm: focus motors on
  cameras 0 1` is printed when the cameras open, once per K230 start; on USB the K230 stays on, so only the first run
  after a flash saw it -> the motors are checked by the shot lines' `af=` (set only when the motor acknowledged);
  (2) cam0's best was position 0, so 3 of its 6 fine positions clip onto 0: 19 distinct positions, not 22 -> 3 to 6
  fine ones accepted; (3) with 2 tiles of detail the board (full values) and the host (one logged decimal) broke a tie
  differently -> the board-against-host pick is compared only for a camera with 8 or more tiles of detail.

- **"The second sweep picks the same position, within 16 codes" was true by luck** (2026-12-20): four sweeps of the
  same view picked 448, 432, 512, 512 -> the curve is flat round its peak (several positions within 90 % of every
  tile's best), which one the scores' grain favours changes -> the check compares the two pictures' sharpness (edge
  within 10 %) and allows the pick two coarse steps.

- **The first "autofocus" sweep on the board ran an image without the autofocus** (2026-12-20). The sweep's console
  had the 16 coarse positions but no fine pass and no `job: af cam<N> focus` line -> the app binary in the SDK output
  was from 09:36 UTC, older than af.c: `install.sh` had not been run after af.c was written, so the SDK tree had no
  af.c and the image build reused the old app -> install.sh, build, flash. Before judging a new function on the
  board, check its log line is in the binary (`strings .../applications/leakcam/leakcam | grep "<its words>"`).
- **Tile scores logged as whole numbers hid the curve** (2026-12-20): in the bench's dim view the scores are 0-11,
  most tiles 0 or 1 at every position -> job.c logs one decimal (`%.1f`), focus_sweep.py reads floats.
- **`af=` cannot be taken back by a token** (2026-12-20): the sim file's last `af=` counts and every value is a lens
  position -> the test removes the sim file (`rm /sdcard/leakcam/sim`) before and after; sim_tokens() makes it again.
