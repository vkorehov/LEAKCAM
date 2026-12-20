#!/usr/bin/env python3
"""test163: the room's surfaces sharp through clutter: 2-3 lens positions merged (DESIGN.md 5.3.31).

User 2026-12-20: "our priority is surfaces", "we need range of focuses. 2..3", "cover will look thru some wires, some
pipes, etc and still need to focus on surfaces", "design tests around this and start implementing".

1. The rule that chooses the positions on made-up sweeps (stack_cases.py, host).
2. On the board, whatever the bench shows: one leak check with the sweep (`afstep=64`), its tile scores logged; the
   positions for each camera from them (focus_sweep.stack: the lens at rest first, at most 3).
3. One leak check per position with both lenses held there (`af=`), the pictures kept.
4. Per camera with more than one position: its pictures aligned and merged on the host, the merge measured against
   its own shots (focus_sweep.judged). A camera with one position needs no merge: said, not judged.
The board does not choose the positions or take the shots by itself yet (README Open).
    tests/test163-focus-stack/run.py
"""
import os
import re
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
from pictures import SIM, shoot, sim_tokens   # noqa: E402
import focus_sweep   # noqa: E402
from PIL import Image   # noqa: E402

CHECK_S = 75
STEP = 64
NEUTRAL = dict(lit="auto", target=105, tmax=66, ledpct=100, stack=1)
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


r = Run(__file__)
out = subprocess.run([sys.executable, os.path.join(HERE, "stack_cases.py")], capture_output=True, text=True)
lines = out.stdout.splitlines()
for ln in lines:
    log(ln)
check("the positions' rule on made-up sweeps (stack_cases.py, host)", out.returncode == 0 and lines
      and all(ln.startswith("ok ") for ln in lines), f"{sum(ln.startswith('ok ') for ln in lines)} of {len(lines)} cases")

dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test163-")
keep = os.path.join(HERE, "last")                # the last run's merged pictures, to look at (not in git)
text, stop, held, t_sweep, t_shots = [], threading.Event(), {}, 0.0, 0.0
own, t_own, con2 = [], 0.0, ""
try:
    cmd(r.fd, f"rm {SIM}", 1)                    # no `af=` left from an earlier run
    sim_tokens(r.fd, dict(NEUTRAL, afstep=STEP))

    def reader():
        while not stop.is_set():
            text.append(cmd(r.fd, None, 0.5))

    t = threading.Thread(target=reader)
    t.start()                                    # before the check: the sweep's lines come during it
    try:
        _, _, t_sweep = shoot(dev, tmp, "sweep", CHECK_S)
    finally:
        time.sleep(1.5)
        stop.set()
        t.join()
    con = "".join(text).replace("\x00", "")
    r.clog_write("sweep", con)
    curves = focus_sweep.parse(con)
    plan = {c: [k for k, _ in focus_sweep.stack(curves[c])] for c in sorted(curves)}
    log(f"sweep {t_sweep:.1f} s; positions", plan)
    cmd(r.fd, f"rm {SIM}", 1)
    for code in sorted({k for v in plan.values() for k in v}):
        sim_tokens(r.fd, dict(NEUTRAL, afstep=0, af=code))
        kept, shots, took = shoot(dev, tmp, f"af{code:04d}", CHECK_S)
        t_shots += took
        held[code] = (kept, [sh.get("af") for sh in shots])
        log(f"held at {code}: {took:.1f} s", held[code][1])
    # the board's own merge: one check that sweeps, chooses the positions and lays them into one picture
    cmd(r.fd, f"rm {SIM}", 1)
    sim_tokens(r.fd, dict(NEUTRAL, afstep=STEP, afmerge=3))
    text2, stop2 = [], threading.Event()

    def reader2():
        while not stop2.is_set():
            text2.append(cmd(r.fd, None, 0.5))

    t = threading.Thread(target=reader2)
    t.start()
    try:
        own, _, t_own = shoot(dev, tmp, "own", CHECK_S)
    finally:
        time.sleep(1.5)
        stop2.set()
        t.join()
    con2 = "".join(text2).replace("\x00", "")
    r.clog_write("board merge", con2)
finally:
    cmd(r.fd, f"rm {SIM}", 1)                    # the lenses free again: no token outlives the test
    sim_tokens(r.fd, NEUTRAL)
    check_answer(dev)

check("the sweep scored both cameras", set(plan) == {0, 1}, str({c: len(curves[c]) for c in curves}))
check("every camera's first position is the lens at rest, 1 to 3 positions each",
      plan and all(v and v[0] == 0 and len(v) <= 3 for v in plan.values()), str(plan))
check("every position was held by both lenses (the shot lines' af=)",
      held and all(len(k) == 2 and a == [float(code)] * 2 for code, (k, a) in held.items()),
      str({code: a for code, (_, a) in held.items()}))
shutil.rmtree(keep, ignore_errors=True)
os.makedirs(keep)
stacked, facts = 0, []
for c, codes in plan.items():
    if len(codes) < 2 or any(len(held.get(k, ([],))[0]) != 2 for k in codes):
        facts.append(f"cam{c}: one position ({codes}), no merge")
        log(facts[-1])
        continue
    stacked += 1
    j = focus_sweep.judged([held[k][0][c] for k in sorted(codes)])
    Image.fromarray(j["picture"]).save(os.path.join(keep, f"cam{c}-merged.jpg"), quality=92)
    for k in sorted(codes):
        shutil.copy(held[k][0][c], os.path.join(keep, f"cam{c}-af{k:04d}.jpg"))
    box, single = j["box"], dict(zip(sorted(codes), j["single"]))
    facts.append(f"cam{c}: positions {sorted(codes)}, sharp blocks single {single}, merged {j['merged']} of "
                 f"{j['blocks']}, far blocks keep {j['far']:.2f}")
    check(f"cam{c}: the merged picture has more sharp blocks than any single shot", j["merged"] > max(j["single"]),
          f"single {single}, merged {j['merged']} of {j['blocks']}")
    check(f"cam{c}: the far blocks keep 90 % of the rest shot's sharpness", j["far"] >= 0.9,
          f"{j['far']:.2f} on {j['far_n']} blocks")
    check(f"cam{c}: the median block keeps 90 % of its sharpest shot", j["kept"] >= 0.9, f"{j['kept']:.2f}")
    check(f"cam{c}: the shared area is at least 85 % of the frame each way",
          box[2] - box[0] >= 0.85 * 2592 and box[3] - box[1] >= 0.85 * 1936, str(box))
check("at least one camera's view needs more than one position (the bench's view)", stacked >= 1, "; ".join(facts))

# the board's own merge (afmerge=3): its positions are the host rule's on the scores it logged, every merge step
# fitted, and its picture against this run's rest shot, block by block (the merged picture is in the rest shot's frame)
curves2 = focus_sweep.parse(con2)
want = {c: [k for k, _ in focus_sweep.stack(curves2[c])] for c in sorted(curves2)}
got = {int(m.group(1)): [int(v) for v in m.group(2).split()]
       for m in re.finditer(r"job: af cam(\d) stack ([\d ]+)", con2)}
merges = [(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), float(m.group(5)), "FAILED" in m.group(0),
           int(m.group(6)))
          for m in re.finditer(r"job: af cam(\d) merge (\d): code (\d+), (\d+) blocks taken, scale ([\d.]+)[^\n]*?\((\d+) ms\)",
                               con2)]
check("the board's merge check gave both pictures", len(own) == 2, f"{len(own)} pictures in {t_own:.1f} s")
check("the board chose the host rule's positions from its own sweep", got and got == want, f"board {got}, host {want}")
check("every merge step fitted and none failed",
      merges and not any(m[5] for m in merges) and len(merges) == sum(len(v) - 1 for v in got.values()),
      "; ".join(f"cam{m[0]} code {m[2]}: {m[3]} blocks, scale {m[4]:.4f}, {m[6]} ms" for m in merges))
check("each merge step's size fit is the lens's (within 1.5 % of 1 + 0.00025 (code - 230))",
      merges and all(abs(m[4] - (1 + 0.00025 * max(0, m[2] - 230))) <= 0.015 for m in merges),
      "; ".join(f"code {m[2]}: {m[4]:.4f}" for m in merges))
own_facts = []
for c in sorted(got):
    if len(got[c]) < 2 or len(own) != 2 or 0 not in held or len(held[0][0]) != 2:
        continue
    a, b = focus_sweep.blocks(held[0][0][c]), focus_sweep.blocks(own[c])
    detail = (a >= 1.5) | (b >= 1.5)
    better = int(((b > 1.15 * a) & detail).sum())
    worse = int(((b < 0.85 * a) & detail).sum())
    took = sum(m[3] for m in merges if m[0] == c)
    shutil.copy(own[c], os.path.join(keep, f"cam{c}-board-merged.jpg"))
    own_facts.append(f"cam{c}: positions {got[c]}, {took} blocks taken; against the rest shot {better} blocks "
                     f"sharper, {worse} less sharp, of {int(detail.sum())} with detail")
    check(f"cam{c}: the board's merged picture is sharper than the rest shot where it took blocks, nowhere worse",
          took > 0 and better >= 0.5 * took and worse <= 0.05 * detail.sum(), own_facts[-1])
check("the board merged at least one camera's picture", own_facts, "; ".join(own_facts))
r.values["Test run time"] = f"{time.time() - r.t0:.0f} s automated (run.py, {r.date}), no setup"
r.values["Focus stack"] = "; ".join(own_facts + facts)
r.values["Speed / rate against the top"] = (f"the sweep's check {t_sweep:.1f} s, then {len(held)} held shots "
                                              f"{t_shots:.1f} s (a check each, driven by the test); the board's own "
                                              f"sweep + merge check {t_own:.1f} s, merge steps "
                                              f"{'/'.join(str(m[6]) for m in merges)} ms")
shutil.rmtree(tmp, ignore_errors=True)
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass; {'; '.join(own_facts + facts)}."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
