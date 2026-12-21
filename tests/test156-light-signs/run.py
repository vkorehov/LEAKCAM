#!/usr/bin/env python3
"""test156: the room's light signs per block (DESIGN.md 5.3.21; README.md).
    tests/test156-light-signs/run.py --host     flicker.c on made frames (this machine, no board)
    tests/test156-light-signs/run.py            the board in the dark room (automatic)
The hand steps (lamps, daylight) are listed in README.md and come with the K230 probe's integration.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "..", "firmware", "k230_app", "common")
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "test-runner"))
checks = []


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def host():
    exe = os.path.join(tempfile.mkdtemp(prefix="test156-"), "flicker_host")
    cc = subprocess.run(["gcc", "-Wall", "-Wextra", "-O2", "-I" + APP, "-o", exe,
                         os.path.join(HERE, "host", "flicker_host.c"), os.path.join(APP, "flicker.c"), "-lm"],
                        capture_output=True, text=True)
    check("host: flicker.c builds, no warning", cc.returncode == 0 and not cc.stderr.strip(), cc.stderr.strip()[:200])
    if cc.returncode:
        return
    out = subprocess.run([exe], capture_output=True, text=True, timeout=60).stdout
    for m in re.finditer(r"^CHECK (pass|FAIL) (.*?): (.*)$", out, re.M):
        check("host: " + m.group(2), m.group(1) == "pass", m.group(3))


if "--host" in sys.argv:
    host()
    sys.exit(1 if [c for c in checks if not c[1]] else 0)

# --- the board, the dark room --------------------------------------------------------------------------------------
from harness import Run, bl   # noqa: E402
from board import K230_PORT, cmd, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import fetch, newest   # noqa: E402

r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test156-")
rows, probe_ms = [], []
try:
    for i in range(3):
        before = newest(dev)                    # only this check's pictures count (2026-11-19: the first check after
        bl("leak check", 90, r"leak: DONE [^\n]*\n")   # a flash sent none, older ones were measured)
        k = re.sub(r"\x1b\[[0-9;]*m|\x00", "", cmd(r.fd, None, 2))
        r.console += k
        m = re.search(r"job: flicker: ([^\n]*?) in (\d+) ms", k)
        probe_ms += [int(m.group(2))] if m else []
        t_up = time.time()                      # this check's pictures may land after DONE: wait for them (at most 15 s)
        while newest(dev) == before and time.time() - t_up < 15:
            time.sleep(0.5)
        _, shots = fetch(dev, tmp, before)
        rows.append(shots)
        log(f"check {i + 1}", m.group(1) if m else "no flicker line", [{x: s.get(x) for x in ("profile", "flk", "fhz")}
                                                                         for s in shots])
finally:
    check_answer(dev)
    shutil.rmtree(tmp, ignore_errors=True)  # nothing left behind (user 2026-11-19: "always cleanup")
check("every check sent its pictures", all(len(sh) == 2 for sh in rows), str([len(sh) for sh in rows]))
# both need the pictures: with none, all() over nothing passed them (2026-11-19, [0, 0, 0] pictures and both "pass")
got = [s for sh in rows for s in sh]
check("every shot line carries the light fields (flk, fhz, blk, lvl, uv)",
      got and all(s and all(x in s for x in ("flk", "fhz", "blk", "lvl", "uv")) for s in got), f"{len(got)} shot lines")
check("the dark room: the flicker probe says too dark to tell (flk=dark)",
      got and all(s.get("flk") == "dark" for s in got), str([[s.get("flk") for s in sh] for sh in rows]))
check("the flicker probe within 0.4 s", probe_ms and max(probe_ms) <= 400, str(probe_ms))
r.set("Flicker probe time per check", f"{probe_ms} ms (the dark room)")
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated")
failed = [c for c in checks if not c[1]]
summary = f"board, the dark room: {len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
