# test146: camera focus - bad focus detected, tuned by hand with the app's turn guide

Status: **steps 1 and 3a pass; steps 2, 3b, 4-6 planned (5.3.30), not run** (2026-11-17): the focus score, its
reference and `unfocused` / `untuned` move to the server (DESIGN.md 5.3.17, 5.3.30): the K230 only streams. Still true
from the earlier runs: FocusGuide 7/7 (host), the phone with the mock board 18/18 (2026-11-14), the board's stream
(both cameras 2592x1936 at 15-16 fps, every picture decodes, every switch starts on an IDR, Stop in 0.1 s). The
board-side scoring runs (15/16 on 2026-11-14) are in HISTORY.md.

Why (user 2026-11-12): "we need to determine bad focus ... ask the user to start the focus tuning procedure", "help
user with direction where to rotate lens; if focus gets worse swap direction"; 2026-11-17: "focus test should also be
done on server side now". A camera out of focus makes the leak comparison blind: a 10 cm puddle at 3 m is ~17x10
pixels when sharp (tests/test144), a soft smear when not.

## How it works (DESIGN.md 5.3.17, 5.3.30)

- **In a leak check:** the server decodes each uploaded picture's grey and scores it (Tenengrad over the 70 tiles of
  256x256) against the camera's reference; below 60 % on 3 LED-lit checks in a row (the LEDs from the EXIF):
  `unfocused`; no reference: `untuned`; the server's change net's `unreliable` (fog, smudge, a covered lens) the same.
  The server flags the camera, notifies once, gives the board 60 s check-ins while it is flagged; the status screen
  offers **Tune focus**.
- **The session:** Tune focus asks the server (`POST /v1/devices/<id>/focus`), the board's next check-in brings a
  `focus` capture, the K230 streams the shown camera's native H.265 (an IDR each second) to `/v1/focus/<id>/stream`;
  the server decodes the key frames, scores each over the 70 tiles and relays `FOC,<cam>,<seq>,<score>` with the
  pictures to the app (`/v1/focus/<id>/live`); the camera buttons, Done (Apply) and Stop go back through
  `/v1/focus/<id>/cmd`. Apply keeps the reference **on the server** (`focus_ref.json` per device and camera); nothing
  is scored or kept on the K230 (k230_app/main/focus.c keeps only the stream).

## Setup

- Step 1: the host only (`cd android && ./gradlew testDebugUnitTest`, aapt2 override on this arm64 host:
  android/README.md).
- Step 3a (no board): the phone on this host's USB (adb), the app and its test APK built for a local server
  (`-PleakcamServer=http://127.0.0.1:8090`); `app_mock.py` builds and starts the server here, `adb reverse` gives the
  phone its port over USB, `tools/test-runner/mock_board_focus.py` plays the board from `mock_cam0.fv` /
  `mock_cam1.fv` (the board's recording of 2026-11-13: [u32 length][u8 IDR][access unit] per frame). Under 5.3.30
  the mock board sends no score: the server scores the recording's key frames.
- Steps 2, 3b, 4-6 (the board): the full firmware and a K230 image built for 5.3.30, the server on the PC with the
  server-side scoring, the app's normal build on the phone, a textured target at ~1.5 m in front of each camera, the
  lens reachable (cover off). No motor: the lens is turned by hand when the step says so, or defocused by a known
  amount (90 degrees from its tuned point, a pen mark).

## Needs (build features and dependencies)

Server: focus.go (key-frame decode, the 70-tile score, the reference `focus_ref.json`, FOC records), the check route's
usable test (`unfocused` / `untuned`), alert.go (the flag, 60 s check-ins). K230: focus.c (the stream, IDR each
second, camera switch). App: FocusActivity + FocusGuide. Tools: app_mock.py, mock_board_focus.py.

## Steps

1. **The guide (host, `FocusGuideTest`):** a simulated lens (sharpness peak at a position, the person turning the
   way the guide says, 1-4 degrees per score, noise 0-5 %): it ends on STOP within 15 degrees of the peak from either
   side; the other side starts with WRONG_WAY; starting at the peak still ends there; a flat scene says NO_DETAIL; a
   jump says "slower".
2. **The session on the board (`run.py`, the bench as the app through the server):** Tune focus asked, the board's
   check-in brings it (under 60 s while flagged); the live records: pictures at 15 fps, every picture decodes
   (2592x1936), **a FOC record from the server once a second** (one per key frame, scored on the server, its delay
   after the key frame's arrival recorded); each camera switch's first picture an IDR within 300 ms of the command;
   Stop ends the board's upload, SENT, the bridge off; 3 check-ins after; the K230's page pool and the BL616's lwIP
   back (no leaked TCP). The K230 console shows no score lines.
3. **The screen:** a) without the board, `app_mock.py`: the waiting state, the live picture per camera with the lens
   picture's arrows driven by the server's scores, each tap's switch at the mock board, Stop when the screen is left;
   b) with the board and a hand: from 90 degrees off, the person follows the screen: the first hint's direction, a
   wrong way told within 2 s, STOP within 5 % of the score at the marked tuned point, Apply -> the server's
   `focus_ref.json` written for that camera (no file on the K230); under 60 s per camera.
4. **Bad focus in a leak check (server):** the reference saved, the lens turned 90 degrees off: the 3rd LED-lit
   check's upload makes the server flag `unfocused` (score below 60 % of the reference); one notification and 60 s
   check-ins; the status screen shows Tune focus; tuned back: the score above 90 %, the offer gone, no leak raised.
   Before any Apply: `untuned`.
5. **Room light does not judge focus:** a room-lit check (EXIF: LEDs off) with the lens off: no `unfocused` from it.
6. **The server net's `unreliable`** (when the server net has the output): defocused, fogged (breath on the lens),
   covered: `unreliable` on each; a sharp lens judged as usual.

## Pass

Step 1: every unit test. Steps 2-6: every check above, the scores and the reference only on the server, the phone
left clean (memory phone-clean-after-tests).

## Result

- 2026-11-12, step 1: `FocusGuideTest` 7/7 (HISTORY.md: two fixes first).
- 2026-11-14, step 3a: `app_mock.py` 18/18: the waiting state, the live picture per camera with the arrows, each
  tap's switch shown by the board in 4-58 ms, Stop on leaving, the phone's hardware H.265 decoder
  (OMX.Exynos.hevc.dec) on 2592x1936 without an error. To run again with the server's scoring (the mock sends no
  score under 5.3.30).
- 2026-11-14, the board's stream (step 2 without the scoring): both cameras 2592x1936 at 15-16 fps, every picture
  decodes, every switch starts on an IDR (`kd_mpi_venc_enable_idr`), Stop in 0.1 s, the page pool back, 3 check-ins
  after, no TCP connection left. **Open: the switch back to J4 took 872 ms (limit 400)** on a slow Wi-Fi morning
  (2.07 MB of the other camera's pictures queued at the switch; J4's IDRs 306 KB median, up to 676 KB); a lower bit
  rate for focus / live sessions would end it: the user's call.
- Server Go tests of the board-side flag (TestFocusCheckin, TestFocusRelay, TestFocusCmd, TestNoCameraLeakDuringFocus)
  passed; under 5.3.30 they change to the server's own scoring (test152).
- **Open (2026-11-19, DESIGN.md 5.3.17 "Near and far both sharp"):** the guide climbs the whole frame's mean score, so it
  stops where the textured near parts are sharpest; a far ceiling may stay soft. Planned: measure per tile through a
  slow turn (near vs far), then the target "the worst textured tile at its best" (the hyperfocal point); no net yet.

## Metrics (**MISSING** on every run: skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | **MISSING** (step 2) | test022 | |
| This part's boot share | n/a: the focus session is not at boot | - | |
| Test run time | step 1: 12 s (gradle, host) | - | |
| Speed / rate against the top | stream (2026-11-14): cam0 168 frames, 15.0 fps, 9577 kbit/s, all decoded; switches 48-68 ms; server's FOC delay per key frame **MISSING** | 15 fps (the sensor); a FOC each second | |
| Current idle / during | **MISSING** (step 2: LEDs on for the session) | floor (test031) | |
| Voltage under load (min) | **MISSING** | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | **MISSING**: energy per tuning (1 min) | - | |
| Per day | n/a: a rare action | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | **MISSING** (step 2) | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** (step 2: 2 min of streaming) | no leak | |
| Image (sizes) | **MISSING**: the K230 image without focus.c's scoring | minimal image (rule) | |
| Compile flags | **MISSING** | smallest code (rule) | |
| Features over the minimal image | the focus stream (k230_app), FocusActivity + FocusGuide (app); the scoring on the server | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the session starts on a running K230 (a check-in's capture).

## Battery energy

**MISSING**: one tuning session (~1 min streaming, LEDs on): a rare action, not in the day's budget.
