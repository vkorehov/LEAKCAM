"""The motorised-focus (VCM) 120 degree OV5647 camera (EXTERNAL_PARTS.md part 6) as a STEP, from the user's caliper
numbers of 2026-12-16 (README.md "The motorised-focus camera, measured"). No vendor model exists (README).

Frame: origin on the board's FRONT face (the camera side) at the can's centre; +Z out of the front (the view
direction); X along the 24.49 mm edges; +Y towards the edge the can is 5.5 mm from (the FFC connector's edge,
assumed from the 222 degree board's layout, to confirm), -Y towards the flex's soldered end (the 9.2 mm side).

Assumed, not measured (marked ASSUMED): hole diameter and row positions (taken from the listing photo and the
222 degree board's 2.24 mm row), the can centred side to side, the lens top flush with the can top, the free flex
3.5 mm + stiffener, the back components as one 1.0 mm envelope clear of 4 x 4 mm squares round the holes.

Run: <venv with build123d>/bin/python build_af120.py [lift_mm]   (default 2.0; 0 = the can pressed onto the board)
Writes OV5647_AF120_lift<lift x10>.step next to this file. pieces() is also used by
mechanical/enclosure/camera_af120.py for the two cameras as placed in the enclosure.
"""
import sys
from pathlib import Path
from build123d import Box, Cylinder, Pos, Rot, Plane, Polygon, extrude, export_step, Compound

BOARD_X, BOARD_Y, BOARD_T = 24.49, 23.36, 1.1     # measured
CAN = 8.6                                         # measured, square
CAN_TOP = 4.0                                     # measured: can top over the board, pressed down
CORNER_DEEP, CORNER_DIAG = 0.5, 9.2               # measured: top corner chamfers, depth; diagonal across them
CAN_FROM_TOP, CAN_FROM_BOTTOM = 5.5, 9.2          # measured (+Y edge, -Y edge)
LENS_D = 5.2                                      # measured, the moving lens
FLEX_W, CAM_FLEX_LEN = 7.8, 17.3                  # measured: flex width; can far edge to the flex's soldered end
FLEX_FREE = 3.5                                   # ASSUMED (photo): free flex before the stiffener
FLEX_T, STIFF_T = 0.15, 0.3                       # ASSUMED
HOLES_X, HOLES_Y = 20.73, 12.33                   # measured, centre to centre
HOLE_D = 2.25                                     # ASSUMED (222 degree board)
ROW_FROM_BOTTOM = 2.24                            # ASSUMED (222 degree board; the photo agrees)
FFC_W, FFC_D, FFC_H, FFC_IN = 22.0, 5.5, 2.24, 0.3   # measured W x D x H; FFC_IN ASSUMED (222 degree board)
PARTS_H = 1.0                                     # measured (~1 mm), the back's components

# board centre in the can frame: the can's centre is CAN_FROM_TOP + CAN/2 from the +Y edge
cy = (CAN_FROM_TOP + CAN / 2) - BOARD_Y / 2       # board centre's Y (the +Y edge is CAN_FROM_TOP from the can)
y_top, y_bot = cy + BOARD_Y / 2, cy - BOARD_Y / 2


def pieces(LIFT):
    """the camera's solids in the frame above, the can lifted LIFT off the board"""
    board = Pos(0, cy, -BOARD_T / 2) * Box(BOARD_X, BOARD_Y, BOARD_T)
    row_b = y_bot + ROW_FROM_BOTTOM
    holes = [(sx * HOLES_X / 2, y) for sx in (-1, 1) for y in (row_b, row_b + HOLES_Y)]
    for x, y in holes:
        board -= Pos(x, y, -BOARD_T / 2) * Cylinder(HOLE_D / 2, BOARD_T * 2)

    # the can, lifted LIFT off the board; the lens disc marks the glass (flush, ASSUMED)
    can = Pos(0, 0, LIFT + CAN_TOP / 2) * Box(CAN, CAN, CAN_TOP)
    # the can's top corners are chamfered CORNER_DEEP down (3.5 mm high at the corners), 9.2 mm across the chamfers
    # on the diagonal (measured): cut the top slab outside a 45 degree square of side CORNER_DIAG
    slab = Pos(0, 0, LIFT + CAN_TOP - CORNER_DEEP / 2) * Box(CAN, CAN, CORNER_DEEP)
    can -= slab - Pos(0, 0, LIFT + CAN_TOP - CORNER_DEEP / 2) * Rot(0, 0, 45) * Box(CORNER_DIAG, CORNER_DIAG, CORNER_DEEP)
    lens = Pos(0, 0, LIFT + CAN_TOP - 0.05) * Cylinder(LENS_D / 2, 0.1)
    can -= lens

    # the flex: free part from the can's -Y edge, a straight ramp from the can's bottom down to the board (the real S
    # bend lies inside it), then the stiffener flat on the board to the soldered end
    y_can_edge = -CAN / 2
    y_end = CAN / 2 - CAM_FLEX_LEN                    # the soldered end
    y_stiff = y_can_edge - FLEX_FREE
    flex_parts = [Pos(0, (y_stiff + y_end) / 2, STIFF_T / 2) * Box(FLEX_W, y_stiff - y_end, STIFF_T)]
    # the free flex as a side profile (Y, Z) extruded across its width: on the board at the stiffener, at the can's
    # bottom edge at the can (a rotated box had square-cut ends and its slope sign flipped, 2026-12-16 review)
    z_can = max(LIFT, FLEX_T)
    ramp = Polygon((y_stiff, 0), (y_can_edge, z_can - FLEX_T), (y_can_edge, z_can), (y_stiff, FLEX_T), align=None)
    flex_parts.append(extrude(Plane.YZ * ramp, amount=FLEX_W / 2, both=True))

    # the back: FFC connector at the +Y edge, components as one envelope clear of the hole corners
    ffc = Pos(0, y_top - FFC_IN - FFC_D / 2, -BOARD_T - FFC_H / 2) * Box(FFC_W, FFC_D, FFC_H)
    parts = Pos(0, cy - FFC_D / 2, -BOARD_T - PARTS_H / 2) * Box(BOARD_X - 1.0, BOARD_Y - FFC_D - 1.0, PARTS_H)
    for x, y in holes:
        parts -= Pos(x, y, -BOARD_T - PARTS_H / 2) * Box(4, 4, PARTS_H * 2)
    return dict(board=board, can=can, stiff=flex_parts[0], ramp=flex_parts[1], ffc=ffc, parts=parts, holes=holes)


if __name__ == "__main__":
    LIFT = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
    p = pieces(LIFT)
    out = Path(__file__).with_name(f"OV5647_AF120_lift{round(LIFT * 10):02d}.step")
    export_step(Compound([p[k] for k in ("board", "can", "stiff", "ramp", "ffc", "parts")]), str(out))
    print(out, "holes", [(round(x, 2), round(y, 2)) for x, y in p["holes"]], "board Y", round(y_bot, 2), round(y_top, 2))
