# test166: the photographer net sets the shot (whole product flow, product firmware)

Status: **the net sets the shot on the board; dark room only (2026-12-21 20:40 UTC): 14 of 15, the one FAIL the
test's own console reading (fixed); daylight runs scheduled 2026-12-22.**

DESIGN.md 5.3.21 "The photographer net". User 2026-12-21: "try to get some integration with NN", "need to have camera
control by photographer net". Until now the net only judged the probe (tests/test164) and the rules set the shot.
With the token `netctl=<n>` the net sets parts of the shot itself (a sum, shot.h NET_*):

- 1, the metering: the blocks with a light into the camera (the net's facing full, or its exposure profile "lamp")
  are left out of the brightness the exposure is set from, in place of the rules' lamp mask (vicap_cap.c);
- 2, the LEDs: on when the net asks for any LED power on either camera (one white chain lights both views), off
  otherwise, in place of the rules' "the room's light needs more than CAP_AMBIENT_MAX";
- 4, the light kind: in the room's light (LEDs off) each block the net calls daylight, a warm or a cold lamp takes that
  kind, so the white balance's preset; dark and dim stay the rules' (a level, a measurement).

The net's 3 x 3 blocks are mapped onto the rules' 4 x 3 (each rules' block takes the net block its centre lies in).
Only with the net's answer for both cameras; otherwise the rules set the shot and the console says so. The default
(no token) is NETCTL_DEFAULT in job.c: 0 until this test shows the net's shots are at least as good.

## Setup

The bench board on USB power, both cameras, the full firmware, the bench server on the PC. No hands, no cable
(`LEAKCAM_LINK=wifi`: the consoles through the server); from anywhere with `LEAKCAM_SERVER=$(cat
~/.leakcam_server)` (the public name and this host's own key, tools/power-bringup/board.py).

## Needs (build features and dependencies)

- K230 program: job.c (`netctl=`, net_blocks, the shot line's netctl=), shot.c / shot.h (struct shot_run's net
  fields, shot_lights, kinds_main), photonet.cc, photonet.h, vicap_cap.c, lightmap.c, cap.h.
- Host: tools/test-runner harness.py, board.py, phone.py, pictures.py (SIM_KEYS netctl).

## Steps

1. Two rounds of three leak checks: `netctl=0`, `netctl=3`, `netctl=7`, the other settings neutral (lit=auto,
   target=105, tmax=66, ledpct=100, stack=1); the K230's console read through each.
2. Per check: the net's answer (`job: net cam<N>: ...`), what it set (`job: net sets cam<N>'s metering: ...`,
   `job: net sets the LEDs: ...`, each beside the rules' choice) and the kept pictures with their shot lines.
3. The pictures measured on the room's blocks (pictures.py measure: brightness, clipped share, noise, edge,
   contrast, colour), each camera's mean per netctl value.

## Pass

- Every check sent both pictures; every shot line says the netctl= asked.
- `netctl=0`: no "net sets" line, the net still answers for both cameras.
- `netctl=3` and `7`: the metered blocks are the net's (console and the shot line's lamp=), the LEDs are on exactly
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
- Open: a view where the net chooses otherwise (daylight, a lamp into a camera): the daylight runs; NETCTL_DEFAULT
  stays 0 until then. The metric rows below.

## Metrics

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Test run time | MISSING | | |
| Net against the rules | MISSING | | |
| Speed / rate against the top | MISSING | | |
