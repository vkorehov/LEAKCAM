"""The change net's training on tiles (library, ml/lib): pairs cut anew at every draw from the dry pictures at the
full frame (2560x1920, 64 tiles of 320x240) and the fixed long-gap test set's report. Used by the DINOv2 trainer
(step4-change-long-train/model_train_long_dinov2.py, GAP "long"; the short gap's pairs wait for its DINOv2 net).

A training pair (nothing stored, nothing multiplied on disk):
  ref   a 320x240 tile of a dry picture: the board's own pictures (ml/step1-change-real) and the made other rooms
  cur   the same tile, and one of
        light only (LIGHT of the pairs)  long gap: a made light change (change_net.light); short gap: the same
                                         light, only the second shot's jitter (gain, gradient, noise): label "same"
        a small change of the surface    a patch put in at any place, turn and size (radius 4..120 px of the
                                         1280x960 frame = 0.004 .. 3.7 % of it), then (long gap) mostly a light
                                         change too:
                                           water    how real or made water changed its surface (current / base
                                                    inside the mask), multiplied into the tile: from the floor
                                                    pairs (real texture, another camera) and the made ceiling leaks
                                           other    a piece of another picture through a random blob: the net is
                                                    not a leak detector, any change of the surface passes
                                         short gap: half of them a mark already in ref that grew (its new rim is
                                         the change)
        not to be judged (UNREL)         defocus, fog, smudge, covered (change_net.degrade)
  both then turned, mirrored and scaled together (geom).
"""
import argparse
import glob
import os
import random
import re
import time
import zlib

import numpy as np

from . import change_net as t
from . import daylight as dl
from . import rooms

ML = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))   # ml/ (the stages reach lib/ through a link)
OUT = os.path.join(ML, "step4-change-long-train", "output")   # the long-gap net's models and test sets
TEST = os.path.join(OUT, "test")                # the long-gap test set (data_make_test.py), set_frame names it
MADE = os.path.join(ML, "step2-change-synthetic", "output", "images")
BOARD = os.path.join(ML, "step1-change-real", "board-2026-11-14")
FW, FH = 1280, 960              # the default frame (16 tiles; DESIGN.md 5.3.25); set_frame(2560): the camera's full
K = 1                           # frame, 2560x1920 in 64 tiles, K = 2 (every size below in 1280-frame pixels x K).
#                                 The DINOv2 trainer uses 2560 (model_train_long_dinov2.py: set_frame(2560)).
TW, TH = 320, 240               # one tile: the net's input
LIGHT, UNREL = 0.33, 0.12       # of the pairs: light only, not to be judged; the rest a small change
OTHER = 0.25                    # of the changes: not water
GAP = "long"                    # --gap: "long" = the two pictures hours apart (a check slot against the one before: the
                                # light may differ completely); "short" = seconds to minutes apart (the follow-ups of
                                # DESIGN.md 5.3.26: the same light, the board's LEDs; the change is often a growing rim);
                                # "days": made rooms over days (lib/rooms, ML.txt 4.13)
GROW_UP = (1.15, 1.6)           # short gap: a mark already there grows by this factor in radius
P_GROW = 0.5                    # short gap: share of the changes that are such a growth (the rest a new mark)
P_SHRINK = 0.5                  # short gap: of those, the share run backwards (the mark shrinks: a moderate leak that
R_MODERATE = 20                 # dries back, user 2026-11-16), only for a mark of radius >= R_MODERATE px of the 1280
                                # frame (about 26 cm across at 2.5 m): "relevant to moderate leaks only"
EVENTS = 0.0                    # short gap, --events P: that share of the "same" pairs carry a light event between the
                                # two shots: a lamp switched (another made light) or a shadow that moved (at the sun's
                                # speed or jumping). 0 (the first short net, 2026-11-16) fired on lamps and shadows
TIMED = False                   # --timed: every pair has two moments (lib/daylight.scene): the light's change as strong as
                                # the clock makes it (night, a basement: little; dawn, a lamp: much), a sun patch's edge
                                # moved at the sun's own speed (user, 2026-11-19: "estimate speed of daylight changes
                                # comparing to speed of leak changes"); GAP "both": long and short pairs half each
R_MIN, R_MAX = 4, 120           # a change's radius in the 1280x960 frame's pixels
R_SMALL, P_SMALL = 30, 0.0      # --small P: that share of the changes has a radius up to R_SMALL (the centimetre
                                # marks: up to about 40 cm across at 2.5 m), the rest above it; 0: one spread over all
HELD_ROOMS = ("attic-slanted", "garage", "office-tiles", "wooden-beams", "laundry-pipes")   # test only
HELD_EVERY = 5                  # every 5th board picture, and every 3rd of the scenes leaks were made on (with
                                # their leaks): test only


def set_frame(width):
    """1280 (16 tiles) or 2560 (64 tiles, the camera's full frame); the test set of that size"""
    global FW, FH, K, TEST
    K = width // 1280
    FW, FH = 1280 * K, 960 * K
    TEST = os.path.join(OUT, "test" if K == 1 else f"test-{FW}")


def native(path):
    """the picture is at least as fine as the frame (a 1280x960 capture is no test of a 2560 frame)"""
    from PIL import Image
    return Image.open(path).size[0] >= FW


def frame(path):
    import cv2
    im = cv2.imread(path, cv2.IMREAD_COLOR)
    if im is None:
        raise SystemExit(f"unreadable: {path}")
    return cv2.cvtColor(cv2.resize(im, (FW, FH), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)


def held_board(f):
    """a board picture belongs to the test by its own name (CRC-32 of the file name % HELD_EVERY == 0): the split
    stays when pictures move (2026-11-19: "every 5th of the sorted list" shifted when 34 unusable ones moved out)"""
    return zlib.crc32(os.path.basename(f).encode()) % HELD_EVERY == 0


UNREL_KINDS = ("covered", "person", "dark", "broken")
P_REAL_UNREL = 0.5              # of the unreliable pairs: a real one (the board's unusable pictures, ML.txt 3b D7)
PERSON_DIFF = 12.0              # a person picture's tile counts when it differs this much (mean grey) from the clean one


def unreliable_files():
    """-> (train, test) [(path, kind)]: the board's real unusable pictures (BOARD/unreliable-<kind>/: a cloth over
    the lens, a person walking through, black, a broken frame; user, 2026-11-19: "this is part of life ... should
    flag as unreliable, is someone walking temporarily we should ignore succh shot")"""
    out = ([], [])
    for k in UNREL_KINDS:
        for f in sorted(glob.glob(os.path.join(BOARD, f"unreliable-{k}", "*.jpg"))):
            out[held_board(f)].append((f, k))
    return out


def camera_of(f):
    """the board's serial and camera position of a board picture (<serial>-<unix>-p<N>.jpg), None for others"""
    r = re.match(r"([0-9A-F]+)-\d+-(p\d)\.jpg$", os.path.basename(f))
    return r and r.group(1) + "-" + r.group(2)


def dry_files():
    """-> (train, test) dry pictures: the board's own and the made rooms; whole rooms and the board pictures
    held_board() picks are the test's and never trained on"""
    board = sorted(glob.glob(os.path.join(BOARD, "*.jpg")))
    rooms = sorted(f for f in glob.glob(os.path.join(MADE, "nano-banana-ceiling-room-*.jpg")))
    scenes = sorted({os.path.realpath(f) for f in glob.glob(os.path.join(MADE, "nano-banana-ceiling-*-sev*-base.jpg"))
                     if "step1-change-real" in os.path.realpath(f)})
    board = [os.path.realpath(f) for f in board]
    held = [f for f in board if held_board(f) and f not in scenes] + scenes[::3] + \
           [f for f in rooms if re.search("room-(" + "|".join(HELD_ROOMS) + ")-", f)]
    return [f for f in board + rooms if f not in held and native(f)], [f for f in held if native(f)]


def leak_files():
    """-> (train, test) made ceiling leaks: a leak belongs to the test when its base is a test picture"""
    held = {os.path.realpath(f) for f in dry_files()[1]}
    leaks = sorted(f for f in glob.glob(os.path.join(MADE, "nano-banana-ceiling-*-sev*.jpg"))
                   if not f.endswith(("-base.jpg", "-mask.jpg")))
    test = [f for f in leaks if os.path.realpath(f[:-4] + "-base.jpg") in held]
    return [f for f in leaks if f not in test], test


def patch(base, cur, mask, rng, disc=0):
    """how the water changed the surface, cut out: -> (ratio current / base, float h x w x 3; alpha h x w) around the
    mask, or around a disc of `disc` px inside it (a small piece of a big puddle); None when the mask is empty"""
    import cv2
    m = (mask > 96).astype(np.float32)
    ys, xs = np.nonzero(m)
    if not len(ys):
        return None
    if disc:
        k = rng.randrange(len(ys))
        d = np.zeros_like(m)
        cv2.circle(d, (int(xs[k]), int(ys[k])), disc, 1, -1)
        m = m * d
        ys, xs = np.nonzero(m)
    pad = 6
    y0, y1 = max(0, ys.min() - pad), min(m.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(m.shape[1], xs.max() + pad + 1)
    a = cv2.GaussianBlur(m[y0:y1, x0:x1], (0, 0), 1.5)
    ratio = (cur[y0:y1, x0:x1].astype(np.float32) + 4) / (base[y0:y1, x0:x1].astype(np.float32) + 4)
    return np.clip(ratio, 0.2, 3.0), a


def put(img, ratio, alpha, cx, cy, radius, rng):
    """the patch at (cx, cy) of img, turned and mirrored at random, sized so that its area is a disc of that radius
    -> (the picture, the changed pixels as a float mask)"""
    import cv2
    h, w = alpha.shape
    k = radius / max(1.0, np.sqrt(float((alpha > 0.5).sum()) / np.pi))
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(0, 360), k)
    if rng.random() < 0.5:
        m = m @ np.array([[-1, 0, w - 1], [0, 1, 0], [0, 0, 1]], np.float64)
    m[0, 2] += cx - w / 2
    m[1, 2] += cy - h / 2
    size = (img.shape[1], img.shape[0])
    a = cv2.warpAffine(alpha, m, size, flags=cv2.INTER_LINEAR)
    r = cv2.warpAffine(ratio, m, size, flags=cv2.INTER_LINEAR, borderValue=(1, 1, 1))
    out = img.astype(np.float32) * (1 + a[..., None] * (r - 1))
    return np.clip(out, 0, 255).astype(np.uint8), a


def blob(shape, cx, cy, radius, rng):
    """a random soft-edged shape of about that radius: a few overlapping ellipses"""
    import cv2
    m = np.zeros(shape, np.float32)
    for _ in range(rng.randint(1, 4)):
        cv2.ellipse(m, (int(cx + rng.uniform(-0.5, 0.5) * radius), int(cy + rng.uniform(-0.5, 0.5) * radius)),
                    (max(1, int(radius * rng.uniform(0.3, 1))), max(1, int(radius * rng.uniform(0.2, 0.8)))),
                    rng.uniform(0, 180), 0, 360, 1, -1)
    return cv2.GaussianBlur(m, (0, 0), rng.uniform(0.8, 2.5))


class Sources:
    """the pictures and patches of one side (train or test), read once"""

    def __init__(self, dry, leaks, floor, rng, discs=True, unrel=()):
        import cv2
        self.dry = [frame(f) for f in dry]
        self.cams = {}                          # a board camera -> its clean pictures (the real unreliable pairs' ref)
        for i, f in enumerate(dry):
            if camera_of(f):
                self.cams.setdefault(camera_of(f), []).append(i)
        self.unrel = [(frame(f), k, camera_of(f)) for f, k in unrel]
        self.patches = []
        for f in leaks:
            p = patch(frame(f[:-4] + "-base.jpg"), frame(f), cv2.resize(
                cv2.imread(f[:-4] + "-mask.jpg", 0), (FW, FH), interpolation=cv2.INTER_AREA), rng)
            if p:
                self.patches.append(p)
        self.made = len(self.patches)
        for b, c, m in floor:                   # floor pairs at their own 640x480; a disc of the puddle each
            bi, ci, mi = cv2.imread(b), cv2.imread(c), cv2.imread(m, 0)
            p = patch(cv2.cvtColor(bi, cv2.COLOR_BGR2RGB), cv2.cvtColor(ci, cv2.COLOR_BGR2RGB), mi, rng,
                      rng.randint(15, 70) if discs else 0)
            if p and (p[1] > 0.5).sum() >= 30:
                self.patches.append(p)


def floor_pairs(n, rng):
    """n wet training pairs of the ML project's floor set (not its validation part): (base, current, mask) paths"""
    wet = [(b, c, m) for b, c, m, sev, w, is_val, cohort, ino in t.ml_pairs()
           if sev > 0 and m and os.path.exists(m) and not is_val and not ino]
    return rng.sample(wet, min(n, len(wet)))


def change(tile, src, rng, radius=None):
    """a small change put into the tile -> (the tile, its changed pixels)"""
    lo, hi = R_MIN, R_MAX
    if P_SMALL and R_MAX > R_SMALL:
        lo, hi = (R_MIN, R_SMALL) if rng.random() < P_SMALL else (R_SMALL, R_MAX)
    r = (radius or int(np.exp(rng.uniform(np.log(lo), np.log(hi))))) * K
    cx, cy = rng.randint(0, TW - 1), rng.randint(0, TH - 1)
    if rng.random() < OTHER:                    # a piece of another dry picture through a random shape
        o = rng.choice(src.dry)
        x, y = rng.randint(0, FW - TW), rng.randint(0, FH - TH)
        a = blob((TH, TW), cx, cy, r, rng) * rng.uniform(0.3, 1.0)
        out = tile * (1 - a[..., None]) + o[y:y + TH, x:x + TW] * a[..., None]
        return out.astype(np.uint8), a
    ratio, alpha = rng.choice(src.patches)
    return put(tile, ratio, alpha, cx, cy, r, rng)


def jitter(x, rng):
    """one more shot in the same light: a little gain, a faint gradient, the sensor's noise"""
    h, w = x.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ang = rng.uniform(0, 2 * np.pi)
    f = rng.uniform(0.97, 1.03) * (1 + rng.uniform(0, 0.03) * ((xx / w - 0.5) * np.cos(ang) + (yy / h - 0.5) * np.sin(ang)))
    out = x.astype(np.float32) * f[..., None]
    out += np.random.default_rng(rng.getrandbits(32)).normal(0, rng.uniform(0.5, 3), out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def shadow(x, rng, d):
    """a shadow's (or a sun patch's) edge moved by d px between two shots of x -> (the first, the second)"""
    import cv2
    h, w = x.shape[:2]
    if rng.random() < 0.5:                      # a straight edge: a window frame, a shelf
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        e = rng.uniform(0, 2 * np.pi)
        a = ((xx - w / 2) * np.cos(e) + (yy - h / 2) * np.sin(e) > rng.uniform(-100, 100) * K).astype(np.float32)
    else:
        a = blob((h, w), rng.randint(0, w - 1), rng.randint(0, h - 1), rng.randint(15, 120) * K, rng)
    a = cv2.GaussianBlur(a, (0, 0), rng.uniform(0.8, 8) * K)
    ang, s = rng.uniform(0, 2 * np.pi), rng.uniform(0.15, 0.6)
    b = cv2.warpAffine(a, np.float32([[1, 0, d * np.cos(ang)], [0, 1, d * np.sin(ang)]]), (w, h),
                       borderMode=cv2.BORDER_REPLICATE)
    if rng.random() < 0.5:                      # a sun patch: brighter, not darker
        return (np.clip(x * (1 + s * m_[..., None]), 0, 255).astype(np.uint8) for m_ in (a, b))
    return (np.clip(x * (1 - s * m_[..., None]), 0, 255).astype(np.uint8) for m_ in (a, b))


def timed_event(x, x1, sc, rng):
    """what the light did between the first shot x and the second x1 (x itself, or x with a change) in the scene sc
    (daylight.scene) -> (the first, the second)"""
    y = x1
    if sc["lamp"]:
        y = t.light(x1, rng)
    elif sc["strength"] > 0.01:
        y = t.light(x1, rng, sc["strength"])
    if sc["move"] > 0:                          # the edge's move at most a tile's width or so (a long gap: gone anyway)
        x, y = _moved(x, y, rng, min(sc["move"], 400) * K)
    return x, y


def _moved(x, y, rng, d):
    """the same moving edge over both shots (x before, y after its own light change)"""
    st = rng.getstate()
    a, _ = shadow(x, rng, d)
    rng.setstate(st)
    _, b = shadow(y, rng, d)
    return a, b


def scene_of(rng, gap):
    """a timed pair's moments; for --events P in the short gap that share of them has something happen (a lamp, a
    cloud, a sun edge moving), the rest as the clock gives (mostly nothing in 15 s - 5 min)"""
    want = gap == "short" and rng.random() < EVENTS
    for _ in range(200):
        sc = dl.scene(rng, gap)
        if not want or sc["lamp"] or sc["move"] > 0 or sc["strength"] > 0.05:
            return sc
    return sc


def event(x, rng):
    """a light event between two shots of x -> (the first, the second): a lamp switched (another made light on the
    second), a shadow moving at the sun's speed for 0.25-5 min (0.1-11 px a minute, its shape kept), or one that
    jumps (a person or a thing moving outside the view)"""
    import cv2
    k = rng.random()
    if k < 1 / 3:
        return x, t.light(x, rng)
    if rng.random() < 0.5:                      # a straight edge: a window frame, a shelf
        yy, xx = np.mgrid[0:TH, 0:TW].astype(np.float32)
        e = rng.uniform(0, 2 * np.pi)
        a = ((xx - TW / 2) * np.cos(e) + (yy - TH / 2) * np.sin(e) > rng.uniform(-100, 100)).astype(np.float32)
    else:
        a = blob((TH, TW), rng.randint(0, TW - 1), rng.randint(0, TH - 1), rng.randint(15, 120), rng)
    a = cv2.GaussianBlur(a, (0, 0), rng.uniform(0.8, 8))
    if k < 2 / 3:                               # the sun
        d = rng.uniform(0.1, 11) * rng.uniform(0.25, 5)
    else:                                       # jumping
        d = rng.uniform(10, 60)
    ang, s = rng.uniform(0, 2 * np.pi), rng.uniform(0.15, 0.6)
    b = cv2.warpAffine(a, np.float32([[1, 0, d * np.cos(ang)], [0, 1, d * np.sin(ang)]]), (TW, TH),
                       borderMode=cv2.BORDER_REPLICATE)

    def shade(m):
        return np.clip(x * (1 - s * m[..., None]), 0, 255).astype(np.uint8)
    return shade(a), shade(b)


def sample_short(src, rng, ref, sc=None):
    """--gap short: both pictures in one light (made or none), the second shot jittered; the change is a new mark or
    a mark already there that grew (its new rim is what changed)"""
    one = np.ones((t.GH, t.GW), np.float32)
    s = rng.getrandbits(32)
    lit = (lambda x: t.light(x, random.Random(s))) if rng.random() < 0.8 else (lambda x: x)
    u = rng.random()
    if u < UNREL:
        return ref, t.degrade(ref, rng)[0], one * 0, one * 0, 1.0
    if u < UNREL + LIGHT:
        x = lit(ref)
        if sc:
            x, y = timed_event(x, x, sc, rng)
            return x, jitter(y, rng), one * 0, one * t.LIGHT_WEIGHT, 0.0
        if rng.random() < EVENTS:
            x, y = event(x, rng)
            return x, jitter(y, rng), one * 0, one * t.LIGHT_WEIGHT, 0.0
        return x, jitter(x, rng), one * 0, one * t.LIGHT_WEIGHT, 0.0
    if rng.random() < P_GROW:
        ratio, alpha = rng.choice(src.patches)
        r1 = int(np.exp(rng.uniform(np.log(R_MIN), np.log(R_MAX)))) * K
        r0 = r1 / rng.uniform(*GROW_UP)
        cx, cy, seed = rng.randint(0, TW - 1), rng.randint(0, TH - 1), rng.getrandbits(32)
        before, a0 = put(ref, ratio, alpha, cx, cy, r0, random.Random(seed))
        cur, a1 = put(ref, ratio, alpha, cx, cy, r1, random.Random(seed))
        ref, a = before, np.clip(a1 - a0, 0, 1)
        if r1 >= R_MODERATE * K and rng.random() < P_SHRINK:   # shrinking: the dried rim is the change
            ref, cur = cur, ref
    else:
        cur, a = change(ref, src, rng)
    cov = (a > 0.3).astype(np.float32).reshape(t.GH, t.CELL, t.GW, t.CELL).mean(axis=(1, 3))
    ref, cur = lit(ref), lit(cur)
    if sc:
        ref, cur = timed_event(ref, cur, sc, rng)
    return ref, jitter(cur, rng), (cov > t.CELL_FRAC).astype(np.float32), one, 0.0


def real_unrel(src, rng):
    """a real unreliable pair: a clean picture of the same camera (else any board picture) against one of its
    unusable pictures, the same tile of both -> (ref, cur) or None; a person's tile only where the person is (the
    tile differs from the clean one), the rest of that picture is just a later picture"""
    x, k, cam = rng.choice(src.unrel)
    pool = src.cams.get(cam) or [i for v in src.cams.values() for i in v]
    if not pool:
        return None
    ref = src.dry[rng.choice(pool)]
    for _ in range(20):
        ox, oy = rng.randint(0, FW - TW), rng.randint(0, FH - TH)
        a, b = ref[oy:oy + TH, ox:ox + TW], x[oy:oy + TH, ox:ox + TW]
        if k != "person" or np.abs(a.astype(np.float32).mean(2) - b.astype(np.float32).mean(2)).mean() > PERSON_DIFF:
            return a, b
    return None


P_PATCH = 0.5                   # days: that share of the light-only pairs has the sun patch at one of the two moments


def sample_days(src, rng, base, x, y):
    """--gap days (lib/rooms, ML.txt 4.13): a made room over days, the check pair 1-24 h apart (its sun patch, clouds
    and lamps by the clock: the net learns them from the pictures; no sun inputs, user 2026-11-20) -> (ref, cur,
    cells, weights, unreliable)"""
    room = rooms.Room(rng, FW, FH, K)
    one = np.ones((t.GH, t.GW), np.float32)
    u = rng.random()
    light_only = UNREL <= u < UNREL + LIGHT
    t1, t2 = rooms.moments(room, rng, rooms.patch_shows if light_only and rng.random() < P_PATCH else None)
    p = room.patch(t2) or room.patch(t1)
    if p is not None and light_only and rng.random() < 0.7:     # the tile where the patch is (it is small in a frame)
        x = int(np.clip(p[0] - TW / 2 + rng.uniform(-TW / 3, TW / 3), 0, FW - TW))
        y = int(np.clip(p[1] - TH / 2 + rng.uniform(-TH / 3, TH / 3), 0, FH - TH))
    f = base
    tile = f[y:y + TH, x:x + TW]
    ns = [rng.getrandbits(32) for _ in range(3)]
    ref = rooms.render(tile, room, t1, x, y, ns[0])
    if u < UNREL:
        pr = real_unrel(src, rng) if src.unrel and rng.random() < P_REAL_UNREL else None
        if pr:                                  # real: no room render (the board's own two pictures)
            return pr[0], pr[1], one * 0, one * 0, 1.0
        return ref, t.degrade(rooms.render(tile, room, t2, x, y, ns[1]), rng)[0], one * 0, one * 0, 1.0
    if light_only:
        return ref, rooms.render(tile, room, t2, x, y, ns[1]), one * 0, one * t.LIGHT_WEIGHT, 0.0
    cur, a = change(tile, src, rng)
    cov = (a > 0.3).astype(np.float32).reshape(t.GH, t.CELL, t.GW, t.CELL).mean(axis=(1, 3))
    return ref, rooms.render(cur, room, t2, x, y, ns[1]), (cov > t.CELL_FRAC).astype(np.float32), one, 0.0


def sample(src, rng):
    """one training pair -> (ref, cur, cells, weights, unreliable)"""
    f = rng.choice(src.dry)
    x, y = rng.randint(0, FW - TW), rng.randint(0, FH - TH)
    if GAP == "days":
        return sample_days(src, rng, f, x, y)
    ref = f[y:y + TH, x:x + TW]
    gap = rng.choice(("long", "short")) if GAP == "both" else GAP
    sc = scene_of(rng, gap) if TIMED else None
    if gap == "short":
        return sample_short(src, rng, ref, sc)
    one = np.ones((t.GH, t.GW), np.float32)
    u = rng.random()
    if u < UNREL:
        pr = real_unrel(src, rng) if src.unrel and rng.random() < P_REAL_UNREL else None
        if pr:
            return pr[0], pr[1], one * 0, one * 0, 1.0
        return ref, t.degrade(ref, rng)[0], one * 0, one * 0, 1.0
    if u < UNREL + LIGHT:
        if sc:
            return timed_event(ref, ref, sc, rng) + (one * 0, one * t.LIGHT_WEIGHT, 0.0)
        return ref, t.light(ref, rng), one * 0, one * t.LIGHT_WEIGHT, 0.0
    cur, a = change(ref, src, rng)
    if sc:
        ref, cur = timed_event(ref, cur, sc, rng)
    elif rng.random() < 0.7:
        cur = t.light(cur, rng)
    cov = (a > 0.3).astype(np.float32).reshape(t.GH, t.CELL, t.GW, t.CELL).mean(axis=(1, 3))
    return ref, cur, (cov > t.CELL_FRAC).astype(np.float32), one, 0.0


def batch(src, n, rng):
    """-> ((refs, curs), (maps, unreliable))"""
    refs, curs, labs, wts, unr = [], [], [], [], []
    for _ in range(n):
        ref, cur, cel, wt, u = sample(src, rng)
        ref, cur, cel, wt = t.geom(ref, cur, cel, wt, rng)
        refs.append(ref), curs.append(cur), labs.append(cel), wts.append(wt), unr.append(u)
    y_map = np.stack([np.stack(labs), np.stack(wts)], axis=-1).astype(np.float32)
    return (np.stack(refs), np.stack(curs)), (y_map, np.array(unr, np.float32)[:, None])


def tiles(x):
    """a 960x1280 frame -> its 16 tiles"""
    return np.stack([x[r * TH:(r + 1) * TH, c * TW:(c + 1) * TW] for r in range(FH // TH) for c in range(FW // TW)])


def test_items():
    """the test set's pictures by group: name -> [(current, base)] paths"""
    groups = {}
    for f in sorted(glob.glob(os.path.join(TEST, "*.jpg"))):
        if f.endswith(("-base.jpg", "-mask.jpg")):
            continue
        g = re.match(r"(?:procedural|real|nano-banana)-ceiling-(.+?)-\d{3}", os.path.basename(f)).group(1)
        groups.setdefault(g, []).append((f, f[:-4] + "-base.jpg"))
    return groups


def report(net):
    """every test frame through all its 16 tiles: the hottest cell of the frame is its score. Thresholds from the
    light-only frames; a change is found when its frame is above"""
    groups = test_items()
    if not groups:
        raise SystemExit(f"no test set in {TEST}: run data_make_test.py")
    score, unrel = {}, {}
    for g, items in groups.items():
        s, us = [], []
        for cur, base in items:
            p, u = net.predict([tiles(frame(base)), tiles(frame(cur))], verbose=0, batch_size=16)[:2]
            s.append(float(p.max()))
            us.append(float(np.mean(u)) if u is not None else np.nan)
        score[g], unrel[g] = np.array(s), np.array(us)
    neg = np.concatenate([v for g, v in score.items() if g.startswith("light")])
    thr, thr99 = neg.max(), np.percentile(neg, 99)
    print(f"\ntest set {TEST}: whole {FW}x{FH} frames, {(FW // TW) * (FH // TH)} tiles each")
    print(f"light-only frames {len(neg)}: strict threshold {thr:.3f} (none above), 99 % level {thr99:.3f}, "
          f"median {np.median(neg):.3f}")
    print(f"  {'group':34s}    n   found strict / 99 %   (median score)")
    for g in sorted(score):
        v = score[g]
        print(f"  {g:34s} {len(v):4d}      {np.mean(v > thr):4.0%} / {np.mean(v > thr99):4.0%}        ({np.median(v):.3f})")
    tiny = np.concatenate([v for g, v in score.items() if re.search(r"^floor-water-r0(04|07|12)$", g)] or [np.zeros(0)])
    if len(tiny):
        print(f"TINY (floor water, radius 4-12 px: about 5-16 cm across at 2.5 m, n {len(tiny)}): found strict "
              f"{np.mean(tiny > thr):.0%}, 99 % {np.mean(tiny > thr99):.0%}")
    small = np.concatenate([v for g, v in score.items() if re.search(r"^floor-water-r0(20|35|50)$", g)] or [np.zeros(0)])
    if len(small):
        print(f"SMALL (floor water, 0.1-0.6 % of the frame, n {len(small)}): found strict {np.mean(small > thr):.0%}, "
              f"99 % {np.mean(small > thr99):.0%}")
    for name, rx in (("USE CASES TINY (4-12 px)", r"^mark-.*-tiny$"), ("USE CASES SMALL (20-50 px)", r"^mark-.*-small$")):
        v = np.concatenate([v for g, v in score.items() if re.search(rx, g)] or [np.zeros(0)])
        if len(v):                              # every use case's marks (test-2560-days, ML.txt 3b), the same thresholds
            print(f"{name} (n {len(v)}): found strict {np.mean(v > thr):.0%}, 99 % {np.mean(v > thr99):.0%}")
    for g in sorted(x for x in score if x.startswith("unrel-")):   # the board's real unusable pictures (ML.txt 3b D7)
        print(f"{g} (n {len(unrel[g])}): flagged unreliable (mean over the tiles > 0.5) {np.mean(unrel[g] > 0.5):.0%}, "
              f"median {np.nanmedian(unrel[g]):.2f}; a change found anyway (above strict) {np.mean(score[g] > thr):.0%}")
    hot = sorted(((v.max(), g) for g, v in score.items() if g.startswith("light")), reverse=True)[:3]
    print("light-only groups scoring highest (they set the threshold):", ", ".join(f"{g} {x:.3f}" for x, g in hot))

