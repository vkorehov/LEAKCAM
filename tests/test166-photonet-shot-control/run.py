#!/usr/bin/env python3
"""test166: the photographer net sets the shot (DESIGN.md 5.3.21 "The photographer net").

User 2026-12-21: "try to get some integration with NN", "need to have camera control by photographer net".

Whatever the bench shows, leak checks in turn with `netctl=0` (the rules set the shot), `netctl=3` (the net sets
the blocks metered on and the LEDs on or off) and `netctl=7` (and the light kind in the room's light), ROUNDS of
each. Checked: what the token names is what the net set (the console's "job: net sets ..." lines, the shot line's
netctl=, lamp=, led=, kinds=, each against the net's own answer mapped here a second time), with `netctl=0` nothing
of it; and the pictures the net set are usable against the rules' pictures of the same view (brightness, clipped
share, noise, edge). The comparison's numbers are the result: they decide what the net sets by default.
    tests/test166-photonet-shot-control/run.py
"""
import os
import re
import shutil
import statistics
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "test-runner"))
from harness import Run   # noqa: E402
from board import K230_PORT, cmd, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import SIM, lamp_bits, measure, shoot, sim_tokens   # noqa: E402

CHECK_S = 75
ROUNDS = 2
MODES = (0, 3, 7)                                # netctl=: 1 metering, 2 LEDs, 4 light kind (shot.h NET_*)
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
checks = []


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
try:
    cmd(r.fd, f"rm {SIM}", 1)
    for i in range(ROUNDS):
        for mode in MODES:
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

check(f"every check sent both pictures ({len(MODES) * ROUNDS} checks)", all(len(k) == 2 for _, _, k, _ in shots),
      str([len(k) for _, _, k, _ in shots]))
done = [s for s in shots if len(s[2]) == 2]
check("every picture's shot line says the netctl= that was asked",
      all(field(p, "netctl") == str(m) for m, _, k, _ in done for p in k),
      str([(m, [field(p, "netctl") for p in k]) for m, _, k, _ in done]))
rules = [s for s in done if s[0] == 0]
check("netctl=0: the net sets nothing (no \"net sets\" line), it still answers",
      rules and all(not METER.search(c) and not LEDS.search(c) and len(CON.findall(c)) == 2 for _, c, _, _ in rules))
facts = []
for mode in MODES[1:]:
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
            ok_meter.append(c in meter and int(meter[c][0], 16) == want and lamp_bits(p) == want)
            lit = float(field(p, "led") or 0) > 0
            ok_led.append(bool(leds) and (leds.group(1) == "on") == want_leds and lit == want_leds)
            kinds = field(p, "kinds") or ""
            named = [(r_ * GW + k, net[c][0][net_block(r_, k)]) for r_ in range(GH) for k in range(GW)
                     if c in net and net[c][0][net_block(r_, k)] in "swc"]
            ok_kind.append(lit or (len(kinds) == GH * GW and all(kinds[b] == w for b, w in named)))
            if c in meter and leds:
                said.append(f"cam{c} blocks {meter[c][0]} (rules {meter[c][2]}), room {meter[c][1]} (rules "
                            f"{meter[c][3]}), LEDs {leds.group(1)} (rules {leds.group(2)}), kinds {kinds}")
    check(f"netctl={mode}: the blocks metered on are the net's (console, the shot line's lamp=)",
          ok_meter and all(ok_meter), str(ok_meter))
    check(f"netctl={mode}: the LEDs are on exactly when the net asks for them on either camera (console, led=)",
          ok_led and all(ok_led), str(ok_led))
    if mode & 4:
        check(f"netctl={mode}: in the room's light every block the net names daylight, warm or cold has that kind "
              f"(kinds=)", ok_kind and all(ok_kind), str(ok_kind))
    facts.append(f"netctl={mode}: " + "; ".join(said[-2:]))

# the pictures: each camera's mean over the rounds, the net's against the rules'
table = {}
for m, _, kept, _ in done:
    for c, p in enumerate(kept):
        v = measure(p, lamp_bits(p))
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
for mode in MODES[1:]:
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
