# test150 history

Runs and obstacles, newest first.

## Runs

- 2026-11-19 06:10-06:15 UTC, board (image 06:07 UTC: the probe log, the gain-free warm judgment, the 66 ms ceiling,
  the lamp mask), the bench's ceiling lamp on and facing camera 0: FAIL (4 product faults, Obstacles of that time).
- 2026-11-19 05:28-05:36 UTC, board (image of 2026-11-18 22:36 UTC, the five kinds): host 35/35; board FAIL 3 + the
  live session (step 5) "no end line", 4 FAILs following from it. Calibration on the real cameras: the dark and the dim
  LED presets grey in 3 rounds (R 114 G 117 B 117), photos under the LEDs R/G 0.98-1.02 (Obstacles of that time).
- 2026-11-18 ~22:30 UTC, host only: 35/35 on the five-kind wb.c (wb_kind, the grey calibration by wb_measure,
  wb.kinds). Obstacle: the calibration check first allowed 6 frames; at a 1:1 colour answer the ^0.3 step needs 7
  from R/G 0.78 -> WB_CAL_ROUNDS 8 (job.c) and the test 8. Another: the "grey: wb_moved not set" check failed on the
  last calibration step's flag -> cleared before (the test's mistake). The board part moved to the new log lines and
  wb.kinds; not run (the PC with the server off).
- **2026-11-14 11:31 UTC: pass 40/40** with the brightness target 105, band 95-115, the stream's step the ratio to the
  power 1.5 (cap.h, vicap_cap.c).
- 2026-11-14 11:26 UTC: 39/40 on that image: "the exposures back within 25 %" failed in the live session (75.9 ms
  before, 53.2 ms after, brightness 96: in the band). The brightness goes with the square root of the exposure, so
  the band's edges are 1.5 apart in exposure: the check allows 0.65-1.5 now; the brightness check is the one that
  counts.
- **2026-11-14 10:55 UTC: pass 40/40** (19 host, 21 board), 442 s.
- 2026-11-14 10:50 UTC: 39/40. Two LED photos differed in colour (bottom red/green 0.85 -> 0.95): a person in blue
  clothes walked through both cameras' views between the shots (seen in the pictures). The check takes up to 4
  photos now and asks for two in a row that agree.
- 2026-11-14 10:44 UTC: the video case passed (kick at frame 22, steps at 25 and 30), the live session did not start:
  "focus: stopped (the app left, nobody watching, or the time is up)", 0 frames. Two causes:
  - the test had no viewer on the live stream (the board ends a session nobody watches): a reader thread added;
  - **a server fault:** the Stop this test sent after a session that never ran stayed queued and ended the next
    session at its first poll, in every later run. In the product: the person leaves the focus / live screen before
    the board joined, and the next Tune focus or Live dies at once. Fixed in server/focus.go (a command is queued only
    for a board that streams; a new ask starts with an empty queue), TestFocusCmd extended, deployed.
  - The exposure check asked for the old exposure within 40 %: wrong, the loop rests anywhere in the brightness band
    (67-117, 1.75 wide): 40 ms after 80 ms before, brightness 73 after 102. Now: between the kicked value and the old.
  - The presets file's second line was split by NUL bytes the K230 console pads with: stripped.
- 2026-11-14 10:34 UTC: the learning check expected the video to learn the LEDs' preset; the K230's first check after
  the restart had already learnt both (the room's on its first 4 rounds, the LEDs' in its lit shot). The checks follow
  that. A `"failed" in output` test for the echo matched an unrelated K230 line ("dump dev(0)chn(1) failed"): it
  looks for "open file" now.
- 2026-11-14 10:32 UTC: the run stopped in the harness: with the phone taken away `adb connect` timed out inside the
  reconnect and raised. A test that needs no phone must run without it: phone.py's adb() answers "" then.
- 2026-11-14 10:21 UTC, first board run: 8 of 19 board checks. What it showed, and what was wrong:
  - **Good:** the presets had been learnt by the board's own checks before the test began (room red 1464 blue 1671,
    LEDs 1539 / 1592) and every start read them; the AWB's own gains meanwhile differed between the cameras (LED
    light: cam0 1551/1586, cam1 1441/1659) while both got the one preset. Colours from shot to shot within 0.02 in
    both lightings; steady 15 s streams 0 exposure steps, brightness 72-96.
  - **Firmware bug (mine):** the `kick=` token was read at the wrong offset (`d + 4`, on the `=`): always 0, no kick.
    Fixed (`d + 5`). And sim_curve() read the file's first 255 bytes, sim_scene() its last: with appended tokens the
    two disagreed once the file grew; both read the newest now.
  - **Test:** `rm sim` and an `echo` right after: the console's echo cannot create a file ("open file failed"), the
    first token (cam0=store) was lost and cam0 read `changed` (the server then asked its judge pictures, more
    sessions in the log). The test only appends now (`lit=auto`, `kick=0` as the neutral values).
  - **Test:** the first console command (`rm wb.presets`) was lost among the K230 lines the BL616 had kept since
    before the flash (they come out when the port is first read): the run waits 3 s and checks with `ls`.
  - **Test:** the presets file's lines were matched per console line (the first carries the prompt): matched in the
    whole text now.
- 2026-11-14 10:02 UTC, host part, first run: 14/19. Three were the test's own expectations (the room's preset had
  already followed to red 1918 when the second phase read it; equal gains asked to the count). One was a finding: the
  two cameras' gains differ by one count of 1024 within a round, because the room's preset moves by fractions between
  the cameras' rounds: accepted (0.1 %), the checks ask for "within 1". Then 19/19.
- 2026-11-14, building the K230 image: `cap_follow` used in cap_stream before its definition after its declaration
  left cap.h (the build stopped; the first build's "exit 0" was only the defconfig step's). Made static above
  cap_stream. Check the image's time after a build (memory check-build-before-use).
- 2026-11-14, design of the light change: dimming the LEDs in mid-stream was written first and dropped: in a bright
  room the LEDs' share is small and nothing would change. The `kick=<n>` token sets the exposure itself to a quarter:
  the same loop has to undo it, in any room light.

## Obstacles

Newest first (the runs before 2026-11-18 have theirs in their run entries above).

- 2026-11-19 06:10-06:15 UTC: the first check kept a room preset "daylight r 1041 b 2380" (a lamp's warm gains): wb.c started in kind daylight
  and learnt from the first frames before any probe had named the light -> nothing is learnt before the first
- 2026-11-19 06:10-06:15 UTC: the first check's LED kind (dim: our LEDs mixed with the lamp) never settled in the 14 learning frames, nothing
  kept, the next video without a preset -> `wb_take()`: the automatic's last gains taken, not grey, the calibration
- 2026-11-19 06:10-06:15 UTC: the lamp mask grew from 2 blocks to 4 as the metering, the lamp left out, lengthened the exposure (the halo clips
  too) -> a lamp block must also be within 0.75 of the brightest block's mean (cap.h CAP_LAMP_NEAR).
- 2026-11-19 06:10-06:15 UTC: every video and the live session right after a K230 start: "__vb_create_pool: too many pools!", "no H.265
  channel" (step 5's "no end line", also the run of 05:28): the H.265 pools were made before the cameras opened,
- 2026-11-19 05:28-05:36 UTC: "both settled results are kept" expected a room kind's preset from the first check -> in the 100 % dark bench room
  there is no room light to learn (five kinds: a dark block takes no room preset) -> the test's mistake: the check
- 2026-11-19 05:28-05:36 UTC: "a video in the room's light: steady" failed on brightness 53 at 4224 ms (the exposure ceiling, 528 x 8) -> the
  bench before sunrise is darker than the band at the longest exposure -> the check accepts the ceiling, steady.
- 2026-11-19 05:28-05:36 UTC: a video under the LEDs took kind "dim" where its check took "dark" (both probes mean 0) -> not explained: the
  video path logged no probe values -> job.c logs per camera the probe exposure, the brightest block and the kinds
- 2026-11-19 05:28-05:36 UTC: the room-light photos (lit=room forced in the dark room) R/G 1.27 B/G 0.56: the daylight preset learnt in the dark;
  with test155's flapping kinds (warm <-> daylight) -> the probe's colour judged with its gains divided out
- 2026-11-19 05:28-05:36 UTC: my own: run.py's host temp file was still named `.presets` (wb.kinds since 2026-11-19) -> renamed.
