#!/usr/bin/env python3
"""How well each difference channel of DIFFS_PAIR alone tells a small surface change from a light change, with no
net at all: numbers on our data before (and beside) the trained variants. User 2026-11-14: "experiment in this
directions, get some numbers on our data".

The detector here is as dumb as can be, so the channel is what is measured: the channel's size (its distance from
"no change") averaged per 16x16 cell, the hottest cell is the pair's score. Thresholds from the negatives as in
the nets' report: strict = no negative above, 99 % = the level 99 % of the negatives stay under.

  A  floor: the held-out real poured water cut to small discs (small_wet) against its dry base; negatives: the
     validation frames against themselves under a made light change (light()), 600 pairs
  B  board: the made ceiling leaks (Nano Banana, small kinds apart) against their base, 320x240 and 4x finer;
     negatives 1: the same bases under a made light change; negatives 2: REAL light changes: two board pictures of
     the same camera and scene at different times of the day (kept when their edges agree: the scene did not move)

    ~/watermeter/.venv/bin/python model_channel_stats.py          about 3 minutes
"""
import glob
import itertools
import os
import random
import re
import sys

import numpy as np

sys.argv, ARGV = sys.argv[:1], sys.argv[1:]
from lib import change_net as t  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MADE = os.path.join(HERE, "..", "step2-change-synthetic", "output", "images")
BOARD = os.path.join(HERE, "..", "step1-change-real", "board-2026-11-14")
SMALL = ("single-hanging-drop", "small-damp-spot", "hairline-drip-trail", "small-drop-cluster", "small-fresh-ring",
         "seam-seep", "pinhole-wet-halo")
# kind -> (an encoding that holds it, its channel there, the channel's "no change" level)
KINDS = {"plain": ("pair-ncc", 2, 128), "ratio": ("pair-ratio", 1, 128), "hp": ("pair-hp", 1, 128),
         "lnorm": ("pair-lnorm", 1, 128), "ncc": ("pair-ncc", 1, 0), "grad": ("pair-grad", 1, 0),
         "chroma": ("pair-chroma", 1, 0)}
NAMES = {"plain": "plain difference (now)", "ratio": "log ratio", "hp": "log ratio, smooth part off",
         "lnorm": "locally normalised", "ncc": "1 - local correlation", "grad": "gradient direction",
         "chroma": "colour at equal brightness"}


def scores(ref, cur):
    """the hottest cell of each channel for each pair -> {kind: N}"""
    out = {}
    for kind, (enc, ch, zero) in KINDS.items():
        t.ENC = enc
        s = []
        for i in range(0, len(ref), 32):
            x = t.encode_pair(np.stack(ref[i:i + 32]), np.stack(cur[i:i + 32]))[..., ch].astype(np.float32)
            c = np.abs(x - zero).reshape(len(x), t.GH, t.CELL, t.GW, t.CELL).mean(axis=(2, 4))
            s.append(c.reshape(len(x), -1).max(1))
        out[kind] = np.concatenate(s)
    return out


def cell_maps(ref, cur, kind):
    enc, ch, zero = KINDS[kind]
    t.ENC = enc
    x = np.concatenate([t.encode_pair(np.stack(ref[i:i + 32]), np.stack(cur[i:i + 32]))[..., ch].astype(np.float32)
                        for i in range(0, len(ref), 32)])
    return np.abs(x - zero).reshape(len(x), t.GH, t.CELL, t.GW, t.CELL).mean(axis=(2, 4))


def cells_apart(trio, refs, rng, radius=20):
    """cell against cell, no "hottest of 300": the cells inside a small wet disc (also under a made light) against
    every cell of the light-only pairs -> the area under the curve (0.5 chance, 1 perfect) and the wet cells found
    while 1 % / 0.1 % of the light-only cells are let through"""
    b = [x[0] for x in trio]
    made = [t.small_wet(x[0], x[1], x[2], rng, radius) for x in trio]
    cur = [t.light(m[0], rng) for m in made]
    wet = np.stack([m[1] for m in made]) > 0
    lit = [t.light(r, rng) for r in refs]
    print(f"\nA2. floor, cell by cell: the cells of a {100 * 3.1416 * radius * radius / (t.BH * t.BW):.1f} % wet disc under a made "
          f"light ({int(wet.sum())} cells) against all cells of {len(refs)} light-only pairs")
    print(f"  {'channel':28s}  area under curve   wet cells found at 1 % / 0.1 % of light cells passed")
    for kind in KINDS:
        p = cell_maps(b, cur, kind)[wet]
        n = cell_maps(refs, lit, kind).ravel()
        order = np.sort(n)
        auc = np.searchsorted(order, p).mean() / len(n)
        print(f"  {NAMES[kind]:28s}  {auc:10.3f}        {np.mean(p > np.percentile(n, 99)):6.0%} / "
              f"{np.mean(p > np.percentile(n, 99.9)):.0%}")


def table(title, pos, negs):
    """pos: [(column, {kind: scores})], negs: [(name, {kind: scores})]: per negative set, found strict / 99 %"""
    for nname, neg in negs:
        print(f"\n{title}; negatives: {nname} (n {len(next(iter(neg.values())))})")
        print(f"  {'channel':28s}" + "".join(f"{c:>14s}" for c, _ in pos) + "    found: strict / 99 %")
        for kind in KINDS:
            thr, thr99 = neg[kind].max(), np.percentile(neg[kind], 99)
            print(f"  {NAMES[kind]:28s}" + "".join(
                f"{f'{np.mean(p[kind] > thr):.0%} / {np.mean(p[kind] > thr99):.0%}':>14s}" for _, p in pos))


def scale(s):
    t.S, t.H, t.W = s, t.BH * s, t.BW * s
    t.GH, t.GW = t.H // t.CELL, t.W // t.CELL


def floor():
    rng = random.Random(1)
    files = sorted(f for f in glob.glob(os.path.join(t.REAL_WET, "real-wet-*.jpg"))
                   if not f.endswith(("-base.jpg", "-mask.jpg")))
    trio = [(t.gray(f[:-4] + "-base.jpg"), t.gray(f), t.cells(f[:-4] + "-mask.jpg")) for f in files]
    trio = [x for x in trio if x[2].max() > 0]
    pos = []
    for radius in (5, 8, 12, 20, 35):
        cur = [t.small_wet(b, c, cel, rng, radius)[0] for b, c, cel in trio]
        share = 100 * 3.1416 * radius * radius / (t.BH * t.BW)
        pos.append((f"{share:.1f} %", scores([b for b, _, _ in trio], cur)))
        pos.append((f"{share:.1f} % lit", scores([b for b, _, _ in trio], [t.light(c, rng) for c in cur])))
    d = t.load()
    vi = list(np.flatnonzero(d["val"]))
    refs = [d["ref"][i] for i in rng.sample(vi, min(600, len(vi)))]
    neg = scores(refs, [t.light(r, rng) for r in refs])
    cells_apart(trio, refs, rng)
    table(f"A. floor, real water as a small disc ({len(trio)} frames; 'lit': also under a made light change)",
          pos, [("made light on validation frames", neg)])


def board(s):
    scale(s)
    rng = random.Random(2)
    leaks = sorted(f for f in glob.glob(os.path.join(MADE, "nano-banana-ceiling-*-sev*.jpg"))
                   if not f.endswith(("-base.jpg", "-mask.jpg")))
    groups = {"small kinds": [f for f in leaks if re.search("ceiling-(" + "|".join(SMALL) + ")-", f)],
              "other kinds": [f for f in leaks if not re.search("ceiling-(" + "|".join(SMALL) + ")-", f)]}
    pos, bases = [], []
    for name, fs in groups.items():
        b, c = [t.gray(f[:-4] + "-base.jpg") for f in fs], [t.gray(f) for f in fs]
        bases += b
        pos.append((f"{name} {len(fs)}", scores(b, c)))
        pos.append(("... lit", scores(b, [t.light(x, rng) for x in c])))
    made = scores(bases * 6, [t.light(x, rng) for x in bases * 6])
    # real light changes: the same camera's pictures over the day whose edges agree (the scene stood still)
    import cv2
    pics = {}
    for f in sorted(glob.glob(os.path.join(BOARD, "*.jpg"))):
        pics.setdefault(re.search(r"-p(\d)\.jpg$", f).group(1), []).append(t.gray(f))

    def edges(x):
        g = cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 2.0 * s)
        e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
        return e - e.mean()
    ra, rb, seen = [], [], 0
    for cam, ims in pics.items():
        es = [edges(x) for x in ims]
        for i, j in itertools.combinations(range(len(ims)), 2):
            seen += 1
            if (es[i] * es[j]).sum() / np.sqrt((es[i] ** 2).sum() * (es[j] ** 2).sum()) > 0.9:
                ra.append(ims[i])
                rb.append(ims[j])
    real = scores(ra, rb)
    print(f"\nreal light pairs: {len(ra)} of {seen} same-camera board pairs kept (edges agree above 0.9)")
    table(f"B. board at {t.W}x{t.H}, made ceiling leaks against their base", pos,
          [("made light on the same bases", made), ("REAL light changes between board pictures", real)])


def board_scales():
    """the frame's resolution alone: the made ceiling leaks under a made light against their bases under a made
    light, cell by cell (16x16 px cells of the frame at that size) and by the hottest cell, at 320x240 up to the
    camera's 2560x1920. Two readings of each channel: its windows kept the same size in the SCENE (they grow with
    the frame) and kept the same size in PIXELS (they see finer detail as the frame grows)."""
    leaks = sorted(f for f in glob.glob(os.path.join(MADE, "nano-banana-ceiling-*-sev*.jpg"))
                   if not f.endswith(("-base.jpg", "-mask.jpg")))
    small = [f for f in leaks if re.search("ceiling-(" + "|".join(SMALL) + ")-", f)]
    print(f"\nC. board, the frame's size: {len(small)} made small ceiling leaks (mask share median "
          f"{np.median([int(re.search(r'area(\d+)', f).group(1)) for f in small]) / 10:.2f} % of the frame) under a made "
          "light, against the same bases under a made light (2 each)")
    print("   per channel: area under the curve cell by cell, wet cells found at 1 % of light cells passed, "
          "leaks found by the hottest cell strict / 99 %")
    for fs in (1, 2, 4, 8):
        for ks, word in ((fs, "windows fixed in the scene"), (1, "windows fixed in pixels")):
            if fs == 1 and ks != 1:
                continue
            scale(fs)
            t.S = ks
            rng = random.Random(3)
            b = [t.gray(f[:-4] + "-base.jpg") for f in small]
            c = [t.light(t.gray(f), rng) for f in small]
            wet = np.stack([t.cells(f[:-4] + "-mask.jpg") for f in small]) > 0
            nb = b * 2
            nc = [t.light(x, rng) for x in nb]
            print(f"\n  frame {t.W}x{t.H}, {word}; wet cells {int(wet.sum())}, a cell = {16 / fs:.0f} px of the 320x240 frame")
            for kind in ("plain", "lnorm", "ncc", "grad"):
                p, n = cell_maps(b, c, kind), cell_maps(nb, nc, kind)
                pw, nn = p[wet], np.sort(n.ravel())
                auc = np.searchsorted(nn, pw).mean() / len(nn)
                hot, nhot = p.reshape(len(p), -1).max(1), n.reshape(len(n), -1).max(1)
                print(f"    {NAMES[kind]:26s} {auc:6.3f}   {np.mean(pw > np.percentile(nn, 99)):5.0%}   "
                      f"{np.mean(hot > nhot.max()):4.0%} / {np.mean(hot > np.percentile(nhot, 99)):.0%}")
    scale(1)


if __name__ == "__main__":
    if "--scales" in ARGV:
        board_scales()
        sys.exit()

    if "--board-only" not in ARGV:
        floor()
    board(1)
    board(4)
