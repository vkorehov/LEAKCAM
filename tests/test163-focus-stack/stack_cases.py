#!/usr/bin/env python3
"""test163, host part: the rule that chooses the lens positions to shoot and merge (focus_sweep.stack, DESIGN.md
5.3.31; user 2026-12-20: "our priority is surfaces", "we need range of focuses. 2..3", "cover will look thru some
wires, some pipes, etc and still need to focus on surfaces") on made-up sweeps, then the merge judged on a recorded
view (pictures of one view at every lens position, leakcam-ml step1-change-real/board-<date>-focus).
    stack_cases.py [<focus folder> [<camera>]]      exit 0 = every case ok
"""
import ctypes
import glob
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "test-runner"))
import focus_sweep   # noqa: E402

CODES = list(range(0, 1024, 64))
bad = 0

# the board's own rule (firmware/k230_app/main/af.c af_stack) built for this host: it must choose what the host's does
_so = os.path.join(tempfile.mkdtemp(prefix="test163-"), "libaf.so")
subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-I", os.path.join(REPO, "firmware", "k230_app", "common"), "-o", _so, os.path.join(REPO, "firmware", "k230_app", "main", "af.c"), "-lm"],
               check=True)
AF = ctypes.CDLL(_so)
AF.af_add.argtypes = (ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_float)


def board_stack(curves, most=3):
    """{code: [scores]} through the board's af_add / af_stack -> the codes it chooses"""
    AF.af_reset()
    for code, scores in curves.items():
        for tile, v in enumerate(scores):
            if v is not None:
                AF.af_add(0, code, tile, v)
    out = (ctypes.c_uint * 3)()
    return list(out[:AF.af_stack(0, out, most)])


def bell(peak, height=10.0, width=96.0, base=0.5):
    return [base + height * np.exp(-((c - peak) / width) ** 2) for c in CODES]


def sweep(tiles):
    """tiles: one score curve per tile (None = outside the lens circle) -> {code: [scores]}"""
    return {c: [None if t is None else round(float(t[i]), 1) for t in tiles] for i, c in enumerate(CODES)}   # tenths, as logged


def case(name, tiles, want, **kw):
    global bad
    got = [c for c, _ in focus_sweep.stack(sweep(tiles), **kw)]
    ok = got == want
    bad += not ok
    print(f"{'ok' if ok else 'FAIL'} {name}: {got}" + ("" if ok else f" (want {want})"))
    if "weights" not in kw:                      # the board has no weights (the net's part is not on it yet)
        brd = board_stack(sweep(tiles), kw.get("most", 3))
        if brd != got:
            bad += 1
            print(f"FAIL {name}: the board's af_stack chooses {brd}")


flat = [0.5] * len(CODES)
case("one far plane: the lens at rest alone", [bell(0)] * 12, [0])
case("a plain wall, nothing to focus on: the lens at rest", [flat] * 12, [0])
case("wires at the lens before a plain wall: rest for the wall, then the wires", [flat] * 8 + [bell(512)] * 6, [0, 512])
case("detail far and near: rest, then the near plane", [bell(0)] * 8 + [bell(576)] * 6, [0, 576])
case("three distances: three positions, rest first, then the bigger group",
     [bell(0)] * 6 + [bell(384)] * 4 + [bell(768)] * 5, [0, 768, 384])
case("four distances, three shots at most: the smallest group left out",
     [bell(0)] * 6 + [bell(320)] * 5 + [bell(640)] * 4 + [bell(960)] * 2, [0, 320, 640])
case("two shots at most", [bell(0)] * 6 + [bell(320)] * 5 + [bell(640)] * 4, [0, 320], most=2)
case("a near group under a tenth of the picture: not worth a shot", [bell(0)] * 19 + [bell(704)], [0])
case("one near tile among few with detail (over a tenth, but alone): no shot for it", [bell(0)] * 8 + [bell(384)], [0])
case("two groups as big: the lower code first", [bell(0)] * 4 + [bell(320)] * 5 + [bell(704)] * 5, [0, 320, 704])
case("tiles outside the lens circle are left out", [None] * 5 + [bell(0)] * 6 + [bell(448)] * 4, [0, 448])
case("the net's weights: the near clutter weighs nothing, no shot for it",
     [bell(0)] * 6 + [bell(576)] * 6, [0], weights=[1.0] * 6 + [0.0] * 6)
case("the net's weights: a few heavy tiles win the second shot",
     [bell(0)] * 4 + [bell(320)] * 6 + [bell(704)] * 2, [0, 704], weights=[1.0] * 4 + [0.1] * 6 + [5.0] * 2, most=2)


def stuck(peak, start=256):
    """a tile's curve on a lens that does not move below `start`: flat there (with grain), a bell from it on"""
    b = bell(peak)
    return [b[CODES.index(start)] * (1.04 if i % 2 else 0.97) if c < start else b[i] for i, c in enumerate(CODES)]


case("a lens that stays at rest below 256, one far plane: no second shot inside that range", [stuck(256)] * 12, [0])
case("the same lens, near detail too: rest, then the near plane", [stuck(256)] * 8 + [stuck(640)] * 6, [0, 640])

# the merge on a recorded view: every block of the merged picture close to its sharpest single shot
if len(sys.argv) > 1:
    folder, cam = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1
    sweeps = glob.glob(os.path.join(folder, "*-afsweep.txt"))
    curves = focus_sweep.parse(open(sweeps[0]).read())[cam]
    shots = {int(re.search(r"-af(\d{4})-", p).group(1)): p for p in glob.glob(os.path.join(folder, f"*-af[0-9]*-cam{cam}.jpg"))}
    use = sorted({min(shots, key=lambda k: abs(k - c)) for c, _ in focus_sweep.stack(curves)})
    j = focus_sweep.judged([shots[c] for c in use])
    box, won, mrg, kept, far = j["box"], j["single"], j["merged"], j["kept"], j["far"]
    print(f"view cam{cam}: positions {use}, shared area {box}, {j['blocks']} blocks where focus matters; sharp "
          f"(>= 90 % of the best shot): single shots {dict(zip(use, won))}, merged {mrg}; merged keeps a median "
          f"{kept:.2f} of the best shot's sharpness, {far:.2f} on the {j['far_n']} far blocks")
    for name, ok in (("merged: more sharp blocks than any single shot", mrg > max(won)),
                     ("merged: the far blocks keep 90 % of the rest shot's sharpness", far >= 0.9),
                     ("merged: the median block keeps 90 % of its best shot's sharpness", kept >= 0.9),
                     ("the shared area is at least 85 % of the frame each way",
                      (box[2] - box[0]) >= 0.85 * 2592 and (box[3] - box[1]) >= 0.85 * 1936)):
        bad += not ok
        print(f"{'ok' if ok else 'FAIL'} {name}")
sys.exit(1 if bad else 0)
