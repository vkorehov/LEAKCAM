#!/usr/bin/env python3
"""check_thin.py PART.stl|PART.step [...] [--min 1.2] [--ok thin_ok.json] [--png out.png]: thin plastic in printed parts.

Wall thickness the way CAD wall-thickness checks measure it: from points spread over the whole surface (--density per
mm2) a ray goes straight in (against the outward normal); the distance to where it leaves the material again is the
wall there, if the face it leaves through is within 45 deg of facing the start's face (else the two faces make a
corner, not a wall: the seam's ~60 deg edges, where the parting leaves the form on the fold's bisector, read 0 at
their tip). Points under --min (1.2 mm: free edges and rims thinner than that sag and melt, memory printed-edges-min-1-2mm)
A point in a box of --ok (default thin_ok.json beside this script: {"part": [[x0, x1, y0, y1, z0, z1, wall, "why"],
...]}, part = the file's stem without _sw) and not thinner than that box's wall (mm, less 0.03) is thin on purpose
(the LED skin, the seam lip) and only counted. The other points are grouped into spots (points within 0.8 mm of each
other); each spot is printed with its area, thinnest wall, centre and box (part frame mm). Exit 1 if any spot is at
least --area mm2.

Why (user, 2026-12-17: "there is again thin artifact, please audit it yourself everywhere always"): slivers left by
cuts that no longer fit the form (the 2026-10-25 base hull at the cover's +X antenna-end corner after the 2026-12-17
flat widening) were found only by the user looking at the parts. Run it on every built part after every rebuild:
SolidWorks exports (STL, part frame) of base, cover, cradle and the LED clamps.

Needs open3d (ray casting) and scipy; STEP input also build123d (tessellated at 0.01 mm).
"""
import argparse, json, os, sys
import numpy as np
import open3d as o3d
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
WALL_DEG = 45.0                                  # faces closer than this to opposite make a wall, wider apart a corner


def load(path):
    if path.lower().endswith((".step", ".stp")):
        import build123d as b, tempfile
        s = b.import_step(path)
        tmp = tempfile.mktemp(suffix=".stl")
        b.export_stl(s, tmp, tolerance=0.01, angular_tolerance=0.1)
        path = tmp
    m = o3d.io.read_triangle_mesh(path)
    m.remove_duplicated_vertices()
    V, F = np.asarray(m.vertices, float), np.asarray(m.triangles)
    if np.abs(V).max() < 1.0:                    # SolidWorks STL in metres
        V = V * 1000.0
    return V, F


def check(path, tmin, density, ok, min_area, rng):
    V, F = load(path)
    a, b_, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    cr = np.cross(b_ - a, c - a)
    area = np.linalg.norm(cr, axis=1) / 2
    keep = area > 1e-9
    a, b_, c, cr, area = a[keep], b_[keep], c[keep], cr[keep], area[keep]
    n = cr / (2 * area[:, None])
    vol = np.einsum("ij,ij->i", a, np.cross(b_, c)).sum() / 6
    out_ = 1.0 if vol >= 0 else -1.0
    n = n * out_                                 # an inward-facing file: flipped
    # points: per triangle round(area * density) (at least one at the centroid of every triangle: small facets count)
    k = np.maximum(1, np.round(area * density).astype(int))
    idx = np.repeat(np.arange(len(area)), k)
    u, v = rng.random(len(idx)), rng.random(len(idx))
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    first = np.r_[0, np.cumsum(k)[:-1]]
    u[first], v[first] = 1 / 3, 1 / 3
    P = a[idx] + u[:, None] * (b_[idx] - a[idx]) + v[:, None] * (c[idx] - a[idx])
    N = n[idx]
    w = (area / k)[idx]                          # the surface each point stands for
    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(V.astype(np.float32)), o3d.core.Tensor(F.astype(np.uint32)))
    rays = np.c_[P - N * 1e-3, -N].astype(np.float32)
    hit = sc.cast_rays(o3d.core.Tensor(rays))
    t = hit["t_hit"].numpy() + 1e-3
    nh = hit["primitive_normals"].numpy() * out_
    # a wall: the ray leaves through a face within WALL_DEG of facing the start's face. Two faces meeting at a wider
    # angle are a corner (the seam's ~60 deg edge where the parting leaves the form along the fold's bisector), not a
    # thin wall: every corner under 90 deg reads 0 at its tip with rays
    wall = np.einsum("ij,ij->i", N, nh) < -np.cos(np.radians(WALL_DEG))
    thin = (t < tmin - 0.02) & wall              # a wall drawn at the minimum (1.2) is no fault
    part = os.path.splitext(os.path.basename(path))[0].replace("_sw", "")
    boxes = ok.get(part, [])
    spots = []
    # a point in an ok box at the box's thickness or more is that box's (per point, before the clustering: a speck
    # next to the 0.65 seam lip once joined the lip's spot and made all of it a fault, 2026-12-17)
    okw = np.full(len(P), None, dtype=object)
    for bx in boxes:
        inb = np.all([(P[:, d] >= bx[2 * d]) & (P[:, d] <= bx[2 * d + 1]) for d in range(3)], axis=0)
        okw[thin & inb & (t >= bx[6] - 0.03) & (okw == None)] = bx[7]   # noqa: E711 (element-wise)
    for why in dict.fromkeys(x for x in okw if x is not None):
        s = okw == why
        spots.append({"area": float(w[s].sum()), "min": float(t[s].min()), "c": P[s].mean(0), "lo": P[s].min(0),
                      "hi": P[s].max(0), "ok": why, "pts": P[s]})
    thin = thin & (okw == None)                                          # noqa: E711
    if thin.any():
        Q, tq, wq = P[thin], t[thin], w[thin]
        pairs = cKDTree(Q).query_pairs(0.8, output_type="ndarray")
        parent = np.arange(len(Q))
        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i, j in pairs:
            ri, rj = root(i), root(j)
            if ri != rj:
                parent[ri] = rj
        lab = np.array([root(i) for i in range(len(Q))])
        for l_ in np.unique(lab):
            s = lab == l_
            q = Q[s]
            cen = q.mean(0)
            spots.append({"area": float(wq[s].sum()), "min": float(tq[s].min()), "c": cen, "lo": q.min(0), "hi": q.max(0), "ok": None, "pts": q})
    spots.sort(key=lambda s_: -s_["area"])
    bad = [s_ for s_ in spots if not s_["ok"] and s_["area"] >= min_area]
    print(f"{part}: {len(P)} points, {thin.sum()} under {tmin} mm, {len(spots)} spots, {len(bad)} to fix "
          f"(>= {min_area} mm2, not in {part}'s ok boxes)")
    for s_ in spots:
        if s_["ok"] or s_["area"] < min_area:
            continue
        print("  FIX  area %6.2f mm2  min %.2f mm  at (%.2f, %.2f, %.2f)  box X %.2f..%.2f Y %.2f..%.2f Z %.2f..%.2f" %
              (s_["area"], s_["min"], *s_["c"], s_["lo"][0], s_["hi"][0], s_["lo"][1], s_["hi"][1], s_["lo"][2], s_["hi"][2]))
    oks = {}
    for s_ in spots:
        if s_["ok"]:
            oks.setdefault(s_["ok"], [0, 0.0, 9.0])
            oks[s_["ok"]][0] += 1; oks[s_["ok"]][1] += s_["area"]; oks[s_["ok"]][2] = min(oks[s_["ok"]][2], s_["min"])
    for why, (cnt, ar, mn) in oks.items():
        print(f"  ok   {cnt} spots {ar:.1f} mm2 min {mn:.2f} mm: {why}")
    small = [s_ for s_ in spots if not s_["ok"] and s_["area"] < min_area]
    if small:
        print(f"  ({len(small)} spots under {min_area} mm2, {sum(s_['area'] for s_ in small):.2f} mm2 in all, thinnest "
              f"{min(s_['min'] for s_ in small):.2f} mm: edge rounding of the tessellation)")
    return part, V, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("parts", nargs="+")
    ap.add_argument("--min", type=float, default=1.2)
    ap.add_argument("--density", type=float, default=6.0, help="points per mm2")
    ap.add_argument("--area", type=float, default=0.5, help="smallest spot reported as a fault, mm2")
    ap.add_argument("--ok", default=os.path.join(HERE, "thin_ok.json"))
    ap.add_argument("--png", help="a picture of the faults (three views per part)")
    a = ap.parse_args()
    ok = json.load(open(a.ok)) if os.path.exists(a.ok) else {}
    rng = np.random.default_rng(1)
    res = [check(p, a.min, a.density, ok, a.area, rng) for p in a.parts]
    if a.png:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        fig, axs = plt.subplots(len(res), 3, figsize=(15, 5 * len(res)), squeeze=False)
        for row, (part, V, bad) in zip(axs, res):
            for ax, (i, j, nm) in zip(row, ((0, 2, "X-Z (top)"), (0, 1, "X-Y (front)"), (2, 1, "Z-Y (side)"))):
                ax.scatter(V[::7, i], V[::7, j], s=0.2, c="0.8")
                for k_, s_ in enumerate(bad):
                    ax.scatter(s_["pts"][:, i], s_["pts"][:, j], s=2, c="r")
                    ax.annotate(str(k_ + 1), (s_["c"][i], s_["c"][j]), color="r", fontsize=9)
                ax.set_aspect("equal"); ax.set_title(f"{part} {nm}: {len(bad)} to fix")
        plt.tight_layout(); plt.savefig(a.png, dpi=60)
    sys.exit(1 if any(bad for _, _, bad in res) else 0)


if __name__ == "__main__":
    main()
