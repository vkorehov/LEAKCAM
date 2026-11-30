#!/usr/bin/env python3
"""Review sheets of the board cohorts made by data_generate_board.py: per picture its base, the picture, and the
picture with the mask's outline (red) -> review-sheets/<group>-<n>.jpg, 8 pictures a sheet. Groups: ceiling-leaks
(every nano-banana-ceiling-<kind> with a mask, sorted by kind), ceiling-light, ceiling-room.
    data_review_board.py
"""
import glob
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "images")
SHEETS = os.path.join(HERE, "review-sheets")
TW, TH, PER = 520, 388, 8


def tile(path, cohort):
    name = os.path.basename(path)[:-4]
    cur = Image.open(path).convert("RGB").resize((TW, TH))
    cells = []
    if os.path.lexists(path[:-4] + "-base.jpg"):
        cells.append(Image.open(path[:-4] + "-base.jpg").convert("RGB").resize((TW, TH)))
    cells.append(cur)
    if os.path.exists(path[:-4] + "-mask.jpg"):
        m = Image.open(path[:-4] + "-mask.jpg").convert("L").resize((TW, TH))
        edge = np.asarray(m.filter(ImageFilter.FIND_EDGES)) > 40
        o = np.asarray(cur).copy()
        o[edge] = (255, 0, 0)
        cells.append(Image.fromarray(o))
    row = Image.new("RGB", (TW * 3, TH + 22), (30, 30, 30))
    for i, c in enumerate(cells):
        row.paste(c, (i * TW, 22))
    ImageDraw.Draw(row).text((6, 4), name, fill=(255, 255, 255))
    return row


def main():
    os.makedirs(SHEETS, exist_ok=True)
    every = sorted(f for f in glob.glob(os.path.join(OUT, "nano-banana-ceiling-*.jpg")) if not f.endswith(("-base.jpg", "-mask.jpg")))
    groups = {"ceiling-light": [f for f in every if os.path.basename(f).startswith("nano-banana-ceiling-light-")],
              "ceiling-room": [f for f in every if os.path.basename(f).startswith("nano-banana-ceiling-room-")]}
    groups["ceiling-leaks"] = [f for f in every if f not in groups["ceiling-light"] + groups["ceiling-room"]]
    for group, files in sorted(groups.items()):
        for old in glob.glob(os.path.join(SHEETS, f"{group}-*.jpg")):
            os.remove(old)
        for k in range(0, len(files), PER):
            rows = [tile(f, group) for f in files[k:k + PER]]
            sheet = Image.new("RGB", (TW * 3, sum(r.height for r in rows)), (30, 30, 30))
            y = 0
            for r in rows:
                sheet.paste(r, (0, y))
                y += r.height
            out = os.path.join(SHEETS, f"{group}-{k // PER + 1:02d}.jpg")
            sheet.save(out, quality=88)
            print(out, len(rows))


if __name__ == "__main__":
    main()
