#!/usr/bin/env python3
"""test164: the photographer net judges the light on the board (DESIGN.md 5.3.21 "The photographer net").

User 2026-12-20: "do damn light judging", "and white balance and exposure", "we need to pass as much metadata and
metrics using headers to server as possible".

Whatever the bench shows, four leak checks in a row with the neutral settings. Each check: the net runs on both
cameras' probe frames on the KPU, says per block of its 3 x 3 grid the white-balance kind, the exposure profile and
the facing, and the LED power; the answer is on the console and in each picture's X-Cam<N>-Shot header. Checked:
the answers are there and well formed, the header says what the console said, an inference is fast, an unchanged
view probed at (nearly) the same exposure gets (nearly) the same answer (the first check after a flash probes at
the 10 ms default and is not compared: README Open). Reported, not judged: how the net's main white-balance kind compares
with the rules' main kind (lightmap.c), which still sets the shot.
    tests/test164-photonet-light-judging/run.py
"""
import collections
import os
import re
import shutil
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
from pictures import SIM, shoot, sim_tokens   # noqa: E402

CHECK_S = 75
ROUNDS = 4
NET_US = 200000                                  # an inference above it: layers fell off the KPU (tests/test013)
SAME_EXP = 1.5                                   # probes whose exposures are within this factor are compared
NEUTRAL = dict(lit="auto", target=105, tmax=66, ledpct=100, stack=1)
NAMES = {"d": "dark", "m": "dim", "s": "daylight", "w": "warm", "c": "cold"}
CON = re.compile(r"job: net cam(\d): white balance ([dmswc]{9}), exposure ([lbnmd]{9}), facing ([012]{9}), "
                 r"LEDs (\d+) %, time \d+ ms \((\d+) us\)")
HDR = re.compile(r"netwb=([dmswc]{9}) netexp=([lbnmd]{9}) netface=([012]{9}) netled=(\d+) netms=\d+ netus=(\d+)")
RULE = re.compile(r"job: light cam(\d): probe ([\d.]+) ms[^\n]*kinds (\w+), lamps (\w+), main (\w+)")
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
tmp = tempfile.mkdtemp(prefix="test164-")
rounds = []                                      # per check: (console answers {cam: tuple}, header answers, rules, s)
try:
    cmd(r.fd, f"rm {SIM}", 1)
    sim_tokens(r.fd, NEUTRAL)
    for i in range(ROUNDS):
        text, stop = [], threading.Event()

        def reader():
            while not stop.is_set():
                text.append(cmd(r.fd, None, 0.5))

        t = threading.Thread(target=reader)
        t.start()                                # before the check: the net's lines come during it
        try:
            kept, _, took = shoot(dev, tmp, f"round{i}", CHECK_S)
        finally:
            time.sleep(1.5)
            stop.set()
            t.join()
        con = "".join(text).replace("\x00", "")
        r.clog_write(f"check {i + 1}", con)
        said = {int(m.group(1)): m.groups()[1:] for m in CON.finditer(con)}
        hdr = {}
        for c, p in enumerate(kept):
            sh = p[:-4] + ".shot"
            m = HDR.search(open(sh).read()) if os.path.exists(sh) else None
            if m:
                hdr[c] = m.groups()
        rules = {int(m.group(1)): m.groups()[1:] for m in RULE.finditer(con)}
        rounds.append((said, hdr, rules, took, "net: not loaded" in con or "net cam" in con and "FAILED" in con))
        log(f"check {i + 1}: {took:.1f} s; net", said, "rules", rules)
finally:
    check_answer(dev)

check("every check: the net answered for both cameras (console)", all(set(s) == {0, 1} for s, *_ in rounds),
      str([sorted(s) for s, *_ in rounds]))
check("no check: the net failed to load or to run", not any(bad for *_, bad in rounds))
check("every picture's shot header carries the net's answer, the same as the console's",
      all(h == s and len(h) == 2 for s, h, *_ in rounds),
      str([{c: "same" if h.get(c) == s.get(c) else "differs" for c in (0, 1)} for s, h, *_ in rounds]))
times = [int(v[4]) for s, *_ in rounds for v in s.values()]
check(f"an inference takes under {NET_US // 1000} ms", times and max(times) < NET_US, f"{times} us")
facts = []
for c in (0, 1):
    got = [(s[c], float(ru[c][0])) for s, _, ru, *_ in rounds if c in s and c in ru]
    if len(got) != ROUNDS:
        continue
    pairs = [(a, b) for (a, ea), (b, eb) in zip(got, got[1:]) if max(ea, eb) <= SAME_EXP * min(ea, eb)]
    moved = {k: max([sum(x != y for x, y in zip(a[j], b[j])) for a, b in pairs] or [9])
             for j, k in enumerate(("white balance", "exposure", "facing"))}
    exps = [e for _, e in got]
    leds = [int(g[3]) for g, _ in got]
    check(f"cam{c}: checks in a row with the same probe exposure get the same answer (at least 2 such pairs, at "
          f"most 1 of 9 blocks differs per part)", len(pairs) >= 2 and max(moved.values()) <= 1,
          f"{len(pairs)} pairs, blocks that differ {moved}, probes {exps} ms, LEDs {leds} %")
    last = got[-1][0]
    main = collections.Counter(last[0]).most_common(1)[0][0]
    rule = rounds[-1][2].get(c, ("?",) * 4)
    facts.append(f"cam{c}: net white balance {last[0]} (main {NAMES[main]}), exposure {last[1]}, facing {last[2]}, "
                 f"LEDs {leds[-1]} %; rules: kinds {rule[1]}, lamps {rule[2]}, main {rule[3]}; first check (probe "
                 f"{exps[0]:.0f} ms): net white balance {got[0][0][0]}")
    log(facts[-1])
check("both cameras answered in every check (the comparison with the rules is reported)", len(facts) == 2,
      "; ".join(facts))
r.values["Test run time"] = f"{time.time() - r.t0:.0f} s automated (run.py, {r.date}), no setup"
r.values["Net against the rules"] = "; ".join(facts)
r.values["Speed / rate against the top"] = (f"an inference {min(times)}-{max(times)} us on the KPU ({len(times)} "
                                              f"runs); a check {min(x[3] for x in rounds):.1f}-"
                                              f"{max(x[3] for x in rounds):.1f} s") if times else "MISSING: no run"
shutil.rmtree(tmp, ignore_errors=True)
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass; {'; '.join(facts)}."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
