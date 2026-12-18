"""The slicer modifiers for fuzzy skin on the outer visible skin only (memory cr10-print-look-decisions; user
2026-10-15: fuzz on the inner structures made them imprecise), for base and cover, in model coordinates:

  python fuzz_regions.py PART.step [...] --out DIR

PART.step: SolidWorks' STEP export of base.SLDPRT / cover.SLDPRT (part frame = model frame). Writes per part:
  <part>_fuzz_on.stl    the skin: every face of the part's outer form piece (<part>_outer.step) that is not shared
                        with the other part's piece, thickened SKIN mm in and OUT_PAST mm out (OrcaSlicer: fuzzy_skin
                        external on this modifier)
  <part>_fuzz_off.stl   added after it, fuzzy skin off: the seam band (the faces the two pieces share, thickened SEAM mm
                        both ways: split faces, lip, rebate) and every opening through the skin (LED holes, camera can,
                        probe leg bores, USB mouths, mic slot: the skin's air), each opening's box grown OPEN mm -
                        every fit there is 0.2 and fuzz adds about +-0.1
Faces are thickened one by one: OpenCascade's solid offset fails on these form pieces (2026-12-18).
orient.py turns them with the part into the print orientation.
"""
import argparse, os
import build123d as b

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN, OUT_PAST, SEAM, OPEN = 1.0, 0.5, 1.2, 1.2


def slab(face, inward, outward):
    """the face thickened inward mm into its solid and outward mm out (its normal points out of the solid)"""
    n = face.normal_at()
    f = face.moved(b.Location(tuple(-inward * n)))
    return b.Solid.thicken(f, inward + outward, normal_override=n)


def fuse(solids):
    out = solids[0]
    for s in solids[1:]:
        out = out + s
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("parts", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    outer = {p: b.import_step(os.path.join(HERE, "..", f"{p}_outer.step")).solids()[0] for p in ("base", "cover")}
    for path in a.parts:
        part = os.path.basename(path).split(".")[0].split("_")[0]
        other = outer["cover" if part == "base" else "base"]
        solid = b.import_step(path)
        piece = outer[part]
        shared = [f for f in piece.faces() if other.distance_to(f.center()) < 0.01]
        skin_faces = [f for f in piece.faces() if other.distance_to(f.center()) >= 0.01]
        skin = fuse([slab(f, SKIN, OUT_PAST) for f in skin_faces])
        seam = fuse([slab(f, SEAM, SEAM) for f in shared])
        air = (skin & piece) - solid                       # the skin's openings
        boxes = []
        for s in air.solids():
            if s.volume < 0.05:                            # specks along faces the two share
                continue
            bb = s.bounding_box()
            boxes.append(b.Pos(*bb.center()) * b.Box(bb.size.X + 2 * OPEN, bb.size.Y + 2 * OPEN, bb.size.Z + 2 * OPEN))
        off = fuse([seam] + boxes) & skin
        b.export_stl(skin, os.path.join(a.out, f"{part}_fuzz_on.stl"))
        b.export_stl(off, os.path.join(a.out, f"{part}_fuzz_off.stl"))
        print(part, len(skin_faces), "skin faces,", len(shared), "shared; skin", round(skin.volume), "mm3; off:",
              len(boxes), "openings,", round(off.volume), "mm3")


if __name__ == "__main__":
    main()
