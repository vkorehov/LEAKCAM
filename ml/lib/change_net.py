"""The change net's data (library, ml/lib): what it answers, the pair encoding, the made light and degradations. The
net is DINOv2-small with its last 4 blocks trained (step4-change-long-train/model_train_long_dinov2.py; the one
architecture since 2026-11-18, DESIGN.md 5.3.30); the server's change service (server/change/change.py) uses
encode_pair() from here.

Per camera, on an earlier picture (ref) and the picture now (cur), one 320x240 tile:
  change      a 15x20 map, per 16x16 cell: the surface changed there (not only the light). The board takes its max.
  unreliable  one value: the picture now is not good enough to tell (out of focus, fogged, smudged, covered, a
              failed camera): the board reports `unfocused` and the server trusts neither `changed` nor `same`.

The pair encoding (DIFFS_PAIR, decided: pgl-rgb): the picture now and two difference channels (encode_pair); the
DINOv2 net reads the two RGB pictures and these channels pooled to its patch grid.

load(): the ML project's floor pairs (LEAKCAM_ML, its step5 model_dataset.build_pairs), read by
step4-change-long-train/model_channel_stats.py.
"""
import os
import sys
import time

# the floor pairs (wet / dry / camera failures, the held-out real water) are the ML project's, read in place: its
# step5 holds the pairing rules (model_dataset.build_pairs), one copy. Its checkout: LEAKCAM_ML (default ~/leakcam)
LEAKCAM_ML = os.environ.get("LEAKCAM_ML", os.path.expanduser("~/leakcam"))
REAL_WET = os.path.join(LEAKCAM_ML, "step3-leak-label", "input-real", "images")


def ml_pairs():
    """the ML project's pairs: its step5 model_dataset.build_pairs(). That module imports the ML project's OWN `lib`
    package, which has the same name as this one (both projects keep their importables in lib/, the ml-naming rule):
    it is imported with its own `lib` in sys.modules, and ours is put back afterwards."""
    ours = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "lib" or k.startswith("lib.")}
    sys.path.insert(0, os.path.join(LEAKCAM_ML, "step5-leak-train"))
    try:
        import model_dataset
        return model_dataset.build_pairs()
    finally:
        sys.path.pop(0)
        for k in [k for k in sys.modules if k == "lib" or k.startswith("lib.")]:
            del sys.modules[k]
        sys.modules.update(ours)

import numpy as np

BH, BW = 240, 320               # the board's net input now (NN.txt: uint8 1x240x320x1); every size below in its pixels
S = 1                           # the frame S times finer (2: 480x640, four tiles of the first size at once;
H, W = BH, BW                   # the weights are shared over the frame, so it is the same net on tiles). The made
                                # lights, failures and small areas keep their size in the scene (their pixels x S)
CELL = 16                       # stride 16: a 15x20 map
GH, GW = H // CELL, W // CELL
CELL_FRAC = 0.03                # a cell is changed when its mask covers more than this
P_DEGRADED = 0.30               # per batch: share of pairs made unreliable
P_LIGHT_SELF = 0.30             # ... made light-only from the reference itself (0.15 until 2026-11-14)
P_SMALL = 0.9                   # ... of the wet pairs cut down to a small wet area (small_wet). Was 0.45; user,
                                # 2026-11-14: "we dont care about whole wet area at all, it is unrealistic case, we
                                # have wide camera": a leak is a small part of what a 222 degree lens sees
SMALL_R = (5, 40)               # the disc's radius in the 320x240 frame's pixels: 0.1 % .. 6.5 % of the frame (was 10-60)
SMALL_WEIGHT = 1.0              # a small wet area's cells count this much. 5 (fourth training, 2026-11-14) made
                                # the net see water in shadows: light-only pairs' hottest cell 0.76 for 0.35, the
                                # threshold 0.997 for 0.989, fewer small areas found. Kept at 1
LIGHT_WEIGHT = 3.0              # a light-only pair's cells count this much: one wrong cell there is a false alarm
POS_WEIGHT = 1.0                # a changed cell's loss weight (most pairs are wet already)
DEGRADATIONS = ("defocus", "fog", "smudge", "covered")


# ---------------------------------------------------------------- data

# the difference encodings: (reference channel, current channel, what the difference is taken of, its form);
# "y" the grey picture, "c" the grey picture after CLAHE. One backbone pass on those three channels.
DIFFS = {
    "diff": ("y", "y", "y", "signed"),              # the first: won the encodings' table (README)
    "diff-clahe": ("c", "c", "c", "signed"),        # CLAHE in all three
    "diff-clahe-rc": ("c", "c", "y", "signed"),     # CLAHE in the two pictures, the difference of the plain ones
    "diff-clahe-d": ("y", "y", "c", "signed"),      # plain pictures, the difference of the CLAHE ones
    "diff-abs": ("y", "y", "y", "abs"),             # the difference's size only: darker or lighter is the same
    "diff-x2": ("y", "y", "y", "x2"),               # the difference four times as strong (clipped): faint marks
    "diff-cur-2d": ("", "y", "y+c", "signed"),      # no reference picture: current, plain difference, CLAHE difference
}
# the same idea in colour (user, 2026-11-14: "also try with colors"): more than three channels, so the backbone's
# first convolution is made anew for them (its ImageNet filters repeated over the channel groups) and trained
DIFFS_COLOUR = {
    "diff-rgb": 9,                                  # reference RGB, current RGB, their difference RGB
    "diff-rgb6": 6,                                 # current RGB, difference RGB (no reference picture)
    "diff-lab5": 5,                                 # reference L, current L, the differences of L, a and b
}
# differences that leave the light out by how they are made (user, 2026-11-14: "ignore shadows and lighting
# differences better somehow"). Light multiplies the picture, so they work on the RATIO of the two pictures, or on
# what a multiplication cannot change. Made before the net from both pictures (encode_pair: plain arithmetic on a
# 320x240 frame, the board's CPU in a few ms, no net layer), three channels: the current grey picture and two of
#   plain    current - reference
#   ratio    log(current / reference): a light change is a smooth field, whatever the surface's own brightness
#   hp       ratio minus its own blur (sigma 12 px): the smooth field gone, soft shadows with it; edges stay
#   lnorm    the difference of the locally normalised pictures (minus local mean, by local deviation, sigma 8 px):
#            blind to a local gain and offset
#   ncc      1 - the local correlation of the two pictures (9x9): 0 where only the light changed, whatever its
#            strength; up where the texture itself is another
#   grad     the turn of the gradient's direction, weighed by its strength: a multiplication keeps directions
#   chroma   the change of colour at equal brightness (r, g shares): a shadow darkens, a water mark tints
DIFFS_PAIR = {
    "pair-ratio": ("ratio", "plain"),
    "pair-hp": ("hp", "ratio"),
    "pair-lnorm": ("lnorm", "plain"),
    "pair-ncc": ("ncc", "plain"),
    "pair-ncc-hp": ("ncc", "hp"),
    "pair-grad": ("grad", "plain"),
    "pair-chroma": ("chroma", "plain"),
    # the three channels that told wet cells from light cells best alone (model_channel_stats.py, ML.txt 4.5:
    # area under the curve 0.91-0.95, 0.84-0.92, 0.83-0.92; the plain difference 0.54-0.58), two at a time
    "pair-grad-lnorm": ("grad", "lnorm"),
    "pair-grad-ncc": ("grad", "ncc"),
    "pair-lnorm-ncc": ("lnorm", "ncc"),
}
# Finer tuning of the chosen pair-grad-lnorm (user, 2026-11-15: "color no color, clahe no clahe, finer tuning of
# selected encoding"): one thing changed at a time. Keys (all optional):
#   pic     the picture channel(s): "grey" (default), "clahe" (the grey picture after CLAHE), "rgb" (the colours:
#           3 channels), "none"
#   pre     "clahe": both pictures through CLAHE before every channel is made
#   colour  True: each difference channel made on R, G and B apart, the strongest of the three kept per pixel
#           (colour seen, no channel added)
#   kinds   the difference channels (default grad, lnorm); "lnorm:4" = lnorm with a 4 px window (default 8),
#           "grad:2" = the gradient taken after a 2 px blur (default 1)
PAIR_TUNE = {
    "pgl-clahe0": {"pic": "clahe"},
    "pgl-clahe": {"pre": "clahe"},
    "pgl-rgbmax": {"colour": True},
    "pgl-rgb": {"pic": "rgb"},
    "pgl-chroma": {"kinds": ("grad", "lnorm", "chroma")},
    "pgl-nopic": {"pic": "none", "kinds": ("grad", "lnorm", "ncc")},
    "pgl-ln4": {"kinds": ("grad", "lnorm:4")},
    "pgl-ln16": {"kinds": ("grad", "lnorm:16")},
    "pgl-ln2s": {"kinds": ("grad", "lnorm:4", "lnorm:16")},
    "pgl-g05": {"kinds": ("grad:0.5", "lnorm")},
    "pgl-g2": {"kinds": ("grad:2", "lnorm")},
    "pgl-rgb-g2": {"pic": "rgb", "kinds": ("grad:2", "lnorm")},      # the two best of the first round together
}
for _k, _v in PAIR_TUNE.items():
    DIFFS_PAIR[_k] = _v.get("kinds", ("grad", "lnorm"))
ENCODINGS = ("luma", "clahe", "rgb", "rgb-clahe") + tuple(DIFFS) + tuple(DIFFS_COLOUR) + tuple(DIFFS_PAIR)


def pair_channels():
    """the number of channels encode_pair makes for ENC"""
    return {"rgb": 3, "none": 0}.get(PAIR_TUNE.get(ENC, {}).get("pic"), 1) + len(DIFFS_PAIR[ENC])


def pair_channel(kind, a, b, ref, cur):
    """one difference channel of two float32 grey pictures (ref, cur: their RGB frames, for chroma) -> (the
    channel before + 128, its "no change" level there)"""
    import cv2
    eps = 4.0
    kind, _, par = kind.partition(":")
    if kind == "plain":
        return (b - a) * 0.5, 0
    if kind in ("ratio", "hp"):
        v = np.log((b + eps) / (a + eps))
        if kind == "hp":
            v = v - cv2.GaussianBlur(v, (0, 0), 12 * S)
        return v * (64 if kind == "ratio" else 160), 0
    if kind == "lnorm":
        sig = float(par or 8) * S

        def ln(x):
            m = cv2.GaussianBlur(x, (0, 0), sig)
            sd = np.sqrt(np.maximum(cv2.GaussianBlur(x * x, (0, 0), sig) - m * m, 0))
            return (x - m) / (sd + eps)
        return (ln(b) - ln(a)) * 40, 0
    if kind == "ncc":
        w = (9 * S, 9 * S)
        ma, mb = cv2.blur(a, w), cv2.blur(b, w)
        va = np.maximum(cv2.blur(a * a, w) - ma * ma, 0)
        vb = np.maximum(cv2.blur(b * b, w) - mb * mb, 0)
        cc = (cv2.blur(a * b, w) - ma * mb + eps) / (np.sqrt(va * vb) + eps)   # flat in both: 1
        return (1 - np.clip(cc, -1, 1)) * 127 - 128, -128                     # 0 .. 2 -> the whole range
    if kind == "grad":
        sig = float(par or 1.0) * S
        ga = cv2.GaussianBlur(a, (0, 0), sig), cv2.GaussianBlur(b, (0, 0), sig)
        ax, ay = cv2.Sobel(ga[0], cv2.CV_32F, 1, 0), cv2.Sobel(ga[0], cv2.CV_32F, 0, 1)
        bx, by = cv2.Sobel(ga[1], cv2.CV_32F, 1, 0), cv2.Sobel(ga[1], cv2.CV_32F, 0, 1)
        na, nb = np.hypot(ax, ay), np.hypot(bx, by)
        cos = (ax * bx + ay * by + eps) / (na * nb + eps)
        return (1 - cos) * np.minimum(np.maximum(na, nb), 64) * 2 - 128, -128
    fa, fb = ref.astype(np.float32) + eps, cur.astype(np.float32) + eps     # chroma
    ca, cb = fa[..., :2] / fa.sum(-1, keepdims=True), fb[..., :2] / fb.sum(-1, keepdims=True)
    return np.abs(cb - ca).sum(-1) * 1500 - 128, -128


def encode_pair(ref, cur):
    """N x H x W x 3 RGB reference and current frames -> N x H x W x C uint8 (C = pair_channels(), 3 but for some
    of PAIR_TUNE): the current picture and the difference channels of DIFFS_PAIR[ENC] (signed ones around 128)"""
    import cv2
    tune = PAIR_TUNE.get(ENC, {})
    pic = tune.get("pic", "grey")
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)) if "clahe" in (pic, tune.get("pre")) else None
    out = np.empty(cur.shape[:3] + (pair_channels(),), np.uint8)
    for i in range(len(cur)):
        r, c = ref[i], cur[i]
        if tune.get("pre") == "clahe":          # the lightness of both through CLAHE, the colours kept
            def eq(x):
                lab = cv2.cvtColor(x, cv2.COLOR_RGB2LAB)
                lab[..., 0] = clahe.apply(lab[..., 0])
                return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
            r, c = eq(r), eq(c)
        a = cv2.cvtColor(r, cv2.COLOR_RGB2GRAY).astype(np.float32)
        b = cv2.cvtColor(c, cv2.COLOR_RGB2GRAY).astype(np.float32)
        n = 0
        if pic == "rgb":
            out[i, ..., :3], n = c, 3
        elif pic != "none":
            out[i, ..., 0], n = (clahe.apply(b.astype(np.uint8)) if pic == "clahe" else b), 1
        for k, kind in enumerate(DIFFS_PAIR[ENC]):
            if tune.get("colour") and kind != "chroma":
                vs = [pair_channel(kind, r[..., q].astype(np.float32), c[..., q].astype(np.float32), r, c)
                      for q in range(3)]
                zero = vs[0][1]
                st = np.stack([v for v, _ in vs])
                v = np.take_along_axis(st, np.abs(st - zero).argmax(0)[None], 0)[0]
            else:
                v = pair_channel(kind, a, b, r, c)[0]
            out[i, ..., n + k] = np.clip(v + 128, 0, 255)
    return out

ENC = "luma"                    # the input's encoding (--encoding), compared as variants (README: the table)


def gray(path):
    """a frame as kept in memory: RGB uint8 at the net's size (the name is from the grey-only first versions)"""
    import cv2
    im = cv2.imread(path, cv2.IMREAD_COLOR)
    if im is None:
        raise SystemExit(f"unreadable: {path}")
    return cv2.cvtColor(cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)


def encode(frames):
    """N x H x W x 3 RGB frames -> the net's input, uint8 N x H x W x 3, by ENC. What the board would do before the
    KPU for each (all cheap on a 320x240 frame):
      luma       the grey picture three times (the first nets)
      clahe      the grey picture after CLAHE (local contrast equalised: less of the light's level and gradients)
      rgb        the colours (the white balance is fixed on the board since 2026-11-14: colours are comparable)
      rgb-clahe  the colours with CLAHE on the lightness (LAB)
      diff...    (DIFFS) channel 0 the grey picture, channel 1 the same after CLAHE; the net itself picks reference,
                 current and their difference from them and runs once"""
    import cv2
    if ENC in ("rgb", "diff-rgb", "diff-rgb6"):
        return frames
    if ENC == "diff-lab5":
        return np.stack([cv2.cvtColor(f, cv2.COLOR_RGB2LAB) for f in frames])
    out = np.empty_like(frames)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)) if "clahe" in ENC else None
    if ENC in DIFFS:
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        for i, f in enumerate(frames):
            y = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
            out[i, ..., 0], out[i, ..., 1], out[i, ..., 2] = y, clahe.apply(y), 0
        return out
    for i, f in enumerate(frames):
        if ENC == "rgb-clahe":
            lab = cv2.cvtColor(f, cv2.COLOR_RGB2LAB)
            lab[..., 0] = clahe.apply(lab[..., 0])
            out[i] = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
            continue
        y = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
        if ENC == "clahe":
            y = clahe.apply(y)
        out[i] = y[..., None]
    return out


class Net:
    """the model fed through encode(): predict() and train_on_batch() take the RGB frames"""

    def __init__(self, model):
        self.model = model

    def inputs(self, pair):
        if ENC in DIFFS_PAIR:                   # all in the "current" input; the reference input is not read
            x = encode_pair(np.asarray(pair[0]), np.asarray(pair[1]))
            return [x, x]
        return [encode(pair[0]), encode(pair[1])]

    def predict(self, pair, **kw):
        return self.model.predict(self.inputs(pair), **kw)

    def train_on_batch(self, pair, y):
        return self.model.train_on_batch(self.inputs(pair), y)


class Frames(list):
    """the pairs' frames as references to the frames read once (stacked, they were copies: 5 GB at --scale 2);
    indexed by a number or by an array of numbers as the stacked array was"""

    def __getitem__(self, i):
        if isinstance(i, (int, np.integer)):
            return list.__getitem__(self, int(i))
        return np.stack([list.__getitem__(self, int(k)) for k in i])


def cells(mask_path):
    """the mask's per-cell coverage -> 0/1 cells; no mask: none changed"""
    import cv2
    if not mask_path or not os.path.exists(mask_path):
        return np.zeros((GH, GW), np.float32)
    m = cv2.imread(mask_path, cv2.IMREAD_GRAYSCALE)
    m = (cv2.resize(m, (W, H), interpolation=cv2.INTER_AREA) > 96).astype(np.float32)
    cov = m.reshape(GH, CELL, GW, CELL).mean(axis=(1, 3))
    return (cov > CELL_FRAC).astype(np.float32)


def load():
    pairs = ml_pairs()
    t0 = time.time()
    cache = {}

    def img(p):
        if p not in cache:
            cache[p] = gray(p)
        return cache[p]

    ref, cur, cel, inop, val, names, known = [], [], [], [], [], [], []
    for b, c, m, sev, w, is_val, cohort, ino in pairs:
        if "-wipe-" in os.path.basename(c) and b != c:
            continue                # a wipe is a real change (NN.txt 2.1) with no mask to say where: out for now
        ref.append(img(b))
        cur.append(img(c))
        cel.append(cells(m) if sev > 0 else np.zeros((GH, GW), np.float32))
        # a generated dry re-render differs from its base in many pixels (the first net's dry pairs reached 0.985):
        # no truth for the map. Real frames and a frame against itself (b == c) are known unchanged
        known.append(sev > 0 or b == c or os.path.basename(c).startswith("real-"))
        inop.append(float(ino))
        val.append(bool(is_val))
        names.append(os.path.basename(c))
    d = dict(ref=Frames(ref), cur=Frames(cur), cells=np.stack(cel), inop=np.array(inop, np.float32),
             val=np.array(val), names=names, known=np.array(known))
    n = len(names)
    print(f"pairs {n} ({d['val'].sum()} validation), wet {int((d['cells'].max(axis=(1, 2)) > 0).sum())}, "
          f"camera failures {int(d['inop'].sum())}, {len(cache)} frames read in {time.time() - t0:.0f} s")
    return d


def light(im, rng, s=1.0):
    """only the light changed: the texture under it stays. Gain and gamma (the room, the exposure), a smooth gradient
    (a window, a lamp to one side), soft shadows (a person, furniture) and hard-edged ones (direct sun, a lamp close
    by), a lamp's bright spot, sensor noise. All multiply the picture: what a puddle does not do (2026-11-14, user:
    "ignore lighting differences but not texture differences on surfaces, like wet surface")

    s: the change's strength (lib/daylight.scene: 0 = the same light, 1 = as before 2026-11-19); every factor is drawn
    as before (the same random sequence) and then taken to that share, so s = 1 gives the very same pictures"""
    import cv2
    x = im.astype(np.float32) / 255.0
    f = np.ones((BH, BW), np.float32)
    if x.ndim == 3 and rng.random() < 0.6:      # the light's colour: daylight to a warm lamp (red up, blue down)
        u = rng.uniform(0.82, 1.22) ** s
        x = x * np.array([u, 1.0, 1.0 / u], np.float32)
    if rng.random() < 0.5:                      # gradient: a plane across the frame
        ang, k = rng.uniform(0, 2 * np.pi), rng.uniform(0.15, 0.6) * s
        yy, xx = np.mgrid[0:BH, 0:BW].astype(np.float32)
        g = ((xx / BW - 0.5) * np.cos(ang) + (yy / BH - 0.5) * np.sin(ang)) * 2
        f *= 1 + k * g
    for _ in range(rng.choice((0, 0, 1, 1, 2, 3))):      # shadows: ellipses and polygons, soft or hard
        m = np.zeros((BH, BW), np.float32)
        if rng.random() < 0.5:
            cv2.ellipse(m, (rng.randint(-40, BW + 40), rng.randint(-40, BH + 40)),
                        (rng.randint(15, 220), rng.randint(10, 160)), rng.uniform(0, 180), 0, 360, 1, -1)
        else:
            n = rng.randint(3, 6)
            cx, cy, rad = rng.randint(0, BW), rng.randint(0, BH), rng.randint(20, 220)
            pts = np.array([[cx + rad * rng.uniform(0.3, 1) * np.cos(t), cy + rad * rng.uniform(0.3, 1) * np.sin(t)]
                            for t in sorted(rng.uniform(0, 2 * np.pi) for _ in range(n))], np.int32)
            cv2.fillPoly(m, [pts], 1)
        m = cv2.GaussianBlur(m, (0, 0), rng.choice((0.7, 1.5, 4, 10, 25)))     # hard edge ... penumbra
        f *= 1 - m * rng.uniform(0.2, 0.7) * s
    if rng.random() < 0.25:                     # a lamp's spot
        m = np.zeros((BH, BW), np.float32)
        cv2.circle(m, (rng.randint(0, BW), rng.randint(0, BH)), rng.randint(30, 150), 1, -1)
        f *= 1 + cv2.GaussianBlur(m, (0, 0), rng.uniform(15, 50)) * rng.uniform(0.2, 0.8) * s
    if f.shape != (H, W):
        f = cv2.resize(f, (W, H), interpolation=cv2.INTER_LINEAR)
    x = np.clip(x * (f[..., None] if x.ndim == 3 else f) * rng.uniform(0.6, 1.5) ** s, 0, 1) ** (rng.uniform(0.7, 1.4) ** s)
    x = x * 255.0 + np.random.default_rng(rng.getrandbits(32)).normal(0, rng.uniform(0, 4), x.shape)
    return np.clip(x, 0, 255).astype(np.uint8)


def degrade(im, rng, kind=None):
    """the picture not good enough to tell: -> (image, kind)"""
    import cv2
    kind = kind or rng.choice(DEGRADATIONS)
    x = im.copy()
    if kind == "defocus":                       # a disc blur: the lens turned off its focus
        r = rng.randint(3, 10) * S
        k = np.zeros((2 * r + 1, 2 * r + 1), np.float32)
        cv2.circle(k, (r, r), r, 1, -1)
        x = cv2.filter2D(x, -1, k / k.sum())
    elif kind == "fog":                         # condensation: veiled and soft
        a = rng.uniform(0.4, 0.8)
        x = (x * (1 - a) + rng.uniform(170, 240) * a).astype(np.uint8)
        x = cv2.GaussianBlur(x, (0, 0), rng.uniform(2, 5) * S)
    elif kind == "smudge":                      # a fingerprint: blurred patches over much of the frame
        b = cv2.GaussianBlur(x, (0, 0), rng.uniform(4, 9) * S)
        m = np.zeros((BH, BW), np.float32)
        for _ in range(rng.randint(2, 5)):
            cv2.ellipse(m, (rng.randint(0, BW), rng.randint(0, BH)), (rng.randint(60, 160), rng.randint(40, 120)),
                        rng.uniform(0, 180), 0, 360, 1, -1)
        m = cv2.GaussianBlur(m, (0, 0), 15)
        if m.mean() < 0.35:                     # too little smudged to say unreliable: cover the centre too
            cv2.ellipse(m, (BW // 2, BH // 2), (130, 100), 0, 0, 360, 1, -1)
            m = cv2.GaussianBlur(m, (0, 0), 15)
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR) if S != 1 else m
        m = m[..., None] if x.ndim == 3 else m
        x = (x * (1 - m) + b * m).astype(np.uint8)
    else:                                       # covered: a hand or a cloth, dark and featureless
        level = rng.uniform(5, 60)
        m = np.zeros((BH, BW), np.float32)
        cx, cy = rng.randint(0, BW), rng.randint(0, BH)
        cv2.ellipse(m, (cx, cy), (rng.randint(250, 400), rng.randint(200, 320)), rng.uniform(0, 180), 0, 360, 1, -1)
        m = cv2.GaussianBlur(m, (0, 0), 25)
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR) if S != 1 else m
        m = m[..., None] if x.ndim == 3 else m
        x = (x * (1 - m) + level * m + np.random.default_rng(rng.getrandbits(32)).normal(0, 3, x.shape) * m)
        x = np.clip(x, 0, 255).astype(np.uint8)
    return x, kind


def small_wet(ref, cur, cel, rng, radius=None):
    """a small leak made from a big one: only a disc of the wet frame, inside its wet cells, put into the dry base
    (real water's texture, a soft 2 px edge) -> (cur, cells). Most masks here are large puddles, and a net taught on
    them alone answers by how much of the frame changed (2026-11-14: the map's mean found every held-out puddle, the
    hottest cell did not)"""
    import cv2
    ys, xs = np.nonzero(cel)
    if not len(ys):
        return cur, cel
    k = rng.randrange(len(ys))
    cx, cy = int(xs[k] * CELL + rng.randint(0, CELL - 1)), int(ys[k] * CELL + rng.randint(0, CELL - 1))
    r = (radius or rng.randint(*SMALL_R)) * S
    m = np.zeros((H, W), np.float32)
    cv2.circle(m, (cx, cy), r, 1, -1)
    big = cv2.resize(cel, (W, H), interpolation=cv2.INTER_NEAREST)
    m = cv2.GaussianBlur(m * big, (0, 0), 2 * S)
    mm = m[..., None] if ref.ndim == 3 else m
    out = (ref * (1 - mm) + cur * mm).astype(np.uint8)
    cov = (m > 0.5).astype(np.float32).reshape(GH, CELL, GW, CELL).mean(axis=(1, 3))
    return out, (cov > CELL_FRAC).astype(np.float32)


SCALE = (0.6, 1.7)      # the camera's throw: nearer / farther than the picture was taken (log-uniform)
TILT = 0.15             # perspective: each tile corner moved up to this share of the tile (a tilted camera)


def geom(ref, cur, cel, wt, rng):
    """the same random turn, mirror, scale and perspective for both frames and the labels of one pair, made anew at
    every draw (nothing is stored or multiplied: user, 2026-11-14). Where a leak comes from, which way a trail runs,
    how big it is in the frame and from which side the camera looks must not matter: only that the surface changed
    there. Any angle, both mirrors, scale SCALE (log-uniform; was 0.8-1.25 until the user's 2026-12-01 "we need to
    have some variation of perspective and camera throw"), a keystone of up to TILT per corner; outside the frame
    the picture is mirrored (the same in both frames, so no difference is made). The labels warp as pixel masks and
    are pooled into cells again."""
    import cv2
    s = float(np.exp(rng.uniform(*np.log(SCALE))))
    m = np.vstack([cv2.getRotationMatrix2D((W / 2, H / 2), rng.uniform(-180, 180), s), [0, 0, 1]])
    if rng.random() < 0.5:                      # mirror: x -> W - 1 - x before the turn
        m = m @ np.array([[-1, 0, W - 1], [0, 1, 0], [0, 0, 1]], np.float64)
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    dst = src + np.float32([[rng.uniform(-TILT, TILT) * W, rng.uniform(-TILT, TILT) * H] for _ in range(4)])
    m = cv2.getPerspectiveTransform(src, dst).astype(np.float64) @ m

    def turn(x, inter):
        return cv2.warpPerspective(x, m, (W, H), flags=inter, borderMode=cv2.BORDER_REFLECT_101)

    def cells_of(c, hard):
        big = turn(cv2.resize(c, (W, H), interpolation=cv2.INTER_NEAREST), cv2.INTER_LINEAR)
        cov = big.reshape(GH, CELL, GW, CELL).mean(axis=(1, 3))
        return (cov > 0.5).astype(np.float32) if hard else cov.astype(np.float32)
    return (turn(ref, cv2.INTER_LINEAR), turn(cur, cv2.INTER_LINEAR), cells_of(cel, True), cells_of(wt, False))
