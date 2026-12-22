# test152: the server's check pipeline: every upload judged and answered with the next wake (Go tests, server/)

Status: **part built and passing** (2026-11-18): server/check.go + server/check_test.go, 8 Go tests pass with the
change service and the water judge as stand-ins (`go test .`); EXIF, focus on the server, the short-gap and series
nets not built yet.

DESIGN.md 5.3.30 (user, 2026-11-17: "ok decided go serverside, and transfer all our design there for change
detection", "focus test should also be done on server side now", "board will wait for server answer having next
wake period, if leak present then server should make wakes every 15 seconds"). Every leak check's two pictures come
to `POST /v1/devices/<id>/check` with their settings in EXIF; before it answers, the server judges each picture:
usable (`dark`, the focus score against the reference, `untuned`, the net's `unreliable`; an ignored camera skipped),
the long-gap net against the slot's "before" (`media/base/<device>-cam<N>-<HHMM>-led.jpg` or `-room.jpg`, the same LED state: DESIGN.md 5.3.35; light only renews it), a
candidate gets follow-ups through `next` (15 s, 1 min, 5 min, 25 min, 2 h), each judged by the long net, the short net
against the follow-up before it and the series net over all of them, then the water judge. The answer carries
`next` (-1 = the next slot) and `checkin`; while a leak is open `checkin` is 15 s with the backoff by the day.

## Setup

Host only: `cd server && go test ./...` (the essential suite's first step, run_tests.py). The nets and the judge are
replaced in the tests by fakes with fixed answers (as TestCameraChangeJudged fakes the judge today), so the tests check
the pipeline's logic and timing, not the nets' quality (that is leakcam-ml/ML.txt and test144). Test pictures: small JPEGs in
server/testdata with EXIF as the K230 writes it (a lit scene, a dark one, a sharp and a blurred one, the same scene
under other light).

## Needs (build features and dependencies)

Server: the check route (multipart or two JPEGs, the device's identity), EXIF reading (DateTimeOriginal, ExposureTime,
gain, white balance, LEDs, slot), the usable test (mean grey, the 70-tile Tenengrad, the reference `focus_ref.json`),
the per-slot "before" store, the follow-up schedule per device and camera, the net interfaces (long, short, series),
judge.go, alert.go (flags, notifications once, LeakSteps), focus.go (key-frame decode and scoring). Go only; no
board, no phone.

## Steps

Each a Go test; the names are proposals.

1. **TestCheckAnswered:** a check upload (both cameras, a "before" already kept) -> `200` with `next` -1 and
   `checkin` (the device's interval) in the answer, `X-Time` set; both pictures kept; the answer within 5 s
   including the fake nets' time (the budget, measured with a fake that sleeps).
2. **TestCheckFirstPicture:** no "before" for the slot yet -> the picture becomes it, no candidate, `next` -1.
3. **TestCheckLightOnly:** the long net says light -> the slot's "before" replaced by the new picture, `next` -1, no
   follow-up, no notification.
4. **TestCheckCandidateFollowUps:** the long net says change (not light) -> `next` 15; the follow-up upload -> `next`
   60; then 300, 1500, 7200 (15 s, 1 min, 5 min, 25 min, 2 h); each follow-up judged by the long net against
   "before", the short net against the previous follow-up and the series net over all; a series that stays the
   same (an object) ends the schedule, its picture becomes the "before", no leak; a follow-up that never comes (the
   board away) ends the schedule at the next slot check.
5. **TestCheckSeriesToJudge:** the series net says "changing size in place" -> the cells and crops go to the fake
   judge; water -> a leak opens (alert, FCM fake), the answer's `checkin` 15 and the leak record asked (capture kind
   `leak`); not water -> no leak, the schedule ends.
6. **TestCheckDark:** a picture with mean grey below 16 and the EXIF exposure at its end -> the camera flagged `dark`,
   one notification, not compared, the "before" kept; the same picture with the exposure far from its end -> judged
   as usual.
7. **TestCheckFocus:** a reference kept; three LED-lit uploads (EXIF LEDs on) scoring below 60 % of it in a row ->
   `unfocused`, one notification, the answers' `checkin` 60 s while flagged; a room-lit blurred one does not count;
   no reference -> `untuned`; a sharp upload above 90 % clears the flag.
8. **TestCheckIgnoredCamera:** camera 0 ignored (`PUT /v1/devices/<id>/cameras/0`) -> its upload is kept but not
   judged (no candidate, no flag, no follow-up); camera 1 judged; the mask never goes to the board (no capture of kind
   `ignore` in any answer).
9. **TestCheckUnreliable:** the fake long net returns `unreliable` -> the camera flagged as for bad focus, no
   candidate.
10. **TestFocusScoreFromKeyFrames:** a recorded focus stream with an IDR each second (a new recording: test146's
    `mock_cam0.fv` of 2026-11-13 has IDRs only every 90 frames, the GOP then) through
    `/v1/focus/<id>/stream` -> one `FOC,<cam>,<seq>,<score>` per key frame (once a second) in `/v1/focus/<id>/live`,
    scored over the 70 tiles; Apply -> `focus_ref.json` for that camera; the same picture's score in a later check is
    100 % of it.
11. **TestLeakCheckinBackoff (exists, 15 s):** a leak open -> `checkin` 15 the first day, 60 the second, 300 the third,
    then the device's interval; a request from the app starts 15 s again; Not a leak / all clear ends it at once.
12. **TestCheckNoBoardVerdicts:** a check-in with an old `job=changed,...` changes nothing (the board's verdicts are no
    longer read; `job` holds `sent` / `failed` / `noserver`).
13. **TestCheckOffSlot:** a check outside the slot (a probe, `humid`, asked) is compared with the nearest slot's
    "before" and writes no "before" back (DESIGN.md 5.3.23), unless DESIGN.md decides otherwise (see Open).

## Pass

Every Go test above passes in `go test ./...`; the answer within 5 s of the upload's end with the fake nets' measured
time; no flag or notification sent twice.

## Result

2026-11-18, `cd server && go test -count=1 .`: ok (all server tests, the new ones in check_test.go):
- TestCheckFirstPictureIsTheBefore: no "before" -> `new`, kept as the slot's, the change service not asked.
- TestCheckLightOnlyRenewsTheSlot: a score below 0.957 -> `same`, the slot's "before" renewed, no other slot touched.
- TestCheckOffSlotRenewsNothing: no X-Slot -> judged against the nearest slot's "before", nothing renewed.
- TestCheckCandidateFollowUpsThenObject: a score of 0.99 -> `next` 15, then each follow-up about 45 / 240 / 1200 /
  5700 s on; no water on all 5 -> `next` -1 and the change kept as the new "before", no leak.
- TestCheckWaterOpensTheLeak: water on the first follow-up -> the leak open, `checkin` 15, its record queued for the
  next check-in.
- TestCheckChangeGoneEndsTheSeries: the change gone at the follow-up -> `next` -1, no judge asked.
- TestCheckUnusablePictures: no picture `failed`, mean grey below 16 `dark`, `unreliable` from 0.5, an ignored camera
  `ignored` (the other still judged).
- TestCheckWithoutChangeService: `unjudged`, `next` -1.

Open: EXIF read (the settings), the focus score and `unfocused` / `untuned` on the server, the short-gap and series
nets (the water judge decides alone now), the answer-time budget with the real DINOv2 service (measured on the PC once
the model is there).

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | n/a: host Go tests | test022 | |
| This part's boot share | n/a: host | - | |
| Test run time | **MISSING** (`go test ./...`) | - | |
| Check answer time (upload end -> answer) | **MISSING** (fake nets; the real nets on the server's machine: test144, ML.txt) | 5 s (DESIGN.md 5.3.30) | |
| Speed / rate against the top | **MISSING**: answers per second the route sustains | - | |
| Current idle / during | n/a: host | floor (test031) | |
| Voltage under load (min) | n/a: host | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: host | - | |
| Per day | n/a: host | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | n/a: host | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | n/a: host (the server's own memory over 1000 uploads **MISSING**) | no leak | |
| Image (sizes) | n/a: host | minimal image (rule) | |
| Compile flags | n/a: Go | smallest code (rule) | |
| Features over the minimal image | n/a: server only | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: host.

## Battery energy

n/a: host. What the answers cost the board (the K230 on until the answer, the follow-ups) is test153 / test102.
