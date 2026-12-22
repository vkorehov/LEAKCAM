#!/usr/bin/env python3
"""test166: the photographer net sets the shot (DESIGN.md 5.3.21 "The photographer net").

User 2026-12-21: "try to get some integration with NN", "need to have camera control by photographer net".

Whatever the bench shows, leak checks in turn with `netctl=0` (the rules set the shot), `netctl=2` (the net sets the
LEDs on or off, the rules the rest), `netctl=3` (the net sets the blocks metered on too) and `netctl=7` (and the light
kind in the room's light), ROUNDS of each; `--modes` picks some of them (the hourly runs: 0,2,3,10). Checked: what the token names is what the net set (the console's "job: net sets ..." lines, the shot line's
netctl=, lamp=, led=, kinds=, each against the net's own answer mapped here a second time), with `netctl=0` nothing
of it; and the pictures the net set are usable against the rules' pictures of the same view (brightness, clipped
share, noise, edge). The comparison's numbers are the result: they decide what the net sets by default.
    tests/test166-photonet-shot-control/run.py [--modes 0,2,3,10]
"""
import argparse
import os
import re
import shutil
import statistics
import sys
import tempfile
import threading
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "test-runner"))
from harness import Run   # noqa: E402
from board import K230_PORT, cmd, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import LED_SET, SIM, lamp_bits, led_power, measure, shoot, shoot_set, shot_fields, sim_tokens   # noqa: E402

CHECK_S = 75
ROUNDS = 2
MODES = (0, 2, 3, 7, 10)                         # netctl=: 1 metering, 2 LEDs, 4 light kind, 8 exposure time (shot.h NET_*)
NEUTRAL = dict(lit="auto", target=105, tmax=66, ledpct=100, stack=1)
MEAN = (60, 160)                                 # a usable picture's room brightness: the target's own range (cap.h)
HALO_MORE = 0.02                                 # clipped share of the picture above the rules' picture's
NOISE_X = 1.5                                    # noise against the rules' picture's
EDGE_X = 0.8                                     # edge against the rules' picture's
GH, GW, PN = 3, 4, 3                             # the rules' blocks (flicker.h), the net's grid (photonet.h)
CON = re.compile(r"job: net cam(\d): white balance ([dmswc]{9}), exposure ([lbnmd]{9}), facing ([012]{9}), "
                 r"LEDs (\d+) %")
METER = re.compile(r"job: net sets cam(\d)'s metering: without blocks ([0-9a-f]{3}), room (\d+) \(the rules: "
                   r"([0-9a-f]{3}), (\d+)\)")
LEDS = re.compile(r"job: net sets the LEDs: (on|off) \(the rules: (on|off)\)")
TIME = re.compile(r"job: net sets the longest exposure: (\d+) ms")
checks = []
ap = argparse.ArgumentParser()
ap.add_argument("--modes", default=",".join(map(str, MODES)), help="the netctl= values, 0 (the rules) always first")
modes = tuple(int(m) for m in ap.parse_args().modes.split(","))
if modes[0] != 0 or len(modes) < 2 or not set(modes) <= set(MODES):
    ap.error(f"--modes: 0 first, then some of {MODES[1:]}")


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def net_block(r, k):
    """the net block a rules' block takes: the one its centre lies in (job.c net_blocks)"""
    return ((2 * r + 1) * PN // (2 * GH)) * PN + (2 * k + 1) * PN // (2 * GW)


def net_lamp(exposure, facing):
    """the blocks the net leaves out of the metering: facing full or the exposure profile lamp"""
    return sum(1 << (r * GW + k) for r in range(GH) for k in range(GW)
               if facing[net_block(r, k)] == "2" or exposure[net_block(r, k)] == "l")


def field(pic, key):
    m = re.search(r"\b" + key + r"=(\S+)", open(pic[:-4] + ".shot").read()) if os.path.exists(pic[:-4] + ".shot") else None
    return m.group(1) if m else None


r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test166-")
shots = []                                       # (mode, console text, [picture cam0, cam1], seconds)
sets = []                                        # per round: the sample set, the view at each power of LED_SET
try:
    cmd(r.fd, f"rm {SIM}", 1)
    for i in range(ROUNDS):
        sets.append(shoot_set(r.fd, dev, tmp, f"round{i}-set", dict(NEUTRAL, netctl=0), CHECK_S))
        log(f"round {i + 1} set:", ", ".join(f"{len(k)} pictures in {t:.1f} s" for k, _, t in sets[-1]))
        for mode in modes:
            sim_tokens(r.fd, dict(NEUTRAL, netctl=mode))
            text, stop = [], threading.Event()

            def reader():
                while not stop.is_set():
                    text.append(cmd(r.fd, None, 0.5))

            t = threading.Thread(target=reader)
            t.start()                            # before the check: the net's lines come during it
            try:
                kept, _, took = shoot(dev, tmp, f"round{i}-net{mode}", CHECK_S)
            finally:
                # the K230's lines reach the server after the pictures (the BL616 sends them once the check gives
                # the radio back): read on until the job's own end (2026-12-21: a check's net lines missed at 1.5 s)
                t_end = time.time()
                while "job: done" not in "".join(text) and time.time() - t_end < 30:
                    time.sleep(0.5)
                stop.set()
                t.join()
            con = "".join(text).replace("\x00", "")
            r.clog_write(f"round {i + 1} netctl={mode}", con)
            shots.append((mode, con, kept, took))
            log(f"round {i + 1} netctl={mode}: {took:.1f} s, {len(kept)} pictures;",
                " | ".join(m.group(0)[5:] for m in list(METER.finditer(con)) + list(LEDS.finditer(con))))
finally:
    cmd(r.fd, f"echo netctl=0 {SIM}", 1)         # the board left as the rules set it, whatever the default becomes
    check_answer(dev)

check(f"every check sent both pictures ({len(modes) * ROUNDS} checks)", all(len(k) == 2 for _, _, k, _ in shots),
      str([len(k) for _, _, k, _ in shots]))
powers = [[[led_power(f) if "led" in f else None for f in s] for _, s, _ in p] for p in sets]
check(f"every round's sample set: both cameras with the LEDs at {LED_SET} %", len(sets) == ROUNDS
      and all(p == [[pct] * 2 for pct in LED_SET] for p in powers), str(powers))
# the LEDs' power must show in the light, not only in the shot line: at 50 % less than at 100 % at the same exposure
# (2026-12-22: 10 to 100 % gave one and the same picture, led.h LED_SHUTDOWN_US). Judged where the LEDs add at least
# 30 % to the room's light. 75 % is not judged: the driver's current limit comes at ~70 % (tests/test009)
dimmed = []
for p in sets:
    if any(len(k) != 2 for k, _, _ in p):
        continue
    for c in (0, 1):
        light = {pct: float(((np.asarray(Image.open(k[c]).convert("L").resize((224, 168)), float) / 255) ** 2.2).mean()
                            / (s[c]["time"] * s[c]["gain"])) for pct, (k, s, _) in zip(LED_SET, p)}
        if light[100] >= 1.3 * light[0]:
            dimmed.append(round((light[50] - light[0]) / (light[100] - light[0]), 2))
check("the LEDs at 50 % give 30-85 % of their light at 100 %", all(0.3 <= d <= 0.85 for d in dimmed),
      str(dimmed) if dimmed else "not judged: the room's light hides the LEDs")
# every lit picture lit whole: its rows' light against the median of the camera's lit pictures at the same power, the top
# third against the bottom third (2026-12-22: 3 of 8 kept a frame exposed while the LEDs came on, the top half dark)
part, lit_n = [], 0
for c in (0, 1):
    rows = {}
    for kept, fields in [(k, s) for p in sets for k, s, _ in p] + [(k, None) for _, _, k, _ in shots]:
        if len(kept) != 2:
            continue
        f = fields[c] if fields else shot_fields(open(kept[c][:-4] + ".shot").read())
        if led_power(f):
            a = (np.asarray(Image.open(kept[c]).convert("L").resize((4, 6), Image.BOX), float) / 255) ** 2.2
            rows.setdefault(led_power(f), []).append((os.path.basename(kept[c]), a.mean(1) / (f["time"] * f["gain"])))
    for same in rows.values():
        lit_n += len(same)
        ref = np.median([v for _, v in same], 0)
        part += [n for n, v in same if (v / ref)[:2].mean() < 0.8 * (v / ref)[-2:].mean()]
check(f"every lit picture is lit whole, top to bottom ({lit_n} pictures)", not part, str(part))
done = [s for s in shots if len(s[2]) == 2]
check("every picture's shot line says the netctl= that was asked",
      all(field(p, "netctl") == str(m) for m, _, k, _ in done for p in k),
      str([(m, [field(p, "netctl") for p in k]) for m, _, k, _ in done]))
rules = [s for s in done if s[0] == 0]
check("netctl=0: the net sets nothing (no \"net sets\" line), it still answers",
      rules and all(not METER.search(c) and not LEDS.search(c) and len(CON.findall(c)) == 2 for _, c, _, _ in rules))
facts = []
for mode in modes[1:]:
    ok_meter, ok_led, ok_kind, said = [], [], [], []
    for m, con, kept, _ in done:
        if m != mode:
            continue
        net = {int(g[0]): g[1:] for g in CON.findall(con)}
        meter = {int(g[0]): g[1:] for g in METER.findall(con)}
        leds = LEDS.search(con)
        want_leds = any(int(v[3]) > 0 for v in net.values())
        for c, p in enumerate(kept):
            want = net_lamp(net[c][1], net[c][2]) if c in net else -1
            # the rules' metering (netctl=2): no "net sets" line for it
            ok_meter.append(c in meter and int(meter[c][0], 16) == want and lamp_bits(p) == want if mode & 1
                            else c not in meter)
            lit = float(field(p, "led") or 0) > 0
            ok_led.append(bool(leds) and (leds.group(1) == "on") == want_leds and lit == want_leds)
            kinds = field(p, "kinds") or ""
            named = [(r_ * GW + k, net[c][0][net_block(r_, k)]) for r_ in range(GH) for k in range(GW)
                     if c in net and net[c][0][net_block(r_, k)] in "swc"]
            ok_kind.append(lit or (len(kinds) == GH * GW and all(kinds[b] == w for b, w in named)))
            if leds:
                blocks = (f"blocks {meter[c][0]} (rules {meter[c][2]}), room {meter[c][1]} (rules {meter[c][3]})"
                          if c in meter else f"blocks {lamp_bits(p):03x} (the rules')")
                said.append(f"cam{c} {blocks}, LEDs {leds.group(1)} (rules {leds.group(2)}), kinds {kinds}")
    check(f"netctl={mode}: the blocks metered on are the {'net' if mode & 1 else 'rules'}'s (console"
          f"{', the shot line lamp=' if mode & 1 else ''})",
          ok_meter and all(ok_meter), str(ok_meter))
    check(f"netctl={mode}: the LEDs are on exactly when the net asks for them on either camera (console, led=)",
          ok_led and all(ok_led), str(ok_led))
    if mode & 4:
        check(f"netctl={mode}: in the room's light every block the net names daylight, warm or cold has that kind "
              f"(kinds=)", ok_kind and all(ok_kind), str(ok_kind))
    if mode & 8:
        # one limit for both cameras, the longer of their two answers; the exposure's time reaches it when it needs more
        ok_time = []
        for m, con, kept, _ in done:
            if m == mode:
                want, set_ms = max(int(field(p, "netms") or 0) for p in kept), TIME.search(con)
                took = [float(field(p, "time") or 0) for p in kept]
                gains = [float(field(p, "gain") or 0) for p in kept]
                ok_time.append(bool(set_ms) and int(set_ms.group(1)) == want and max(took) <= want + 1
                               and all(g < 1.01 or abs(t - want) < 1 for t, g in zip(took, gains)))
        check(f"netctl={mode}: the longest exposure is the net's (console, time= gain=)", ok_time and all(ok_time), str(ok_time))
    facts.append(f"netctl={mode}: " + "; ".join(said[-2:]))

# the pictures: each camera's mean over the rounds, the net's against the rules'
# the same area for all of a camera's pictures: without every block any of them was metered without. Each with its own
# lamp= left the window out of the rules' pictures only, and the net's looked sharper and richer in contrast for it
# (2026-12-22, the first daylight runs)
table = {}
skip = {}
for _, _, kept, _ in done:
    for c, p in enumerate(kept):
        skip[c] = skip.get(c, 0) | lamp_bits(p)
for m, _, kept, _ in done:
    for c, p in enumerate(kept):
        v = measure(p, skip[c])
        v["led"] = float(field(p, "led") or 0) > 0
        v["exp"] = float(field(p, "time") or 0) * float(field(p, "gain") or 0)
        table.setdefault((m, c), []).append(v)
mean = {k: {q: statistics.mean(x[q] for x in v) for q in ("mean", "halo", "noise", "edge", "contrast", "rg", "bg", "exp")}
        for k, v in table.items()}
lit = {k: sum(x["led"] for x in v) for k, v in table.items()}
rows = []
for (m, c), v in sorted(mean.items()):
    rows.append(f"netctl={m} cam{c}: LEDs in {lit[(m, c)]}/{len(table[(m, c)])}, exposure {v['exp']:.0f} ms x gain, "
                f"brightness {v['mean']:.0f}, clipped {100 * v['halo']:.2f} %, noise {v['noise']:.2f}, edge "
                f"{v['edge']:.1f}, contrast {v['contrast']:.0f}, R/G {v['rg']:.2f}, B/G {v['bg']:.2f}")
    log(rows[-1])
for mode in modes[1:]:
    for c in (0, 1):
        a, b = mean.get((mode, c)), mean.get((0, c))
        if not a or not b:
            check(f"netctl={mode} cam{c}: pictures to compare", False)
            continue
        check(f"netctl={mode} cam{c}: usable against the rules' picture: brightness {MEAN[0]}-{MEAN[1]}, clipped at "
              f"most +{100 * HALO_MORE:.0f} %, noise at most x{NOISE_X}, edge at least x{EDGE_X}",
              MEAN[0] <= a["mean"] <= MEAN[1] and a["halo"] <= b["halo"] + HALO_MORE
              and a["noise"] <= NOISE_X * b["noise"] and a["edge"] >= EDGE_X * b["edge"],
              f"brightness {a['mean']:.0f} (rules {b['mean']:.0f}), clipped {100 * a['halo']:.2f} % "
              f"({100 * b['halo']:.2f}), noise {a['noise']:.2f} ({b['noise']:.2f}), edge {a['edge']:.1f} "
              f"({b['edge']:.1f})")
times = [t for *_, t in shots]
r.values["Test run time"] = f"{time.time() - r.t0:.0f} s automated (run.py, {r.date}), no setup"
r.values["Net against the rules"] = " | ".join(rows)
r.values["Speed / rate against the top"] = f"a check {min(times):.1f}-{max(times):.1f} s ({len(times)} checks)"
keep = os.path.join(HERE, "last-run")
shutil.rmtree(keep, ignore_errors=True)
shutil.copytree(tmp, keep)                       # the pictures of the last run, to look at (git-ignored)
shutil.rmtree(tmp, ignore_errors=True)
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass; " + "; ".join(facts) + ". " + " | ".join(rows) + "."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
