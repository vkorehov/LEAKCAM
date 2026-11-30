"""Per-block light on an evenly lit scene: the photographer net's probe frames with their labels known by construction
(DESIGN.md 5.3.21 "The photographer net"; ML.txt 3c's grid: profile x facing x block).

A probe frame is what the board sees before a shot: LEDs off, one fixed exposure, its last white balance (here none:
the light's own colour shows). Per block of the 3x3 grid a light is drawn: its kind (the white-balance profile:
dark, dim, daylight, warm lamp, cold lamp), its level and whether a source faces the camera. The light is smooth
across the frame (block centres interpolated), a cold lamp flickers (rolling-shutter bands), a facing source is a
clipped disc with a halo (full) or a halo coming in from the frame's edge (partial).

Labels per block: wb (WB_KINDS), exposure (EXPOSURES, from the level and the facing), facing (FACINGS); per frame:
led (LED_POWERS, how much the LEDs must add: from the room's darkest blocks). The level bands and the LED rule are
PROVISIONAL (2026-11-20): the bench sweeps (tests/test158) replace them with measured winners.
"""
import numpy as np

WB_KINDS = ("dark", "dim", "daylight", "warm", "cold")        # lightmap.c's letters d m s w c
EXPOSURES = ("lamp", "bright", "normal", "dim", "dark")
FACINGS = ("none", "partial", "full")
WB_LETTERS = "dmswc"                                           # the shot line's kinds= letters
LED_POWERS = (0, 10, 25, 50, 100)
GRID = 3

# light level (scene brightness multiplier at the probe's exposure; 1.0 = the scene as made) per kind
LEVEL = {"dark": (0.005, 0.04), "dim": (0.05, 0.25), "daylight": (0.3, 1.8), "warm": (0.2, 1.2), "cold": (0.2, 1.2)}
# the light's colour as the sensor sees it with no white balance: R, G, B gains (G = 1), a random spread on top
COLOUR = {"dark": (1.0, 1.0, 1.0), "dim": (1.0, 1.0, 1.0), "daylight": (0.85, 1.0, 1.15),
          "warm": (1.6, 1.0, 0.55), "cold": (0.95, 1.0, 1.2)}


def exposure_of(level, facing):
    if facing == 2:
        return 0                                    # lamp: left out of metering, white balance and the change judge
    return 1 if level > 1.2 else 2 if level > 0.3 else 3 if level > 0.05 else 4


def led_of(levels, facings):
    """the LED power the room needs: from the darkest blocks without a source in view"""
    room = sorted(l for l, f in zip(levels, facings) if f < 2) or [0.0]
    low = room[len(room) // 3]                      # the lower third: the LEDs fill the dark part of the view
    return 0 if low >= 0.3 else 1 if low >= 0.15 else 2 if low >= 0.08 else 3 if low >= 0.04 else 4


def draw(rng):
    """one light: (kinds, levels, facings) per block, row by row. Like rooms: one or two kinds over the frame, not
    nine independent ones; dark and dim follow the level"""
    main = rng.choice(["daylight", "warm", "cold", "dim", "dark"], p=[0.3, 0.2, 0.15, 0.2, 0.15])
    other = rng.choice(["daylight", "warm", "cold"])
    split = rng.random() < 0.45                     # a second light over part of the frame (a window, a lamp)
    region = set(rng.choice(GRID * GRID, size=rng.integers(1, 5), replace=False)) if split else set()
    kinds, levels, facings = [], [], []
    base = rng.uniform(*LEVEL[main])
    for b in range(GRID * GRID):
        k = other if b in region else main
        lv = rng.uniform(*LEVEL[k]) if b in region else base * rng.uniform(0.6, 1.5)
        lv = float(np.clip(lv, 0.003, 2.5))
        if k in ("daylight", "warm", "cold", "dim", "dark"):   # the kind follows the level for the dark end
            k = "dark" if lv < 0.04 else "dim" if lv < 0.25 and k in ("dim", "dark") else k
        kinds.append(k)
        levels.append(lv)
        facings.append(0)
    lit = [b for b in range(GRID * GRID) if kinds[b] in ("daylight", "warm", "cold")]
    if lit and rng.random() < 0.4:                  # a source in view: a lamp or a window, full or partial
        b = int(rng.choice(lit))
        facings[b] = 2 if rng.random() < 0.5 else 1
    return kinds, levels, facings


def _smooth(vals, h, w):
    """3x3 block values -> an h x w map, bilinear between block centres (light has no seams)"""
    g = np.asarray(vals, np.float32).reshape(GRID, GRID, -1)
    ys = (np.arange(h) + 0.5) / h * GRID - 0.5
    xs = (np.arange(w) + 0.5) / w * GRID - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, GRID - 2)
    x0 = np.clip(np.floor(xs).astype(int), 0, GRID - 2)
    fy = np.clip(ys - y0, 0, 1)[:, None, None]
    fx = np.clip(xs - x0, 0, 1)[None, :, None]
    a = g[y0][:, x0]
    b = g[y0][:, x0 + 1]
    c = g[y0 + 1][:, x0]
    d = g[y0 + 1][:, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def render(scene, light, rng):
    """scene: h x w x 3 uint8 (evenly lit) -> the probe frame (uint8) under light = draw(rng)"""
    kinds, levels, facings = light
    h, w, _ = scene.shape
    lin = (scene.astype(np.float32) / 255.0) ** 2.2
    gains = []
    for k in kinds:
        c = np.array(COLOUR[k], np.float32) * rng.uniform(0.92, 1.08, 3).astype(np.float32)
        gains.append(c / c[1])
    m = _smooth([[lv * g[0], lv * g[1], lv * g[2]] for lv, g in zip(levels, gains)], h, w)
    img = lin * m
    rows = np.arange(h, dtype=np.float32)[:, None]
    for b, k in enumerate(kinds):                   # a cold lamp's flicker: rolling-shutter bands in its block
        if k == "cold":
            by, bx = divmod(b, GRID)
            ys, xs = slice(by * h // GRID, (by + 1) * h // GRID), slice(bx * w // GRID, (bx + 1) * w // GRID)
            band = 1 + rng.uniform(0.05, 0.2) * np.sin(rows[ys] / rng.uniform(3, 8) + rng.uniform(0, 6))
            img[ys, xs] *= band[..., None]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for b, f in enumerate(facings):                 # a source into the camera: clipped core + halo, or halo only
        if not f:
            continue
        by, bx = divmod(b, GRID)
        cy = (by + rng.uniform(0.25, 0.75)) * h / GRID
        cx = (bx + rng.uniform(0.25, 0.75)) * w / GRID
        if f == 1:                                  # partial: the source just outside the frame's nearest edge
            cy = -0.15 * h if by == 0 else 1.15 * h if by == GRID - 1 else cy
            cx = -0.15 * w if bx == 0 else 1.15 * w if bx == GRID - 1 else cx
        r = rng.uniform(0.02, 0.06) * w
        d2 = ((yy - cy) ** 2 + (xx - cx) ** 2) / r ** 2
        col = gains[b][None, None, :]
        img += (rng.uniform(3, 8) * np.exp(-d2 / rng.uniform(8, 30)))[..., None] * col
        if f == 2:
            img += (20.0 * (d2 < 1))[..., None]
    # the sensor: shot noise and read noise at the probe's gain, clipping, the ISP's gamma
    gain = rng.uniform(1, 8)
    img = img + rng.normal(0, 1, img.shape).astype(np.float32) * np.sqrt(np.maximum(img, 0) * 0.002 * gain + 1e-5 * gain ** 2)
    img = np.clip(img, 0, 1) ** (1 / 2.2)
    return (img * 255 + 0.5).astype(np.uint8)


def labels(light):
    kinds, levels, facings = light
    return ([WB_KINDS.index(k) for k in kinds], [exposure_of(lv, f) for lv, f in zip(levels, facings)],
            list(facings), led_of(levels, facings))
