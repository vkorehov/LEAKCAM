#!/usr/bin/env python3
"""test154: the dark room, our LEDs the only light (DESIGN.md 5.3.21 "The dark room"). User 2026-11-18: "there is no
lamp now, i think we should optimize better to shot without additional light, only our led", "images still come
noisy", "damn white balance needs to be tuned big time", "add specific tests for dark room please. light room is much
easier case".

The room must be dark (lamps off, curtains closed): the first check proves it (the K230 chose the LEDs). Then SHOTS
leak checks, the server's answer mocked (no net, the pictures still kept in media/check on the PC); every picture
fetched and measured on the white ceiling: colour (R/G, B/G of the lit pixels), brightness, noise between neighbour
pixels, contrast, sharpness; the K230's exposure x gain and LED time from its log. Then each camera's last picture
against the reference (reference/dark-led-cam<N>.jpg: the user's best so far, 2026-11-18 21:20 UTC, "store them in git
and always tune cameras to match", 2026-11-19): as sharp (edge), as grey, no more grain than it.
    tests/test154-dark-room-led-picture/run.py [--shots N]
"""
import os
import re
import shutil
import sys
import tempfile
import time


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "test-runner"))
from harness import Run, bl   # noqa: E402
from board import K230_PORT, cmd, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import fetch, measure   # noqa: E402

SHOTS = int(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else 6
CHECK_S = 75
GREY = (0.90, 1.10)            # R/G and B/G of the lit white ceiling
STEADY = 0.03                  # the same colour shot to shot (the last 3)
BRIGHT = (90, 120)             # the picture's mean (the K230 holds its sparse sample at 95-115)
NOISE_MAX = 0.50               # grey levels between neighbour pixels on the flat half: camera 0 at 0.45 judged "very good
                               # for dark env" (user, 2026-11-18); lamp-lit 0.06 / 0.09; a soft picture reads low (cam1 0.18)
REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference")   # the pictures to match (git LFS)
REF_EDGE = 0.85                # each camera's edge sharpness at least this share of its reference's (a 2 px blur: 0.70)
REF_COLOUR = 0.05              # R/G and B/G within this of the reference's
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


r = Run(__file__)
dev = board_id()
fw = firmware()
if fw != "full":
    r.finish(f"not run: the board runs {fw or 'nothing'}, not the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test154-")
rows = []
try:
    for i in range(SHOTS):
        out = bl("leak check", CHECK_S, r"leak: DONE [^\n]*\n")
        k = cmd(r.fd, None, 2)
        r.console += k
        r.clog_write("K230", k)
        cap = re.search(r"job: captured, (LEDs|room light), frames \d+ / \d+, ([\d.]+) / ([\d.]+) ms, LEDs (\d+) ms", k)
        wb = re.findall(r"wb: LED frame R (\d+) G (\d+) B (\d+): the LEDs' gains r (\d+) -> (\d+), b (\d+) -> (\d+)", k)
        pics, _ = fetch(dev, tmp)
        ms = [measure(p) for p in pics]
        rows.append((cap.groups() if cap else None, wb, ms, pics))
        log(f"shot {i + 1}", cap.groups() if cap else "no capture line", wb[-1] if wb else "wb unchanged",
            [{k2: round(v, 3) for k2, v in x.items()} for x in ms])
finally:
    check_answer(dev)
lit = [c for c, _, _, _ in rows if c]
check("dark room: every check lit by the LEDs (the dark profile chosen)",
      len(lit) == SHOTS and all(c[0] == "LEDs" for c in lit), f"{[c[0] for c in lit]}")
last = [m for _, _, ms, _ in rows[-2:] for m in ms]
check("colour: the white ceiling grey in the last 2 checks, both cameras (R/G, B/G 0.90-1.10)",
      len(last) == 4 and all(GREY[0] <= m["rg"] <= GREY[1] and GREY[0] <= m["bg"] <= GREY[1] for m in last),
      " ".join(f"{m['rg']:.2f}/{m['bg']:.2f}" for m in last))
grey_at = next((i + 1 for i, (_, _, ms, _) in enumerate(rows)
                if ms and all(GREY[0] <= m["rg"] <= GREY[1] and GREY[0] <= m["bg"] <= GREY[1] for m in ms)), None)
for cam in (0, 1):
    seq = [ms[cam]["rg"] for _, _, ms, _ in rows[-3:] if len(ms) > cam]
    check(f"colour steady cam{cam}: R/G of the last 3 checks within {STEADY}",
          len(seq) == 3 and max(seq) - min(seq) <= STEADY, " ".join(f"{x:.3f}" for x in seq))
check("brightness 90-120, both cameras, every check", all(BRIGHT[0] <= m["mean"] <= BRIGHT[1]
                                                           for _, _, ms, _ in rows for m in ms),
      " ".join(f"{m['mean']:.0f}" for _, _, ms, _ in rows for m in ms))
check(f"noise <= {NOISE_MAX} grey levels between neighbour pixels (last check)",
      all(m["noise"] <= NOISE_MAX for m in rows[-1][2]), " ".join(f"{m['noise']:.2f}" for m in rows[-1][2]))
# against the reference: the same white ceiling and view assumed (the edges depend on what is in the picture); the
# view's likeness to the reference (correlation of 64x48 thumbnails) is printed with each so a moved board is seen
def likeness(a, b):
    import numpy as np
    from PIL import Image
    x, y = (np.asarray(Image.open(f).convert("L").resize((64, 48)), np.float32).ravel() for f in (a, b))
    x, y = x - x.mean(), y - y.mean()
    return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) or 1))


last_pics = rows[-1][3] if rows and len(rows[-1]) > 3 else []
for cam, m in enumerate(rows[-1][2] if rows else []):
    ref_path = os.path.join(REF, f"dark-led-cam{cam}.jpg")
    ref = measure(ref_path)
    view = f"view likeness {likeness(ref_path, last_pics[cam]):.2f}" if cam < len(last_pics) else "view not compared"
    check(f"reference cam{cam}: edges as sharp (at least {REF_EDGE:.0%} of the reference's)",
          m["edge"] >= REF_EDGE * ref["edge"], f"{m['edge']:.2f} vs {ref['edge']:.2f}, {view}")
    check(f"reference cam{cam}: colour within {REF_COLOUR} of the reference (R/G, B/G)",
          abs(m["rg"] - ref["rg"]) <= REF_COLOUR and abs(m["bg"] - ref["bg"]) <= REF_COLOUR,
          f"{m['rg']:.2f}/{m['bg']:.2f} vs {ref['rg']:.2f}/{ref['bg']:.2f}")
    check(f"reference cam{cam}: no more grain than the reference (noise at most its + 0.05)",
          m["noise"] <= ref["noise"] + 0.05, f"{m['noise']:.2f} vs {ref['noise']:.2f}")
r.set("Dark room: colour per check (R/G / B/G cam0, cam1)", "; ".join(
    " ".join(f"{m['rg']:.2f}/{m['bg']:.2f}" for m in ms) for _, _, ms, _ in rows) +
    (f"; grey from check {grey_at}" if grey_at else "; never grey"))
r.set("Dark room: exposure x gain cam0 / cam1, LED time", "; ".join(f"{c[1]} / {c[2]} ms, LEDs {c[3]} ms" for c in lit))
r.set("Dark room: noise / contrast / sharpness / edge (last check)", "; ".join(
    f"cam{i} {m['noise']:.2f} / {m['contrast']:.0f} / {m['sharp']:.0f} / {m['edge']:.2f}" for i, m in enumerate(rows[-1][2])))
shutil.rmtree(tmp, ignore_errors=True)      # the fetched pictures: nothing left behind (user 2026-11-19: "always cleanup")
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated")
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
