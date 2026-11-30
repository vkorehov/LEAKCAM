#!/usr/bin/env python3
"""Places for the FLUX.2 leak batch (ML.txt 4.18; user 2026-11-30: "start generating", "and then launch batch").

FLUX.2 paints into a mask, so the batch needs the places first: on the floor (down views) / the ceiling (up views),
found like the shader series does (data_shader_leak_series.surface: the plane in the scene's relight cache, by
normal and offset, stopped at walls, furniture, joists), the leak's size in centimetres on that plane (the
perspective follows). The kinds and their sizes follow the prompts (WHAT in data_flux2_leaks_kaggle.py); trails and
seeps are long thin shapes at a random angle. Needs output/relight-cache (the PC).

Out, one item per place, named like the test set so the test script paints them unchanged:
  OUTDIR/NNNN-<kind>-areaAAA-<scene>-base.jpg   the dry scene (a copy: the upload needs the pixels)
  OUTDIR/NNNN-<kind>-areaAAA-<scene>-mask.jpg   the place, quality 100; area = its share per 10,000
The test script goes into OUTDIR too (the batch notebook runs it on the items).
<scene> = the scene's name without "nano-banana-scene-" (data_flux2_import.py links the wet picture back to it).

    data_flux2_batch_masks.py OUTDIR [--per-scene 2] [--seed 1]
"""
import argparse
import glob
import math
import os
import random
import shutil
import sys

import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.join(HERE, "..")
sys.path.insert(0, STAGE)
import data_relight_scenes as R          # noqa: E402  CACHE, SCENES, W, H, HFOV
import data_shader_leak_series as S      # noqa: E402  surface, outline

# kind: (long side cm, short side cm or None = round); the prompts' sizes with the halo/ring included
FLOOR = {"floor-single-drop": ((3, 6), None), "floor-drop-cluster": ((5, 10), None),
         "floor-small-puddle": ((5, 12), None), "floor-damp-spot": ((6, 14), None),
         "floor-wall-trail": ((15, 40), (2, 4))}
CEILING = {"ceiling-hanging-drop": ((3, 6), None), "ceiling-damp-spot": ((4, 10), None),
           "ceiling-pinhole-halo": ((3, 7), None), "ceiling-seam-seep": ((10, 30), (1, 2.5)),
           "ceiling-fresh-ring": ((8, 16), None)}
MIN_PX = 150                              # smaller is a few pixels at 512: nothing the model can draw


def place(c, sn, kind, size, rng):
    """-> the mask (H x W bool) of one leak on the scene's floor / ceiling plane, or None"""
    valid, p, nrm = S.surface(c, sn)
    f = (R.W / 2) / np.tan(R.HFOV / 2)
    mpp = p[..., 2] / f                                       # metres a pixel
    a = rng.uniform(*size[0]) / 200                           # half the long side, m
    b = rng.uniform(*size[1]) / 200 if size[1] else a
    dt = cv2.distanceTransform(valid, cv2.DIST_L2, 5) * mpp
    ok = np.argwhere(dt > 0.6 * a)
    if not len(ok):
        return None
    cy, cx = ok[rng.randrange(len(ok))]
    e = np.array([1.0, 0, 0], np.float32)
    u = e - nrm * float(e @ nrm)
    u /= np.linalg.norm(u)
    v = np.cross(nrm, u)
    d = p - p[cy, cx]
    pu, pv = (d * u).sum(-1), (d * v).sum(-1)                 # plane coordinates, m
    t = rng.uniform(0, math.pi)                               # the long axis' angle
    qu, qv = pu * math.cos(t) + pv * math.sin(t), -pu * math.sin(t) + pv * math.cos(t)
    shape = S.outline(rng)
    m = (np.sqrt((qu / a) ** 2 + (qv / b) ** 2) < shape(np.arctan2(qv / b, qu / a))) & (valid > 0)
    return m if m.sum() >= MIN_PX else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--per-scene", type=int, default=2)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    scenes = sorted(f for f in glob.glob(os.path.join(R.SCENES, "nano-banana-scene-*.jpg"))
                    if os.path.exists(os.path.join(R.CACHE, os.path.basename(f)[:-4] + ".npz")))
    n = 0
    for i, s in enumerate(scenes):
        sn = os.path.basename(s)
        c = np.load(os.path.join(R.CACHE, sn[:-4] + ".npz"))
        kinds = CEILING if "-up-" in sn else FLOOR
        names = list(kinds)
        img = Image.open(s)
        for k in range(a.per_scene):
            rng = random.Random(f"flux2 place {a.seed} {sn} {k}")
            kind = names[(i * a.per_scene + k) % len(names)]      # every kind as often
            for _ in range(5):
                m = place(c, sn, kind, kinds[kind], rng)
                if m is not None:
                    break
            else:
                print(sn, kind, "no place", flush=True)
                continue
            mk = cv2.resize(m.astype(np.uint8) * 255, img.size, interpolation=cv2.INTER_NEAREST)
            n += 1
            area = int(round(10000 * (mk > 0).mean()))
            stem = os.path.join(a.out, f"{n:04d}-{kind}-area{area:03d}-{sn[len('nano-banana-scene-'):-4]}")
            shutil.copy(s, stem + "-base.jpg")
            Image.fromarray(mk).save(stem + "-mask.jpg", quality=100)
    shutil.copy(os.path.join(HERE, "data_flux2_leaks_kaggle.py"), a.out)   # the batch notebook runs it
    print(n, "places on", len(scenes), "scenes")


if __name__ == "__main__":
    main()
