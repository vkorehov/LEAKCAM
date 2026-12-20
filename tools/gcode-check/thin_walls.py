#!/usr/bin/env python3
"""Check a sliced G-code file (OrcaSlicer) for thin features that will print with air in them, before it is printed.

Why (2026-12-20, CR-10, the cradle's 1.2 mm bar, three prints lost): with the Arachne wall generator a wall is split
into a whole number of lines whose width is stretched to fill it. Just under the thickness where one more line fits,
the lines are at their widest: a 1.2 mm wall at 0.45 mm line width came out as TWO lines 0.6 mm wide from a 0.4 mm
nozzle, with nothing between them. Two lines that wide only just meet; the smallest shortfall (the start after a
travel on a Bowden tube) leaves air between them. Temperature, flow and pressure advance did not cure it; 0.42 mm
line width did, by moving the threshold (three lines), which is luck for that one thickness. So every file is
checked, whatever the settings:

  1. stretched wall lines: wall moves (outer, inner, overhang wall) wider than --wide (default 1.25 x nozzle), by
     place: where, which layers, how wide, how long;
  2. narrow places without plastic: each layer drawn at 0.02 mm with every line at the width its plastic fills,
     then the area a 0.5 mm closing adds (slits and pinholes inside the part), by place.

    thin_walls.py file.gcode [--nozzle 0.4] [--wide 0.5] [--slit 0.3] [--png layer_index]
Exit 1 when a wall line is wider than --wide over 2 mm or more of length in a place in two or more layers (the
first layer is left out: its line is wider on purpose), or a place has more than --slit mm2 without plastic in a
layer (places beside sparse infill are left out: it is open on purpose). The fix is in the slicer or the model, never in the G-code: another wall line
width (try +-0.03 steps), a lower minimum wall width, or the feature's thickness; slice again and check again.

A line's width from its plastic: OrcaSlicer's line is a rectangle with round ends, area = (w - h) h + pi h^2 / 4, so
w = area / h + h (1 - pi / 4). For the drawing the line is as wide as a rectangle of that area (area / h): what the
plastic can fill without counting on squeeze-out.
"""
import argparse
import re
import sys

import cv2
import numpy as np

WALLS = ("Outer wall", "Inner wall", "Overhang wall")
SKIP = ("Skirt", "Brim", "Support", "Support interface", "Custom", "Prime tower")
STEP = 0.02                                  # mm per pixel of the drawing


def moves(path):
    """-> layers: [(x0, y0, x1, y1, plastic area mm2, role, layer height)]"""
    area = np.pi * (1.75 / 2) ** 2
    layers, cur, x, y, e, role, rel, h = [], None, 0.0, 0.0, 0.0, "", True, 0.2
    for line in open(path, errors="replace"):
        if line.startswith(";LAYER_CHANGE"):
            cur = []
            layers.append(cur)
        elif line.startswith(";TYPE:"):
            role = line[6:].strip()
        elif line.startswith(";HEIGHT:"):
            h = float(line[8:])
        elif line.startswith("; filament_diameter ="):
            area = np.pi * (float(line.split("=")[1].split(",")[0]) / 2) ** 2
        elif line.startswith("M82"):
            rel = False
        elif line.startswith("M83"):
            rel = True
        elif line.startswith("G92") and "E" in line:
            e = 0.0
        elif line.startswith(("G1 ", "G0 ")):
            m = {k: float(v) for k, v in re.findall(r"([XYE])(-?\d*\.?\d+)", line.split(";")[0])}
            nx, ny, de = m.get("X", x), m.get("Y", y), 0.0
            if "E" in m:
                de = m["E"] if rel else m["E"] - e
                e = e + de if rel else m["E"]
            d = float(np.hypot(nx - x, ny - y))
            if cur is not None and de > 0 and d > 1e-4 and role not in SKIP:
                cur.append((x, y, nx, ny, de * area / d, role, h))
            x, y = nx, ny
    if not layers:
        raise SystemExit(f"{path}: no ;LAYER_CHANGE lines (not an OrcaSlicer file?)")
    return layers


def places(items, reach=1.5):
    """items [(x, y, layer, value)] -> groups of items within `reach` mm of each other in x, y (any layer)"""
    groups = []
    for it in items:
        for g in groups:
            if abs(g[0][0] - it[0]) <= reach and abs(g[0][1] - it[1]) <= reach:
                g.append(it)
                break
        else:
            groups.append([it])
    return groups


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("gcode")
    ap.add_argument("--nozzle", type=float, default=0.4)
    ap.add_argument("--wide", type=float, help="wall lines wider than this are stretched (default 1.25 x nozzle)")
    ap.add_argument("--slit", type=float, default=0.3, help="mm2 without plastic in one place of a layer that fails")
    ap.add_argument("--png", type=int, help="write this layer's drawing to <gcode>.layer<N>.png")
    a = ap.parse_args()
    wide = a.wide or 1.25 * a.nozzle
    layers = moves(a.gcode)
    fat, slits, widths = [], [], []
    for n, layer in enumerate(layers):
        if not layer:
            continue
        for x0, y0, x1, y1, ar, role, h in layer:
            if role in WALLS:
                w = ar / h + h * (1 - np.pi / 4)
                d = float(np.hypot(x1 - x0, y1 - y0))
                widths.append((w, d))
                if w > wide and n > 0:               # the first layer has its own, wider line on purpose
                    fat.append(((x0 + x1) / 2, (y0 + y1) / 2, n, (w, d)))
        pts = np.array([s[:4] for s in layer])
        ox, oy = pts[:, [0, 2]].min() - 1, pts[:, [1, 3]].min() - 1
        img = np.zeros((int((pts[:, [1, 3]].max() + 1 - oy) / STEP), int((pts[:, [0, 2]].max() + 1 - ox) / STEP)), np.uint8)
        for x0, y0, x1, y1, ar, role, h in layer:
            cv2.line(img, (int((x0 - ox) / STEP), int((y0 - oy) / STEP)), (int((x1 - ox) / STEP), int((y1 - oy) / STEP)),
                     255, max(1, int(round(min(ar / h, 3 * a.nozzle) / STEP))), cv2.LINE_AA)
        img = (img > 127).astype(np.uint8)
        # sparse infill is open on purpose: its cells' corners are not slits (the clamps' gyroid failed the first
        # form of this check, 2026-12-20). Nothing within 0.6 mm of a sparse infill line counts
        open_ = np.zeros_like(img)
        for x0, y0, x1, y1, ar, role, h in layer:
            if role == "Sparse infill":
                cv2.line(open_, (int((x0 - ox) / STEP), int((y0 - oy) / STEP)), (int((x1 - ox) / STEP), int((y1 - oy) / STEP)),
                         1, int(1.2 / STEP))
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(0.5 / STEP), int(0.5 / STEP)))
        gap = cv2.morphologyEx(img, cv2.MORPH_CLOSE, k) - img
        cnt, lab, st, cen = cv2.connectedComponentsWithStats(gap)
        for i in range(1, cnt):
            mm2 = st[i, 4] * STEP * STEP
            if mm2 >= 0.05 and not open_[lab == i].any():
                slits.append((cen[i][0] * STEP + ox, cen[i][1] * STEP + oy, n, mm2))
        if a.png == n:
            cv2.imwrite(f"{a.gcode}.layer{n}.png", (255 - img * 255 + gap * 120)[::-1])
    bad = 0
    ws = np.array([w for w, _ in widths])
    ds = np.array([d for _, d in widths])
    print(f"{a.gcode}: {len(layers)} layers; wall lines {ds.sum():.0f} mm, width median {np.median(ws):.2f}, "
          f"widest {ws.max():.2f} mm; wider than {wide:.2f}: {ds[ws > wide].sum():.1f} mm of line")
    print(f"stretched wall lines (wider than {wide:.2f} mm, {wide / a.nozzle:.2f} x the nozzle):")
    for g in sorted(places(fat), key=lambda g: -sum(v[1] for *_, v in g)):
        length = sum(v[1] for *_, v in g)
        per_layer = length / len({it[2] for it in g})
        fail = per_layer >= 2.0 and len({it[2] for it in g}) >= 2
        bad += fail
        print(f"  {'FAIL' if fail else 'note'} at X{g[0][0]:.1f} Y{g[0][1]:.1f}: layers {min(it[2] for it in g)}-"
              f"{max(it[2] for it in g)}, up to {max(v[0] for *_, v in g):.2f} mm wide, {per_layer:.1f} mm of line a layer")
    if not fat:
        print("  none")
    print(f"narrow places without plastic (a 0.5 mm closing fills them; FAIL from {a.slit} mm2 in a layer):")
    shown = 0
    for g in sorted(places(slits), key=lambda g: -max(it[3] for it in g)):
        worst = max(it[3] for it in g)
        fail = worst >= a.slit
        bad += fail
        if fail or shown < 6:
            shown += 1
            print(f"  {'FAIL' if fail else 'note'} at X{g[0][0]:.1f} Y{g[0][1]:.1f}: layers {min(it[2] for it in g)}-"
                  f"{max(it[2] for it in g)}, up to {worst:.2f} mm2 in a layer")
    if not slits:
        print("  none")
    print("FAIL: do not print; change the wall line width, the minimum wall width or the feature" if bad else "ok")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
