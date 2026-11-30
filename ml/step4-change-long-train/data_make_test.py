#!/usr/bin/env python3
"""The change net's fixed test set at the decided resolution, 1280x960 (user, 2026-11-14: "make test data on that
resolution"): whole frames on disk, the same for every variant, made only from pictures and water no training
ever sees (lib/tiles.py: HELD_ROOMS, every 5th board picture, the leaks made on them, the ML project's
held-out real poured water).

output/test/ (the name is the label, the skill ml-naming; -base.jpg a link to the dry original, never a copy):
  procedural-ceiling-light-<NNN>.jpg                      a held-out dry picture under a made light: NOT changed
  real-ceiling-light-<NNN>.jpg -> a board picture         a REAL light change: two board pictures of one camera
                                                          whose edges agree (the scene stood still); link + base
  procedural-ceiling-floor-water-r<RRR>-<NNN>-area<A>.jpg real poured water (held out) put into a held-out dry
        + -mask.jpg                                       picture as a patch of radius RRR px (020 035 050 080 140
                                                          = 0.1 0.3 0.6 1.6 4.8 % of the frame), under a made light
  procedural-ceiling-made-<kind>-<NNN>-area<A>.jpg        a held-out made ceiling leak as painted, under a made
        + -mask.jpg                                       light
  procedural-ceiling-other-r<RRR>-<NNN>.jpg + -mask.jpg   a piece of another picture through a random shape: a
                                                          change that is not water (it must pass too)
r<RRR> is in pixels of the 1280x960 frame also in output/test-2560 (--frame 2560: the same size in the scene, twice
the pixels), so the groups of the two sets are the same marks.
area: the changed pixels' share of the frame in units of 0.01 % (area0012 = 0.12 %).

    ~/watermeter/.venv/bin/python data_make_test.py [--dry-run]      the folder is made anew each time (seed 7)
"""
import argparse
import glob
import itertools
import math
import os
import random
import re
import shutil

import numpy as np

from lib import daylight as dl
from lib import rooms
from lib import tiles as m

t = m.t
RADII = (20, 35, 50, 80, 140)
PER_RADIUS = 40                 # floor-water frames per radius
LIGHTS = 6                      # made lights per held-out dry picture
OTHER = 12                      # not-water frames per radius of (20, 50, 140)


def light_frame(x, rng):
    """a made light over a whole frame: each tile-sized part of change_net.light's field would be too
    fine; the field is made at the base size and stretched over the frame (shadows 4 times as wide)"""
    t.H, t.W = m.FH, m.FW
    try:
        return t.light(x, rng)
    finally:
        t.H, t.W = t.BH, t.BW


def save(name, cur, base_path, mask=None):
    from PIL import Image
    Image.fromarray(cur).save(os.path.join(m.TEST, name + ".jpg"), quality=95 if m.K == 1 else 90)
    os.symlink(os.path.relpath(os.path.realpath(base_path), m.TEST), os.path.join(m.TEST, name + "-base.jpg"))
    if mask is not None:
        Image.fromarray(((mask > 0.3) * 255).astype(np.uint8)).save(os.path.join(m.TEST, name + "-mask.jpg"), quality=100)


TINY = (4, 7, 12)               # radius px: a mark of about 5 / 9 / 16 cm across at 2.5 m through a lens that puts
                                # ~190 degrees on the frame's width (0.15 degrees a pixel at 1280x960); 2 / 4 / 6 cm at 1 m


def add_tiny():
    """the sizes the product is for (user, 2026-11-14: "how big leak in centimeters is small?": the first groups'
    smallest patch, radius 20 px, is 26 cm across at 2.5 m): real floor water as patches of radius 4, 7 and 12 px,
    under a made light, into the held-out dry pictures. Its own seed: the set that is there stays as it is."""
    rng = random.Random(11)
    dry = m.dry_files()[1]
    frames = [m.frame(f) for f in dry]
    real = sorted(f for f in glob.glob(os.path.join(t.REAL_WET, "real-wet-*.jpg"))
                  if not f.endswith(("-base.jpg", "-mask.jpg")))
    src = m.Sources([], [], [(f[:-4] + "-base.jpg", f, f[:-4] + "-mask.jpg") for f in real], rng)
    for old in glob.glob(os.path.join(m.TEST, "procedural-ceiling-floor-water-r00*")) + \
            glob.glob(os.path.join(m.TEST, "procedural-ceiling-floor-water-r012*")):
        os.remove(old)
    for r in TINY:
        for i in range(PER_RADIUS):
            j = rng.randrange(len(dry))
            ratio, alpha = rng.choice(src.patches)
            cur, am = m.put(frames[j], ratio, alpha, rng.randint(r, m.FW - r), rng.randint(r, m.FH - r), r, rng)
            save(f"procedural-ceiling-floor-water-r{r:03d}-{i + 1:03d}-area{int(round((am > 0.3).mean() * 1e6)):04d}ppm",
                 light_frame(cur, rng), dry[j], am)
    for g, items in sorted(m.test_items().items()):
        if "floor-water" in g:
            print(f"  {g:34s} {len(items)}")


BOARD_TZ = "Europe/Riga"        # the board pictures' time zone: their UTC is in their names


def frame_event(x0, x1, sc, rng):
    """lib/tiles.timed_event over a whole frame (the made light's field stretched, as light_frame)"""
    t.H, t.W = m.FH, m.FW
    try:
        return m.timed_event(x0, x1, sc, rng)
    finally:
        t.H, t.W = t.BH, t.BW


def real_pairs(gaps):
    """real light changes: two held-out board pictures of one camera whose edges agree (the scene stood still), the
    gap in range -> [(earlier, later, its name's tag)]"""
    import cv2
    held = set(m.dry_files()[1])
    board = sorted(f for f in glob.glob(os.path.join(m.BOARD, "*.jpg")) if os.path.realpath(f) in held)

    def edges(x):
        g = cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 8)
        e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
        return e - e.mean()
    es = {f: edges(m.frame(f)) for f in board}
    out = []
    for fa, fb in itertools.combinations(board, 2):
        ta, tb = (int(os.path.basename(f).split("-")[1]) for f in (fa, fb))
        if fa[-6:] != fb[-6:] or not gaps[0] <= tb - ta <= gaps[1]:
            continue
        if (es[fa] * es[fb]).sum() / np.sqrt((es[fa] ** 2).sum() * (es[fb] ** 2).sum()) > 0.9:
            out.append((fa, fb, dl.tag(BOARD_TZ, ta, tb)))
    return out


def make_timed(gap):
    """output/test-2560-<gap>-timed (user, 2026-11-19: the sun's place by the time zone, the light by the clock):
    every frame a made pair of moments (lib/daylight.scene, its place and times in the name: dl.tag), the light changed
    as much as they make it. long: the groups of test-2560 (the same held-out pictures and water). short (the
    follow-ups, 15 s - 5 min, the second shot jittered):
      light-same    the clock's own scene (mostly nothing happens)    light-lamp   a lamp switched
      light-cloud   daylight changed (a cloud)                        light-sun    a sun edge moved at the sun's speed
      floor-water-r<RRR>   a new mark      grow-r<RRR>   a mark there grew 1.15-1.6x (base: the smaller mark, a file)
      shrink-r<RRR>        the same backwards, radius >= 20 only (tiles.R_MODERATE)
    real-ceiling-light: board pictures of one camera, the real gap (long: an hour and more; short: up to 10 min)"""
    from PIL import Image
    rng = random.Random(7)
    m.TEST = os.path.join(m.OUT, f"test-{m.FW}-{gap}-timed")
    dry = m.dry_files()[1]
    real = sorted(f for f in glob.glob(os.path.join(t.REAL_WET, "real-wet-*.jpg"))
                  if not f.endswith(("-base.jpg", "-mask.jpg")))
    shutil.rmtree(m.TEST, ignore_errors=True)
    os.makedirs(m.TEST)
    frames = [m.frame(f) for f in dry]
    src = m.Sources([], [], [(f[:-4] + "-base.jpg", f, f[:-4] + "-mask.jpg") for f in real], rng)
    m.EVENTS = 0.5

    def scene(kind=None):
        for _ in range(500):
            sc = m.scene_of(rng, gap)
            if kind is None or kind == ("lamp" if sc["lamp"] else "sun" if sc["move"] > 0 else
                                        "cloud" if sc["strength"] > 0.05 else "same"):
                return sc
        raise SystemExit(f"no {kind} scene in 500 draws")

    def lit(x, s):
        return light_frame(x, random.Random(s))

    def save2(name, base_img, cur, base_path, mask, sc):
        """a pair whose base is made too (a grown mark): both pictures are files"""
        name = f"{name}-{dl.tag(sc['tz'], sc['t1'], sc['t2'])}"
        Image.fromarray(cur).save(os.path.join(m.TEST, name + ".jpg"), quality=90)
        if base_img is None:
            os.symlink(os.path.relpath(os.path.realpath(base_path), m.TEST), os.path.join(m.TEST, name + "-base.jpg"))
        else:
            Image.fromarray(base_img).save(os.path.join(m.TEST, name + "-base.jpg"), quality=90)
        if mask is not None:
            Image.fromarray(((mask > 0.3) * 255).astype(np.uint8)).save(os.path.join(m.TEST, name + "-mask.jpg"), quality=100)

    def pair(j, before, after, mask, name, kind=None):
        """before / after (the dry frame j or a changed one) through one scene; long: the base is the dry original"""
        sc = scene(kind)
        if gap == "long":
            b, c = frame_event(before, after, sc, rng)
            save2(name, None if before is frames[j] and b is before else b, c, dry[j], mask, sc)
            return
        s = rng.getrandbits(32)
        b, c = frame_event(lit(before, s), lit(after, s), sc, rng)
        save2(name, b, m.jitter(c, rng), dry[j], mask, sc)

    n = 0
    for j in range(len(dry)):
        for kind in ((None,) * 3 if gap == "long" else ("same", "lamp", "cloud", "sun", "sun")):
            n += 1
            pair(j, frames[j], frames[j], None, f"procedural-ceiling-light{'-' + kind if kind else ''}-{n:03d}", kind)
    for k, (fa, fb, tg) in enumerate(real_pairs((3600, 10 ** 7) if gap == "long" else (10, 600))):
        os.symlink(os.path.relpath(fb, m.TEST), os.path.join(m.TEST, f"real-ceiling-light-{k + 1:03d}-{tg}.jpg"))
        os.symlink(os.path.relpath(fa, m.TEST), os.path.join(m.TEST, f"real-ceiling-light-{k + 1:03d}-{tg}-base.jpg"))
    for r in TINY + RADII:
        for i in range(20):
            j = rng.randrange(len(dry))
            ratio, alpha = rng.choice(src.patches)
            q, cx, cy, seed = r * m.K, rng.randint(r * m.K, m.FW - r * m.K), rng.randint(r * m.K, m.FH - r * m.K), rng.getrandbits(32)
            cur, am = m.put(frames[j], ratio, alpha, cx, cy, q, random.Random(seed))
            pair(j, frames[j], cur, am, f"procedural-ceiling-floor-water-r{r:03d}-{i + 1:03d}")
            if gap != "short":
                continue
            r0 = q / rng.uniform(*m.GROW_UP)
            small, a0 = m.put(frames[j], ratio, alpha, cx, cy, r0, random.Random(seed))
            pair(j, small, cur, np.clip(am - a0, 0, 1), f"procedural-ceiling-grow-r{r:03d}-{i + 1:03d}")
            if r >= m.R_MODERATE:
                pair(j, cur, small, np.clip(am - a0, 0, 1), f"procedural-ceiling-shrink-r{r:03d}-{i + 1:03d}")
    files = glob.glob(os.path.join(m.TEST, "*.jpg"))
    print(f"made {len(files)} files in {m.TEST}, "
          f"{sum(os.path.getsize(f) for f in files if not os.path.islink(f)) / 1e6:.0f} MB")
    for g, items in sorted(m.test_items().items()):
        print(f"  {g:34s} {len(items)}")


def _sun_h(room, t):
    return dl.sun(room.lat, room.lon, t)[0]


def _day(room):
    room.basement = room.leds = False


# the use cases (ML.txt 3b): name -> (zones or None, the room's traits, the moments' condition)
USE_CASES = {
    "window-sun": (None, _day, rooms.patch_shows),
    "overcast": (None, lambda r: (_day(r), setattr(r, "overcast", True)),
                 lambda r, a, b: _sun_h(r, a) > 10 and _sun_h(r, b) > 10),
    "dusk": (None, _day, lambda r, a, b: _sun_h(r, a) > 8 and _sun_h(r, b) < -4 and r.lamp(b) > 0),
    "basement": (None, lambda r: (setattr(r, "basement", True), setattr(r, "leds", False)),
                 lambda r, a, b: r.lamp(a) != r.lamp(b)),
    "night-leds": (None, lambda r: setattr(r, "leds", True), lambda r, a, b: _sun_h(r, a) < -6 and _sun_h(r, b) < -6),
    "headlights": (None, lambda r: (_day(r), setattr(r, "headlights", True)),
                   lambda r, a, b: r.car(a) is not None or r.car(b) is not None),
    "reflection": (None, lambda r: (_day(r), setattr(r, "reflection", True), setattr(r, "overcast", False)),
                   rooms.patch_shows),
    "profile-switch": (None, lambda r: setattr(r, "profile", True), lambda r, a, b: r.camera(a) != r.camera(b)),
    # the board's photographer (DESIGN.md 5.3.21; user 2026-11-20: "better to have various cohorts"); polar,
    # southern and dst went with the sun inputs (ML.txt 4.13: they only tested those)
    "cold-lamp": (None, lambda r: (setattr(r, "basement", True), setattr(r, "leds", False), setattr(r, "cold", True)),
                  lambda r, a, b: r.lamp(a) != r.lamp(b)),
    "dark-leds": (None, lambda r: (setattr(r, "leds", True), setattr(r, "dark", True)), None),
    "led-cross": (None, lambda r: (_day(r), setattr(r, "ledcross", True)),
                  lambda r, a, b: r.led_on(a) != r.led_on(b)),
    "mixed-light": (None, lambda r: (_day(r), setattr(r, "blockwb", True)),
                    lambda r, a, b: _sun_h(r, a) > 5 and r.lamp(b) > 0),
    "lamp-in-view": (None, lambda r: (setattr(r, "basement", True), setattr(r, "leds", False),
                                      setattr(r, "lampview", True)), lambda r, a, b: r.lamp(a) > 0 and r.lamp(b) > 0),
    "stacked": (None, lambda r: setattr(r, "stack", True), lambda r, a, b: r.stacked(a) != r.stacked(b)),
    "other-change": (None, lambda r: None, None),
}
# a little per cohort, many cohorts (user 2026-11-20: "dont generate too many images until camera arrives", "just a
# little bit. but better to have various cohorts"): 5 light-only pairs and each mark size once
LIGHTS_PER_CASE, MARKS = 5, ((4, "tiny"), (7, "tiny"), (12, "tiny"), (20, "small"), (35, "small"), (50, "small"))
MADE_UNREL, UNREL_PER_KIND = ("fog", "smudge", "person"), 3     # made unusable pictures (D7), besides the board's real


def _unusable(x, kind, rng):
    """a whole frame made unusable (D7): fog (veiled, soft), smudge (blurred patches over much of it), person (a dark
    silhouette, head and body, over a third of the frame or more)"""
    import cv2
    h, w = x.shape[:2]
    if kind == "fog":
        a = rng.uniform(0.4, 0.8)
        y = (x * (1 - a) + rng.uniform(170, 240) * a).astype(np.uint8)
        return cv2.GaussianBlur(y, (0, 0), rng.uniform(2, 5) * m.K)
    if kind == "smudge":
        b = cv2.GaussianBlur(x, (0, 0), rng.uniform(4, 9) * m.K)
        k = np.zeros((h, w), np.float32)
        for _ in range(rng.randint(3, 6)):
            cv2.ellipse(k, (rng.randint(0, w), rng.randint(0, h)), (rng.randint(w // 8, w // 3), rng.randint(h // 8, h // 3)),
                        rng.uniform(0, 180), 0, 360, 1, -1)
        k = cv2.GaussianBlur(k, (0, 0), 30 * m.K)[..., None]
        return (x * (1 - k) + b * k).astype(np.uint8)
    k = np.zeros((h, w), np.float32)                    # a person close to the camera: head and shoulders
    cx, s = rng.randint(w // 5, 4 * w // 5), rng.uniform(0.5, 0.9) * h
    cv2.ellipse(k, (cx, int(h - s * 0.35)), (int(s * 0.45), int(s * 0.55)), 0, 0, 360, 1, -1)
    cv2.circle(k, (cx, int(h - s * 1.0)), int(s * 0.2), 1, -1)
    k = cv2.GaussianBlur(k, (0, 0), 8 * m.K)[..., None]
    tone = np.array([rng.uniform(20, 90)] * 3, np.float32) * np.array([1.1, 1.0, 0.9], np.float32)
    return (x * (1 - k) + tone * k).astype(np.uint8)


def make_days():
    """output/test-2560-days (ML.txt 3b, 4.13): made rooms over days (lib/rooms), every frame a check pair 1-24 h
    apart (-base.jpg the first moment, a file); realistic UTC moments in a real time zone, both in the name (dl.tag:
    they place the room's sun, they are no net input: user 2026-11-20, ML.txt 4.13).
    Per use case (USE_CASES): light-<case>-<NNN> light only (LIGHTS_PER_CASE), mark-<case>-tiny / -small-<NNN>-r<RRR>
    held-out real water of radius 4-12 / 20-50 px of the 1280 frame (two per radius); other-change: a piece of
    another picture instead of water (a change that is not water must be found too)"""
    from PIL import Image
    rng = random.Random(7)
    m.TEST = os.path.join(m.OUT, f"test-{m.FW}-days")
    dry = m.dry_files()[1]
    real = sorted(f for f in glob.glob(os.path.join(t.REAL_WET, "real-wet-*.jpg"))
                  if not f.endswith(("-base.jpg", "-mask.jpg")))
    shutil.rmtree(m.TEST, ignore_errors=True)
    os.makedirs(m.TEST)
    frames = [m.frame(f) for f in dry]
    src = m.Sources([], [], [(f[:-4] + "-base.jpg", f, f[:-4] + "-mask.jpg") for f in real], rng)
    src.dry = frames

    def pair(case, x0, x1, mask, name):
        zones, traits, want = USE_CASES[case]
        room = rooms.Room(rng, m.FW, m.FH, m.K, zones)
        traits(room)
        for _ in range(20):                     # a room whose moments meet the use case (moments() gives up silently)
            t1, t2 = rooms.moments(room, rng, want)
            if not callable(want) or want(room, t1, t2):
                break
            room = rooms.Room(rng, m.FW, m.FH, m.K, zones)
            traits(room)
        else:
            raise SystemExit(f"{case}: no room met the use case in 20 rooms x 400 draws")
        name = f"{name}-{dl.tag(room.tz, t1, t2)}"
        for suffix, x, tm in (("", x1, t2), ("-base", x0, t1)):
            img = rooms.render(x, room, tm, noise_seed=rng.getrandbits(32))
            Image.fromarray(img).save(os.path.join(m.TEST, name + suffix + ".jpg"), quality=90)
        if mask is not None:
            Image.fromarray(((mask > 0.3) * 255).astype(np.uint8)).save(os.path.join(m.TEST, name + "-mask.jpg"), quality=100)

    n = 0
    for case in USE_CASES:
        if case != "other-change":
            for i in range(LIGHTS_PER_CASE):
                n += 1
                j = rng.randrange(len(dry))
                pair(case, frames[j], frames[j], None, f"procedural-ceiling-light-{case}-{n:03d}")
        for i, (r, size) in enumerate(MARKS):
            j, q = rng.randrange(len(dry)), r * m.K
            cx, cy = rng.randint(q, m.FW - q), rng.randint(q, m.FH - q)
            if case == "other-change":
                o = frames[(j + 1 + rng.randrange(len(dry) - 1)) % len(dry)]
                am = m.blob((m.FH, m.FW), cx, cy, q, rng) * rng.uniform(0.4, 1.0)
                cur = (frames[j] * (1 - am[..., None]) + np.roll(o, (rng.randint(100, 800), rng.randint(100, 1100)),
                                                                   axis=(0, 1)) * am[..., None]).astype(np.uint8)
            else:
                ratio, alpha = rng.choice(src.patches)
                cur, am = m.put(frames[j], ratio, alpha, cx, cy, q, rng)
            pair(case, frames[j], cur, am, f"procedural-ceiling-mark-{case}-{size}-{i + 1:03d}-r{r:03d}")
        print(f"  {case}: done", flush=True)
    # made unusable pictures against the same picture clean (D7): condensation, a smudge on the lens, a person passing
    for kind in MADE_UNREL:
        for i in range(UNREL_PER_KIND):
            j = rng.randrange(len(dry))
            base = frames[j]
            cur = _unusable(base, kind, rng)
            room = rooms.Room(rng, m.FW, m.FH, m.K)
            t1, t2 = rooms.moments(room, rng)
            name = f"procedural-ceiling-unrel-{kind}-{i + 1:03d}-{dl.tag(room.tz, t1, t2)}"
            Image.fromarray(cur).save(os.path.join(m.TEST, name + ".jpg"), quality=90)
            Image.fromarray(base).save(os.path.join(m.TEST, name + "-base.jpg"), quality=90)
    # the board's real unusable pictures (held out), each against a clean picture of its camera: must be flagged
    # unreliable (ML.txt 3b D7); real times, Europe/Riga
    clean = {}
    for f in dry:
        if m.camera_of(f):
            clean.setdefault(m.camera_of(f), []).append(f)
    for i, (f, k) in enumerate(m.unreliable_files()[1]):
        pool = clean.get(m.camera_of(f)) or [g for v in clean.values() for g in v]
        b = rng.choice(pool)
        tb, tf = (int(os.path.basename(x).split("-")[1]) for x in (b, f))
        name = f"real-ceiling-unrel-{k}-{i + 1:03d}-{dl.tag(BOARD_TZ, min(tb, tf), max(tb, tf))}"
        for suffix, x in (("", f), ("-base", b)):
            os.symlink(os.path.relpath(x, m.TEST), os.path.join(m.TEST, name + suffix + ".jpg"))
    files = glob.glob(os.path.join(m.TEST, "*.jpg"))
    print(f"made {len(files)} files in {m.TEST}, {sum(os.path.getsize(f) for f in files) / 1e6:.0f} MB")
    for g, items in sorted(m.test_items().items()):
        print(f"  {g:34s} {len(items)}")


def main():
    import cv2
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--frame", type=int, default=2560, choices=(1280, 2560), help="2560 (decided 2026-11-14): the camera's full frame, "
                    "the same sizes in the scene (every radius x 2), fewer frames (each is four times the bytes)")
    ap.add_argument("--add-tiny", action="store_true", help="only add the centimetre-sized groups (TINY) to the "
                    "set that is there; nothing else is touched")
    ap.add_argument("--timed", choices=("long", "short"), help="make output/test-2560-<gap>-timed instead (make_timed)")
    ap.add_argument("--days", action="store_true", help="make output/test-2560-days instead (make_days)")
    a = ap.parse_args()
    if a.days:
        m.set_frame(a.frame)
        return make_days()
    if a.timed:
        m.set_frame(a.frame)
        return make_timed(a.timed)
    if a.add_tiny:
        return add_tiny()
    m.set_frame(a.frame)
    global RADII, PER_RADIUS, LIGHTS, OTHER
    if m.K != 1:
        RADII, PER_RADIUS, LIGHTS, OTHER = TINY + RADII, 20, 3, 4
    rng = random.Random(7)
    dry = m.dry_files()[1]
    leaks = m.leak_files()[1]
    real = sorted(f for f in glob.glob(os.path.join(t.REAL_WET, "real-wet-*.jpg"))
                  if not f.endswith(("-base.jpg", "-mask.jpg")))
    print(f"held out: {len(dry)} dry pictures, {len(leaks)} made ceiling leaks, {len(real)} real floor water frames")
    plan = {"light": len(dry) * LIGHTS, "floor-water": len(RADII) * PER_RADIUS, "made": len(leaks), "other": 3 * OTHER}
    print("to make:", plan)
    if a.dry_run:
        return
    shutil.rmtree(m.TEST, ignore_errors=True)
    os.makedirs(m.TEST)
    frames = [m.frame(f) for f in dry]
    n = 0
    for f, x in zip(dry, frames):
        for _ in range(LIGHTS):
            n += 1
            save(f"procedural-ceiling-light-{n:03d}", light_frame(x, rng), f)
    # real light changes among the held-out board pictures and any other board picture of the same camera
    board = sorted(glob.glob(os.path.join(m.BOARD, "*.jpg")))

    def edges(x):
        g = cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 8)
        e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
        return e - e.mean()
    held = set(dry)
    es = {f: edges(m.frame(f)) for f in board}
    k = 0
    for fa, fb in itertools.combinations(board, 2):
        if fa[-6:] != fb[-6:] or not (fa in held and fb in held):
            continue
        if (es[fa] * es[fb]).sum() / np.sqrt((es[fa] ** 2).sum() * (es[fb] ** 2).sum()) > 0.9:
            k += 1
            os.symlink(os.path.relpath(fb, m.TEST), os.path.join(m.TEST, f"real-ceiling-light-{k:03d}.jpg"))
            os.symlink(os.path.relpath(fa, m.TEST), os.path.join(m.TEST, f"real-ceiling-light-{k:03d}-base.jpg"))
    print(f"real light pairs among the held-out board pictures: {k}")
    src = m.Sources([], [], [(f[:-4] + "-base.jpg", f, f[:-4] + "-mask.jpg") for f in real], rng)
    for r in RADII:
        for i in range(PER_RADIUS):
            j = rng.randrange(len(dry))
            ratio, alpha = rng.choice(src.patches)
            q = r * m.K
            cur, am = m.put(frames[j], ratio, alpha, rng.randint(q, m.FW - q), rng.randint(q, m.FH - q), q, rng)
            save(f"procedural-ceiling-floor-water-r{r:03d}-{i + 1:03d}-area{int(round((am > 0.3).mean() * 1e4)):04d}",
                 light_frame(cur, rng), dry[j], am)
    for i, f in enumerate(leaks):
        kind = re.match(r"nano-banana-ceiling-(.+?)-\d{3}", os.path.basename(f)).group(1)
        mask = cv2.resize(cv2.imread(f[:-4] + "-mask.jpg", 0), (m.FW, m.FH), interpolation=cv2.INTER_AREA) / 255.0
        save(f"procedural-ceiling-made-{kind}-{i + 1:03d}-area{int(round((mask > 0.3).mean() * 1e4)):04d}",
             light_frame(m.frame(f), rng), f[:-4] + "-base.jpg", mask)
    for r in (20, 50, 140):
        for i in range(OTHER):
            j, o = rng.randrange(len(dry)), rng.randrange(len(dry))
            q = r * m.K
            am = m.blob((m.FH, m.FW), rng.randint(q, m.FW - q), rng.randint(q, m.FH - q), q, rng) * rng.uniform(0.4, 1.0)
            other = np.roll(frames[o], (rng.randint(100, 800), rng.randint(100, 1100)), axis=(0, 1))
            cur = (frames[j] * (1 - am[..., None]) + other * am[..., None]).astype(np.uint8)
            save(f"procedural-ceiling-other-r{r:03d}-{i + 1:03d}", light_frame(cur, rng), dry[j], am)
    files = glob.glob(os.path.join(m.TEST, "*.jpg"))
    print(f"made {len(files)} files in {m.TEST}, "
          f"{sum(os.path.getsize(f) for f in files if not os.path.islink(f)) / 1e6:.0f} MB")
    for g, items in sorted(m.test_items().items()):
        print(f"  {g:34s} {len(items)}")


if __name__ == "__main__":
    main()
