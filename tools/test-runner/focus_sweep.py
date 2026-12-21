"""The focus sweep's numbers (DESIGN.md 5.3.31; the K230's test token afstep=, job.c): from the console's
`job: af cam<N> code <c> score <s>: <tile> <tile> ...` lines to each tile's best lens code and the few lens positions
that leave every tile sharp, and the merge of pictures taken at those positions (the sharpest tile of each).

parse(console)            {cam: {code: [tile score or None (outside the lens circle)]}}
picks(console)            the board's own picks, {cam: (code, tiles sharp, tiles with detail)}
pick(curves)              the board's rule (af.c) on the logged curves: the same triple, for tests/test162
best(curves)              per tile (code, peak, gain): the best code (a parabola through the top three steps), its
                          score, and peak / lowest: a tile whose gain is under FLAT has nothing to focus on (plain wall)
positions(curves, keep)   the fewest sweep codes such that every tile with detail has >= keep of its best score at
                          one of them (greedy cover), with the tiles each one serves
stack(curves, most)       the positions to shoot and merge: the lens at rest (the room's surfaces) first, then the
                          codes that add the most tiles with detail, at most `most` in all
judged(paths)             the merge measured against its own shots, block by block (tests/test163)
merge(paths, tile)        pictures of one view at several lens codes -> one RGB array, each tile from the picture
                          where it is sharpest (gradient energy), the choice smoothed so no tile edge shows
"""
import re

import numpy as np

EPS = 1e-3          # a tie counts as reached, as on the board (af.c at_least): the scores are tenths
FLAT = 1.5          # peak / lowest score of a tile over the sweep below this: no detail there to focus on
LINE = re.compile(r"job: af cam(\d) code (\d+) score ([\d.]+): ([-\d. ]+)")
PICK = re.compile(r"job: af cam(\d) focus (\d+): (?:(\d+) of (\d+) tiles|no tile)")


def parse(console):
    out = {}
    for m in LINE.finditer(console.replace("\x00", "")):
        out.setdefault(int(m.group(1)), {})[int(m.group(2))] = [None if v == "-" else float(v)
                                                                for v in m.group(4).split()]
    return out


def picks(console):
    """the board's own picks: {cam: (code, tiles sharp, tiles with detail)}, (0, None, None) when it found no tile with detail"""
    return {int(m.group(1)): (int(m.group(2)), int(m.group(3)) if m.group(3) else None,
                              int(m.group(4)) if m.group(4) else None)
            for m in PICK.finditer(console.replace("\x00", ""))}


def pick(curves, keep=0.9, floor=1.0):
    """the board's rule (firmware/k230_app/main/af.c af_pick) on one camera's logged curves -> (code, tiles sharp, tiles
    with detail), None when no tile has detail. Positions in the order the board scored them (the first of equals
    wins there): the coarse sweep rising, then the fine pass rising"""
    step = min(b - a for a, b in zip(sorted(curves), sorted(curves)[1:]))
    coarse = max(b - a for a, b in zip(sorted(curves), sorted(curves)[1:]))
    codes = sorted(c for c in curves if c % coarse == 0) + sorted(c for c in curves if c % coarse) if step != coarse \
        else sorted(curves)
    n = len(next(iter(curves.values())))
    served, total, detail = {c: 0 for c in codes}, {c: 0.0 for c in codes}, 0
    for t in range(n):
        v = {c: curves[c][t] for c in codes if t < len(curves[c]) and curves[c][t] is not None}
        if not v:
            continue
        top, low = max(v.values()), min(v.values())
        if top < floor or top + EPS < FLAT * low:
            continue
        detail += 1
        for c, x in v.items():
            total[c] += x / top
            served[c] += x + EPS >= keep * top
    if not detail:
        return None
    b = codes[0]
    for c in codes[1:]:
        if served[c] > served[b] or (served[c] == served[b] and total[c] > total[b]):
            b = c
    for c in codes:                             # as good as that one: the lowest code (af.c AF_SAME)
        if served[c] == served[b] and total[c] >= 0.98 * total[b] and c < b:
            b = c
    return b, served[b], detail


def best(curves):
    """curves: {code: [tile scores]} of one camera -> [(code, peak, gain) or None per tile]"""
    codes = sorted(curves)
    a = np.array([[np.nan if v is None else v for v in curves[c]] for c in codes], float)    # codes x tiles
    out = []
    for t in range(a.shape[1]):
        s = a[:, t]
        if np.isnan(s).any():
            out.append(None)
            continue
        i = int(s.argmax())
        code = float(codes[i])
        if 0 < i < len(codes) - 1:
            l, m, r = s[i - 1], s[i], s[i + 1]
            d = l - 2 * m + r
            if d < 0:
                code += 0.5 * (l - r) / d * (codes[i + 1] - codes[i])
        out.append((code, float(s[i]), float(s[i] / max(s.min(), 1e-9))))
    return out


def positions(curves, keep=0.9, floor=1.0):
    """-> [(code, [tiles])], the first serving the most tiles; tiles without detail (as the board judges it, af.c:
    best under FLAT x lowest or under `floor`) are served by any"""
    codes = sorted(curves)
    b = best(curves)
    need = {t for t, v in enumerate(b) if v and v[2] >= FLAT - 1e-6 and v[1] >= floor}
    ok = {c: {t for t in need if curves[c][t] + EPS >= keep * max(curves[k][t] for k in codes)} for c in codes}
    out = []
    while need:
        c = max(codes, key=lambda k: len(ok[k] & need))
        got = ok[c] & need
        if not got:
            break
        out.append((c, sorted(got)))
        need -= got
    return out


def stack(curves, most=3, keep=0.9, floor=1.0, least=0.1, weights=None):
    """the lens positions to shoot and merge (DESIGN.md 5.3.31, user 2026-12-20: surfaces first, 2..3 positions).
    The first is always the lowest code of the sweep, the lens at rest: the room's surfaces (floor, walls, ceiling)
    are far and often too plain for any tile to score, so no rule on tile scores may leave them out (bench view
    2026-12-20: the ceiling behind wires was no tile "with detail", the cover went to the wires alone). Then, at
    most `most` in all, the code that adds the most weight of tiles with detail not yet sharp, while it adds at
    least `least` of the whole weight and at least 2 tiles (one tile alone is no group: cam0 2026-12-20, 1 of 9
    detail tiles peaked at 384, and that shot gave the merged picture no block); of codes adding the same, the lowest. Weights: 1 per tile until the
    photographer net gives them (`weights`, one per tile). -> [(code, [tiles])] in the order chosen"""
    codes = sorted(curves)
    b = best(curves)
    need = {t for t, v in enumerate(b) if v and v[2] >= FLAT - 1e-6 and v[1] >= floor}
    top = {t: max(curves[k][t] for k in codes) for t in need}
    ok = {c: {t for t in need if curves[c][t] + EPS >= keep * top[t]} for c in codes}
    w = {t: (weights[t] if weights else 1.0) for t in need}
    whole, out = sum(w.values()), [(codes[0], sorted(ok[codes[0]]))]
    # the codes at which the lens has not left its rest yet (the coil's start current; cam0 2026-12-20: scores flat
    # from 0 to 320): the picture there is the rest picture, grain alone made tiles "sharper" at 144 and a second,
    # identical shot was taken. Such a code: the median of the tiles sharp at rest (3 or more) still within 10 % of
    # its rest score, and every lower code such a code too. A lens that moved shows it there first
    idle, at_rest = {codes[0]}, ok[codes[0]]
    for c in codes[1:]:
        r = sorted(curves[c][t] / max(curves[codes[0]][t], 1e-6) for t in at_rest)
        if len(r) < 3 or not 0.9 <= r[len(r) // 2] <= 1.1:
            break
        idle.add(c)
    for c in idle:
        need -= ok[c]
    live = [c for c in codes if c not in idle]
    while need and live and len(out) < most:
        c = max(live, key=lambda k: (round(sum(w[t] for t in ok[k] & need), 6), -k))
        got = ok[c] & need
        if sum(w[t] for t in got) < least * whole - 1e-9 or len(got) < 2:
            break
        out.append((c, sorted(got)))
        need -= got
    return out


def blocks(path, tile=64):
    """a picture's sharpness per `tile`-pixel block: the mean absolute gradient of its grey (the board's afmerge.c
    measure), rows x columns. To compare two pictures of one view in one frame (the board's merged picture against
    its rest shot)"""
    from PIL import Image
    y = np.asarray(Image.open(path).convert("L"), np.float32)
    g = np.abs(np.diff(y, axis=1))[:-1, :] + np.abs(np.diff(y, axis=0))[:, :-1]
    h, w = g.shape[0] // tile * tile, g.shape[1] // tile * tile
    return g[:h, :w].reshape(h // tile, tile, w // tile, tile).mean((1, 3))


def align(paths):
    """the pictures as RGB float arrays, each warped onto the first one and all cut to the area they share: the
    picture grows with the lens code on these modules (+7 % from rest to code 512, tests/test162 HISTORY 2026-12-20),
    and merged unaligned every edge came out double. The first path is the reference: give the lowest code first
    (the widest view), so the others only shrink. -> (pictures, (x0, y0, x1, y1) of the shared area in the frame)"""
    import cv2
    def small(im):
        g = cv2.cvtColor(cv2.resize(im, (im.shape[1] // 4, im.shape[0] // 4)), cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(g, (0, 0), 3).astype(np.float32)
    ref = cv2.imread(paths[0])
    h, w = ref.shape[:2]
    out, box = [ref], [0.0, 0.0, float(w), float(h)]
    for p in paths[1:]:
        im = cv2.imread(p)
        warp = np.eye(2, 3, dtype=np.float32)
        _, warp = cv2.findTransformECC(small(ref), small(im), warp, cv2.MOTION_AFFINE,
                                       (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6))
        warp[:, 2] *= 4
        out.append(cv2.warpAffine(im, warp, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                  borderMode=cv2.BORDER_REPLICATE))
        inv = cv2.invertAffineTransform(warp)                       # where this picture's corners land in the frame
        c = (inv @ np.array([[0, 0, 1], [w, h, 1]], np.float32).T).T
        box = [max(box[0], c[0][0]), max(box[1], c[0][1]), min(box[2], c[1][0]), min(box[3], c[1][1])]
    x0, y0, x1, y1 = int(np.ceil(box[0])), int(np.ceil(box[1])), int(box[2]), int(box[3])
    return [o[y0:y1, x0:x1, ::-1].astype(np.float32) for o in out], (x0, y0, x1, y1)


def merge(paths, tile=64):
    """the pictures aligned (align()), then each `tile` x `tile` block from the picture where its gradient energy is
    highest; the per-block choice is turned into per-pixel weights by a blur one block wide, so neighbours from
    different pictures blend. The result is the area all pictures share (smaller than the frame)"""
    from PIL import Image, ImageFilter
    pics, _ = align(sorted(paths)) if len(paths) > 1 else ([np.asarray(Image.open(paths[0]).convert("RGB"), np.float32)], None)
    h, w = pics[0].shape[:2]
    hb, wb = h // tile, w // tile
    energy = []
    for p in pics:
        y = p.mean(2)
        g = np.zeros_like(y)
        g[:-1, :-1] = np.abs(np.diff(y, axis=1))[:-1, :] ** 2 + np.abs(np.diff(y, axis=0))[:, :-1] ** 2
        energy.append(g[:hb * tile, :wb * tile].reshape(hb, tile, wb, tile).mean((1, 3)))
    pick = np.argmax(np.stack(energy), axis=0)                                  # blocks
    out = np.zeros_like(pics[0])
    total = np.zeros((h, w), np.float32)
    for i, p in enumerate(pics):
        blocks = np.kron(pick == i, np.ones((tile, tile), np.uint8)) * 255
        m = Image.fromarray(np.pad(blocks, ((0, h - hb * tile), (0, w - wb * tile)), mode="edge").astype(np.uint8))
        wgt = np.asarray(m.filter(ImageFilter.GaussianBlur(tile / 2)), np.float32) + 1e-3
        out += p * wgt[..., None]
        total += wgt
    return np.rint(out / total[..., None]).clip(0, 255).astype(np.uint8), pick


def judged(paths, tile=64):
    """the merge of `paths` (one view, several lens codes; the lowest code first = the lens at rest) against its own
    shots, on the area they share, per `tile` block of gradient: -> dict(box, blocks = blocks where focus matters
    (the sharpest shot at least 1.5 x the softest and 2 grey levels of gradient), single = per shot the blocks
    within 90 % of the sharpest shot, merged = the same for the merge, kept = the merge's median share of the
    sharpest shot's gradient, far = the same over the blocks the first shot shows best (the far surfaces), far_n)"""
    singles, box = align(sorted(paths))
    merged, _ = merge(paths, tile)

    def energy(a):
        y = a.astype(np.float32).mean(2)
        e = np.abs(np.diff(y, axis=1))[:-1, :] + np.abs(np.diff(y, axis=0))[:, :-1]
        h, w = e.shape[0] // tile * tile, e.shape[1] // tile * tile
        return e[:h, :w].reshape(h // tile, tile, w // tile, tile).mean((1, 3))

    es = np.stack([energy(x) for x in singles])
    em, top, low = energy(merged), es.max(0), es.min(0)
    det = (top >= 1.5 * low) & (top >= 2.0)
    share = em / np.maximum(top, 1e-6)
    first = det & (es.argmax(0) == 0)
    return dict(box=box, blocks=int(det.sum()), single=[int(((e >= 0.9 * top) & det).sum()) for e in es],
                merged=int(((em >= 0.9 * top) & det).sum()), kept=float(np.median(share[det])) if det.any() else 1.0,
                far=float(np.median(share[first])) if first.any() else 1.0, far_n=int(first.sum()), picture=merged)
