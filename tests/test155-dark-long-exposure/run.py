#!/usr/bin/env python3
"""test155: the long exposure in the dark (DESIGN.md 5.3.21, decided 2026-11-18; user: "in dark environments it is
acceptable to sacrifice framerate in favour of recognizable picture", "rise exposure to optimum", "do it just with
reduced framerate for dark mode", "add test cases for that").

The room dark, one view. For each longest exposure time (the K230's test token `tmax=<ms>`): 3 leak checks, the
server's answer mocked; the last one's pictures measured (pictures.py) and its shot lines read (the board's own
X-Cam<N>-Shot: profile, time, gain, LED time). Then a 15 s video in the dark at the default: its frame rate falls to
1 / the exposure, it still completes. Picks the optimum from the measurements.
    tests/test155-dark-long-exposure/run.py
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "test-runner"))
from harness import Run, bl   # noqa: E402
from board import K230_PORT, cmd, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import fetch, measure   # noqa: E402

TMAX = [66, 264, 528, 1000]        # ms: the 15 fps frame (cap.h CAP_T_LONG, the default since 2026-11-19), then stretched
if "--tmax" in sys.argv:            # a subset: --tmax 66,528
    TMAX = [int(x) for x in sys.argv[sys.argv.index("--tmax") + 1].split(",")]
SHOTS = 3                          # per limit: the exposure settles on the new limit, the last is measured
CHECK_S = 90                       # a check at most (a dark frame up to ~1 s, the settle frames, the 45 s answer wait)
BRIGHT = (90, 120)
GREY = (0.90, 1.10)
SERVER = "http://192.168.1.131:8090"
VIDEO_S = 15
SENT_S = 150
SIM = "/sdcard/leakcam/sim"
VIDEO = "--no-video" not in sys.argv
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def clean(s):
    return re.sub(r"\x1b\[[0-9;]*m|\x00", "", s)


def k(c, secs=1.5):
    out = clean(cmd(r.fd, c, secs))
    r.console += out
    return out


def leak_check():
    """one check: (DONE's fields, ms CHECK -> DONE, the K230's capture line fields)"""
    t = time.time()
    out = clean(bl("leak check", CHECK_S, r"leak: DONE [^\n]*\n"))
    ms = int((time.time() - t) * 1000)
    kl = k(None, 2)
    m = re.search(r"leak: DONE (\S+)", out)
    cap = re.search(r"job: captured, (LEDs|room light), frames (\d+) / (\d+), ([\d.]+) / ([\d.]+) ms, LEDs (\d+) ms", kl)
    return (m.group(1) if m else None), ms, (cap.groups() if cap else None)


def token(tm):
    """the K230's token file read back: True its last tmax= is tm, None another, False no file"""
    o = k(f"cat {SIM}", 1.5)
    if "open" in o.lower() and "failed" in o:   # cat: "Open <file> failed"
        return False
    found = re.findall(r"tmax=(\d+)", o.split(f"cat {SIM}")[-1])
    return bool(found) and found[-1] == str(tm) or None


def post(path, body):
    req = urllib.request.Request(SERVER + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as f:
        return json.loads(f.read())


r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test155-")
rows = {}
try:
    for tm in TMAX:
        # the console's echo only appends: a missing file (a NAND flash erases it, no job makes it) is made by a cp;
        # the token read back, not the echo's error trusted (it came too late once: 66 ran at 528, 2026-11-18)
        k(f"echo tmax={tm} {SIM}", 1)
        if token(tm) is False:
            k(f"cp /sdcard/leakcam/exposure {SIM}", 1.5)
            k(f"echo tmax={tm} {SIM}", 1.5)
        if not token(tm):
            r.finish(f"not run: tmax={tm} is not the last token in {SIM}", False, switch_off=False)
            sys.exit(1)
        last = None
        for i in range(SHOTS):
            last = leak_check()
        pics, shots = fetch(dev, tmp)
        ms = [measure(p) for p in pics]
        rows[tm] = (last, shots, ms)
        log(f"tmax {tm}", last, [{x: s.get(x) for x in ("profile", "time", "gain", "led")} for s in shots],
            [{x: round(v, 3) for x, v in m.items()} for m in ms])

    # the video in the dark at the default limit
    k(f"echo tmax=528 {SIM}", 1)
    t0 = time.time()
    video, vlines, vframes, vexp = None, "", {}, {}
    if VIDEO:
        post(f"/v1/devices/{dev}/capture", {"kind": "video"})
        bl("presence now", 1)
    while VIDEO and time.time() - t0 < SENT_S:
        vlines += k(None, 2)
        s = clean(bl("capture", 1.5))
        if re.search(r"last video \S+", s) and "one running" not in s and "job: stream cam1" in vlines:
            video = time.time() - t0
            break
    vframes = {int(m.group(1)): int(m.group(2)) for m in
               re.finditer(r"job: stream cam(\d): (\d+) frames", vlines)}
    vexp = {int(m.group(1)): float(m.group(2)) for m in
            re.finditer(r"job: stream cam(\d): \d+ frames, \d+ exposure steps, mean \d+ at the last one measured, "
                        r"exposure ([\d.]+) ms", vlines)}
finally:
    k(f"rm {SIM}", 1)
    check_answer(dev)

ok_rows = {tm: v for tm, v in rows.items() if v[0][0] and v[1] and all(v[1])}
check("every limit: the checks answered and the shot lines kept", len(ok_rows) == len(TMAX),
      " ".join(f"{tm}: {v[0][0]}" for tm, v in rows.items()))
check("dark room: every check took the dark profile",
      all(s.get("profile") == "dark" for _, sh, _ in ok_rows.values() for s in sh))
long_t = {tm: [s.get("time", 0) for s in sh] for tm, (_, sh, _) in ok_rows.items()}
check("the frame stretches: at 264 ms and longer a camera's time goes past 66 ms",
      any(t > 70 for tm, ts in long_t.items() if tm >= 264 for t in ts), str(long_t))
check("time before gain: a gain over 1 only with the time at its limit",
      all(s.get("gain", 1) <= 1.05 or s.get("time", 0) >= 0.95 * tm for tm, (_, sh, _) in ok_rows.items() for s in sh),
      "; ".join(f"{tm}: " + " ".join(f"{s.get('time')}x{s.get('gain')}" for s in sh) for tm, (_, sh, _) in ok_rows.items()))
check("brightness 90-120 at every limit", all(BRIGHT[0] <= m["mean"] <= BRIGHT[1] for _, _, ms in ok_rows.values()
                                              for m in ms),
      " ".join(f"{tm}: {ms[0]['mean']:.0f}/{ms[1]['mean']:.0f}" for tm, (_, _, ms) in ok_rows.items()))
check("colour grey at every limit (R/G, B/G 0.90-1.10)", all(GREY[0] <= m["rg"] <= GREY[1] and GREY[0] <= m["bg"] <=
                                                             GREY[1] for _, _, ms in ok_rows.values() for m in ms))
if 66 in ok_rows and max(ok_rows) > 66:
    n66, nlong = ok_rows[66][2][0]["noise"], ok_rows[max(ok_rows)][2][0]["noise"]
    check("camera 0's noise falls with the long exposure (the longest <= 0.6 x at 66 ms)", nlong <= 0.6 * n66,
          f"{n66:.2f} -> {nlong:.2f}")
check(f"every check within the BL616's 75 s", all(v[0][1] < 75000 for v in ok_rows.values()),
      " ".join(f"{tm}: {v[0][1]} ms" for tm, v in ok_rows.items()))
if VIDEO:
    check("the dark video completes at the reduced frame rate (frames ~ 15 s / the exposure, at least 5)",
          video is not None and len(vframes) == 2 and all(f >= 5 for f in vframes.values()),
          f"{video and round(video)} s, frames {vframes}, exposure {vexp} ms")
# the optimum: the least noise per LED time; recorded, CAP_T_LONG set from it by hand (DESIGN.md 5.3.21)
table = "; ".join(
    f"{tm} ms: cam0 {sh[0].get('time')} ms x {sh[0].get('gain')}, cam1 {sh[1].get('time')} ms x {sh[1].get('gain')}, "
    f"LEDs {cap[5] if cap else '?'} ms, noise {ms[0]['noise']:.2f}/{ms[1]['noise']:.2f}, sharp {ms[0]['sharp']:.1f}/"
    f"{ms[1]['sharp']:.1f}, CHECK->DONE {done_ms} ms"
    for tm, ((_, done_ms, cap), sh, ms) in ok_rows.items())
r.set("Long exposure per limit (time x gain, LED time, noise, sharpness, check time)", table)
if VIDEO:
    r.set("Dark video at 528 ms", f"{video and round(video)} s to SENT, frames {vframes}, exposure {vexp} ms")
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated")
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
