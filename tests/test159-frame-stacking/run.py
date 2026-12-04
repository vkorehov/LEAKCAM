#!/usr/bin/env python3
"""test159: several short frames averaged per shot (DESIGN.md 5.3.21 "Several short frames"; the K230 token stack=).

User 2026-11-19: "very good points add to design and implement test cases for this". The same scene, the same
setting, one frame against 4 and 8 averaged: the grain must fall by about 1 / sqrt(N) and the sharpness stay. The
room's light at 66 ms (gain up to 8: the grainiest case of the window sweep, test158) and the LEDs at 66 ms. The
server's answer mocked; the pictures measured on the room's blocks (pictures.py), then deleted.
    tests/test159-frame-stacking/run.py
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "test-runner"))
from harness import Run   # noqa: E402
from board import K230_PORT, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import lamp_bits, measure, shoot, sim_tokens   # noqa: E402

CHECK_S = 75
CASES = [("room", 1), ("room", 4), ("room", 8), ("led", 1), ("led", 4)]
NEUTRAL = dict(lit="auto", target=105, tmax=66, ledpct=100, stack=1)     # the defaults again at the end (job.c)
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test159-")
got = {}
try:
    for lit, k in CASES:
        sim_tokens(r.fd, dict(lit=lit, target=105, tmax=66, ledpct=100, stack=k))
        pics, shots, took = shoot(dev, tmp, f"{lit}{k}", CHECK_S)
        if not pics:
            log(lit, k, "no pictures")
            continue
        got[(lit, k)] = ([measure(p, lamp_bits(p)) for p in pics], shots, took)
        log(lit, f"stack {k}", [f"cam{c} noise {m['noise']:.3f} edge {m['edge']:.2f} mean {m['mean']:.0f}"
                                for c, m in enumerate(got[(lit, k)][0])],
            [{f: sh.get(f) for f in ("time", "gain", "led", "stack")} for sh in shots], f"{took:.1f} s")
finally:
    sim_tokens(r.fd, NEUTRAL)
    check_answer(dev)
    shutil.rmtree(tmp, ignore_errors=True)      # nothing left behind (user 2026-11-19: "always cleanup")
check("every case gave both pictures", len(got) == len(CASES), f"{len(got)} of {len(CASES)}")
for (lit, k), (ms, shots, took) in sorted(got.items()):
    check(f"{lit} stack {k}: the shot line says stack={k}", all(sh.get("stack") == k for sh in shots),
          str([sh.get("stack") for sh in shots]))
    one = got.get((lit, 1))
    if k == 1 or not one:
        continue
    for c in (0, 1):
        n1, nk = one[0][c]["noise"], ms[c]["noise"]
        e1, ek = one[0][c]["edge"], ms[c]["edge"]
        # 1 / sqrt(k) with room: the ISP's own denoise and the measure's floor (a soft picture also reads low)
        check(f"{lit} cam{c}: {k} frames, less grain", nk <= n1 * (1.3 / k ** 0.5),
              f"noise {nk:.3f} vs {n1:.3f} (1/sqrt({k}) = {1 / k ** 0.5:.2f}, x{nk / max(n1, 1e-6):.2f})")
        check(f"{lit} cam{c}: {k} frames, as sharp", ek >= 0.85 * e1, f"edge {ek:.2f} vs {e1:.2f}")
for lit in ("room", "led"):
    for k in (4, 8):
        if (lit, 1) in got and (lit, k) in got:
            r.set(f"Check time, {lit} {k} frames", f"{got[(lit, k)][2]:.1f} s against {got[(lit, 1)][2]:.1f} s")
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated, {len(CASES)} checks")
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
