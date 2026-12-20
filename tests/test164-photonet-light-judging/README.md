# test164: the photographer net judges the light on the board (whole product flow, product firmware)

Status: **pass** (2026-12-20): 7 of 7 checks; the net answers for both cameras in every check in 1.6 ms on the KPU, the answer is in every picture's header, and checks probed at the same exposure agree within 1 of 9 blocks. Open: whether its answers are right (it calls the bench's evening light warm on camera 0 and daylight on camera 1, the rules call both dim), its LED power, and a cold probe.

DESIGN.md 5.3.21 "The photographer net". User 2026-12-20: "do damn light judging", "and white balance and exposure",
"we need to pass as much metadata and metrics using headers to server as possible". The net (MobileNetV2, int8, on
the KPU) reads each camera's probe frame (LEDs off) and says per block of a 3 x 3 grid the white-balance kind, the
exposure profile and whether a light faces the camera, and per frame the LED power. Its answer goes to the console
and into each picture's `X-Cam<N>-Shot` header; the shot's settings still come from the rules (lightmap.c,
vicap_cap.c) until the net is proven against them on real views.

## Setup

The bench board on USB power, both cameras, the full firmware, the bench server on the PC. No hands.

## Needs (build features and dependencies)

- K230 program: photonet.cc, photonet.h, photonet_data.c with photonet.kmodel (firmware/k230_nn
  compile_photographer.py), job.c (the probe step, the shot line), vicap_cap.c (the probe frame as RGB), cap.h,
  rtsmart/Makefile (C++ and the nncase runtime), install.sh.
- Host: tools/test-runner harness.py, board.py, phone.py, pictures.py.

## Steps

1. Four leak checks in a row with the neutral settings, the view unchanged; the K230's console read through each.
2. Per check and camera: the console's `job: net cam<N>: white balance ..., exposure ..., facing ..., LEDs ... %
   (<ms> ms)` and the kept picture's shot header (`netwb= netexp= netface= netled= netus=`).

## Pass

- Every check: the net answered for both cameras; no load or run failure.
- Every picture's header carries the net's answer, the same as the console's.
- An inference takes under 200 ms (more: layers fell off the KPU, tests/test013).
- Checks in a row whose probes ran at the same exposure (within 1.5 times) get the same answer: at least 2 such
  pairs, at most 1 of 9 blocks differs per part. The first check after a flash probes at the 10 ms default and is
  not compared (Open).
- Reported, not judged: the net's answer beside the rules' kinds and main kind.

## Result

Run of 2026-12-20, 19:02 UTC, the bench in its evening room light (LEDs off for the probe):

- The kmodel: 2793824 B, int8, every convolution on the KPU (55 GNNEConv2D, no plain Conv2D left). On the nncase
  simulator against the trained net, 16 held-out frames: white balance 139 of 144 blocks the same, exposure 140,
  facing 143, LED power 15 of 16.
- On the board an inference takes 1.60-1.68 ms (8 runs). Both cameras answered in all 4 checks; each picture's
  header carried the console's answer.
- Same probe exposure, same answer: 2 pairs per camera, at most 1 block of 9 differs in white balance and in
  exposure, none in facing.
- Camera 0 (probe 163 ms): white balance `mdmwwwwww` (main: warm lamp), exposure `ddmnnnbnn`, facing `000000200`,
  LEDs 0 %. Camera 1 (probe 252 ms): white balance `dssssssss` (main: daylight), exposure `dmbnnnbnn`, facing
  `000000100`, LEDs 0 %. The rules (lightmap.c) call every block dim on both cameras, with lamps in blocks 200 / 300.

Open:
- Nobody has said which is right for this view: the net and the rules disagree (warm / daylight against dim), and
  the two cameras get different kinds in one room. The net was trained on made-up light only.
- The LED power is not steady: camera 0 said 100, 100, 0, 0 % over the four checks (probes 10, 145, 163, 163 ms).
- A cold probe: the first check after a flash probes at 10 ms (brightest block 24-31 of 255); scaled to the net's
  reference exposure the frame reads as dark almost everywhere (`ddddddsdd`, LEDs 100 %). A probe far below the
  reference exposure is no input for the net.
- The reference exposure (PN_REF_EXP 0.2 s) and the full-range BT.601 colour conversion are assumptions, not
  measured against the training frames.
- The net does not set anything yet; the light amount per block and the light's direction are not outputs yet.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: not measured in this run (the K230 stays on, USB power) | - | |
| This part's boot share | n/a: not measured (USB power, no meter) | - | |
| Test run time | 62 s (run.py, 2026-12-20) | - | |
| Net against the rules | cam0 net main warm, cam1 net main daylight; rules: dim on both | - | |
| Speed / rate against the top | an inference 1.60-1.68 ms on the KPU (8 runs) | - | |
| Current idle / during (min / avg / peak) | n/a: not measured (USB power, no meter) | floor (test031) | |
| Voltage under load (min) | n/a: not measured (USB power, no meter) | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: not measured (USB power, no meter) | - | |
| Per day | n/a: not measured (USB power, no meter) | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not measured (USB power, no meter) | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: not measured in this run (4 checks; the net is loaded once) | no leak | |
| Image (sizes) | kdimg 49856512 B (46092288 before), leakcam 8170088 B (1071096 before: the kmodel 2793824 B and the nncase runtime) | minimal image (rule) | |
| Compile flags | the product's (-O3 -flto -march=rv64imafdcv) | smallest code (rule) | |
| Features over the minimal image | photonet.cc, the nncase runtime, photonet.kmodel | - | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

Not measured: the K230 stays on (USB power).

## Battery energy

Not measured (USB power, no meter).
