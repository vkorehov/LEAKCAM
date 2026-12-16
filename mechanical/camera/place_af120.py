"""Where the two AF-120 cameras go in the frozen form (mechanical/camera/README.md "Placement"). Global search: the
bottom camera, the top one its point twin (both scored): cans straight (axis +-Y), squares aligned (one world turn THETA), each board
tilted under its can on the flex (gap 0.2..2.5 under every can corner), with --both also turned 180 deg about its normal
through the can (the old rule; one orientation since 2026-12-16, user). Distance = exact for a convex region: min over the local form planes of the plane's distance
to the farthest box vertex. Clashes: keep-outs (boxes), LED strips/clamps/probe legs (their mesh points)."""
import sys, os, json, math, argparse, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "enclosure"))
import build123d as b
from form_model import KEEP
from scipy.optimize import differential_evolution
E = os.path.join(HERE, "..", "enclosure") + os.sep
FORM = sys.argv[sys.argv.index("--form") + 1] if "--form" in sys.argv else E + "form_outer.step"
form = b.import_step(FORM).solids()[0]
PL = []
for f in form.faces():
    c = f.center(); n = f.normal_at(c)
    PL.append((np.array([n.X, n.Y, n.Z]), n.X * c.X + n.Y * c.Y + n.Z * c.Z, np.array([[v.X, v.Y, v.Z] for v in f.vertices()])))
def local_planes(side):                 # faces with a vertex within 32 mm of the old lens spot on that side
    ref = np.array([0, -20.0 if side < 0 else 36.0, -1.1])
    sel = [(n, d) for n, d, V in PL if np.min(np.linalg.norm(V - ref, axis=1)) < 32 and n[1] * side > -0.2]
    return np.array([s[0] for s in sel]), np.array([s[1] for s in sel])
LP = {s: local_planes(s) for s in (-1, 1)}
for s in (-1, 1): print("side", s, "planes", len(LP[s][1]), file=sys.stderr)
BY_C = (5.5 + 4.3) - 23.36 / 2          # board centre y in the camera frame
y_top = BY_C + 23.36 / 2
BOXES = [((-12.245, 12.245), (BY_C - 11.68, BY_C + 11.68), (-1.1, 0.0)),                 # board
         ((-11.745, 11.745), (BY_C - 11.68 + 0.5, y_top - 5.5 - 0.5), (-2.1, -1.1)),      # back parts
         ((-11.0, 11.0), (y_top - 0.3 - 5.5, y_top - 0.3), (-3.34, -1.1))]               # FFC
VERTS = np.array([[x, y, z] for bx in BOXES for x in bx[0] for y in bx[1] for z in bx[2]])
def grid(bx, k=5):
    return np.array([[x, y, z] for x in np.linspace(*bx[0], k) for y in np.linspace(*bx[1], k) for z in np.linspace(*bx[2], 2)])
SAMPLES = np.vstack([grid(bx) for bx in BOXES])
KB = np.array([k[:6] for i, k in enumerate(KEEP) if i not in (1, 2, 3, 4, 10, 11)])
CLOUD = []
for nm in ("leds_base", "leds_cover", "led_clamp_1", "led_clamp_2", "led_clamp_3", "led_clamp_4", "probe_legs"):
    sh = b.import_step(E + nm + ".step")
    for s_ in sh.solids():
        vs, _ = s_.tessellate(0.2)
        CLOUD += [[v.X, v.Y, v.Z] for v in vs]
CLOUD = np.array(CLOUD)
print("cloud", len(CLOUD), file=sys.stderr)
def skin_t(p, a, side):                 # exit distance along a from p (convex local planes)
    N, D = LP[side]; na = N @ a
    m = na > 1e-6
    return np.min((D[m] - N[m] @ p) / na[m])
def spin(n, th):
    u0 = np.array([1.0, 0, 0]); u0 = u0 - n * (u0 @ n); u0 /= np.linalg.norm(u0)
    w = np.array([0, 0, 1.0]); w = w - n * (w @ n) - u0 * (w @ u0); w /= np.linalg.norm(w)
    t = math.radians(th)
    return math.cos(t) * u0 + math.sin(t) * w           # world turn: towards +Z on both sides (aligned)
G = np.linspace(-1, 1, 5)
def side_score(side, TH, dx, dz, tx, tz, lift, PH=None, report=False):
    a = np.array([0, float(side), 0])
    uc = spin(a, TH); vc = np.cross(a, uc)
    c = np.array([dx, 0.0, -1.1 + dz])
    pts = [c + uc * p * 4.3 + vc * q * 4.3 for p in G for q in G]
    # skin crossing along a, measured from Y 0 plane points
    ts = [skin_t(p_, a, side) for p_ in pts]          # distance from the Y-0 point to the skin along a
    topd = max(ts) + 0.5                                # the can top 0.5 past the outermost crossing
    canb = c + a * (topd - 4.0)
    rx, rz = math.radians(tx), math.radians(tz)
    n = np.array([math.sin(rz), math.cos(rx) * math.cos(rz), math.sin(rx)]) * side; n /= np.linalg.norm(n)
    u = spin(n, TH if PH is None else PH); v = np.cross(n, u)   # PH: the board turned on its own (flex twists)
    q0 = canb - a * lift
    gaps = np.array([(canb + uc * p * 4.3 + vc * r * 4.3 - q0) @ n for p in (-1, 1) for r in (-1, 1)])
    pen = min(0, gaps.min() - 0.2) + min(0, 2.5 - gaps.max())
    N, D = LP[side]
    worst, info = 99.0, []
    for fl in ((1, -1) if A.both else (1,)):
        R = np.stack([u * fl, v * fl, n], axis=1)           # camera frame -> world
        W = VERTS @ R.T + q0
        dist = (D[:, None] - N @ W.T).min()                 # min over planes and vertices
        S = SAMPLES @ R.T + q0
        inb = ((S[:, None, 0] > KB[None, :, 0] - 0.3) & (S[:, None, 0] < KB[None, :, 1] + 0.3) &
               (S[:, None, 1] > KB[None, :, 2] - 0.3) & (S[:, None, 1] < KB[None, :, 3] + 0.3) &
               (S[:, None, 2] > KB[None, :, 4] - 0.3) & (S[:, None, 2] < KB[None, :, 5] + 0.3)).any()
        loc = (CLOUD - q0) @ R                               # cloud in the camera frame
        hit = False
        for bx in BOXES:
            hit |= bool(((loc[:, 0] > bx[0][0] - 0.3) & (loc[:, 0] < bx[0][1] + 0.3) & (loc[:, 1] > bx[1][0] - 0.3) &
                         (loc[:, 1] < bx[1][1] + 0.3) & (loc[:, 2] > bx[2][0] - 0.3) & (loc[:, 2] < bx[2][1] + 0.3)).any())
        d = dist - (2.0 if inb else 0) - (2.0 if hit else 0)
        info.append((round(float(dist), 2), bool(inb), hit)); worst = min(worst, d)
    worst += 3 * pen
    if report:
        return worst, dict(origin=q0.round(3).tolist(), n=n.round(5).tolist(), u=u.round(5).tolist(), can_centre=c.round(3).tolist(),
                           can_top_along_axis=round(float(topd), 3), lift_at_centre=round(float(lift), 2), gaps=gaps.round(2).tolist(),
                           standout=[0.5, round(float(max(ts) - min(ts) + 0.5), 2)], orient=info, pen=round(float(pen), 3))
    return worst
def twin(xb):
    """the top camera: the bottom one reflected through the form's centre (point symmetry, 2026-12-16): can offsets
    negated, the same tilts (n turns with the side), lift and board turn"""
    return [-xb[0], -xb[1]] + list(xb[2:])
def total(x):
    TH = x[0]
    return -min(side_score(-1, TH, *x[1:K + 1]), side_score(1, TH, *twin(x[1:K + 1])))
ap = argparse.ArgumentParser()
ap.add_argument("--tilt", type=float, default=10.0, help="max board tilt under the can, deg")
ap.add_argument("--both", action="store_true", help="each board must also fit turned 180 deg")
ap.add_argument("--seed", type=int, default=4)
ap.add_argument("--theta", type=float, help="fix the cans' turn, deg (0 / 90: square along the enclosure's axes)")
ap.add_argument("--form", help="outer form STEP (default enclosure/form_outer.step)")
ap.add_argument("--at", type=float, nargs=2, metavar=("X", "Z"), help="the bottom can's centre fixed here (the top one at its point twin)")
ap.add_argument("--board-turn", action="store_true", help="each board turns on its own about its normal (the can keeps THETA)")
ap.add_argument("--centre", type=float, help="max lens offset from the face centre (X 0, Z -1.1), mm")
A = ap.parse_args()
MT = A.tilt
TB = (A.theta, A.theta + 1e-9) if A.theta is not None else (0, 180)
CB = A.centre if A.centre is not None else 99
K = 6 if A.board_turn else 5
def side_bounds(sg):
    if A.at:                                    # offsets from (0, -1.1); the top can at the point twin: both negated
        dx, dz = A.at[0] * -sg, (A.at[1] + 1.1) * -sg
        return [(dx, dx + 1e-9), (dz, dz + 1e-9)]
    return [(max(-10, -CB), min(10, CB)), (max(-16, -CB), min(16, CB))]
bounds = [TB] + side_bounds(-1) + [(-MT, MT), (-MT, MT), (0.3, 2.5)] + [(0, 180)] * (K - 5)   # the bottom camera only
r = differential_evolution(total, bounds, popsize=40, maxiter=400, tol=1e-7, seed=A.seed, polish=True, workers=1)
x = r.x
out = {"theta": round(float(x[0]), 2), "score": round(float(-r.fun), 3)}
for side, xs in ((-1, x[1:K + 1]), (1, twin(x[1:K + 1]))):
    w, info = side_score(side, x[0], *xs, report=True)
    out[str(side)] = dict(score=round(float(w), 3), x=np.round(xs, 3).tolist(), **info)
out["args"] = vars(A)
print(json.dumps(out, indent=1))
