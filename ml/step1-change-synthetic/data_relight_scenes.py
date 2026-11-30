#!/usr/bin/env python3
"""Realistic room light put on the evenly lit scenes and on their leaks, with open weights (user 2026-11-20: "work on
lighting change in gpu please", "we need to have permutation of different lighting next"; Marigold-IID + Depth
Anything V2 + our own light sources, "to produce realistic results").

Per scene, once (the slow part, GPU):
  albedo     Marigold-IID lighting (prs-eth/marigold-iid-lighting-v1-1): the surface's own colour, the scene's light
             taken out
  depth      Depth Anything V2 small (relative depth) -> 3D points with the camera's focal length (108 degrees across,
             DESIGN.md 5.3.21) -> normals from the neighbours, turned to face the camera
cached as output/relight-cache/<scene>.npz.
Per shot (CPU, ~1 s): a lighting SETUP (v3, user 2026-11-21: "there will be multipoint lighting and rarely single
point", "use wider light"; approved "much better lighting"), drawn by weight, 135 shots a scene:
  ceiling 30   ceiling fixtures (wide panels; small discs in view when the camera looks up)
  window  18   a big soft daylight source just past a frame edge
  mixed   20   fixtures + a lamp out of view
  lamps   14   two or three lamps out of view, warm / neutral
  bulb     8   one small bare bulb (the rare single point)
  dark    10   one weak lamp, high gain (the LEDs would be needed)
Each source is sampled over its size (soft shadows), wrapped Lambert, plus light bounced off the room and an ambient
share, times the fine part of the photo's own shading (real contact shadows). Then the LEAKCAM camera's look
(lib/camera_look: 2592 x 1936, soft lens, veiling haze, dark tinted corners, a partial auto white balance, the ISP's
denoised grain and flat tone; fitted to the sharpest real shots, user 2026-11-21), one camera unit per scene. Each
shot is seeded by scene + index: a stopped run continues with the same light.

Leaks (user 2026-11-23: "adjust contrast on them in a similar way to produce training ready set"): every approved
leak of output/leaks (Nano Banana, pasted on its scene: outside its mask it is the scene) gets the same 135 shots as
its scene, in the identical light (one render: the leak enters as the surface's reflectance change inside its mask).

Names (naming skill), all in output/relit/:
  marigold-relight-<scene minus nano-banana-scene->-<setup>-<iii>.jpg   a light-only pair: -base.jpg -> the scene
      through the same camera unit (../scenes-camera/<scene>.jpg); no mask, dry by construction
  marigold-relight-<leak minus nano-banana->-<setup>-<iii>.jpg   a leak pair: -base.jpg -> the scene's shot of the
      same setup and index (same light, only the leak and the sensor noise differ), -mask.jpg the leak's mask

    data_relight_scenes.py --cache [--only S]      the per-scene albedo and depth (GPU; CPU works, slowly)
    data_relight_scenes.py --render [--only S] [--n N]   N permutations a scene (all 135 without --n)
"""
import argparse
import glob
import os
import random
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import camera_look as L    # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCENES = os.path.join(HERE, "output", "scenes")
CAMSCENES = os.path.join(HERE, "output", "scenes-camera")     # the scenes as the camera would save them (-base)
CACHE = os.path.join(HERE, "output", "relight-cache")
OUT = os.path.join(HERE, "output", "relit")
LEAKS = os.path.join(HERE, "output", "leaks")       # the approved Nano Banana leaks, pasted on their scenes
W, H = 1200, 900                                    # the scenes' size (1200x896 padded to 4:3 by resizing)
HFOV = np.radians(108.4)                            # DESIGN.md 5.3.21: 120 degrees taken as the diagonal

COLOURS = {     # linear RGB of the light sources
    "warm": (1.0, 0.72, 0.42),       # 2700 K bulb / lamp
    "neutral": (1.0, 0.88, 0.72),    # 4000 K LED
    "cold": (0.92, 1.0, 1.12),       # 5000-6500 K fluorescent / LED panel
    "sky": (0.85, 0.95, 1.12),       # daylight through a window
}
SETUPS = {      # how a room is lit (user 2026-11-21: "it is not usual in reality ... there will be multipoint
    # lighting and rarely singlepoint", "looking like computer game, not like realistic lights"): weight, lights
    # wide, soft light (user 2026-11-21: "still light profile is very directional, use wider light"): big
    # sources, gentle falloff, wrapped shading, much bounce and ambient
    "ceiling": 30,   # 1-4 ceiling fixtures of one colour
    "window": 18,    # daylight from one window beside the view
    "mixed": 20,     # a window + 1-2 warm lamps
    "lamps": 14,     # 2-3 lamps (floor / desk), mixed white
    "bulb": 8,       # one bare bulb: the only hard light (rare)
    "dark": 10,      # night: only a faint spill, the LEDs would be needed
}
PER_SCENE = 135

def cache(scene_path, dev):
    """albedo (H x W x 3, 0-1) and 3D points / normals of one scene -> the npz"""
    import torch
    from diffusers import MarigoldIntrinsicsPipeline
    from transformers import pipeline
    name = os.path.basename(scene_path)[:-4]
    dst = os.path.join(CACHE, name + ".npz")
    if os.path.exists(dst):
        return dst
    img = Image.open(scene_path).convert("RGB").resize((W, H), Image.LANCZOS)
    global _iid, _depth
    if "_iid" not in globals():
        dt = torch.float16 if dev == "cuda" else torch.float32
        _iid = MarigoldIntrinsicsPipeline.from_pretrained("prs-eth/marigold-iid-lighting-v1-1", torch_dtype=dt).to(dev)
        _depth = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=dev)
    out = _iid(img, num_inference_steps=4 if dev == "cpu" else 8, output_type="np")
    albedo = np.asarray(_albedo_hwc(out), np.float32)       # targets albedo, shading, residual: the first
    albedo = np.asarray(Image.fromarray((np.clip(albedo, 0, 1) * 255).astype(np.uint8)).resize((W, H)),
                        np.float32) / 255.0
    d = np.asarray(_depth(img)["predicted_depth"].squeeze(), np.float32)
    d = np.asarray(Image.fromarray(d).resize((W, H), Image.BILINEAR), np.float32)
    z = 1.0 / np.maximum(d / d.max(), 0.02)         # Depth Anything gives inverse relative depth: z up to scale
    z = z / np.median(z)
    f = (W / 2) / np.tan(HFOV / 2)
    xs, ys = np.meshgrid(np.arange(W) - W / 2, np.arange(H) - H / 2)
    p = np.stack([xs * z / f, ys * z / f, z], -1).astype(np.float32)
    n = np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0))
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    n = facing_camera(n, p)
    os.makedirs(CACHE, exist_ok=True)
    np.savez_compressed(dst, albedo=albedo.astype(np.float16), p=p.astype(np.float16), n=n.astype(np.float16))
    return dst


def facing_camera(n, p):
    """each normal turned towards the camera, judged by the view ray (n . p < 0): the sign of n's z part alone was
    noise on surfaces seen at a slant and left 78 % of a room's normals pointing away (the floor and ceiling all;
    only the back wall lit, as a flat glowing panel; review 2026-11-20, ML.txt 3c)"""
    return n * -np.sign((n * p).sum(-1, keepdims=True) + 1e-6)


def _albedo_hwc(out):
    """the albedo of a Marigold intrinsics answer (output_type np: targets x H x W x 3, albedo first)"""
    a = np.asarray(out.prediction)
    return a[0] if a.ndim == 4 else a


def shadow(q, src, n=20):
    """1 where the source sees the point, 0 where something nearer the camera is in the way: marched in the picture
    from each point towards the source (screen-space shadows from the depth), at the size of q"""
    h, w = q.shape[:2]
    f = (w / 2) / np.tan(HFOV / 2)
    lit = np.ones((h, w), np.float32)
    for t in np.linspace(0.04, 0.96, n):
        r = q + (src - q) * t                       # a point on the way to the source
        u = np.clip((r[..., 0] * f / np.maximum(r[..., 2], 1e-3) + w / 2).astype(int), 0, w - 1)
        v = np.clip((r[..., 1] * f / np.maximum(r[..., 2], 1e-3) + h / 2).astype(int), 0, h - 1)
        lit *= np.where(q[v, u, 2] < r[..., 2] * 0.88, 0.0, 1.0)      # small depth jumps (frames) no blockers
    return lit


def lights(setup, q, up, rng):
    """the setup's sources: (position, size, colour, weight, aim), positions in the camera's frame (x right, y down,
    z ahead; the scene's median depth is 1); aim: the direction a fixture shines (None: all round). up: the camera
    looks at the ceiling (fixtures can be in view). Free lamps stay out of view: drawn in mid-air they looked like
    glowing balls in a game (review 2026-11-21)."""
    h, w = q.shape[:2]
    f = (w / 2) / np.tan(HFOV / 2)

    def on_ray(fu, fv, k):                          # a point k x the way to the surface along a picture position
        x, y = (fu - 0.5) * w, (fv - 0.5) * h       # fu, fv: 0..1 in the frame, outside = out of view
        z = float(q[int(np.clip(fv, 0, 0.999) * h), int(np.clip(fu, 0, 0.999) * w), 2]) * k
        return np.array([x * z / f, y * z / f, z], np.float32)

    def fixture(col):                               # on the ceiling: in view when the camera looks up; shines
        if up:                                      # away from the ceiling (lit it white-hot beside it before)
            fu, fv = rng.uniform(-0.3, 1.3), rng.uniform(-0.3, 0.6)
            pos = on_ray(fu, fv, 0.93)
            return pos, rng.uniform(0.04, 0.1), col, rng.uniform(0.6, 1.0), -pos / np.linalg.norm(pos)
        pos = np.array([rng.uniform(-0.9, 0.9), rng.uniform(-0.9, 0.2), rng.uniform(-0.6, 0.15)], np.float32)
        aim = np.array([0, 0.2, 1], np.float32) - pos * 0.3        # above / behind the camera, towards the room
        return pos, rng.uniform(0.4, 0.8), col, rng.uniform(0.6, 1.0), aim / np.linalg.norm(aim)

    def window():                                   # a big soft source just past a frame edge
        a = rng.uniform(0, 2 * np.pi)
        e = 0.5 + 0.62 * np.array([np.cos(a), np.sin(a)]) / max(abs(np.cos(a)), abs(np.sin(a)))
        pos = on_ray(e[0], e[1], rng.uniform(0.2, 0.5))   # well off the floor (close: two blobs on it)
        aim = np.array([0, 0, 1], np.float32) - pos / max(float(np.linalg.norm(pos)), 1e-6)
        return pos, rng.uniform(0.9, 1.5), COLOURS["sky"], rng.uniform(0.8, 1.2), aim / np.linalg.norm(aim)

    def lamp(col, size):                            # in the room, out of view, well off the surfaces (near them
        a = rng.uniform(0, 2 * np.pi)               # they made hot spots)
        e = 0.5 + rng.uniform(0.55, 0.75) * np.array([np.cos(a), np.sin(a)]) / max(abs(np.cos(a)), abs(np.sin(a)))
        return on_ray(e[0], e[1], rng.uniform(0.15, 0.45)), size, col, rng.uniform(0.4, 1.0), None

    if setup == "ceiling":
        col = COLOURS[rng.choice(["warm", "neutral", "cold"])]
        return [fixture(col) for _ in range(rng.randint(1, 4))]
    if setup == "window":
        return [window()]
    if setup == "mixed":
        return [window()] + [lamp(COLOURS["warm"], rng.uniform(0.2, 0.4)) for _ in range(rng.randint(1, 2))]
    if setup == "lamps":
        return [lamp(COLOURS[rng.choice(["warm", "warm", "neutral"])], rng.uniform(0.2, 0.4))
                for _ in range(rng.randint(2, 3))]
    if setup == "bulb":
        return [lamp(COLOURS["warm"], 0.02)]       # hard light: the one rare case
    return [lamp(COLOURS[rng.choice(["warm", "neutral", "sky"])], 0.3)]      # dark: a faint far spill


def render(c, scene_lin, setup, up, rng, ratios=(None,), step=4):
    """linear light of the scene under the setup, once per reflectance ratio (None = the scene itself, an array = a
    leak: the leak picture over the scene inside its mask, how the water changed the surface), + the sensor's gain.
    Light: several soft sources (each sampled over its size: soft shadows), computed at a quarter of the size
    (smooth, as real indoor light is), plus the light bounced off the room, all times the photo's own shading (its
    real contact shadows and occlusion). Every ratio gets the same light, exposure and fixture glare: a leak and its
    scene differ only inside the leak."""
    import cv2
    albedo, p, n = (c[k].astype(np.float32) for k in ("albedo", "p", "n"))
    n = facing_camera(n, p)                         # caches made before 2026-11-21 hold the old orientation
    h, w = H // step, W // step
    q = cv2.resize(p, (w, h), interpolation=cv2.INTER_AREA)
    nq = cv2.GaussianBlur(cv2.resize(n, (w, h), interpolation=cv2.INTER_AREA), (0, 0), 1.5)
    nq /= np.linalg.norm(nq, axis=-1, keepdims=True) + 1e-6       # smoothed: no stripes at depth jumps
    srcs = lights(setup, q, up, rng)
    direct = np.zeros((h, w, 3), np.float32)
    for pos, size, col, wt, aim in srcs:
        e = np.zeros((h, w), np.float32)
        k = 1 if size < 0.05 else 4 if size < 0.3 else 8
        for _ in range(k):                          # samples over the source: soft shadows, soft falloff
            j = np.array([rng.uniform(-1, 1) for _ in range(3)], np.float32)
            if aim is not None:                     # a panel / window: samples across its face only (spread
                j -= aim * float(j @ aim)           # towards the ceiling, they lit it white around the fixture)
            sp = pos + np.float32(size) * j
            lv = sp - q
            d2 = (lv ** 2).sum(-1)
            lam = np.clip(((nq * lv).sum(-1) / np.sqrt(d2 + 1e-9) + 0.35) / 1.35, 0, 1)   # wrapped: soft
            emit = 1.0 if aim is None else np.clip(0.3 + 0.7 * (-lv * aim).sum(-1) / np.sqrt(d2 + 1e-9), 0, 1)
            e += emit * lam / (d2 + size ** 2 + 0.15) * (shadow(q, sp) if sp[2] > 0.05 else 1.0)   # 0.03: a surface next to a source is bright, not white-hot
        e /= max(float(e.mean()), 1e-6)             # each source by its share, not by an arbitrary distance
        direct += (wt * e)[..., None] * np.array(col, np.float32)
    alb_q = cv2.resize(albedo, (w, h), interpolation=cv2.INTER_AREA)
    bounce = cv2.GaussianBlur(alb_q * direct, (0, 0), w / 5) * rng.uniform(1.2, 2.0)   # light off the walls
    amb = direct.mean((0, 1)) * rng.uniform(0.3, 0.55)
    light = cv2.resize(cv2.GaussianBlur(direct, (0, 0), 1.6) + bounce + amb, (W, H), interpolation=cv2.INTER_CUBIC)
    shade = cv2.GaussianBlur((scene_lin / np.maximum(albedo, 0.04)).mean(-1), (0, 0), 2)
    shade = np.clip(shade / np.maximum(cv2.GaussianBlur(shade, (0, 0), W / 20), 1e-4), 0.05, 3)
    # the photo's own shading, its fine part only: real occlusion and contact shadows; the broad part was the photo's
    # own light direction and put the same hot corner into every setup (review 2026-11-21)
    lit = light * shade[..., None] ** rng.uniform(0.4, 0.7)
    img = albedo * lit
    f = (W / 2) / np.tan(HFOV / 2)
    level = rng.uniform(0.03, 0.08) if setup == "dark" else rng.uniform(0.25, 1.5)   # how much light: the gain
    scale = level * 0.18 / max(float(np.median(img.mean(-1))), 1e-6)   # the scene's exposure, kept for its leaks
    glare = np.zeros_like(img)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for pos, size, col, wt, aim in srcs:            # a fixture in view: its small, sharp, clipped disc (the
        if pos[2] <= 0.05 or aim is None:           # camera's haze makes the bloom)
            continue
        sx, sy = pos[0] * f / pos[2] + W / 2, pos[1] * f / pos[2] + H / 2
        if not (0 <= sx < W and 0 <= sy < H) or p[int(sy), int(sx), 2] < pos[2] * 0.9:
            continue
        rad = max(3.0, size * 0.5 * f / pos[2])
        r = np.sqrt((xx - sx) ** 2 + (yy - sy) ** 2) / rad
        glow = np.clip((1.2 - r) * 4, 0, 1) * rng.uniform(8, 20) + 0.6 / (1 + (r / 1.5) ** 2.5)
        glare += (glow * wt * level * 0.18)[..., None] * np.array(col, np.float32)
    outs = [(img if r is None else albedo * r * lit) * scale + glare for r in ratios]
    return outs, float(np.clip(1 / level, 0.3, 16))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", action="store_true")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    scenes = sorted(f for f in glob.glob(os.path.join(SCENES, "nano-banana-scene-*.jpg")) if a.only in f)
    if a.cache:
        import torch
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        for s in scenes:
            print("cache", os.path.basename(s), cache(s, dev), flush=True)
    if a.render:
        os.makedirs(OUT, exist_ok=True)
        from multiprocessing import Pool
        with Pool(a.jobs) as pool:                  # one scene a worker (the render is numpy on the CPU)
            for msg in pool.imap_unordered(render_scene, [(s, a.n) for s in scenes]):
                print(msg, flush=True)


def leaks_of(scene):
    """the approved leaks made on this scene (their -base link names it), each as (name, linear picture, mask)"""
    out = []
    for f in sorted(glob.glob(os.path.join(LEAKS, "nano-banana-leak-*.jpg"))):
        if f.endswith(("-base.jpg", "-mask.jpg")) or os.path.basename(os.readlink(f[:-4] + "-base.jpg")) != scene:
            continue
        lin = L.to_linear(np.asarray(Image.open(f).convert("RGB").resize((W, H), Image.LANCZOS)))
        mask = Image.open(f[:-4] + "-mask.jpg").convert("L")
        out.append((os.path.basename(f)[:-4], lin, mask))
    return out


def leak_ratio(lin, scene_lin, mask):
    """how the leak changed the surface's reflectance: the leak over the scene inside its mask (widened a little and
    feathered: its soft edge too), exactly 1 outside (the leaks were pasted: outside the mask they ARE the scene)"""
    import cv2
    m = (np.asarray(mask.resize((W, H), Image.BILINEAR)) > 96).astype(np.float32)
    m = np.clip(cv2.GaussianBlur(cv2.dilate(m, np.ones((5, 5), np.uint8)), (0, 0), 2) * 1.5, 0, 1)
    r = np.clip(lin / np.maximum(scene_lin, 0.004), 0.05, 4)
    return 1 + (r - 1) * m[..., None]


def render_scene(args):
    s, n = args
    sn = os.path.basename(s)
    cp = os.path.join(CACHE, sn[:-4] + ".npz")
    if not os.path.exists(cp):
        return "no cache " + sn
    c = np.load(cp)
    cam = L.unit(random.Random("camera " + sn))     # one unit a scene: its base, every shot, its leaks' shots
    nrng = np.random.default_rng(random.Random(sn).randrange(1 << 30))
    base = os.path.join(CAMSCENES, sn)
    if not os.path.exists(base):
        os.makedirs(CAMSCENES, exist_ok=True)
        lin = L.to_linear(np.asarray(Image.open(s).convert("RGB").resize((W, H), Image.LANCZOS)))
        Image.fromarray(L.apply(lin, cam, nrng)).save(base, quality=90)
    scene_lin = L.to_linear(np.asarray(Image.open(s).convert("RGB").resize((W, H), Image.LANCZOS)))
    leaks = [(name, leak_ratio(lin, scene_lin, mask), mask) for name, lin, mask in leaks_of(sn)]
    up = "-up-" in sn
    names, weights = list(SETUPS), list(SETUPS.values())
    made = 0
    for i in range(n or PER_SCENE):
        rng = random.Random(f"{sn} {i}")            # per shot: a stopped run continues with the same light
        setup = rng.choices(names, weights)[0]
        name = f"marigold-relight-{sn[18:-4]}-{setup}-{i:03d}"
        todo = [(name, None, None)] + [(f"marigold-relight-{ln[12:]}-{setup}-{i:03d}", r, m) for ln, r, m in leaks]
        todo = [t for t in todo if not os.path.exists(os.path.join(OUT, t[0] + ".jpg"))]
        if not todo:
            continue
        lins, gain = render(c, scene_lin, setup, up, rng, ratios=[r for _, r, _ in todo])
        wb = L.white_balance(np.random.default_rng(rng.randrange(1 << 30)))   # one moment: one cast for all
        for (dname, r, m), lin in zip(todo, lins):
            Image.fromarray(L.apply(lin, cam, nrng, gain, wb)).save(os.path.join(OUT, dname + ".jpg"), quality=90)
            link = os.path.join(OUT, dname + "-base.jpg")
            if not os.path.lexists(link):           # scene: its camera base; leak: the scene in the same light
                os.symlink(os.path.join("..", "scenes-camera", sn) if r is None else name + ".jpg", link)
            if m is not None:
                m.resize((L.OUT_W, L.OUT_H), Image.BILINEAR).point(lambda v: 255 if v > 96 else 0).save(
                    os.path.join(OUT, dname + "-mask.jpg"), quality=100)
            made += 1
    return f"rendered {sn}: {made} ({len(leaks)} leaks)"


if __name__ == "__main__":
    main()
