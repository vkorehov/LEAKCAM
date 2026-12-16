"""The two motorised-focus (AF-120) cameras in the enclosure, from their poses (mechanical/camera/af120_poses.json,
place_af120.py; README.md there, "Placement"): bottom camera in the base, top camera in the cover.

  keep(part)  the seat that stays solid round the camera board (form_model.py passes it to the hollow): the board's
              footprint grown by the wall, from just inside the board's back out through the skin
  cuts(part)  what build_base.py / build_cover.py cut off (camera_<part>.step, written by running this file):
              - the board pocket (+0.2 on the size), open inwards for the board going in along its normal
              - the can's way: the 8.8 mm square (can 8.6 + 0.2) from the board up to the stop plane 0.5 under the
                can top, then the same square with its corners chamfered (9.4 across the diagonal, the can's 9.2 +
                0.2) out through the skin: only the can's chamfered top 0.5 mm passes, its square corners stop on
                them (user, 2026-12-16; the can glued)
              - the free flex's room between the board and the can, and the stiffener's recess in the floor
              - the screw pilot: one M2x5 thread-forming from the board's back, in the only hole with the plastic
                for it (5.4 mm in front; the other three have 2.2 mm)
              - square pegs left standing in the other three holes (they locate the board; no screws there)
Frames: board frame = origin on the board front under the can's centre, x = u (the 24.49 edges), z = n (out),
y = n x u (towards the FFC edge); camera geometry as mechanical/camera/build_af120.py.
"""
import json, math, os
import numpy as np
import build123d as b

HERE = os.path.dirname(os.path.abspath(__file__))
POSES = json.load(open(os.path.join(HERE, "..", "camera", "af120_poses.json")))
SIDE = {"base": "-1", "cover": "1"}

FIT = 0.2                                   # +0.2 on the size (the printer's 0.2; user rule)
WALL = 1.2                                  # pocket walls round the board
BOARD_X, BOARD_Y, BOARD_T = 24.49, 23.36, 1.1
CAN, CAN_H, CORNER_DEEP, CORNER_DIAG = 8.6, 4.0, 0.5, 9.2
BY_C = (5.5 + CAN / 2) - BOARD_Y / 2        # board centre y in the board frame
Y0, Y1 = BY_C - BOARD_Y / 2, BY_C + BOARD_Y / 2
BACK = 1.1 + 2.24                            # board + FFC connector behind the front
FLEX_W, FLEX_FREE, STIFF_END = 7.8, 3.5, CAN / 2 - 17.3
HOLES = [(-10.365, -11.32), (-10.365, 1.01), (10.365, -11.32), (10.365, 1.01)]
SCREW_HOLE = {"base": (10.365, 1.01), "cover": (-10.365, 1.01)}   # the one with 5.4 mm of plastic in front (the
                                            # others 2.2); mirrored on the top camera (point symmetry)
PILOT_R, PILOT_D = 0.8, 4.2                 # Ø1.6; M2x5 through the 1.1 board = 3.9 in, 0.3 spare, 1.2 plastic past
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
    return board * box(-BOARD_X / 2 - g, BOARD_X / 2 + g, Y0 - g, Y1 + g, -BOARD_T - 0.5, 30.0)


def cuts(part):
    board, can = frames(part)
    f = FIT / 2
    pocket = box(-BOARD_X / 2 - f, BOARD_X / 2 + f, Y0 - f, Y1 + f, -BACK - 3.0, 0.0)
    for h in HOLES:
        if h != SCREW_HOLE[part]:
            pocket -= box(h[0] - PEG / 2, h[0] + PEG / 2, h[1] - PEG / 2, h[1] + PEG / 2, -BOARD_T + 0.1, 0.0)
    flex = box(-FLEX_W / 2 - 0.3, FLEX_W / 2 + 0.3, -CAN / 2 - FLEX_FREE - 0.4, 0.0, -0.1, 2.9)    # board to can
    stiff = box(-FLEX_W / 2 - 0.2, FLEX_W / 2 + 0.2, STIFF_END - 0.2, -CAN / 2 - FLEX_FREE + 0.2, -0.1, 0.45)
    pilot = b.Pos(*SCREW_HOLE[part], 0) * b.Cylinder(PILOT_R, PILOT_D, align=(b.Align.CENTER, b.Align.CENTER, b.Align.MIN))
    s = CAN + FIT
    stop = CAN_H - CORNER_DEEP
    way = box(-s / 2, s / 2, -s / 2, s / 2, -3.5, stop)                                  # up to the stop plane
    d = CORNER_DIAG + FIT
    mouth = box(-s / 2, s / 2, -s / 2, s / 2, stop, CAN_H + 15.0) & \
        (b.Pos(0, 0, stop + (CAN_H + 15.0 - stop) / 2) * b.Rot(0, 0, 45) * b.Box(d, d, CAN_H + 15.0 - stop))
    return [board * pocket, board * flex, board * stiff, board * pilot, can * way, can * mouth]


if __name__ == "__main__":
    form = b.import_step(os.path.join(HERE, "form_outer.step")).solids()[0]
    for part in ("base", "cover"):
        cs = cuts(part)
        b.export_step(b.Compound(cs), os.path.join(HERE, f"camera_{part}.step"))
        k = keep(part)
        print(part, "cuts", [round(c.volume, 1) for c in cs], "keep", round(k.volume, 1))
