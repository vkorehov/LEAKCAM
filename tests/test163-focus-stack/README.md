# test163: surfaces sharp through clutter: 2-3 lens positions merged (whole product flow, product firmware)

Status: **pass** (2026-12-20): the rule (15 of 15 made-up sweeps, each also through the board's own af.c), the merge on a recorded view, and on the board: the firmware chooses the positions, shoots them in one check and sends the merged picture (cam1: 3 positions, 83 blocks from the near shots); one view only.

DESIGN.md 5.3.31. User 2026-12-20: "our priority is surfaces", "we need ceiling as well, so we dont need to focus
only on one thing, we need range of focuses. 2..3", "it is realistic scenario when cover will look thru some wires,
some pipes, etc and still need to focus on surfaces", "design tests around this and start implementing". One lens
position cannot show the room's surfaces and things close to the lens sharp together, and the single-position
autofocus (test162) went to the wires. So a check takes the lens at rest (the room) and up to two nearer positions
chosen from the sweep, and the pictures are merged into one, on the board (user 2026-12-20: "Board (K230)").

## Setup

Host part: none (a recorded view from leakcam-ml `step1-change-real/board-<date>-focus`, one picture per lens
position and the sweep's scores). Board part: the product BL616 pair + product K230 image on USB power, two OV5647
modules with a focus motor, the board still, a view with things close to the lens and the room behind them.

## Needs (build features and dependencies)

Runner: focus_sweep.py (`stack`, `align`, `merge`, `parse`, `blocks`), pictures.py (`sim_tokens`), numpy, OpenCV
(`findTransformECC`), Pillow, gcc (stack_cases.py builds af.c for the host). Board: af.c (`af_stack`: the positions),
afmerge.c (the fit and the merge), vicap_cap.c (`cap_focus_begin` / `add` / `end`), job.c (the token `afmerge=<n>`
with `afstep=`, the shot line's `afs=`), vcm.c.

## Steps

1. `stack_cases.py`: `focus_sweep.stack()` on 15 made-up sweeps (each without weights also through the board's `af_stack`, built for the host): one far plane, a lens that stays at rest below code 256, a plain wall, wires before a plain
   wall, far and near detail, three and four distances, the limit of shots, a near group too small for a shot, a tie,
   one near tile alone, tiles outside the lens circle, the net's weights (clutter weighing nothing; a few heavy tiles).
2. `stack_cases.py <focus folder> <camera>`: the positions for the recorded view, its pictures aligned and merged;
   per 64-pixel block the sharpness (gradient) of the merged picture against the sharpest single shot.
3. `run.py` on the board: one check with `afstep=64` (the sweep's scores on the console), the positions per camera
   from `focus_sweep.stack()`, one check per position with `af=<code>` (both lenses held), the pictures of each camera
   with two or more positions merged and judged as in step 2. Merged pictures in `last/`.
4. `run.py`, the board's own merge: one check with `afstep=64 afmerge=3`: the firmware sweeps, chooses each camera's
   positions (`job: af cam<N> stack ...`), shoots them and merges (`job: af cam<N> merge <j>: ...`), and sends the
   merged picture. Compared: its positions with `focus_sweep.stack()` on the scores it logged; each merge step's size
   fit with the lens's law; the picture, per 64-pixel block, with this run's rest shot. `last/cam<N>-board-merged.jpg`.
5. Scenes to run the board part in: through wires at a few centimetres to a ceiling (the bench view of 2026-12-20),
   through a pipe or a grille to a floor, a plain floor alone (one shot), the dark room with the LEDs, a lamp into
   the camera.

## Pass

Step 1: every case. Step 2: the merged picture has more sharp blocks (at least 90 % of the best shot) than any
single shot; the blocks the lens at rest shows best (the far surfaces) keep a median of at least 90 % of that shot's
sharpness; the median block keeps at least 90 % of its best shot's; the shared area is at least 85 % of the frame
each way. Step 3: every camera's first position is the lens at rest, 1 to 3 positions each, every position held by both
lenses, the step 2 checks on the board's own pictures, at least one camera needing more than one position. Step 4:
both pictures come; the board's positions are the host rule's on its own sweep; every merge step fits and none
fails; each size fit within 1.5 % of 1 + 0.00025 x (code - 230); per camera with two or more positions the picture
is sharper than the rest shot in at least half as many blocks as were taken and less sharp in at most 5 % of the
blocks with detail; at least one camera merged.

## Result

2026-12-20 (the bench view: cam0 sees the ceiling alone, cam1 looks past a clip, wires and the board's edge at a few
centimetres to the ceiling, a lamp in view):
- The rule: 15 of 15 cases, the board's `af_stack` choosing the same in each. The lens at rest is always the first
  position: the room's surfaces are far and often too plain for any tile to score. No position is taken among the
  codes at which the lens has not left its rest, and none for one tile alone.
- The recorded view, cam1: positions 0, 448, 512. Of 165 blocks where focus matters the single shots have
  21 / 68 / 89 sharp, the merged picture 120; it keeps a median 0.98 of the best shot's sharpness, 0.99 on the 21 far
  blocks. Shared area 2414 x 1798 of 2592 x 1936.
- On the board, positions by the runner (one check per position, merged on the host): cam0 one position (0), no
  merge. cam1 positions 0, 448, 464: sharp blocks single 78 / 51 / 71, merged 125 of 155; the far blocks keep 1.00.
- On the board, its own merge (one check, 13.2 s with the sweep): cam0 position 0 alone. cam1 positions 0, 416, 464,
  the same as the host rule gives on the logged sweep; size fits 1.0480 and 1.0602 (the law: 1.0465, 1.0585); 47 and
  36 blocks taken, 1.69 and 1.64 s a step (the lens move and its settling frames included); against the rest shot
  65 blocks sharper, 8 less sharp, of 275 with detail. The picture keeps the whole frame (2592 x 1936, the rest
  shot's geometry); the shot line says `afs=0/416:47/464:36`.

Open:
- The sweep and the merge run only by the test tokens; a normal check does neither yet (DESIGN.md 5.3.31).
- 8 blocks are less sharp than in the rest shot: blocks holding both a near edge and far detail go to the near shot
  whole (the choice is per 64-pixel block).
- cam1's positions differ between sweeps of one view (416 / 432 / 448 / 464 this day): the second and third groups
  of tiles are close in size and the near things span a range of distances.
- The positions are chosen with every tile weighing the same. The photographer net's focus head does not replace
  the sweep: three variants, each wrong on all 6 recorded real views (leakcam-ml step0-photographer-train/README.md).
- The LEDs stay on through the merge steps (3.3 s more for two steps): the energy is not measured.
- "At rest = the room sharp" holds for these two modules (cam0: flat from code 0 to 320); not checked per module.
- One view only; the other scenes of step 5 are not run.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: not measured in this run (the K230 stays on, USB power) | target (test022) | |
| This part's boot share | n/a: not measured (USB power, no meter) | - | |
| Test run time | 227 s (run.py, 2026-12-20); 25 s stack_cases.py with the recorded view | - | |
| Focus stack | the board's merge, cam1: positions 0 / 416 / 464, 83 blocks taken, 65 sharper and 8 less sharp than the rest shot of 275 | sharper where taken, at most 5 % less sharp | host merge of single shots: 78 / 51 / 71 single, 125 merged of 155 |
| Speed / rate against the top | the check with sweep and merge 13.2 s; a merge step 1.65 s (5.3 s before the fit's search was narrowed) | a leak check without the stack (test153) | sweep 15.3 s in the runner's own sweep check |
| Current idle / during (min / avg / peak) | n/a: not measured (USB power, no meter) | floor (test031) | |
| Voltage under load (min) | n/a: not measured (USB power, no meter) | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: not measured (USB power, no meter) | - | |
| Per day | n/a: not measured (USB power, no meter) | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not measured (USB power, no meter) | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: not measured (USB power, no meter) | no leak | |
| Image (sizes) | kdimg 46092288 B (unchanged size), leakcam 1071096 B | minimal image (rule) | |
| Compile flags | the product's (-O3 -flto -march=rv64imafdcv) | smallest code (rule) | |
| Features over the minimal image | afmerge.c, af_stack, cap_focus_*; 7.6 MB of heap per camera while it merges | - | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: not measured (USB power, no meter).

## Battery energy

n/a: not measured (USB power, no meter).
