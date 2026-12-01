#!/usr/bin/env python3
"""Drop leaks as their wet patch only, drawn by code on the FLUX batch's drop places (ML.txt 4.18, 2026-12-01).

Every drawn drop was judged unrealistic (user 2026-12-01: FLUX's beads "out of scale with the rest of the residue";
the shader's lens drops at 0.3-0.9 cm "disproportionally big and bright", at 1-4 mm still "unrealistic"). At the
cameras' distances a drop is a few pixels; what they see is the wet patch around it. So the three drop kinds
(floor-single-drop, floor-drop-cluster, ceiling-hanging-drop) become that patch: the place's mask (the kind's wet
ring in cm on the floor / ceiling plane, data_flux2_batch_masks.py) darkened as a reflectance change in linear light
(data_shader_leak_series.wet_ratio's look: dark 0.6-0.78 ** 2.2, mottled by blurred noise, ** 0.6 as its drops'
patch), soft edge. The wet patch sheet was "perfect" (user 2026-12-01).

The label: luma changed > 18 (as data_flux2_import.py), at least MIN_PX pixels, else "not seen" (red brick, dark
wood, far away: the patch is there but the camera would not see it) and not kept.

Names (naming skill), output/leaks-wetpatch/:
  shader-wetpatch-<floor|ceiling>-<kind>-<NNN>-area<AAA>-b<B>.jpg   area per 10,000, b = the 3x3 block of the
      label's centre (rows top down), as the FLUX and Nano Banana leaks
  ...-base.jpg -> ../scenes/nano-banana-scene-<scene>.jpg     ...-mask.jpg  the label, quality 100

    data_wet_patch_drops.py PLACES     PLACES = the batch's places folder (data_flux2_batch_masks.py output)
"""
import glob
import math
import os
import random
import re
import sys

import cv2
import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from lib import camera_look as L    # noqa: E402

DEST = os.path.join(HERE, "output", "leaks-wetpatch")
SCENES = os.path.join(HERE, "output", "scenes")
RING_CM = {"floor-single-drop": 4.5, "floor-drop-cluster": 7.5, "ceiling-hanging-drop": 4.5}   # mid of the sizes
MIN_PX = 20
W = np.array([0.299, 0.587, 0.114], np.float32)


def crop(base, m):
    """the patch on the place's mask: base uint8 H x W x 3, m bool -> uint8 picture"""
    ys, xs = np.nonzero(m)
    pad = 40
    y0, y1 = max(ys.min() - pad, 0), min(ys.max() + pad, m.shape[0])
    x0, x1 = max(xs.min() - pad, 0), min(xs.max() + pad, m.shape[1])
    sc = L.to_linear(base[y0:y1, x0:x1])
    mm = m[y0:y1, x0:x1].astype(np.float32)
    return sc, mm, (y0, y1, x0, x1)


def paint(base, m, kind, rng):
    sc, mm, (y0, y1, x0, x1) = crop(base, m)
    ppc = 2 * math.sqrt(mm.sum() / math.pi) / RING_CM[kind]         # px a cm: the ring's equivalent diameter
    soft = cv2.GaussianBlur(mm, (0, 0), max(1.0, 0.4 * ppc))
    nz = cv2.GaussianBlur(np.random.default_rng(rng.randrange(1 << 30)).normal(0, 1, mm.shape).astype(np.float32),
                          (0, 0), max(1.5, ppc))
    nz /= nz.std() + 1e-6                                           # the mottle: water soaks in unevenly
    dark = (rng.uniform(0.6, 0.78) ** 2.2 * np.exp(0.12 * nz)) ** 0.6
    out = base.copy()
    lin = sc * (1 + (dark - 1) * soft)[..., None]
    out[y0:y1, x0:x1] = np.clip(255 * lin ** (1 / 2.2), 0, 255).round().astype(np.uint8)
    return out


def main():
    places = sys.argv[1]
    os.makedirs(DEST, exist_ok=True)
    nxt = {}
    for f in os.listdir(DEST):
        mt = re.match(r"shader-wetpatch-(.+?)-(\d{3})-area", f)
        if mt:
            nxt[mt.group(1)] = max(nxt.get(mt.group(1), 0), int(mt.group(2)))
    kept = unseen = 0
    for mf in sorted(glob.glob(os.path.join(places, "*-mask.jpg"))):
        stem = os.path.basename(mf)[:-9]
        mt = re.match(r"\d+-(.+?)-area\d+-(.+)$", stem)
        kind, scene = mt.group(1), mt.group(2)
        if kind not in RING_CM:
            continue
        assert os.path.exists(os.path.join(SCENES, f"nano-banana-scene-{scene}.jpg")), scene
        base = np.asarray(Image.open(os.path.join(places, stem + "-base.jpg")).convert("RGB"))
        m = np.asarray(Image.open(mf).convert("L")) > 96
        res = paint(base, m, kind, random.Random("wetpatch " + stem))
        d = np.abs(res.astype(np.float32) @ W - base.astype(np.float32) @ W) > 18
        lab = np.asarray(Image.fromarray(d.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(3))
                         .filter(ImageFilter.MaxFilter(5))) > 0
        if lab.sum() < MIN_PX:
            unseen += 1
            continue
        ys, xs = np.nonzero(lab)
        h, w = lab.shape
        blk = 3 * min(2, int(ys.mean() * 3 / h)) + min(2, int(xs.mean() * 3 / w))
        nxt[kind] = nxt.get(kind, 0) + 1
        name = os.path.join(DEST, f"shader-wetpatch-{kind}-{nxt[kind]:03d}-area{int(round(10000 * lab.mean())):03d}"
                                  f"-b{blk}")
        Image.fromarray(res).save(name + ".jpg", quality=95)
        Image.fromarray(lab.astype(np.uint8) * 255).save(name + "-mask.jpg", quality=100)
        os.symlink(os.path.join("..", "scenes", f"nano-banana-scene-{scene}.jpg"), name + "-base.jpg")
        kept += 1
    print(f"kept {kept}, not seen {unseen} -> {DEST}")


if __name__ == "__main__":
    main()
