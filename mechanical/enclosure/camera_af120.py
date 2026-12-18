"""The two motorised-focus (AF-120) cameras in the enclosure, from their poses (mechanical/camera/af120_poses.json,
place_af120.py; README.md there, "Placement"): bottom camera in the base, top camera in the cover.

  keep(part)  the seat that stays solid round the camera board (form_model.py passes it to the hollow): the board's
              footprint grown by the wall, from the board's back plane out through the skin
  cuts(part)  what build_base.py / build_cover.py cut off (camera_<part>.step, written by running this file):
              - the board pocket (+0.2 on the size), open inwards for the board going in along its normal
              - the can's way: the plain 8.8 mm square (can 8.6 + 0.2) from the board out through the skin; the can
                is glued at its height (user, 2026-12-16: no corner stop - on the sloped facets only one corner of a
                stop would have caught)
              - the free flex's room between the board and the can, and the stiffener's recess in the floor
              - the screw pilots: two M2x5 thread-forming from the board's back, in the hole row next to the can
                (5.65 / 5.76 mm of plastic in front at the flat's pose, 2026-12-16; the far row 4.75: too little for
                4.2 + 1.2); user: "two screws if possible"
              - square pegs left standing in the other two holes (they locate the board; no screws there)
  camera(part) the camera as placed (OV5647_AF120_<part>.step, written by running this file, inserted in
              fit/fit.SLDASM): board, back parts and stiffener in the board frame, the can in its own straight frame,
              the free flex lofted between the stiffener's end and the can's bottom edge
Frames: board frame = origin on the board front under the can's centre, x = u (the 24.49 edges), z = n (out),
y = n x u (towards the FFC edge); camera geometry as mechanical/camera/build_af120.py.
"""
import json, math, os
import sys
import numpy as np
import build123d as b

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "camera"))
import build_af120                                              # noqa: E402  (the camera's solids)
POSES = json.load(open(os.path.join(HERE, "..", "camera", "af120_poses.json")))
SIDE = {"base": "-1", "cover": "1"}

FIT = 0.2                                   # +0.2 on the size (the printer's 0.2; user rule)
WALL = 1.2                                  # pocket walls round the board
BOARD_X, BOARD_Y, BOARD_T = 24.49, 23.36, 1.1
CAN, CAN_H = 8.6, 4.0
BY_C = (5.5 + CAN / 2) - BOARD_Y / 2        # board centre y in the board frame
Y0, Y1 = BY_C - BOARD_Y / 2, BY_C + BOARD_Y / 2
BACK = 1.1 + 2.24                            # board + FFC connector behind the front
FLEX_W, FLEX_FREE, STIFF_END = 7.8, 3.5, CAN / 2 - 17.3
HOLES = [(-10.365, -11.32), (-10.365, 1.01), (10.365, -11.32), (10.365, 1.01)]
SCREW_HOLES = [(-10.365, 1.01), (10.365, 1.01)]          # the row next to the can, both parts
PILOT_R, PILOT_D = 0.8, 4.2                 # Ø1.6; M2x5 through the 1.1 board = 3.9 in, 0.3 spare; 1.45 / 1.56 plastic past (5.65 / 5.76 in front)
PEG = 1.5                                   # square peg in a Ø2.25 hole (diagonal 2.12)


def frames(part):
    d = POSES[SIDE[part]]
    n, u, q0 = (np.array(d[k], float) for k in ("n", "u", "origin"))
    side = int(SIDE[part])
    a = np.array([0.0, side, 0.0])
    th = math.radians(POSES["theta"])
    uc = np.array([math.cos(th), 0.0, math.sin(th)])            # the can's square, straight (aligned on both sides)
    canb = np.array(d["can_centre"], float) + a * (d["can_top_along_axis"] - CAN_H)
    board = b.Location(b.Plane(origin=tuple(q0), x_dir=tuple(u), z_dir=tuple(n)))
    can = b.Location(b.Plane(origin=tuple(canb), x_dir=tuple(uc), z_dir=tuple(a)))
    return board, can


def box(x0, x1, y0, y1, z0, z1):
    return b.Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * b.Box(x1 - x0, y1 - y0, z1 - z0)


def keep(part):
    board, _ = frames(part)
    g = FIT / 2 + WALL
    # from the board's back plane: the walls stop flush with the PCB (user, fit 2026-12-18 Sketch11/12: 0.5 past the
    # back, the rim stood in the FFC cable's way out at board level)
    return board * box(-BOARD_X / 2 - g, BOARD_X / 2 + g, Y0 - g, Y1 + g, -BOARD_T, 30.0)


def cuts(part):
    board, can = frames(part)
    f = FIT / 2
    pocket = box(-BOARD_X / 2 - f, BOARD_X / 2 + f, Y0 - f, Y1 + f, -BACK - 3.0, 0.0)
    for h in HOLES:
        if h not in SCREW_HOLES:
            pocket -= box(h[0] - PEG / 2, h[0] + PEG / 2, h[1] - PEG / 2, h[1] + PEG / 2, -BOARD_T + 0.1, 0.0)
    flex = box(-FLEX_W / 2 - 0.3, FLEX_W / 2 + 0.3, -CAN / 2 - FLEX_FREE - 0.4, 0.0, -0.1, 2.9)    # board to can
    stiff = box(-FLEX_W / 2 - 0.2, FLEX_W / 2 + 0.2, STIFF_END - 0.2, -CAN / 2 - FLEX_FREE + 0.2, -0.1, 0.45)
    pilot = [b.Pos(*h, 0) * b.Cylinder(PILOT_R, PILOT_D, align=(b.Align.CENTER, b.Align.CENTER, b.Align.MIN)) for h in SCREW_HOLES]
    s = CAN + FIT
    way = box(-s / 2, s / 2, -s / 2, s / 2, -3.5, CAN_H + 15.0)                         # board to past the skin
    return [board * pocket, board * flex, board * stiff] + [board * q for q in pilot] + [can * way]


FFC_WAY = 8.0                               # the FFC cable's way out past the board's FFC edge


def ffc_way(part):
    """the room the FFC cable needs leaving the connector at the board's +Y edge: the connector's width + 0.5 each
    side, from the connector's front out FFC_WAY past the edge, from the board's back down past the connector.
    Nothing is cut here: the LED clamps' ears and bosses stay out of it (user 2026-12-17: a clamp screw blocked
    the flex's way out of both cameras)"""
    board, _ = frames(part)
    w = build_af120.FFC_W / 2 + 0.5
    return board * box(-w, w, Y1 - build_af120.FFC_D, Y1 + FFC_WAY, -BACK - 2.0, -BOARD_T)


def camera(part):
    board, can = frames(part)
    p = build_af120.pieces(0.0)                                 # can on the board's plane: placed by the can frame
    fixed = [board * p[k] for k in ("board", "stiff", "ffc", "parts")]
    ends = []
    for loc, y, z in ((board, -CAN / 2 - FLEX_FREE, build_af120.FLEX_T / 2), (can, -CAN / 2, -build_af120.FLEX_T / 2)):
        pl = b.Plane(origin=(0, y, z), x_dir=(1, 0, 0), z_dir=(0, 1, 0))
        ends.append(loc * b.Face.make_rect(FLEX_W, build_af120.FLEX_T, pl))
    return fixed + [can * p["can"], b.Solid.loft([b.Wire(e.outer_wire().edges()) for e in ends])]


if __name__ == "__main__":
    form = b.import_step(os.path.join(HERE, "form_outer.step")).solids()[0]
    for part in ("base", "cover"):
        cs = cuts(part)
        b.export_step(b.Compound(cs), os.path.join(HERE, f"camera_{part}.step"))
        k = keep(part)
        print(part, "cuts", [round(c.volume, 1) for c in cs], "keep", round(k.volume, 1))
        cam = camera(part)
        b.export_step(b.Compound(cam), os.path.join(HERE, f"OV5647_AF120_{part}.step"))
        print(part, "camera", [round(c.volume, 1) for c in cam])
