#!/usr/bin/env python3
"""10 leaks by each of the other ways, for the user's review (user 2026-11-20: "get 10 pictures from each method and
let me review"; ML.txt 3c "LEAKS ON THE SCENES"). Nano Banana's own 10 are output/leaks (approved).

  copy    an approved Nano Banana leak cut out by its mask (how it changed its surface: wet / dry inside the mask),
          scaled from its view's centimetres to the target's and multiplied into another scene of the same
          direction, any block (lib/tiles.patch / put)
  water   real poured water of the leakcam project's floor pairs (another camera, 640x480: lib/change_net.ml_pairs),
          the same way, floor views only
  shader  a physical wet look drawn by code: a damp patch darkens the surface (water fills the pores: the albedo
          down, the colour a little deeper), a puddle also smooths it and takes a faint sheen, a drop is a small
          lens (the surface under it magnified) with a dark rim and a bright highlight
The size in cm -> pixels: the scenes' views (data_generate_scenes VIEWS) and the field of view (2.77 x the distance
across: DESIGN.md 5.3.21): 15 cm, 50 cm, 1 m, 40 cm, 3 m for views 001-005.

Names: <method>-leak-<floor|ceiling>-<kind>-<NNN>-cm<CC>-b<B>.jpg (+ -base.jpg link, -mask.jpg), output/leaks-review/.
Review only: no training reads this folder.
"""
import glob
import os
import random
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from lib import tiles as T          # noqa: E402
from lib import change_net as CN    # noqa: E402

SCENES = os.path.join(HERE, "output", "scenes")
LEAKS = os.path.join(HERE, "output", "leaks")
OUT = os.path.join(HERE, "output", "leaks-review")
DIST = {1: 0.15, 2: 0.5, 3: 1.0, 4: 0.4, 5: 3.0}     # the views' distance, m


def px_per_cm(scene, width):
    v = int(os.path.basename(scene)[-7:-4])
    return width / (2.77 * DIST[v] * 100)


def place(img, rng, r):
    """a centre in a random block, the leak inside the frame -> (cx, cy, block)"""
    h, w = img.shape[:2]
    b = rng.randrange(9)
    by, bx = divmod(b, 3)
    cx = int(np.clip((bx + rng.uniform(0.2, 0.8)) * w / 3, r + 2, w - r - 3))
    cy = int(np.clip((by + rng.uniform(0.2, 0.8)) * h / 3, r + 2, h - r - 3))
    return cx, cy, b


def save(method, up, kind, cm, img, mask, scene, b, n):
    name = f"{method}-leak-{'ceiling' if up else 'floor'}-{kind}-{n:03d}-cm{int(round(cm)):02d}-b{b}"
    Image.fromarray(img).save(os.path.join(OUT, name + ".jpg"), quality=95)
    Image.fromarray(((mask > 0.3) * 255).astype(np.uint8)).save(os.path.join(OUT, name + "-mask.jpg"), quality=100)
    os.symlink(os.path.join("..", "scenes", os.path.basename(scene)), os.path.join(OUT, name + "-base.jpg"))
    return name


def scenes_of(up):
    return sorted(f for f in glob.glob(os.path.join(SCENES, "nano-banana-scene-*.jpg")) if ("-up-" in f) == up)


def copy(rng, n=10):
    src = sorted(f for f in glob.glob(os.path.join(LEAKS, "nano-banana-leak-*.jpg"))
                 if not f.endswith(("-base.jpg", "-mask.jpg")))
    out = []
    for i in range(n):
        s = src[i % len(src)]
        base = np.asarray(Image.open(s[:-4] + "-base.jpg").convert("RGB"))
        wet = np.asarray(Image.open(s).convert("RGB"))
        mask = np.asarray(Image.open(s[:-4] + "-mask.jpg").convert("L"))
        ratio, alpha = T.patch(base, wet, mask, rng)
        up = "-ceiling-" in s
        r_src = np.sqrt((mask > 96).sum() / np.pi)
        cm = 2 * r_src / px_per_cm(os.path.realpath(s[:-4] + "-base.jpg"), base.shape[1])
        tgt = rng.choice([f for f in scenes_of(up) if os.path.realpath(f) != os.path.realpath(s[:-4] + "-base.jpg")])
        img = np.asarray(Image.open(tgt).convert("RGB"))
        r = max(2.0, cm / 2 * px_per_cm(tgt, img.shape[1]))
        cx, cy, b = place(img, rng, int(r))
        res, a = T.put(img, ratio, alpha, cx, cy, r, rng)
        kind = os.path.basename(s).split("-")[4] + "-" + os.path.basename(s).split("-")[5]
        kind = kind.split("-0")[0]
        out.append(save("copy", up, kind, cm, res, a, tgt, b, i + 1))
    return out


def water(rng, n=10):
    pairs = [(bp, cp, mp) for bp, cp, mp, sev, w, is_val, cohort, ino in CN.ml_pairs()
             if sev > 0 and mp and os.path.exists(mp) and not is_val and not ino]
    out = []
    for i in range(n):
        bp, cp, mp = rng.choice(pairs)
        base, cur = (np.asarray(Image.open(p).convert("RGB")) for p in (bp, cp))
        mask = np.asarray(Image.open(mp).convert("L").resize(base.shape[1::-1]))
        p = T.patch(base, cur, mask, rng, disc=rng.choice([0, 12, 25]))
        if p is None:
            continue
        tgt = rng.choice(scenes_of(False))
        img = np.asarray(Image.open(tgt).convert("RGB"))
        cm = rng.choice([3, 5, 8, 12, 15])
        r = max(2.0, cm / 2 * px_per_cm(tgt, img.shape[1]))
        cx, cy, b = place(img, rng, int(r))
        res, a = T.put(img, *p, cx, cy, r, rng)
        out.append(save("water", False, "puddle", cm, res, a, tgt, b, i + 1))
    return out


def shader(rng, n=10):
    out = []
    kinds = ["damp", "puddle", "drop", "drops"]
    for i in range(n):
        up = i % 3 == 2
        kind = ["damp", "drop"][i % 2] if up else kinds[i % 4]
        tgt = rng.choice(scenes_of(up))
        img = np.asarray(Image.open(tgt).convert("RGB")).astype(np.float32)
        ppc = px_per_cm(tgt, img.shape[1])
        h, w = img.shape[:2]
        if kind in ("damp", "puddle"):
            cm = rng.choice([5, 8, 12]) if kind == "damp" else rng.choice([4, 6, 10])
            r = max(2.0, cm / 2 * ppc)
            cx, cy, b = place(img, rng, int(r))
            m = T.blob((h, w), cx, cy, r, rng)
            dark = rng.uniform(0.6, 0.78)
            wet = img * dark
            g = wet.mean(2, keepdims=True)
            wet = g + (wet - g) * 1.15                               # water deepens the colour a little
            if kind == "puddle":                                     # smoother surface + a faint sheen
                wet = cv2.GaussianBlur(wet, (0, 0), 1.2) * 0.85 + wet * 0.15
                yy = (np.arange(h, dtype=np.float32)[:, None] - (cy - r)) / max(r, 1)
                wet += (np.clip(1 - np.abs(yy - 0.4), 0, 1) * rng.uniform(10, 25))[..., None]
            res = img * (1 - m[..., None]) + wet * m[..., None]
        else:
            cm = rng.uniform(0.6, 1.5)
            r0 = max(1.5, cm / 2 * ppc)
            cx, cy, b = place(img, rng, int(r0 * 4))
            res, m = img.copy(), np.zeros((h, w), np.float32)
            for k in range(1 if kind == "drop" else rng.randint(3, 5)):
                x = cx + (0 if k == 0 else rng.uniform(-3, 3) * r0)
                y = cy + (0 if k == 0 else rng.uniform(-3, 3) * r0)
                rr = r0 * rng.uniform(0.6, 1.1)
                yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
                d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2) / rr
                inside = d < 1
                mx = (x + (xx - x) * 0.6).astype(np.float32)                # a lens: the surface magnified
                my = (y + (yy - y) * 0.6).astype(np.float32)
                lens = cv2.remap(res, mx, my, cv2.INTER_LINEAR)
                res = np.where(inside[..., None], lens * 0.92, res)
                rim = np.clip(1 - np.abs(d - 0.95) / 0.12, 0, 1)
                res = res * (1 - 0.45 * rim[..., None])
                hl = np.exp(-(((xx - (x - 0.35 * rr)) ** 2 + (yy - (y - 0.35 * rr)) ** 2) / (0.18 * rr) ** 2))
                res = res + (hl * 160)[..., None]
                halo = np.clip(1 - (d - 1) / 1.2, 0, 1) * (d >= 1)          # the damp ring around it
                res = res * (1 - 0.18 * halo[..., None])
                m = np.maximum(m, np.clip(1 - (d - 1) / 1.2, 0, 1))
        res = np.clip(res, 0, 255).astype(np.uint8)
        out.append(save("shader", up, kind, cm, res, m, tgt, b, i + 1))
    return out


def sheet(names, path):
    W, H = 400, 300
    im = Image.new("RGB", (W * 3, H * len(names)))
    d = ImageDraw.Draw(im)
    for i, n in enumerate(names):
        wet = Image.open(os.path.join(OUT, n + ".jpg"))
        base = Image.open(os.path.join(OUT, n + "-base.jpg"))
        m = np.asarray(Image.open(os.path.join(OUT, n + "-mask.jpg")).convert("L")) > 96
        ys, xs = np.nonzero(m)
        cy, cx = (int(ys.mean()), int(xs.mean())) if len(ys) else (wet.height // 2, wet.width // 2)
        s = max(120, int(max(np.ptp(ys), np.ptp(xs)) * 1.6)) if len(ys) else 200
        box = (max(0, cx - s), max(0, cy - s * 3 // 4), min(wet.width, cx + s), min(wet.height, cy + s * 3 // 4))
        im.paste(wet.resize((W, H)), (0, i * H))
        im.paste(base.crop(box).resize((W, H)), (W, i * H))
        im.paste(wet.crop(box).resize((W, H)), (2 * W, i * H))
        d.rectangle((0, i * H, 3 * W, i * H + 14), fill="black")
        d.text((2, i * H + 2), n + "   | whole | dry, close | wet, close", fill="white")
    im.save(path, quality=85)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for f in glob.glob(os.path.join(OUT, "*")):
        os.remove(f)
    rng = random.Random(7)
    sp = sys.argv[1] if len(sys.argv) > 1 else OUT
    for method, fn in (("copy", copy), ("water", water), ("shader", shader)):
        names = fn(rng)
        sheet(names, os.path.join(sp, f"review-{method}.jpg"))
        print(method, len(names), flush=True)
