#!/usr/bin/env python3
"""test167: the best shot settings for every light and distance, one case at a time, the light and the distance set by hand
(user 2026-12-22: "sweeps of perfect settings for each conditions", "lets try getting this conditions by my hands").

    run.py --list                 the 36 cases, which are done
    run.py --case dark-200        one case: a look at the light first (is it what the case asks?), then the sweep
    run.py --case dark-200 --look the look only, to place the lamp
    ... --rehearsal               a try with the unit not assembled: kept in rehearsal/, never a sample
Over Wi-Fi, no cable: LEAKCAM_LINK=wifi LEAKCAM_PHONE=0. The pictures: cells/<case>/ (README.md).
"""
import argparse
import fcntl
import glob
import os
import re
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "tools", d) for d in ("power-bringup", "test-runner")]
import board  # noqa: E402
import phone  # noqa: E402
from pictures import lamp_bits, measure, shoot, sim_tokens  # noqa: E402

LIGHTS = {"dark": "all lamps off, curtains shut",
          "side-hard": "one bare lamp level with the unit, to the side of the view, 1-2 m from the target: sharp shadows",
          "side-soft": "the same lamp through white cloth or paper, or bounced off a side wall: soft shadows",
          "even-soft": "the lamp bounced off the wall behind the unit, or two soft lamps left and right alike",
          "day-side": "lamps off, one window to the side of the view",
          "day-even": "lamps off, curtains open, the window behind the unit or an overcast sky: the target lit evenly"}
THROWS = (20, 50, 100, 150, 200, 250)            # cm, lens to the target
CASES = [f"{lt}-{t:03d}" for t in THROWS for lt in LIGHTS]
NEUTRAL = dict(lit="auto", ledpct=100, tmax=66, target=105)
NOISE_OK, EDGE_OK, CLIP_OK, MEAN_OK = 0.15, 0.90, 0.01, (90, 125)     # provisional, from the dark room (test166)
EQUAL = 0.1                                      # faults this close are equal: one repeat differs by as much
SIDE, EVEN = 2.0, 1.4                            # left : right light of a side case at least, of an even one at most
CELLS = os.path.join(HERE, "cells")


def setting(led, ms, target=105):
    return dict(lit="led" if led else "room", ledpct=led or 100, tmax=ms, target=target)


def name(s):
    return f"y{s['target']}-ms{s['tmax']:03d}"


def sides(pic):
    """the brighter side's light over the other's (linear, the outer thirds; left/right and top/bottom, the larger)"""
    a = (np.asarray(Image.open(pic).convert("L").resize((48, 36), Image.BOX), float) / 255) ** 2.2 + 1e-4
    lr, tb = a[:, :16].mean() / a[:, 32:].mean(), a[:12].mean() / a[24:].mean()
    return max(lr, 1 / lr, tb, 1 / tb)


def light_ok(light, shots, ratio):
    room = max(s["mean"] for s in shots)
    if light == "dark":
        return room < 20, f"without LEDs the picture's brightness is {room:.0f} (dark: under 20)"
    if room < 20:
        return False, f"too dark for this case: brightness {room:.0f} at the longest exposure"
    if light.endswith("even") or light.startswith("even"):
        return min(ratio) <= EVEN, f"side to side {ratio[0]:.1f} / {ratio[1]:.1f} : 1 (even: one camera at most {EVEN})"
    return max(ratio) >= SIDE, f"side to side {ratio[0]:.1f} / {ratio[1]:.1f} : 1 (from the side: one camera at least {SIDE})"


def judge(rows):
    """per setting its faults over both cameras, then the LEDs' time: the best is the one with the least fault, among
    equals the least LED light (fewer shadows, less energy), then the least noise"""
    best_edge = [max(r["m"][c]["edge"] for r in rows if r["m"][c]["mean"] > 40) if
                 any(r["m"][c]["mean"] > 40 for r in rows) else 1.0 for c in (0, 1)]
    for r in rows:
        f = 0.0
        for c in (0, 1):
            m = r["m"][c]
            f += max(0, m["noise"] - NOISE_OK) / NOISE_OK + max(0, EDGE_OK - m["edge"] / best_edge[c]) * 5
            f += max(0, m["halo"] - CLIP_OK) * 50 + max(0, MEAN_OK[0] - m["mean"], m["mean"] - MEAN_OK[1]) / 10
        r["fault"] = f
    least = min(r["fault"] for r in rows)
    return min((r for r in rows if r["fault"] <= least + EQUAL),
               key=lambda r: (r["led_ms"] * r["led"], sum(m["noise"] for m in r["m"])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--case", choices=CASES)
    ap.add_argument("--look", action="store_true")
    ap.add_argument("--rehearsal", action="store_true", help="not the assembled unit: kept in rehearsal/, no sample")
    ap.add_argument("--anyway", action="store_true", help="sweep though the light is not what the case asks")
    a = ap.parse_args()
    if a.list or not a.case:
        for c in CASES:
            done = os.path.exists(os.path.join(CELLS, c, "best.txt"))
            print(f"{'done' if done else '    '}  {c:14} {int(c[-3:]) / 100:.1f} m, {LIGHTS[c[:-4]]}")
        return
    light, d = a.case[:-4], os.path.join(os.path.join(HERE, "rehearsal") if a.rehearsal else CELLS, a.case)
    if glob.glob(os.path.join(d, "*.jpg")) and not a.look:
        ap.error(f"{d} holds pictures already: move it away to take the case again")
    lock = open("/tmp/leakcam-test166.lock", "w")    # the hourly run's: one user of the board at a time
    fcntl.flock(lock, fcntl.LOCK_EX)
    os.makedirs(d, exist_ok=True)
    dev, t0, rows = board.BENCH_BOARD, time.time(), []
    phone.check_answer(dev, -1, 60)                  # mocked: a judged check would open a leak
    fd = board.k230()

    def take(led, ms, target=105):
        s = setting(led, ms, target)
        sim_tokens(fd, s)
        kept, shots, _ = shoot(dev, d, name(s), 40)
        if len(kept) != 2:
            print(f"LED {led} % {name(s)}: no pictures", flush=True)
            return None
        r = dict(led=led, s=s, led_ms=max(x["led"] for x in shots), shots=shots, pics=kept,
                 m=[measure(p, lamp_bits(p)) for p in kept])
        rows.append(r)
        print(f"LED {led:3} % {name(s)}: " + " | ".join(
            f"cam{c} {x['time']:.0f} ms x {x['gain']:.1f}, brightness {m['mean']:.0f}, noise {m['noise']:.2f}, edge "
            f"{m['edge']:.1f}, clipped {100 * m['halo']:.1f} %" for c, (x, m) in enumerate(zip(shots, r["m"]))), flush=True)
        return r

    try:
        look = take(0, 264)
        if not look:
            raise SystemExit("the board sent no pictures")
        ok, why = light_ok(light, look["shots"], [sides(p) for p in look["pics"]])
        print(f"LIGHT {'ok' if ok else 'NOT YET'}: {a.case}: {why}", flush=True)
        if a.look or not (ok or a.anyway):
            for p in look["pics"]:                   # a look is no sample: only a whole case is kept
                os.remove(p)
                os.remove(p[:-4] + ".shot")
            return
        for led, ms in ((0, 66), (50, 66), (75, 66), (100, 66), (50, 264), (75, 264), (100, 264)):
            if led or light != "dark":               # a dark room without LEDs: the look is enough
                take(led, ms)
        best = judge(rows)
        take(best["led"], 132)
        for target in (90, 120):
            take(best["led"], best["s"]["tmax"], target)
        best = judge(rows)
        line = (f"led={best['led']} tmax={best['s']['tmax']} target={best['s']['target']} fault={best['fault']:.2f} "
                f"ledms={best['led_ms']:.0f}")
        open(os.path.join(d, "best.txt"), "w").write(line + "\n")
        print(f"BEST {a.case}: {line}; {len(rows)} settings in {time.time() - t0:.0f} s", flush=True)
    finally:
        sim_tokens(fd, NEUTRAL)
        phone.check_answer(dev)


if __name__ == "__main__":
    main()
