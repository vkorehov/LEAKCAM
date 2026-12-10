---
name: verify-jlc-placement
description: Verify a JLCPCB pick-and-place (CPL) before ordering assembly - every part's EasyEDA footprint placed the way JLCPCB does it must land pad for pad on the board (ODB++), right function per pad; suggests the rotation fix. Use when the user asks to verify placements/rotations, shows a JLCPCB placement preview, or after regenerating the CPL.
---

# Verify JLCPCB part placement

```
V=~/.claude/skills/verify-jlc-placement/scripts/verify_jlc_cpl.py
cd ~/k230d-hw/LEAKCAM
python3 $V PickPlace_MIFA.csv BOM_ASSEMBLY.csv "Project Outputs for LEAKCAM/MIFA.tgz" --pinmap JLC_PINMAP.csv
#   --offline   cache only, never fetch        --all   also list the parts that pass
```

Exit 1 when a part fails. A failure says why and, when a quarter turn fixes it,
`fits at CPL rotation +N`: add that to `JLC_ROTATION.csv` and regenerate with
`jlc_assembly_files.py --rot JLC_ROTATION.csv` (find-cheapest-part skill), then rerun.

## How JLCPCB places (the model the script uses)

The raw EasyEDA footprint of the part's LCSC number, its origin on CPL Mid X/Y.
Top: turned CCW by the CPL angle. Bottom: turned first, then mirrored left-right.
(Derived from LEAKCAM previews: U16 pin-1 mark to the pixel, D1 on the bottom.)

Checks per part:
- **position**: each EasyEDA pad centre within half its smaller side of a board pin;
- **function**: EasyEDA pad number = board pin name. 2-pad R/C/L/FB with no A/K/+/- symbol
  pins may be either way round. Parts whose numbering differs on purpose go in the pinmap
  CSV (`lcsc,ee_pad,our_pad,reason`); the failure line prints the EasyEDA pin names
  (e.g. `1=A, 2=K`) so you can compare with our schematic pin names;
- **no EasyEDA footprint** (API answers 404): these are the checkerboard squares in the
  JLCPCB preview; JLCPCB places them from X/Y/angle. For 2-pad parts the script checks the CPL
  point is the pad midpoint and the angle runs along the pads (0/180 = along X).

## Cache: never download twice

`~/.cache/easyeda/<C-number>.json`, shared by every project. A number is fetched only when it
is not cached; 404 answers are cached too. Each number is looked up once per run, 3 s apart,
and the first failed request (HTML error page, 403) stops all fetching for the run. Do not
retry in a loop: rerun later or use `--offline`. Never delete cache entries to "refresh".

## When the user shows a preview screenshot

Run the script rather than eyeballing. Only look at the picture for what the script cannot
see: parts missing from the preview, a part on the wrong side, and checkerboards on parts
the script did not list as having no footprint.
