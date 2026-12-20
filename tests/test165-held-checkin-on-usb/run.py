#!/usr/bin/env python3
"""test165: on USB power the board hears from the server within seconds: the held check-in (DESIGN.md 5.3.12
"Commands at once on USB power").

User 2026-12-20: "on USB power ... always using streaming commands from HTTP from server", "it doesnt make sense to
poll 1 minute", "WIFI should have fast turnaround so on USB i want to have it long polling instead of 1 min poll".

The board on USB power, the full firmware, its check-in interval 60 s. A setting changed at the server (the
check-in interval, by PUT, with no `presence now`) must reach the board in seconds, not at the next interval; a
leak check started in the middle of a hold must get the radio and upload; the hold must be back after it.
    tests/test165-held-checkin-on-usb/run.py
"""
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "test-runner"))
from harness import Run   # noqa: E402
from board import bl, log   # noqa: E402
from phone import SERVER, board_checkin, board_id, firmware   # noqa: E402

TOLD_S = 10            # a change must be on the board within it (the user's wait); measured ~2-4 s
CHECK_S = 75           # leak_check.c JOB_MAX_MS
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def put_checkin(dev, s):
    """the interval at the server only: phone.intervals() also asks the board for a check-in now, which this test
    must not do"""
    req = urllib.request.Request(f"{SERVER}/v1/devices/{dev}/intervals", method="PUT",
                                 data=json.dumps({"checkin": s, "leakcheck": 0}).encode())
    urllib.request.urlopen(req, timeout=10).read()


def told(dev, s):
    """seconds until the board's own check-in interval is s after the server was told, None: not in 2 x TOLD_S"""
    put_checkin(dev, s)
    t0 = time.time()
    while time.time() - t0 < 2 * TOLD_S:
        if board_checkin() == s:
            return time.time() - t0
        time.sleep(0.3)
    return None


def metric(name):
    m = re.search(rf"[&:? ]{name}=([^&\s]*)", bl("metrics", 2, r"kver="))
    return m.group(1) if m else ""


r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
if metric("chg") != "1":
    r.finish("not run: the board is not on USB power", False, switch_off=False)
    sys.exit(1)
times = []
try:
    put_checkin(dev, 60)
    bl("presence now", 1)                        # the start state: told 60 s, the next check-ins held
    t0 = time.time()
    while board_checkin() != 60 and time.time() - t0 < 30:
        time.sleep(0.5)
    time.sleep(8)                                # the check-in after it is the first held one: let it start
    for s in (61, 62, 60):
        t = told(dev, s)
        times.append(t)
        check(f"interval {s} s set at the server is on the board within {TOLD_S} s, with no check-in asked",
              t is not None and t <= TOLD_S, "not taken" if t is None else f"{t:.1f} s")
        time.sleep(6)                            # the next hold running before the next change
    fails0 = metric("fails")
    before = metric("jago")
    bl("leak check", 2)                          # in the middle of a hold: it must give the radio up
    t0, job = time.time(), ""
    while time.time() - t0 < CHECK_S:
        time.sleep(2)
        age = metric("jago")
        if age.isdigit() and (not before.isdigit() or int(age) < int(before)) and int(age) < time.time() - t0 + 3:
            job = metric("job")
            break
    took = time.time() - t0
    check("a leak check started during a hold uploads both pictures", job.startswith("sent,sent"),
          f"job {job or 'no DONE'} after {took:.0f} s")
    time.sleep(8)
    t = told(dev, 61)
    times.append(t)
    check(f"after the leak check the hold is back: a change is on the board within {TOLD_S} s",
          t is not None and t <= TOLD_S, "not taken" if t is None else f"{t:.1f} s")
    check("no check-in failed during the run", metric("fails") == fails0, f"fails {fails0} -> {metric('fails')}")
finally:
    put_checkin(dev, 60)
got = [t for t in times if t is not None]
r.values["Test run time"] = f"{time.time() - r.t0:.0f} s automated (run.py, {r.date}), no setup"
r.values["Speed / rate against the top"] = (f"a server change on the board in {min(got):.1f}-{max(got):.1f} s "
                                              f"({len(got)} changes; 60 s check-in interval)") if got else \
    "MISSING: no change reached the board"
failed = [c for c in checks if not c[1]]
summary = (f"{len(checks) - len(failed)}/{len(checks)} checks pass; a change at the server reached the board in "
           + (f"{min(got):.1f}-{max(got):.1f} s" if got else "no case") + " (check-in interval 60 s).")
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
