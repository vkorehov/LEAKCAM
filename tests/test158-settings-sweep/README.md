# test158: the settings sweep: the best capture settings for one lighting situation (whole product flow, product firmware)

Status: **changed 2026-11-20, not run since: the board names the profile, references stored per profile, contrast asserted** (dim reference from 2026-11-19).

DESIGN.md 5.3.21 "The KPU is the photographer", step 2 (user 2026-11-19: "KPU decision is to adjust picture taking
settings", "if we can take picture better with lights into camera we should do best job on KPU side", "always have a
sweep of settings in each sittuation and collect best results matching in sharpness and noise level to our
references. and if no reference make some long found reference the best so far, show to me please so i can
approve"). User 2026-11-20: "you should judge yourself from first picture", "store reference best swiped pictures for
each profile please", "add assertions to test so constrasts are good for each profile, so test fails if contrast is
not met", "no daylight!! adjust tests": nothing about the scene is given by hand. The board's first picture at the
automatic setting names the profile (its shot line's `profile=`: dark, dim, daylight, warm, cold), `-lamp` added when
its `lamp=` mask shows a lamp facing a camera; the best setting is that profile's label for the KPU net and its
pictures the profile's reference.

## Setup

Product BL616 pair + product K230 image with the sim tokens `target=` and `ledpct=` (job.c, 2026-11-19), full
firmware, USB power, the server on the PC (its answers mocked: the pictures are kept in `media\check`). The bench set
to a situation by hand (lamps, curtains) or as it is; nothing is named by hand. The board does not move during a sweep.

## Needs (build features and dependencies)

K230: job.c (`sim_curve`: `lit=`, `target=`, `ledpct=`, `tmax=`, `stack=`; grab_lit), vicap_cap.c (`lamp_mask`, `frame_mean`,
`cap_target`, `cap_stack_all`), stack.c, cap.h, lightmap.c, wb.c. Runner: pictures.py (`measure(path, skip)`, `room_mask`, `halo`), phone.py
`check_answer`, `media_cleanup`.

## Steps

`tests/test158-settings-sweep/run.py` (`--quick`: only target 105):
0. One picture at the automatic setting: its shot lines' `profile=` (and `lamp=`) name the profile.
1. For each setting of the grid (22): the tokens in the K230's /sdcard/leakcam/sim, one `leak check` (the server's
   answer mocked), both pictures and their shot lines fetched.
   - room light: target 85 / 105 / 125 x the longest time 66 / 264 ms;
   - our LEDs: power 30 / 60 / 100 % x target 85 / 105 / 125 at 66 ms, and 100 % at 264 ms;
   - several short frames averaged (`stack=`, tests/test159): room light 4 and 8 frames at 66 ms, 4 at 264 ms; the
     LEDs 4 frames at 66 ms (target 105).
2. Each picture measured on the room's blocks (the shot line's `lamp=` blocks left out): edge, noise, R/G, B/G,
   brightness, and the clipped share of the whole picture (halo).
3. Scored against the situation's reference (`reference/<profile>[-lamp]-cam<N>.jpg` here; the dark room's in test154),
   without one against the sweep's sharpest: short of its edge (x3), over its noise, off grey (beyond 0.05), out of
   90-120, the clipped area. Lowest wins.
4. Contrast per profile: each camera's best picture at least 90 % of its profile reference's contrast and never
   under 35 (pictures.py contrast: the 98th minus the 2nd percentile; the references measured 44.7-60.7).
5. The winner's pictures and shot lines stored as `reference/<profile>[-lamp]-cam<N>.jpg` / `.shot` when the profile
   has none, or when both cameras' are sharper at no more noise (+0.02): references only get better. The defaults
   written back (`lit=auto target=105 tmax=66 ledpct=100`); the fetched pictures deleted; the harness clears the
   server's media folder.

## Pass

Both pictures for every setting. With a reference: the best setting's pictures at least 85 % of the reference's edge
and at most its noise + 0.05, each camera; the contrast of step 4 met, each camera (FAIL otherwise); the board named
a profile.

## Result

dim (window side, 2026-11-19 13:40 UTC, nobody in view; the window's light low by then: room level 36): best
`lit=led target=105 tmax=264 ledpct=100` (264 ms x gain 1.0): cam0 edge 7.1, noise 0.03, R/G 0.95; cam1 edge 8.2,
noise 0.03, R/G 1.00. Next `target=125` (edge 8.1 / 10.5, noise 0.05 / 0.06). Proposed in
`reference/dim-cam*.jpg` (its shot line: profile=dim; accepted 2026-11-20, the user: judge it yourself). Earlier the same day in brighter window light
(12:10 UTC) the room's own light won (`lit=room target=125 tmax=264`): the best setting follows the daylight. The
four stack settings are left out (the board does not average frames yet, test159).

Open: the score's weights are provisional (sharpness first, as the user asked); bracketing (two exposures) is not in
the grid yet (needs the firmware to take and merge two).

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 178 s automated (run.py, 2026-11-19), no setup | - | |
| Best setting per scene | window-side: lit=led target=105 tmax=264 ledpct=100; cam0 edge 7.08 noise 0.03 rg/bg 0.95/1.02 mean 107 halo 0.0 %; cam1 edge 8.24 noise 0.03 rg/bg 1.00/1.01 mean 107 halo 0.0 % | - | the label per situation |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB; the LED power is a swept setting | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: the LED time per setting is in its shot line | - | |
| Per day | n/a: a bench sweep | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test153 repeats the same check | no leak | |
| Image (sizes) | the K230 image with target= / ledpct= (2026-11-19) | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | the sim tokens target=, ledpct= (test only, a few lines) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

n/a: on USB; the LED power and time per setting are in each shot line.
