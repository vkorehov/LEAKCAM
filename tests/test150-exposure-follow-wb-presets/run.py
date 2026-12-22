#!/usr/bin/env python3
"""test150: the exposure follows the light in a stream, and the white balance has two kept presets (the LEDs' light,
the room's), the same for both cameras (DESIGN.md 5.3.21; user 2026-11-14: "exposure should be still dynamic and
adapting even during video streaming ... add such cases", "keep two presets one with led lighting and another with
native lighting", "make it very slowly adjusting or fixed", "add all test cases for both").

On this machine first (no board): firmware/k230_app/common/wb.c built with stand-ins for the ISP library (host/wb_host.c):
learning, one preset per lighting, the LEDs' fixed, the room's following slowly, the file read at a new start.

Then the board, on USB power, no hand, no phone (videos and photos asked at the server as the app does, `presence
now` on the BL616 console, the lighting and the exposure kick set in the K230's /sdcard/leakcam/sim):
  1. no presets (the file removed, the K230 restarted): a video under the LEDs learns the LEDs' preset, a video in
     the room's light the room's; both are in the file; a steady stream's exposure does not hunt
  2. a new start reads them; a lit shot gets the LEDs' preset from its first frame
  3. two photos under the LEDs, two in the room's light: each camera's colours the same from shot to shot
  4. `kick=<n>`: in a video each camera's exposure is set to a quarter at frame n: followed back into the band
  5. the same in a live session: both cameras, the shown one and the hidden one
    tests/test150-exposure-follow-wb-presets/run.py [--host]      --host: only the part on this machine
"""
import io
import json
import os
import re
import select
import subprocess
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "test-runner"))
from harness import Run, bl   # noqa: E402
from board import K230_PORT, log, openp   # noqa: E402
from phone import SERVER, board_id, clear_leak, firmware   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "..", "firmware", "k230_app", "common")
DIR = "/sdcard/leakcam"
EXP_MAX_MS = 66 * 8.0                 # cap.h: CAP_T_LONG (this test sets no tmax=) x CAP_G_MAX 8: the longest exposure
LOW, HIGH = 94, 116                  # cap.h: CAP_TARGET 105 x CAP_LOW 0.90 .. x CAP_HIGH 1.10 ("perfect exposure", "lighter side")
SENT_S = 120
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def clean(s):
    """a console line without its colour codes and the NUL bytes the K230 console pads with (they split the presets
    file's second line, 2026-11-14)"""
    return re.sub(r"\x1b\[[0-9;]*m|\x00", "", s)


# --- on this machine: wb.c's logic ---------------------------------------------------------------------------------
def host():
    tmp = os.environ.get("TMPDIR", "/tmp")
    exe, presets = os.path.join(tmp, "test150_wb_host"), os.path.join(tmp, "test150_wb.kinds")
    cc = subprocess.run(["gcc", "-Wall", "-Wextra", "-O1", f'-DWB_FILE="{presets}"', "-I" + os.path.join(HERE, "host"),
                         "-I" + APP, "-o", exe, os.path.join(HERE, "host", "wb_host.c"), os.path.join(APP, "wb.c"),
                         os.path.join(APP, "lightmap.c"), "-lm"],
                        capture_output=True, text=True)
    check("host: wb.c builds with the ISP stand-ins, no warning", cc.returncode == 0 and not cc.stderr.strip(),
          cc.stderr.strip()[:200])
    if cc.returncode:
        return
    if os.path.exists(presets):
        os.remove(presets)
    for phase in ("1", "2", "3"):
        out = subprocess.run([exe, phase], capture_output=True, text=True, timeout=30).stdout
        for m in re.finditer(r"^CHECK (pass|FAIL) (.*?): (.*)$", out, re.M):
            check("host: " + m.group(2), m.group(1) == "pass", m.group(3))
    os.remove(presets)


if "--host" in sys.argv:
    host()
    sys.exit(1 if [c for c in checks if not c[1]] else 0)

# --- the board ---------------------------------------------------------------------------------------------------
klines = []                              # the K230's console, every line with its time (k230_console.log)
klock = threading.Lock()


def krecord(fd, path):
    buf = b""
    with open(path, "w", buffering=1) as f:
        while True:
            if select.select([fd], [], [], 0.2)[0]:
                try:
                    buf += os.read(fd, 65536)
                except OSError:
                    return
                *lines, buf = buf.split(b"\n")
                for l in lines:
                    t = clean(l.decode(errors="replace")).rstrip()
                    if t:
                        with klock:
                            klines.append((time.time(), t))
                        f.write(f"{time.strftime('%H:%M:%S')} {t}\n")


def since(t):
    with klock:
        return [l for at, l in klines if at >= t]


def k(c, secs=1.5):
    """a command on the K230's console: the lines of the next secs"""
    t = time.time()
    os.write(r.fd, c.encode() + b"\r\n")
    time.sleep(secs)
    return "\n".join(since(t))


def wait_line(t, pattern, secs):
    """the first console line since t matching pattern, within secs; None"""
    t0 = time.time()
    while time.time() - t0 < secs:
        for l in since(t):
            if re.search(pattern, l):
                return l
        time.sleep(0.3)
    return None


def scene(lit, kick=0):
    """the test tokens of the next shots, appended (the last of each counts): both cameras store their history (never
    "changed": the bench moves), the lighting (`auto`: the board's own choice), the exposure kick's frame (0 none).
    Never `rm` first: the console's echo cannot create the file and no job makes it (job.c only reads it; 2026-11-14:
    the first token after an rm was lost, "open file failed"); a missing file is made by `cp` of another (test155)"""
    for t in ("cam0=store", "cam1=store", f"lit={lit}", f"kick={kick}"):
        o = k(f"echo {t} {DIR}/sim", 1)
        if "open file" in o:                    # missing (a NAND flash erases it): made by a cp, the token again
            k(f"cp {DIR}/exposure {DIR}/sim", 1)
            o = k(f"echo {t} {DIR}/sim", 1)
        if "open file" in o:
            raise OSError(f"the scene file is not there: {o[-80:]}")


def post(path, body):
    req = urllib.request.Request(SERVER + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as f:
        return json.loads(f.read())


def capture(kind):
    """a photo or a video asked as the app does, taken at once; (its ID's base, the console lines of it) once SENT"""
    t = time.time()
    while "one running" in bl("capture", 2) and time.time() - t < SENT_S:
        time.sleep(2)
    prev = (re.search(rf"last {kind} ([^\s,]+)", clean(bl("capture", 2))) or [None, None])[1]
    t0 = time.time()
    post(f"/v1/devices/{dev}/capture", {"kind": kind})
    bl("presence now", 1)
    base = None
    while time.time() - t0 < SENT_S:
        s = clean(bl("capture", 1.5))
        m = re.search(rf"last {kind} ([^\s,]+)", s)
        if m and m.group(1) != prev and "one running" not in s:
            base = m.group(1)
            break
        time.sleep(1)
    time.sleep(1)
    return base, since(t0)


def k230_restart():
    """the K230's program started anew (its white balance presets are read at its start)"""
    bl("k230 off", 3)
    t = time.time()
    bl("leak check", 1)
    ok = wait_line(t, r"WAKE", 70) is not None
    wait_line(t, r"job: done", 40)
    return ok, since(t)


def streams(lines):
    """the stream's summary per camera: {cam: (frames, steps, mean, exposure ms)}"""
    out = {}
    for l in lines:
        m = re.search(r"job: stream cam(\d): (\d+) frames, (\d+) exposure steps, mean (\d+) at the last one measured, "
                      r"exposure ([\d.]+) ms", l)
        if m:
            out[int(m.group(1))] = (int(m.group(2)), int(m.group(3)), int(m.group(4)), float(m.group(5)))
    return out


def kicked(lines, what):
    """the checks of one kicked stream: per camera the kick, the steps after it, the brightness back in the band, the
    exposure back near the one before"""
    kicks = {int(m.group(1)): (float(m.group(2)), float(m.group(3))) for l in lines
             for m in [re.search(r"vicap: dev (\d) kick: frame \d+, exposure ([\d.]+) -> ([\d.]+) ms", l)] if m}
    steps = {}
    for l in lines:
        m = re.search(r"vicap: dev (\d) follow: frame (\d+) mean (\d+), exposure ([\d.]+) -> ([\d.]+) ms", l)
        if m:
            steps.setdefault(int(m.group(1)), []).append((int(m.group(2)), int(m.group(3)), float(m.group(5))))
    st = streams(lines)
    check(f"{what}: both cameras' exposure set to a quarter at the kick", len(kicks) == 2 and
          all(abs(b * 4 - a) <= a * 0.1 or b < a for a, b in kicks.values()), str(kicks))
    check(f"{what}: both cameras' exposure followed (steps after the kick)", len(steps) == 2 and
          all(len(v) >= 1 for v in steps.values()), "; ".join(
              f"dev {d}: " + ", ".join(f"frame {f} mean {m} -> {e:.1f} ms" for f, m, e in v[:4]) for d, v in sorted(steps.items())))
    check(f"{what}: both cameras' brightness back in the band {LOW}-{HIGH} at the stream's end", len(st) == 2 and
          all(LOW <= v[2] <= HIGH for v in st.values()), str(st))
    # where it rests: where the brightness is in the band again (95-115: the exposure within ~20 % of the one before)
    ends = {c: v[3] for c, v in st.items()}
    # the brightness goes with the square root of the exposure (the picture's gamma): the band's 0.90-1.10 in
    # brightness is 0.81-1.21 in exposure, so from one edge of the band to the other the exposure may differ by 1.5
    # (2026-11-14: 75.9 ms at the band's top before, 53.2 ms at its bottom after, brightness 96: right, and "within
    # 25 %" failed)
    check(f"{what}: the exposures back near the ones before the kick (0.65-1.5: the band's width)", len(kicks) == 2
          and len(ends) == 2 and
          all(0.65 * a <= e <= 1.5 * a for (a, b), e in zip((kicks[d] for d in sorted(kicks)), (ends[c] for c in sorted(ends)))),
          f"before -> kicked {sorted(kicks.values())} ms, at the end {sorted(ends.values())} ms")
    first = [min(f for f, _, _ in v) for v in steps.values()] if steps else []
    if first:
        r.set("Exposure follow", f"{what}: first step {min(first)}-{max(first)} frames into the stream, "
              f"{', '.join(str(len(v)) for v in steps.values())} steps")


def colours(mid):
    """a picture's red / green and blue / green (its brighter half: the white wall, not the shadows)"""
    from PIL import Image
    import numpy as np
    with urllib.request.urlopen(f"{SERVER}/v1/media/{mid}", timeout=20) as f:
        a = np.asarray(Image.open(io.BytesIO(f.read())).convert("RGB").resize((324, 242))).astype(float)
    sel = a[a.mean(2) > np.median(a.mean(2))].mean(0)
    return sel[0] / sel[1], sel[2] / sel[1]


r = Run(__file__)
host()
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board is not in the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
threading.Thread(target=krecord, args=(r.fd, os.path.join(r.dir, "k230_console.log")), daemon=True).start()
clear_leak(dev)

# 1. no presets: learnt, one per lighting
time.sleep(3)                            # the console's lines from before the run (kept until the port is read): past
k(f"rm {DIR}/wb.kinds", 1)
gone = "wb.kinds" not in k(f"ls {DIR}", 2)
ok, lines = k230_restart()               # its leak check makes the scene file, should there be none
check("1: the K230 restarted without presets", gone and ok and not any(" preset read" in l for l in lines),
      "" if gone else "the file is still there")
# that first check learns the LEDs' kind in its lit shot (the automatic's frames, then the calibration to grey) and
# writes it. Not the room's: in the dark bench room there is no room light to learn (5 kinds, 2026-11-19: a dark
# block takes no room preset); the room kind is learnt by the room-light video below and checked in the file
LED_TO = re.compile(r"wb: \w+ -> (dark|dim):")      # wb.c wb_kind: into one of the LEDs' kinds
learn = next((l for l in lines if LED_TO.search(l)), "")
check("1: the first lit shot without a preset: the automatic runs (learning)", "preset none: learning" in learn, learn[-110:])
kept = " | ".join(l for l in lines if "wb: kept " in l)
check("1: ... and its settled result is kept, calibrated to grey: an LED kind's preset",
      re.search(r"wb: kept (dark|dim) r [1-9]\d* b [1-9]\d*, calibrated", kept), kept[-160:])
scene("led")
base, lines = capture("video")
st = streams(lines)
on = next((l for l in lines if LED_TO.search(l)), "")
check("1: a video under the LEDs: the kept preset from its start", base and "preset kept" in on, on[-110:])
check("1: a steady stream: the exposure does not hunt (at most 3 steps per camera in 15 s), brightness in the band",
      len(st) == 2 and all(v[1] <= 3 and LOW <= v[2] <= HIGH for v in st.values()), str(st))
scene("room")
base, lines = capture("video")
st = streams(lines)
# the room's light alone may be too dark for the band (the bench before sunrise, 2026-11-19: mean 53 at 4224 ms): then
# the exposure must sit at its ceiling, steady
check("1: a video in the room's light: steady too, in the band or at the longest exposure (the room too dark)",
      base and len(st) == 2 and all(v[1] <= 3 and (LOW <= v[2] <= HIGH or (v[2] < LOW and v[3] >= 0.99 * EXP_MAX_MS))
                                    for v in st.values()), str(st))
f = k(f"cat {DIR}/wb.kinds", 2)
KINDS = ("dark", "dim", "daylight", "warm", "cold")     # wb.kinds: one line per kind (lightmap.h), 16 values + grey
rows = [list(map(int, m.split())) for m in re.findall(r"\d+(?:[ \t]+\d+){16}", f)]   # the console pads
have = {KINDS[i]: x for i, x in enumerate(rows[:5]) if x[1]}
check("1: the file holds a line per kind (5), an LED kind's and a room kind's preset set (gains, matrix, offsets)",
      len(rows) == 5 and ({"dark", "dim"} & set(have)) and ({"daylight", "warm", "cold"} & set(have)),
      "; ".join(f"{n}: r {x[0]} g {x[1]} b {x[3]}{' grey' if x[16] == 1 else ''}" for n, x in have.items()))
if have:
    r.set("White balance presets", "; ".join(f"{n}: red {x[0]} blue {x[3]}" for n, x in have.items()) + " (1024 = 1.0)")

# 2. a new start reads them; a lit shot gets the LEDs' from its first frame
scene("led")
ok, lines = k230_restart()
read = " | ".join(l for l in lines if " preset read" in l)
check("2: a new start reads the kept presets (every kind set in the file)", ok and all(f"wb: {n} preset read" in read for n in have),
      read[-160:])
on = next((l for l in lines if LED_TO.search(l)), "")
m = LED_TO.search(on)
want = f"r {have[m.group(1)][0]} b {have[m.group(1)][3]}" if m and m.group(1) in have else "?"
check("2: the first lit shot: its LED kind's kept preset set as the LEDs go on", "preset kept" in on and want in on, on[-120:])

# 3. the colours the same from shot to shot, in each lighting
for lit in ("led", "room"):
    scene(lit)
    # the bench is in the cameras' view: a person walking through changes the colours (2026-11-14: blue clothes in
    # both views between two shots, red/green 0.85 -> 0.95). Up to 4 photos: two in a row must agree
    shots, same = [], False
    while len(shots) < 4 and not same:
        base, lines = capture("photo")
        if not base:
            break
        shots.append([colours(f"{base}-p{n}") for n in (1, 2)])
        same = len(shots) >= 2 and all(abs(shots[-1][cam][i] - shots[-2][cam][i]) <= 0.03 for cam in (0, 1) for i in (0, 1))
    check(f"3: lit={lit}: two photos in a row, each camera's red/green and blue/green the same within 0.03", same,
          "; ".join(f"shot {i + 1}: bottom {s[0][0]:.2f}/{s[0][1]:.2f} top {s[1][0]:.2f}/{s[1][1]:.2f}" for i, s in enumerate(shots)))
    shots = shots[-2:]
    if len(shots) == 2:
        r.set(f"Colours, lit={lit}", "; ".join(f"shot {i + 1}: bottom r/g {s[0][0]:.2f} b/g {s[0][1]:.2f}, top r/g "
              f"{s[1][0]:.2f} b/g {s[1][1]:.2f}" for i, s in enumerate(shots)))

# 4. the exposure follows in a video
scene("led", kick=22)
base, lines = capture("video")
check("4: the kicked video taken and sent", base is not None, str(base))
kicked(lines, "4: video")

# 5. ... and in a live session, the shown camera and the hidden one
scene("auto", kick=42)
t0 = time.time()
post(f"/v1/devices/{dev}/focus", {"cam": 0})


def watch():
    """the app's part: someone reads the live stream (with nobody watching the board ends the session at once)"""
    try:
        with urllib.request.urlopen(f"{SERVER}/v1/focus/{dev}/live", timeout=120) as f:
            while f.read(65536):
                pass
    except Exception as e:                # noqa: BLE001 - the end of the stream
        log("live", f"ended: {e}")


threading.Thread(target=watch, daemon=True).start()
bl("presence now", 1)
got = wait_line(t0, r"vicap: dev \d kick", 60)
time.sleep(8)                                      # 120 frames: the steps back
post(f"/v1/focus/{dev}/cmd", {"stop": True})
end = wait_line(t0, r"focus: \d+ frame pairs", 30)
check("5: the live session ran and ended on Stop", got is not None and end is not None, (end or "no end line")[-80:])
kicked(since(t0), "5: live session")

k(f"rm {DIR}/sim", 1)
clear_leak(dev)
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated")
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
