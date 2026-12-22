# test166: the photographer net sets the shot (whole product flow, product firmware)

Status: **pass in the dark room (2026-12-22 21:06 UTC, 11 of 11): the net sets the LEDs and the longest exposure, noise a
quarter of the rules'. Daylight: hourly from 2026-12-23 06:00 local, unattended (below); the rules stay the default.**

DESIGN.md 5.3.21 "The photographer net". User 2026-12-21: "try to get some integration with NN", "need to have camera
control by photographer net". Until now the net only judged the probe (tests/test164) and the rules set the shot.
With the token `netctl=<n>` the net sets parts of the shot itself (a sum, shot.h NET_*):

- 1, the metering: the blocks with a light into the camera (the net's facing full, or its exposure profile "lamp")
  are left out of the brightness the exposure is set from, in place of the rules' lamp mask (vicap_cap.c);
- 2, the LEDs: on when the net asks for any LED power on either camera (one white chain lights both views), off
  otherwise, in place of the rules' "the room's light needs more than CAP_AMBIENT_MAX";
- 4, the light kind: in the room's light (LEDs off) each block the net calls daylight, a warm or a cold lamp takes that
  kind, so the white balance's preset; dark and dim stay the rules' (a level, a measurement);
- 8, the longest exposure time: 66, 132 or 264 ms, the longer of the two cameras' answers, in place of the fixed
  CAP_T_LONG (66 ms). The metering finds the exposure inside it, time first, then gain (needs the net with the time
  output, leakcam-ml `--shot`).

The net's 3 x 3 blocks are mapped onto the rules' 4 x 3 (each rules' block takes the net block its centre lies in).
Only with the net's answer for both cameras; otherwise the rules set the shot and the console says so. The default
(no token) is NETCTL_DEFAULT in job.c: 0 until this test shows the net's shots are at least as good.

## Setup

The bench board on USB power, both cameras, the full firmware, the bench server on the PC. No hands, no cable
(`LEAKCAM_LINK=wifi`: the consoles through the server); from anywhere with `LEAKCAM_SERVER=$(cat
~/.leakcam_server)` (the public name and this host's own key, tools/power-bringup/board.py).

Unattended in every light (user 2026-12-22): `leakcam-daylight.timer` (systemd user timer, linked from this folder,
the user's units run without a login: linger on) starts `daylight.sh` every hour 06:00-20:00 local. Each run: its
log `daylight/<UTC>.log`, its pictures `daylight/<UTC>-pictures/`, then `daylight/summary.md` rebuilt by
`daylight_summary.py` (per run and camera, for each netctl). They try netctl 0, 2, 3 and 10 (`--modes 0,2,3,10`; 7 showed no
gain). While the Mac sleeps this VM is paused and the hour is missed. A lock
skips a run while another holds the board (`daylight/skipped.txt`). The PC (bench server) and this VM must be on.
Stop: `systemctl --user disable --now leakcam-daylight.timer`.

## Needs (build features and dependencies)

- K230 program: job.c (`netctl=`, net_blocks, the shot line's netctl=), shot.c / shot.h (struct shot_run's net
  fields, shot_lights, kinds_main), photonet.cc, photonet.h, vicap_cap.c, lightmap.c, cap.h.
- Host: tools/test-runner harness.py, board.py, phone.py, pictures.py (SIM_KEYS netctl).

## Steps

0. Each round starts with the sample set (`pictures.py shoot_set`): the view without the LEDs, then with them at 50,
   75 and 100 % (`roundN-set-camC-led000-...` to `-led100-...`), for the ML samples (leakcam-ml `data_collect_checks.py`).
1. Two rounds of five leak checks: `netctl=0`, `2`, `3`, `7`, `10` (`--modes` picks some of them), the other settings neutral (lit=auto,
   target=105, tmax=66, ledpct=100, stack=1); the K230's console read through each.
2. Per check: the net's answer (`job: net cam<N>: ...`), what it set (`job: net sets cam<N>'s metering: ...`,
   `job: net sets the LEDs: ...`, each beside the rules' choice) and the kept pictures with their shot lines.
3. The pictures measured on the room's blocks (pictures.py measure: brightness, clipped share, noise, edge,
   contrast, colour), each camera's mean per netctl value.

## Pass

- Every round's set: both cameras with the LEDs at 0, 50, 75 and 100 % (led=, white= of the shot line).
- Every lit picture is lit whole: against the median of the camera's pictures at the same LED power, its top third has
  at least 80 % of the light its bottom third has.
- Every check sent both pictures; every shot line says the netctl= asked.
- `netctl=0`: no "net sets" line, the net still answers for both cameras.
- `netctl=10`: the longest exposure is the net's (console, time=), and a gain above 1 only with the time at that limit.
- `netctl=3` and `7`: the metered blocks are the net's (console and the shot line's lamp=); with 2 the rules' (no "net
  sets ... metering" line). With 2, 3, 7 and 10 the LEDs are on exactly
  when the net asks for power on either camera (console and led=); with 7, in the room's light every block the net
  names daylight / warm / cold has that kind in kinds=.
- Each camera's pictures set by the net against the rules' of the same view: brightness 60-160, clipped share at
  most +2 points, noise at most x1.5, edge at least x0.8.

## Result

- 2026-12-21 20:31-20:40 UTC, the dark room (evening, lights off), the whole test through the public name: with
  netctl 3 and 7 the K230 logs each choice beside the rules' (`net sets cam0's metering: without blocks 000, room 11
  (the rules: 000, 12)`, `net sets the LEDs: on (the rules: on)`), and the shot lines show it (lamp=, led=, kinds=):
  every check right. The net chose as the rules did (no lamp block, LEDs on), so the pictures are the same: per camera
  brightness 109-112, clipped 0 %, noise 0.41-0.47, edge 10.2-11.1, 528 ms with the LEDs, for 0, 3 and 7 alike.
- A check takes 6-9 s with the K230 on and the test's fixed answer.
- 2026-12-22, daylight, a window in both views, three runs (09:22, 10:00, 12:00 UTC; `daylight/summary.md`), the room
  without the window blocks: **metering: the rules are better.** The net does not see the window as a light into the
  camera (facing 0 there), leaves no block out, and the room comes out darker (83-96 against 99-112, 10-16 %); no
  steady difference in sharpness or noise, the window burnt out about as much (0-1 point less). **LEDs: the net is better.** At 12:00 UTC the rules lit the room
  (both rounds) and the daylight picture turned pink (cam0 R/G 1.18, B/G 1.16); the net left them off (0.98, 0.97). Not
  steady yet: in the first of those checks, with the rules in control, the net too asked for full LEDs on cam0. Light
  kinds (netctl 7): no gain seen.
- The pink picture of 12:00 UTC is a fault of the rules' white balance, whoever switches the LEDs on: one "dim" preset
  for every mix of our light and the room's. Since 2026-12-22 the K230 program works each block's colour out from the
  room's share of its light (lightmap.c light_mix, DESIGN.md 5.3.21; shot line `rsh=`; `roomwb=0` turns it off).
  Simulated on that run's pictures: cam0 1.18 / 1.16 -> 1.03-1.08 / 0.99-1.00. On the board since 2026-12-22 16:00 UTC;
  in daylight not measured yet.
- 2026-12-22 16:20 UTC, the colour fix on against off (`roomwb=0`) by turns, lamp + LEDs, 2 rounds, R/G / B/G: on cam0
  1.16-1.17 / 0.82-0.83, cam1 1.08 / 0.93; off cam0 1.12 / 0.91-0.92, cam1 1.04 / 1.02. **In lamp light the fix is
  slightly worse.** The weaker red against 15:30 UTC (1.35 / 1.23) comes from the dim preset, calibrated anew during a
  video at 15:59 UTC (r 1840 -> 1595). Likely why: that calibration was made with the lamp on, so the preset already
  holds the lamp's share and the mix takes it out a second time (not proven).
- 13:00 UTC, dusk, and 15:30 UTC, evening: the net and the rules both lit the room. `netctl=2` works as asked (15:30,
  every check passed): the rules' metering, the net's LEDs.
- **Exposure in the dark room (2026-12-22 20:10 UTC, LEDs 100 %, the same light split differently into time and gain;
  camera 0 / 1):**

  | Longest time | Noise | Edge | LEDs on |
  |---|---|---|---|
  | 66 ms x 8 (the default) | 0.43 / 0.44 | 8.3 / 9.2 | 0.24 s |
  | 132 ms x 4 | 0.21 / 0.22 | 8.1 / 9.2 | 0.5 s |
  | **264 ms x 2** | 0.10 / 0.11 | 8.1 / 9.4 | 1.0 s |
  | 528 ms x 1 | 0.08 / 0.07 | 8.4 / 9.1 | 1.9 s |

  Noise follows the gain, sharpness does not suffer (nothing moves): best is the shortest time that keeps the gain at 2,
  264 ms here. `target=125` clips towards white and is noisier. `stack=` averages nothing (no memory for a third frame)
  and only waits 1.1 s with the LEDs on. Without LEDs the room shows nothing even at 1000 ms x 8.
- **The net sets the longest exposure (netctl 8), dark room, 2026-12-22 20:56-21:06 UTC, kver ...2044, the whole test with
  `--modes 0,10`: PASS.** It chose 264 ms in both rounds. Camera 0 / 1, rules against net: noise 0.43 / 0.44 -> **0.10 / 0.11**,
  edge 8.2 / 9.5 -> 8.1 / 9.6, brightness and colour the same. Only the dark room; in daylight from the runs of 2026-12-23.
- **The LEDs' shadows do not depend on the exposure:** 1.8-2.05 stops deep at every time, against the same view in
  daylight. Something near the LEDs throws them.
- Open: netctl 2 against 0 in daylight (the hourly runs); the colour fix on the board (`roomwb=0` against without); the
  net retrained with windows and the exposure output (on the board since 2026-12-22 20:52 UTC, kver ...2044; its daylight
  answers from the runs of 2026-12-23); NETCTL_DEFAULT stays 0 until then.
- LED power (2026-12-22 16:55 UTC, `ledpct=`): 50 % gives 0.53-0.61, 75 % 0.85 (one set) of the light at 100 %, both cameras (runs of 17:00 and 18:39 UTC too). The metric rows below.

## Metrics

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Test run time | 618 s (`--modes 0,10`, 2 rounds) | - | 4 modes about 19 min |
| Net against the rules | noise 0.10 / 0.11 against 0.43 / 0.44, edge 8.1 / 9.6 against 8.2 / 9.5 | noise at most x1.5, edge at least x0.8 | dark room, netctl 10 |
| Speed / rate against the top | a check 5.0-8.3 s; an update written at 2474 kB/s | - | over Wi-Fi |
| Boot, power-on -> READY (median / max of 5) | n/a: no boot in this test | | |
| This part's boot share | n/a: no boot in this test | | |
| Current idle / during (min / avg / peak) | n/a: no meter (USB power, unattended) | | |
| Voltage under load (min) | n/a: no meter | | |
| Power, energy per operation | n/a: no meter; estimate for 264 ms: +0.1 mAh a dark check | | |
| Per day | n/a: no meter | | |
| Temperature die / board (start / peak / end) | n/a: not logged by this test | | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test164 measures the net's memory | | |
| Image (sizes) | K230 5917157 B, video 2126165 B, photonet.kmodel 2794296 B | | |
| Compile flags | the product's | | |
| Features over the minimal image | n/a: product image | | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | | |
