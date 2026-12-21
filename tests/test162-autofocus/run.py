#!/usr/bin/env python3
"""test162: autofocus on the motorised-focus cameras (DESIGN.md 5.3.31; firmware/k230_app/main/af.c, vcm.c, job.c).

User 2026-12-20: "test them and lest code taking picture with ideal focus", "we need to take best picture possbiel
under various condition, and maximize focus at all areas visible", "cover with testcases motorized focus".

1. The pick's rules on made-up sweeps, on the host (af_cases.c with the board's af.c): one plane, two planes, a plain
   wall, grain, no motor, ties, the fine pass, the table's bounds.
2. On the board, whatever the bench shows: one leak check with the test token `afstep=64` (the lenses step through
   their whole range, then the quarter steps round each camera's best); each camera logs its pick and the shot line
   carries it (`af=`: the motor acknowledged the position).
3. The pick is the one the logged tile scores give (the same rule on the host, focus_sweep.pick()), for a camera with
   enough detail.
4. A second sweep gives the same sharpness (edge within 10 %, the pick within two coarse steps: the curve is flat
   round its peak) for a camera with enough detail.
5. The autofocus picture is as sharp as the sharpest of four fixed lens positions (`af=` 0, 341, 682, 1023;
   pictures.py `edge`, at least 90 %), for a camera with enough detail.
A camera whose view has too little detail to judge (under DETAIL_MIN tiles) is reported and left out of 4 and 5.
    tests/test162-autofocus/run.py
"""
import os
import shutil
import subprocess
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
import focus_sweep   # noqa: E402

CHECK_S = 75
STEP = 64
FIXED = (0, 341, 682, 1023)
DETAIL_MIN = 8          # tiles with detail (of 70) for a camera's pick to be compared: fewer and one tile's grain decides
NEUTRAL = dict(lit="auto", target=105, tmax=66, ledpct=100, stack=1)
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def sweep(r, dev, tmp, name):
    """one leak check with the focus sweep, the console kept -> (pictures, shot fields, seconds, console text)"""
    text, stop = [], threading.Event()

    def reader():
        while not stop.is_set():
            text.append(cmd(r.fd, None, 0.5))

    t = threading.Thread(target=reader)
    t.start()                                   # before the check: the sweep's lines come during it
    try:
        kept, shots, took = shoot(dev, tmp, name, CHECK_S)
    finally:
        time.sleep(1.5)                         # lines through the BL616's second port (skill board-bringup)
        stop.set()
        t.join()
    con = "".join(text).replace("\x00", "")
    r.clog_write(name, con)
    return kept, shots, took, con


r = Run(__file__)
# 1. the pick's rules, on the host
exe = os.path.join(tempfile.mkdtemp(prefix="test162-"), "af_cases")
app = os.path.join(REPO, "firmware", "k230_app", "main")
cc = subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-I", app, "-I", os.path.join(app, "..", "common"), "-o", exe, os.path.join(HERE, "af_cases.c"),
                     os.path.join(app, "af.c"), "-lm"], capture_output=True, text=True)
out = subprocess.run([exe], capture_output=True, text=True) if cc.returncode == 0 else None
shutil.rmtree(os.path.dirname(exe), ignore_errors=True)
lines = out.stdout.splitlines() if out else []
for ln in lines:
    log(ln)
check("the pick's rules on made-up sweeps (af_cases.c, host)", out is not None and out.returncode == 0 and lines
      and all(ln.startswith("ok ") for ln in lines),
      cc.stderr.strip()[:300] if cc.returncode else f"{sum(ln.startswith('ok ') for ln in lines)} of {len(lines)} cases")

dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test162-")
runs, fixed = [], {}
try:
    cmd(r.fd, f"rm {SIM}", 1)                    # no `af=` left from an earlier run: it would hold both lenses
    for i in (1, 2):
        sim_tokens(r.fd, dict(NEUTRAL, afstep=STEP))
        kept, shots, took, con = sweep(r, dev, tmp, f"af{i}")
        runs.append(dict(kept=kept, shots=shots, took=took, con=con, curves=focus_sweep.parse(con),
                         picks=focus_sweep.picks(con)))
        log(f"sweep {i}: {took:.1f} s, picks", runs[-1]["picks"], [sh.get("af") for sh in shots])
    cmd(r.fd, f"rm {SIM}", 1)
    for code in FIXED:
        sim_tokens(r.fd, dict(NEUTRAL, afstep=0, af=code))
        kept, shots, took = shoot(dev, tmp, f"fix{code}", CHECK_S)
        fixed[code] = (kept, shots)
        log(f"fixed {code}: {took:.1f} s", [sh.get("af") for sh in shots])
finally:
    cmd(r.fd, f"rm {SIM}", 1)                    # the lenses free again: no token outlives the test
    sim_tokens(r.fd, NEUTRAL)
    check_answer(dev)

a = runs[0]
# 2. motors, picks, the shot line
# the motors: vcm.c names them once, when the cameras open (the first job after a K230 start; on USB the K230 stays
# on, so a later run does not see the line). Every run: a lens position in a shot line means that camera's motor
# acknowledged the write (job.c sets shot_af only on vcm_set() == 0)
for ln in a["con"].splitlines():
    if "vcm:" in ln:
        log(ln.strip()[-110:])
check("both focus motors take a position (each shot line of the sweep has af=)",
      len(a["shots"]) == 2 and all(isinstance(sh.get("af"), float) for sh in a["shots"]),
      str([sh.get("af") for sh in a["shots"]]))
check("the sweep gave both pictures", len(a["kept"]) == 2, f"{len(a['kept'])} pictures in {a['took']:.1f} s")
coarse = len(range(0, 1024, STEP))
# the 6 fine positions clip at the range's ends: a best at 0 or 960 leaves 3 new ones
check(f"every lens position scored for both cameras ({coarse} coarse, then 3 to 6 fine ones)",
      all(len(a["curves"].get(c, {})) >= coarse + 3 for c in (0, 1)),
      str({c: len(a["curves"].get(c, {})) for c in (0, 1)}))
steps = coarse + 6
check("each camera logged its pick", set(a["picks"]) == {0, 1}, str(a["picks"]))
check("the shot lines carry the picks (af=)",
      len(a["shots"]) == 2 and all(a["shots"][c].get("af") == a["picks"].get(c, (None,))[0] for c in (0, 1)),
      str([sh.get("af") for sh in a["shots"]]))
# 3. the board's pick is what its logged scores give
judged = [c for c in (0, 1) if c in a["picks"] and (a["picks"][c][2] or 0) >= DETAIL_MIN]
# one mask per camera for every picture compared: the board's lamp mask (the shot line's lamp=) moved by a block
# between two shots of one view (0x300, then 0x200), and the same picture measured 6.9 with one and 12.0 with the
# other: a "soft" autofocus picture that was not (2026-12-20). The blocks any of the pictures named are left out
skip = [0, 0]
for kept in [x["kept"] for x in runs] + [fixed[k][0] for k in FIXED]:
    for c, p in enumerate(kept if len(kept) == 2 else []):
        skip[c] |= lamp_bits(p)
for c in judged:                                # with a tile or two of detail the logged decimal decides a tie
    if c not in a["curves"]:
        continue
    host = focus_sweep.pick(a["curves"][c])
    board = a["picks"][c]
    # the log has one decimal, the board the full value: a tile at the edge of a threshold may fall the other way
    check(f"cam{c}: the board's pick is the logged scores' pick (within one fine step, tiles within 2)",
          (host is None and board[1] is None) or (host is not None and board[1] is not None
                                                  and abs(host[0] - board[0]) <= STEP // 4
                                                  and abs(host[1] - board[1]) <= 2 and abs(host[2] - board[2]) <= 2),
          f"board {board}, host {host}")
for c in (0, 1):
    if c not in judged:
        log(f"cam{c}: too little detail in view to judge its focus ({a['picks'].get(c)}), left out of the comparisons")
check("at least one camera sees enough detail to judge (the bench's view)", bool(judged),
      str({c: a["picks"].get(c) for c in (0, 1)}))
# 4. the same view, the same sharpness. Not the same code: round the peak the curve is flat (four sweeps of one view
# picked 448, 432, 512, 512 on 2026-12-20, all as sharp), so the code may move by a coarse step or two
b = runs[1]
for c in judged:
    e1 = measure(a["kept"][c], skip[c])["edge"] if len(a["kept"]) == 2 else 0
    e2 = measure(b["kept"][c], skip[c])["edge"] if len(b["kept"]) == 2 else 0
    check(f"cam{c}: a second sweep gives the same sharpness (edge within 10 %, the pick within {2 * STEP})",
          c in b["picks"] and abs(b["picks"][c][0] - a["picks"][c][0]) <= 2 * STEP and min(e1, e2) >= 0.9 * max(e1, e2),
          f"code {a['picks'][c][0]} then {b['picks'].get(c, (None,))[0]}, edge {e1:.2f} then {e2:.2f}; "
          + " then ".join(f"{sh[c].get('time')} ms x {sh[c].get('gain')} {sh[c].get('profile')}"
                          for sh in (a["shots"], b["shots"]) if len(sh) == 2))
# 5. sharper than any fixed position
edges = {}
for c in judged:
    if len(a["kept"]) != 2 or any(len(fixed[k][0]) != 2 for k in FIXED):
        check(f"cam{c}: pictures for the comparison", False, "a check sent no pictures")
        continue
    auto = measure(a["kept"][c], skip[c])["edge"]
    fx = {k: measure(fixed[k][0][c], skip[c])["edge"] for k in FIXED}
    edges[c] = (auto, fx)
    check(f"cam{c}: the autofocus picture as sharp as the sharpest fixed position (edge >= 90 %)",
          auto >= 0.9 * max(fx.values()), f"autofocus (code {a['picks'][c][0]}) edge {auto:.2f}; fixed "
          + ", ".join(f"{k}: {v:.2f}" for k, v in fx.items()))
    check(f"cam{c}: focus matters in this view (the fixed positions' edge differs by 10 % or more)",
          max(fx.values()) >= 1.1 * min(fx.values()), f"{min(fx.values()):.2f} .. {max(fx.values()):.2f}")
for k in FIXED:
    check(f"af={k}: both lenses held there (the shot lines)",
          len(fixed[k][1]) == 2 and all(sh.get("af") == k for sh in fixed[k][1]), str([sh.get("af") for sh in fixed[k][1]]))

r.set("Autofocus", "; ".join(
    f"cam{c} code {a['picks'][c][0]}, {a['picks'][c][1]} of {a['picks'][c][2]} tiles with detail sharp"
    if a["picks"].get(c, (0, None))[1] is not None else f"cam{c} no tile with detail" for c in (0, 1))
      + "; " + "; ".join(f"cam{c} edge {e[0]:.2f} vs fixed best {max(e[1].values()):.2f}" for c, e in edges.items()))
r.set("Speed", f"a leak check with the sweep {a['took']:.1f} / {b['took']:.1f} s ({steps} lens positions)")
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated, 6 leak checks")
shutil.rmtree(tmp, ignore_errors=True)
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass; picks {a['picks']}."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
