# ml: the board's change net and its dataset

**Design, decisions, results and status of the ML side in one place: [ML.txt](ML.txt).**

What the LEAKCAM board's own net is taught with and how (firmware/NN.txt: the net; DESIGN.md 5.3.24: why it is here).
The conventions are the ML project's (leakcam-ml, ~/leakcam): naming, dataset layout, coding, cleanup, image
generation. In short:

- **Stages link forward, never copy:** `step0-photographer-train/` (the photographer net, first: it sets how the
  board takes its pictures) and `step1-change-real/` (the board's own pictures, the only originals) ->
  `step2-change-synthetic/` (what is made on them) -> `step3-change-label/` (a person's review: the approved set, as
  links) -> `step4-change-long-train/` (the long-gap change net), `step5-change-short-train/` (the short-gap change
  net) -> `step6-change-series-train/` (the series net over both) -> (retired 2026-11-17: `step7-change-kmodel/`, the board's kmodels; the nets run on the server, DESIGN.md 5.3.30).
  Each stage's `output/` holds only what that stage makes; shared code is in `lib/` (a `lib -> ../lib` link in each
  stage).
- **The name is the label, no CSV:** `<generator>-<cohort with its kind>-<NNN>[-sev<SSS>][-area<AAA>].jpg`;
  `<the same name>-base.jpg` is a link to the picture it was made from, `<the same name>-mask.jpg` its mask. A
  sample that has a mask always ships it. No `-sev`: dry by construction.
- **Scripts by role:** `data_*` makes, checks or reviews pictures, `model_*` trains or judges the net.
- **Decisions by measurement** (user 2026-11-14: "always be data driven, test multiple encoding variants, judge by
  results of net"): an idea about the input's encoding, the net or the loss is one more variant trained on the same
  data, epochs and seed and judged by the same report; the table of the variants is kept in the stage's README.
- **The pictures are in git (LFS)**, unlike the ML project's `output/`.

| Stage | Holds | Scripts |
|---|---|---|
| `step0-photographer-train/` | the photographer net (DESIGN.md 5.3.21): probe frame -> per-block white-balance and exposure profile, facing, LED power; the made scenes relit per block (`lib/photo_light.py`) | `model_train_photographer.py` |
| `step1-change-real/` | the real pictures only: `board-<date>/` the board's native pictures (2592x1936), the sharpest and most contrasty of each place and setting kept (ML.txt 5); never one with a person in it used as a base | `data_capture_session.py` (a capture session under the device) |
| `step2-change-synthetic/` | made pictures only: `output/scenes/` the permutation grid's evenly lit scenes (ML.txt 3c), Nano Banana 2.1 in the user's own cloud project | `data_generate_scenes.py` (pilot / batch submit / fetch); `data_generate_board.py`, `data_review_board.py` (the old leaks on board pictures: no input since 2026-11-20) |
| `step3-change-label/` | the approved set (links), after a person's look at the sheets | to come |
| `lib/` | the shared code: the net, its encodings, made light and degradations (`change_net.py`); tiles, sources, the training loop and the test report (`tiles.py`) | - |
| `step4-change-long-train/` | the long-gap change net (a check slot against the one before: other light), `output/failures/` (the only pairs kept of the old sets, 2026-11-20) | `model_train_long.py`, `data_make_test.py`, `model_channel_stats.py` |
| `step5-change-short-train/` (planned) | the short-gap change net (the follow-ups 15 s - 5 min apart: the same light), `output/change-short-pgl-rgb.keras` | `model_train_short.py` |
| `step6-change-series-train/` | the series net over seven change maps (DESIGN.md 5.3.26); `input-long`, `input-short` link the two nets | `model_train_series.py` |
| `step7-change-kmodel/` | RETIRED 2026-11-17 (DESIGN.md 5.3.30: the nets run on the server): the int8 kmodels and the check that every layer runs on the KPU; `input-*` link the three nets | `model_export_kmodel.py`, `model_kpu_check.py` (`infra_x86.sh`), `model_backbones.py` |

The floor pairs (wet, dry, camera failures, the held-out real poured-water sequence) stay in the ML project and are
read in place through `LEAKCAM_ML` (default `~/leakcam`): the two projects share conventions, not files.

## Cohorts of step1 (2026-11-14)

| The name starts with | What | Siblings |
|---|---|---|
| `nano-banana-ceiling-<kind>-` | a leak on a ceiling or wall: drops-and-drip-trails, dried-ring-stain, thin-wet-film, fresh-patch-with-rim, blister-with-droplets, large-spreading-stain; `-sev` by the kind, `-area` the mask's share in permille | `-base.jpg`, `-mask.jpg` |
| `nano-banana-ceiling-light-<kind>-` | the same scene under another light, no leak: evening-lamp, person-shadow, bright-sun | `-base.jpg` |
| `nano-banana-ceiling-room-<kind>-` | another room's ceiling as this camera would take it (12 kinds of room; a real board picture as the reference for the camera's look) | none: a made original |

Only the leak is the model's: the picture is the base with the model's pixels put in through the mask (every pixel
outside it is the camera's), and the mask is the measured difference of the two pictures. Gates: the scene outside
the mask did not move (1 - NCC of the blurred luma <= 0.06), the mask 0.15-30 % of the frame; a light picture keeps
the scene's edges (NCC of the gradient magnitudes >= 0.55); a new room is not the reference's own scene.

## Obstacles

- 2026-11-16, the folders split into lib/ and one stage per net: the ML project's `model_dataset` (read in place for
  the floor pairs) imports ITS `lib` package, the same name as ours; `lib/change_net.ml_pairs()` imports it with
  its own `lib` and puts ours back. Paths in lib/ go through `realpath` (the stages reach it through a link).
- 2026-11-14: first made in the ML project's tree (step2-leak-synthetic, step6-change-net) and moved here the same
  day (user: "we should place change-net dataset in this project git").
- 2026-11-14: names changed twice within the hour (`nano-banana-ceiling-003`, then `ceiling-<kind>-`, then the
  project's generator-first form with the kind): two batches stopped and their pictures removed.
- 2026-11-14: stopping a batch with `pgrep -f <its log's name>` matched the shell that ran the command and ended it
  (memory never-kill-by-pattern): by PID only.
- 2026-11-14: 4 s between requests ran into 429; 12 s, and 65 s after a 429.
- 2026-11-14, the mask: weak blobs away from the leak (the model shifts a lamp's glow) and a ring stain whose middle
  was left out: only areas holding a strong difference are kept, an open ring gets its hull, holes are filled.
- 2026-11-14, the prompt: a "thin wet film" came out lighter than the paint and over a decoration: the prompts say
  darker, never lighter, and only on a plain painted area.

## Small leaks first (user, 2026-11-14)

"Concentrate trainings on small leak detections ... big leaks means our device is useless already." DESIGN.md
5.3.25. In this folder that means:

- the generator makes the small kinds (`SMALL`) first and they are most of the wet pictures;
- every training report is read from its small-area lines first; the variants' table leads with them;
- a new cohort or variant is proposed by what it does for marks of a few centimetres.

Obstacles (2026-11-14): the first "single hanging drop" came out 7 % of the picture's width (the model paints a
close-up): the prompt now names the size in the picture ("no wider than about 2 % of the picture's width") and the
mask's upper limit for small kinds rejects the rest; a small kind's mask keeps only the area with the strongest
difference, since the lower size floors alone would let a lamp's shifted glow in; a mark under 0.05 % of the frame
has `-area000` in its name (permille), its mask holds the exact size.

## Real small leaks under the device: the session (planned, needs a hand)

`ml/step1-change-real/data_capture_session.py` (its head has the steps and the names). One round is about ten minutes: a
dry baseline, light-only changes (a lamp, a shadow), then one drop, a cluster, a 5 cm damp spot, a 15 cm trail, a
10 cm patch, and the same while it dries; every step is shot with the LEDs and in the room's light, both cameras,
at 2592x1936. A round per light of the room (daylight, evening lamp, dark): `--round a --light daylight`.
The pictures land in `ml/step1-change-real/board-<date>-small-leaks/` with `-base.jpg` links to the round's dry picture; the
masks are measured and reviewed afterwards in `ml/step3-change-label/`. This set is HELD OUT: it judges the nets,
it is not trained on, until there are several sessions.

Checked on the bench 2026-11-14 (`--check`: one shot, 4 s, two pictures of 2592x1936). Obstacle: a photo is two
pictures (one of each camera), not four as a leak's set: the first check asked for `-p3` and got 404.

## Cleaned 2026-11-14 (skill ml-cleanup 9)

With the decisions on small leaks, the whole wet area and 1280x960: the models and logs of every 320x240 variant
(their numbers are in ML.txt 4), the compile check's `.tflite` / `.kmodel` files (the counts in ML.txt 4.3),
`large-spreading-stain` (its picture and the kind itself) and two small-kind pictures over the later 0.4 % size
limit. The last 320x240 net (`output/change.keras`) went the same day, when the first tile-trained net replaced it.
