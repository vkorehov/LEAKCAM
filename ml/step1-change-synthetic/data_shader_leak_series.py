#!/usr/bin/env python3
"""Growing leaks drawn by code (the shader) on the relit scenes, as the follow-up series the server judges (user
2026-11-23: "use leak drawing, and made some 4 samples of leak, so we can train also our temporal axis. simulate
typical leak area grow, and take our timing intervals defined").

A series = the dry shot (the relit scene, data_relight_scenes) + 4 pictures of the same leak in the same light:
the candidate and the follow-ups at 15 s, 1 min, 5 min after it (DESIGN.md 5.3.26). Growth (ML.txt 4.10): the radius
x sqrt(1 + t / tau), tau fast 0.5 / medium 3 / slow 20 min, each x 0.6-1.6; small leaks first (memory: a drop, a
few cm at the candidate).

Kinds (the wet look of data_review_leak_methods "shader", as a change of the surface's reflectance, so the leak takes
the shot's light like its surface does):
  floor    damp     a damp patch spreading: darker, colour a little deeper, a darker wet front at its edge
           puddle   water standing: darker, smoother, a faint sheen
           drops    drops under a drip: more of them with time (a lens each: the surface magnified, a dark rim,
                    a highlight) and a damp patch growing around them
  ceiling  damp     a damp stain spreading
           drip     a damp stain + one hanging drop growing on it
Drawn ON the floor (down views) / ceiling (up views): the plane found in the scene's cached 3D points (by normal and
offset), the leak's shape in centimetres on it (the perspective follows: flat ellipses on a slanted floor), stopped
where the plane ends (a wall, furniture, a joist; review 2026-11-23: drops on a brick wall, a puddle up a wall).
Every frame of a series: one fixed outline (polar harmonics) scaled by the growth, so it spreads, not reshuffles;
the damp darkening mottled (water soaks in unevenly).

Names (naming skill), output/leak-series/:
  shader-series-<floor|ceiling>-<kind>-<NNN>-<fast|medium|slow>-t<SSSS>-cm<CC>.jpg   t = seconds after the
      candidate (0000, 0015, 0060, 0300), cm = the wet patch's diameter then
  -base.jpg -> ../relit/<the scene's shot in the same light> (the dry picture before the leak)
  -mask.jpg  the wet area at that moment (2592 x 1936)
The series' frames are the names that differ only in -t and -cm.

    data_shader_leak_series.py [--per-scene 4] [--only S] [--seed 1]   N series a scene (scenes with a relight
        cache), numbered over the sorted scenes; a stopped run continues (finished series are skipped)
"""
import argparse
import glob
import math
import os
import random
import sys

import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from lib import camera_look as L    # noqa: E402
import data_relight_scenes as R     # noqa: E402

OUT = os.path.join(HERE, "output", "leak-series")
TIMES = (0, 15, 60, 300)                           # the candidate and its follow-ups, s (DESIGN.md 5.3.26)
TAU = {"fast": 30, "medium": 180, "slow": 1200}    # s (ML.txt 4.10)
DIST = {1: 0.15, 2: 0.5, 3: 1.0, 4: 0.4, 5: 3.0}   # the views' distance, m (data_generate_scenes VIEWS)
KINDS = {False: ["damp", "puddle", "drops"], True: ["damp", "drip"]}


def surface(c, sn):
    """the floor (down views) / ceiling (up views) as seen: the plane of the bottom / top centre third, by normal and
    by offset (a wall or furniture is not on it) -> (mask W x H uint8, points in metres, the plane's normal)"""
    up = "-up-" in sn
    p = c["p"].astype(np.float32) * DIST[int(sn[-7:-4])]   # the cache's depth has median 1: the view's distance
    n = R.facing_camera(c["n"].astype(np.float32), p)
    n = cv2.GaussianBlur(n, (0, 0), 6)
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    reg = (slice(0, R.H // 3) if up else slice(2 * R.H // 3, R.H), slice(R.W // 3, 2 * R.W // 3))
    ref = np.median(n[reg].reshape(-1, 3), 0)
    ref /= np.linalg.norm(ref)
    off = (p * ref).sum(-1)
    d0 = np.median(off[reg])
    valid = ((n * ref).sum(-1) > 0.9) & (np.abs(off - d0) < 0.15 * abs(d0))
    valid = cv2.morphologyEx(valid.astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    nl, lab, st, _ = cv2.connectedComponentsWithStats(valid)
    if nl > 1:                                      # the plane's pieces (bays between joists), not specks
        area = st[1:, cv2.CC_STAT_AREA]
        valid = np.isin(lab, 1 + np.flatnonzero(area >= 0.2 * area.max())).astype(np.uint8)
    return valid, p, ref


def outline(rng):
    """one leak's fixed shape: radius factor by angle (a few harmonics, random phases)"""
    hs = [(k, rng.uniform(0.04, 0.22) / k ** 0.6, rng.uniform(0, 2 * math.pi)) for k in range(2, 7)]
    return lambda a: 1 + sum(amp * np.cos(k * a + ph) for k, amp, ph in hs)


def wet_ratio(scene_lin, m, dark, sat=1.15, front=0.0):
    """damp: water fills the pores (darker, the colour a little deeper; dark may vary per pixel: mottled); front: a
    darker rim at the wet edge"""
    d = dark[..., None] if np.ndim(dark) else dark
    wet = scene_lin * d
    g = wet.mean(-1, keepdims=True)
    wet = g + (wet - g) * sat
    r = np.clip(wet / np.maximum(scene_lin, 0.004), 0.05, 4)
    if front:
        rim = np.clip(m * (1 - m) * 4, 0, 1)        # the soft edge of the mask
        r = r * (1 - front * cv2.GaussianBlur(rim, (0, 0), 1.5))[..., None]
    return 1 + (r - 1) * m[..., None]


def drop_ratio(scene_lin, ratio, x, y, rr, rng_hl):
    """one drop at pixel (x, y), radius rr px: a lens (the surface under it magnified), a dark rim, a highlight"""
    yy, xx = np.mgrid[0:R.H, 0:R.W].astype(np.float32)
    d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2) / rr
    lens = cv2.remap(scene_lin, (x + (xx - x) * 0.8).astype(np.float32), (y + (yy - y) * 0.8).astype(np.float32),
                     cv2.INTER_LINEAR)                # a flat drop: a weak lens (0.6 looked like glass marbles)
    inside = np.clip((1 - d) * rr, 0, 1)[..., None]
    lr = np.clip(lens * 0.8 / np.maximum(scene_lin, 0.004), 0.05, 4)
    ratio = ratio * (1 - inside) + lr * inside
    rim = np.clip(1 - np.abs(d - 0.95) / 0.15, 0, 1)
    ratio = ratio * (1 - 0.3 * rim[..., None])
    hl = np.exp(-(((xx - (x - 0.35 * rr)) ** 2 + (yy - (y - 0.35 * rr)) ** 2) / max(0.12 * rr, 0.6) ** 2))
    return ratio * (1 + hl * rng_hl)[..., None], np.clip(1.2 - d, 0, 1)


def series(scene_lin, c, sn, kind, rng):
    """-> speed, [(t, ratio W x H x 3, mask W x H, diameter cm)] for TIMES, drawn ON the floor / ceiling plane: sizes
    in centimetres there (the perspective follows), stopped where the plane ends (a wall, furniture)"""
    valid, p, nrm = surface(c, sn)
    speed = rng.choices(list(TAU), [1, 2, 1])[0]
    tau = TAU[speed] * rng.uniform(0.6, 1.6)
    shape = outline(rng)
    big = {"damp": (2, 8), "puddle": (3, 10), "drops": (2, 5), "drip": (2, 6)}[kind]
    r1 = rng.uniform(*big) / 200                    # the patch's radius at the candidate, m
    rmax = r1 * math.sqrt(1 + TIMES[-1] / tau)
    f = (R.W / 2) / np.tan(R.HFOV / 2)
    mpp = p[..., 2] / f                             # metres a pixel (facing the camera)
    dt = cv2.distanceTransform(valid, cv2.DIST_L2, 5) * mpp
    ok = np.argwhere(dt > 0.6 * rmax)
    cy, cx = ok[rng.randrange(len(ok))] if len(ok) else np.unravel_index(np.argmax(dt), dt.shape)
    a = np.array([1.0, 0, 0], np.float32)
    u = a - nrm * float(a @ nrm)
    u /= np.linalg.norm(u)
    v = np.cross(nrm, u)
    d = p - p[cy, cx]
    pu, pv = (d * u).sum(-1), (d * v).sum(-1)       # plane coordinates, m
    rho, ang = np.sqrt(pu ** 2 + pv ** 2), np.arctan2(pv, pu)
    on = cv2.GaussianBlur(valid.astype(np.float32), (0, 0), 1.5)
    soft = max(0.003, 1.2 * float(mpp[cy, cx]))
    nz = cv2.GaussianBlur(np.random.default_rng(rng.randrange(1 << 30)).normal(0, 1, (R.H, R.W)).astype(np.float32),
                          (0, 0), 6)
    nz /= nz.std() + 1e-6                           # the mottle: water soaks in unevenly
    dark = rng.uniform(0.6, 0.78) ** 2.2 * np.exp(0.12 * nz)   # the damp darkening, linear
    drops = [(rng.uniform(-0.7, 0.7), rng.uniform(-0.7, 0.7), rng.uniform(0.25, 0.65) / 100, rng.uniform(0.5, 1.5))
             for _ in range(12)]                    # a drip's drops (plane offset in patch radii, radius m, shine)
    rate = rng.uniform(1, 4) / tau                  # drops a second
    out = []
    for t in TIMES:
        g = math.sqrt(1 + t / tau)
        r = r1 * g
        m = np.clip((r * shape(ang) - rho) / soft + 0.5, 0, 1).astype(np.float32) * on
        if kind == "puddle":
            ratio = wet_ratio(scene_lin, m, dark * 0.9, 1.2)
            smooth = cv2.GaussianBlur(scene_lin, (0, 0), 1.5) / np.maximum(scene_lin, 0.004)
            ratio = ratio * (1 + (np.clip(smooth, 0.5, 2) - 1) * m[..., None])
            sheen = np.clip(1 - np.abs(pv / max(r, 1e-3) - 0.3) * 2, 0, 1) * rng.uniform(0.2, 0.5)
            ratio = ratio * (1 + (sheen * m)[..., None])
        elif kind == "damp":
            ratio = wet_ratio(scene_lin, m, dark, front=0.25 if t < tau else 0.1)
        else:                                       # drops / drip: a damp patch + drops on it
            m = m * (0.55 if kind == "drops" else 1.0)
            ratio = wet_ratio(scene_lin, m, dark ** 0.6)
            n = min(len(drops), 1 + int(rate * t)) if kind == "drops" else 1
            for k, (dx, dy, rr, hl) in enumerate(drops[:n]):
                ox, oy = (dx * r, dy * r) if k else (0.0, 0.0)
                yx = np.unravel_index(np.argmin((pu - ox) ** 2 + (pv - oy) ** 2 + (1 - on) * 1e3), pu.shape)
                rd = max(1.2, rr * (min(g, 1.6) if kind == "drip" else 1) / float(mpp[yx]))
                ratio, dm = drop_ratio(scene_lin, ratio, float(yx[1]), float(yx[0]), rd, hl)
                m = np.maximum(m, dm)
        out.append((t, ratio, m, 200 * r))
    return speed, out


def make(args):
    s, k, seed = args
    sn = os.path.basename(s)
    c = np.load(os.path.join(R.CACHE, sn[:-4] + ".npz"))
    rng = random.Random(f"series {seed} {k}")
    i = rng.randrange(R.PER_SCENE)                  # the scene's shot whose light the series takes
    srng = random.Random(f"{sn} {i}")               # = data_relight_scenes' seed: the identical light
    names, weights = list(R.SETUPS), list(R.SETUPS.values())
    setup = srng.choices(names, weights)[0]
    base = f"marigold-relight-{sn[18:-4]}-{setup}-{i:03d}.jpg"
    scene_lin = L.to_linear(np.asarray(Image.open(s).convert("RGB").resize((R.W, R.H), Image.LANCZOS)))
    up = "-up-" in sn
    kind = rng.choice(KINDS[up])
    speed, frames = series(scene_lin, c, sn, kind, rng)
    need_base = not os.path.exists(os.path.join(R.OUT, base))
    lins, gain = R.render(c, scene_lin, setup, up, srng,
                          ratios=([None] if need_base else []) + [f[1] for f in frames])
    wb = L.white_balance(np.random.default_rng(srng.randrange(1 << 30)))
    cam = L.unit(random.Random("camera " + sn))
    nrng = np.random.default_rng(rng.randrange(1 << 30))
    if need_base:                                   # the scene's shot not rendered here yet: the same one
        os.makedirs(R.OUT, exist_ok=True)
        Image.fromarray(L.apply(lins.pop(0), cam, nrng, gain, wb)).save(os.path.join(R.OUT, base), quality=90)
    stem = f"shader-series-{'ceiling' if up else 'floor'}-{kind}-{k:03d}-{speed}"
    for (t, _, m, cm), lin in zip(frames, lins):
        name = f"{stem}-t{t:04d}-cm{int(round(cm)):02d}"
        Image.fromarray(L.apply(lin, cam, nrng, gain, wb)).save(os.path.join(OUT, name + ".jpg"), quality=90)
        mk = cv2.resize(m, (L.OUT_W, L.OUT_H), interpolation=cv2.INTER_LINEAR)
        Image.fromarray(((mk > 0.3) * 255).astype(np.uint8)).save(os.path.join(OUT, name + "-mask.jpg"), quality=100)
        link = os.path.join(OUT, name + "-base.jpg")
        if not os.path.lexists(link):
            os.symlink(os.path.join("..", "relit", base), link)
    return stem


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-scene", type=int, default=4)
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    scenes = sorted(f for f in glob.glob(os.path.join(R.SCENES, "nano-banana-scene-*.jpg"))
                    if a.only in f and os.path.exists(os.path.join(R.CACHE, os.path.basename(f)[:-4] + ".npz")))
    os.makedirs(OUT, exist_ok=True)
    done = {int(os.path.basename(f).split("-")[4]) for f in glob.glob(os.path.join(OUT, "shader-series-*-t0000-*"))
            if not f.endswith(("-base.jpg", "-mask.jpg")) and os.path.basename(f).split("-")[4].isdigit()}
    work = [(s, 1 + i * a.per_scene + j, a.seed) for i, s in enumerate(scenes) for j in range(a.per_scene)]
    work = [w for w in work if w[1] not in done]    # a stopped run continues
    from multiprocessing import Pool
    with Pool(min(a.jobs, max(1, len(work)))) as pool:
        for msg in pool.imap_unordered(make, work):
            print(msg, flush=True)


if __name__ == "__main__":
    main()
