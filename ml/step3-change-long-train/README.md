# step3-change-long-train: the long-gap change net

The net for a check slot against the one before (DESIGN.md 5.3.28, 5.3.29): `model_train_long.py` (shared code in
`../lib/`), the fixed test set `data_make_test.py` -> `output/test-2560`, the kept net
`output/change-long-pgl-rgb.keras`. Results and decisions: ../ML.txt. Below: the history of the first version (made
in the ML project as step6-change-net, 2026-11-12; its `model_train_change.py` is now `../lib/change_net.py`).


`model_train_change.py`: the KPU change net of the LEAKCAM board (LEAKCAM repo `firmware/NN.txt` 2.3, DESIGN.md
5.3.12 and 5.3.17), started on this project's pairs before real board frames exist (user 2026-11-12: "start
something already ... will change later to something real with needed resolution"). Two outputs from the history
frame and the frame now (luma 320x240):

- `change`: a 15x20 map, the scene changed in that cell (not only the light);
- `unreliable`: the picture now is not good enough to tell (defocus, fog, smudge, a covered lens, a failed camera).

`input-pairs -> ../step5-leak-train` (its `build_pairs()`: the pairing rules, one copy); `output/change.keras`;
`review-sheets/change-pairs.jpg` (`--sheet`): the made pairs, checked before training.

## Result, 2026-11-12 (12 epochs, 26 s each on this CPU; validation 592 pairs, every one also degraded each way)

| | n | change map max | unreliable > 0.5 |
|---|---|---|---|
| wet | 274 | 62 % above the threshold 0.999 | 0.0 % |
| dry (generated re-renders, real transitions) | 38 | median 0.985, 0 % above | 0.0 % |
| light only (gain, gamma, noise) | 80 | median 0.54, 0 % above | 0.0 % |
| defocus / fog / smudge / covered | 592 each | - | 100 % each |
| camera failure (step4 real-fail-*) | 20 | - | 100 % |

- `unreliable` separates cleanly here; its degradations are made by the same code as the training ones: real
  defocused, fogged and covered LEAKCAM frames are the test that counts.
- The change map is weak: dry pairs still reach 0.985 (generated dry re-renders differ from their base in many
  pixels), so the no-false-alarm threshold sits at 0.999. First run with changed cells weighted 8: every map near 1,
  35 % of wet above; weight 1 (now): 62 %.
- The wipe cohort is out (a real change with no mask to say where).

## Result, 2026-11-14 (third training: 18 epochs; the light changes with shadows, the small wet areas)

User 2026-11-14: "find a way ... so it will ignore lighting differences but will not ignore texture differences on
surfaces, like wet surface water on surface, dissolved water difference", "first we need to make perfect NN on k230".

What changed in the training: `light()` also makes smooth gradients, soft and hard-edged shadows (ellipses, polygons)
and lamp spots (all multiply the picture: the texture under them stays); a light-only pair's cells weigh 3; generated
dry re-renders no longer teach the map (no truth: they differ from their base in many pixels); 45 % of the wet pairs
are cut down to a small wet disc of real water in the dry base (`small_wet`). The report adds the held-out real
poured-water sequence (step3 input-real, 100 frames, never trained on), also as small areas.

| | first net (11-12) | second (shadows only) | third |
|---|---|---|---|
| light-only pairs: the map's hottest cell, median | 0.54 (gain / gamma only) | 0.77 | 0.35 |
| ... cells above 0.5, median / 99 % / largest | - | 7 / - / 39 | 0 / 7 / 15 (2368 pairs) |
| threshold with no light-only or dry pair above it | 0.999 | 0.999 | 0.989 |
| held-out real water above it, by severity 0-0.05 / -0.15 / -0.3 / -0.5 / -1 | not measured | 0 / 0 / 44 / 26 / 0 % | 100 / 100 / 100 / 100 / 100 % |
| ... under another light (shadows) | - | 0 / 0 / 0 / 23 / 33 % | 33 / 59 / 100 / 98 / 93 % |
| the hottest cell lies in the wet area | - | 74 % | 88 % |

Small areas of the held-out water (a disc, 320x240 frame), third net, hottest cell above 0.989:

| radius | share of the frame | found, as it is / another light | hottest cell in the wet area |
|---|---|---|---|
| 8 px | 0.3 % | 0 / 0 % | 78 % |
| 12 px | 0.6 % | 2 / 1 % | 89 % |
| 20 px | 1.6 % | 5 / 0 % | 100 % |
| 35 px | 5.0 % | 19 / 16 % | 98 % |
| 60 px | 14.7 % | 43 / 26 % | 97 % |

- A light change with shadows is told from water on the whole puddle; **a small wet area is found in the right
  place but not surely enough**: the threshold is set by the rarest light-only pairs (99 % of them stay below 0.943).
- Not good enough for the board yet. Limits: one floor, one camera (not a LEAKCAM), the "light" is made, not real.
- A fourth training (the small areas' wet cells weighted 5, 60 % of the wet pairs small, 24 epochs) was worse:
  light-only pairs' hottest cell 0.76 (median) for 0.35, 4 cells above 0.5 for 0, threshold 0.997; the held-out
  water under another light 11-80 % for 33-100 %. Weighting the wet cells up makes shadows read as water at this
  resolution. `output/change.keras` is the third net. What is left to try is more and truer data (the ceiling cohort
  on real board pictures, step2 `data_generate_board.py`) and the native resolution in tiles, not the loss weights.
- `train-v2.log`, `train-v3.log`, `train-v4.log`: the runs.

## Next

- Real board frames at the board's resolution (NN.txt 2.1): pairs from the LEAKCAM job's histories, real wet
  tests, and real defocus / fog / cover frames from test146.
- The kmodel (int8, nncase 2.11) and the KPU time; the board's code for both outputs (NN.txt 2.6).

## Variants: the input's encoding (2026-11-14, 12 epochs each, same data, seed and report)

Read from the small areas first (DESIGN.md 5.3.25). "Strict" = above a threshold that none of the 2539 dry and
light-only pairs reaches; "99 %" = above the level 99 % of them stay under. Small areas: the held-out real water cut
to a disc (5 % of the frame = radius 35 px, 15 % = radius 60 px); the hottest cell of the map decides.

| Encoding (`--encoding`) | 1.6 % strict / 99 % | 5 % strict / 99 % | 15 % strict / 99 % | whole area strict / 99 % | strict threshold |
|---|---|---|---|---|---|
| luma (grey, the first nets) | 0 / 4 % | 0 / 21 % | 6 / 53 % | 31 / 100 % | 0.996 |
| clahe (grey, CLAHE) | 0 / 21 % | 2 / 42 % | 1 / 67 % | 8 / 100 % | 0.994 |
| rgb (colour) | 0 / 6 % | 0 / 24 % | 7 / 50 % | 48 / 100 % | 0.998 |
| rgb-clahe | 0 / 13 % | 0 / 37 % | 0 / 60 % | 0 / 100 % | 0.998 |
| **diff** (one pass on reference, current, their difference) | **11 / 40 %** | **19 / 57 %** | **38 / 82 %** | **69 / 100 %** | 0.999 |

- **diff wins on every small-area line** and is the only one that finds any small area at the strict threshold. It
  is also one backbone pass instead of two, with a head of 1x1 convolutions only. Its weak side: defocus and smudge
  over the whole set flagged unreliable in 88 % and 89.5 % (the others 100 %).
- CLAHE helps small areas at the 99 % level and hurts at the strict one; colour alone changes little.
- All are still far from the goal: a 1.6 % area is found in 11 % at best at the strict threshold.
- Logs: `train-enc-<encoding>.log` (not in git: `*.log`); the models `output/change-<encoding>.keras`.

Next variants, one change each (the switches are in `model_train_change.py`): `--geom` (each training pair turned,
mirrored and scaled anew: where a leak comes from must not matter), `--scale 2` (the frame twice as fine, 480x640:
four tiles of the first size; the floor pictures are 640x480, so finer than that needs the 2592x1936 ceiling
pictures), then both on `diff`.

### Each training pair turned, mirrored and scaled anew (`--geom`, 2026-11-14, on luma, 12 epochs)

| Variant | 1.6 % strict / 99 % | 5 % strict / 99 % | 15 % strict / 99 % | whole area strict / 99 % | strict threshold |
|---|---|---|---|---|---|
| luma | 0 / 4 % | 0 / 21 % | 6 / 53 % | 31 / 100 % | 0.996 |
| luma + geom | 0 / 8 % | 0 / 28 % | 0 / 58 % | 0 / 100 % | 0.997 |

**Decided by the user the same day: "use augmentation, it is already clear we need it".** Training always turns
the pairs now (no switch); every table BELOW this line is with it, the encodings' table above is without.

The measurement: mixed. A little better on small areas at the 99 % level, worse at the strict threshold, and the 99 % level itself
dropped (0.986 -> 0.956: the dry and light-only pairs sit lower). Not decided: the task is harder with it and the
run is the same 12 epochs; it is tried again on the winning encoding, with more epochs as its own variant.

## Which nets run on the K230's accelerator alone

`model_backbones.py` (the candidates as the board would get them) and `infra_x86.sh model_kpu_check.py` (each
compiled to an int8 kmodel, the compiler's IR counted). A net with compute left on the CPU is out before it is
trained (user, 2026-11-14). The table: `kpu/*.ops.txt`, summed in `kpu-check.log`; copied here when the run ends.
