# test013: KPU, change net (leakcam_change.kmodel)

Status: **retired** (2026-11-17): by DESIGN.md 5.3.30, the change nets run on the server; no kmodel is built or
loaded on the board. The measured results (int8 net whole on the KPU, 0.5 ms per inference, one distance 2.9 ms
median, threshold 0.43) are in HISTORY.md.

Why retired: since DESIGN.md 5.3.30 (decided 2026-11-17) the K230 compares nothing. It takes both cameras' pictures,
uploads them and waits for the server's answer; the long-gap, short-gap and series nets run on the server in float
without the KPU's limits (int8, ~210 KB, no upsampling). change.cc, the kmodel load and leakcam-ml/step7-change-kmodel/ go
from the board. What judges the nets now: the ML test sets and report (leakcam-ml/ML.txt 4.8 / 4.10, 4.11); the server's
check pipeline: tests/test152. The folder is kept for its record. Rerun nothing here unless the KPU comes back into
the product.

## Setup

n/a: retired (the test image with `leakcam_kputest` and the int8 kmodel: HISTORY.md).

## Needs (build features and dependencies)

n/a: retired. The product image needs no KPU driver, nncase runtime, AI2D or kmodel for the leak check any more.

## Steps

None (retired). The old steps: HISTORY.md.

## Pass

n/a: retired.

## Result

Retired 2026-11-17. Every measured figure (speed, threshold, what the KPU needed to run, temperatures, memory) is in
HISTORY.md, section "Superseded (2026-11-17, DESIGN.md 5.3.30)". The KPU current (+22 mA, test051) and the
DDR / heat runs that used `leakcam_kputest` as a load (test016, test025, test026) keep their figures.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> app init | n/a: retired (last values: HISTORY.md) | test022 | |
| This part's boot share | n/a: retired | - | |
| Test run time | n/a: retired | - | |
| Speed / rate against the top | n/a: retired (one distance 2.9 ms median on the KPU: HISTORY.md) | SPEEDS.txt | |
| Current idle / during | n/a: retired | floor (test031) | |
| Voltage under load (min) | n/a: retired | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: retired (no change net on the board) | - | |
| Per day | n/a: retired | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | n/a: retired | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | n/a: retired | no leak | |
| Image (sizes) | n/a: retired (the kmodel leaves the image) | minimal image (rule) | |
| Compile flags | n/a: retired | smallest code (rule) | |
| Features over the minimal image | n/a: retired; removes the nncase runtime and the kmodel from the product image | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: retired.

## Battery energy

n/a: retired. The energy of a check is now the upload's (tests/test102, test153).
