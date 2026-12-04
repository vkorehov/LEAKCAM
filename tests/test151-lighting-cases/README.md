# test151: the cameras in different lighting (exposure, white balance presets, LEDs, the leak judge)

Status: **planned (5.3.30), not run** (2026-11-17): 12 cases with a hand at the bench, rewritten for DESIGN.md 5.3.30
(the verdicts come from the server, the board only takes and sends); planned 2026-11-14 (user: "add different test
cases for different lighting please, I will help later, plan for now"). The board-side plan is in HISTORY.md. The cases without a hand are already in test150 (the lighting forced by the test
tokens `lit=led` / `lit=room`, the exposure kicked in mid-stream).

DESIGN.md 5.3.21 (exposure held at 95-115 of 255, white balance from two kept presets), 5.3.22 and 5.3.30 (every
check's pictures go to the server: usable (`dark`, focus), the long-gap net against the slot's "before" (`light`
renews it), a candidate gets follow-ups, then the water judge; a change of the light must not be a leak). This test changes the real light, which needs
a hand at the bench: each case is one hand step (`phone.hand()`: the runner prints what to do and goes on when
`echo <word> > ~/.leakcam_hand` is written).

## Setup

Product BL616 pair + product K230 image, the full firmware with a network stored, on USB power, the board lying
still with both cameras' views free, the server on the PC with the leak judge. A room that can be made dark
(curtains, door), a ceiling lamp, a warm desk lamp, a torch (the phone's). No phone needed by the runner.

## Steps

Each case: the hand step, then two leak checks and two photos 10 s apart, and for the stream cases a 15 s video or a
live session during which the light is changed. Read per camera from the K230 console and the pictures: brightness
(the kept frame's mean), exposure, LEDs on or off and for how long, the white balance preset used, red/green and
blue/green of the picture (all from the EXIF and the picture at the server), and what the server answered: usable
(`dark`, `unfocused`), the long net's verdict (`light` / candidate), the follow-ups asked (`next`), the judge.

| # | Light | Hand step | Expected |
|---|---|---|---|
| 1 | Daylight, steady | none (the start) | room light, LEDs off, brightness 95-115, the server: no change, the room's preset |
| 2 | Dark room | curtains and door closed, lamps off | LEDs on, the LEDs' preset from the first frame, brightness 95-115 within the LEDs' reach, LED time <= 300 ms per shot; a camera with nothing in reach: the server flags `dark`, no leak |
| 3 | Dark -> ceiling lamp | the lamp on between two checks | the second check in room light with the room's preset; the server: `light` (the slot's "before" renewed), or a candidate whose follow-ups and judge find no water: **no leak, no notification** |
| 4 | Ceiling lamp -> dark | the lamp off between two checks | the second check with the LEDs; the server: `light` or no water: no leak |
| 5 | Warm lamp only | the desk lamp on, the ceiling lamp off, curtains closed | room light if enough; colours warmer than case 1 by the lamp (the room's preset follows only slowly: recorded, not a failure); two photos the same within 0.03 |
| 6 | Lamp switched during a video | a 15 s video asked; the lamp off at ~5 s, on at ~10 s | both cameras' brightness back in 95-115 within 2 s of each switch; the white balance does not jump (red/green of frames 1 s before and 3 s after a switch within 0.05) |
| 7 | Lamp switched during a live session | the same in a live session of 30 s | the same, the shown and the hidden camera |
| 8 | A torch into one lens | the phone's torch held 30 cm in front of the bottom camera for a check | that camera's exposure at its short end, no black or all-white picture (mean 95-115 or the exposure at its limit, logged); the other camera untouched; the server: no leak (`light`, or a candidate the judge clears) |
| 9 | One camera covered | a cloth over the top camera | the server flags it `dark` (5.3.18, 5.3.30): no leak, one quiet notification, the other camera judged as usual |
| 10 | Sunlight or a bright window in view | the board turned so that a window is in one camera's view | brightness 95-115 or the exposure at its short limit; the other camera's colours unchanged (the one preset is not pulled by this camera's scene: red/green within 0.03 of case 1) |
| 11 | A long day | none: a photo every 30 min from morning to evening (run with `--day`) | brightness 95-115 in every photo; the room's preset over the day (recorded); LEDs on only when the room is dark |
| 12 | Water under each light | a wet cloth laid on the floor in view, in daylight and in the dark room | a candidate, the follow-ups (15 s, 1 min, 5 min) asked in the answers, the judge: water, the leak alert with the pictures (the first real water in front of a LEAKCAM: the model was trained on another camera, DESIGN.md 5.3.22) |

## Pass

In every light both cameras' pictures are at the same brightness (95-115) and keep their colours from shot to shot;
the LEDs are on only when the room is too dark; a change of the light alone never opens a leak or sends a
notification; a dark or covered camera is reported as that, not as a leak; water is found in daylight and in the
dark.

## Result

None yet.

## Needs (build features and dependencies)

K230: wb.c presets, cap_stream's exposure follow, job.c (room light / LEDs choice, EXIF, the upload). Server: the
check route (usable, long-gap net, follow-ups, series net), judge.go and judge/judge.py on the PC. Runner: `phone.hand()` with the words below, Pillow + numpy, ffmpeg (frames of the videos).

Hand words (one per case): `dark`, `lampon`, `lampoff`, `warm`, `video` (the runner counts down the switches),
`live`, `torch`, `covered`, `window`, `wet`, `dry`.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Test run time | **MISSING** | - | |
| Brightness per case (bottom / top) | **MISSING** | 95-115 | |
| LED time per lit shot | **MISSING** | <= 300 ms (270 ms with the kept preset) | |
| Exposure recovery after a lamp switch | **MISSING** | <= 2 s | |
| Colours per case (red/green, blue/green) | **MISSING** | the same from shot to shot (0.03) | |
| The server's long net per lighting change | **MISSING** | `light` (or a candidate the judge clears) | |
| The judge per lighting change | **MISSING** | no water | |
| The judge on real water | **MISSING** | water (severity >= 0.15) | |
