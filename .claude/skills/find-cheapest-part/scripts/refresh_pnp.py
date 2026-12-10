#!/usr/bin/env python3
"""Refresh the Comment and Description columns of Altium's pick-and-place CSV from the
schematic sheets, keeping every coordinate, layer, rotation and footprint untouched.
  refresh_pnp.py "Project Outputs for X/Pick Place for X.csv" --sheets "*.SchDoc" [--dry-run]
Why: Altium writes the PnP from the PCB, whose component Comment/Description only follow
the schematic after an ECO (Design > Update PCB). After a part swap in the sheets with
altium_sch_edit.py (same footprint), this brings the PnP in line without Altium, so
jlc_assembly_files.py builds the BOM from the new part numbers.
Positions are never derived here; if parts moved or footprints changed, re-export from Altium.
The file keeps its preamble, quoting and line endings; only changed rows are rewritten.
"""
import sys, os, csv, glob, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bom_from_sch import sheet_components


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('pnp'); ap.add_argument('--sheets', default='*.SchDoc')
    ap.add_argument('--dry-run', action='store_true'); a = ap.parse_args()
    comps = {}
    for s in sorted(glob.glob(a.sheets)): comps.update(sheet_components(s))
    raw = open(a.pnp, 'rb').read(); nl = '\r\n' if b'\r\n' in raw else '\n'
    lines = raw.decode('latin1').split(nl)
    hi = next(i for i, l in enumerate(lines) if l.lstrip('"').startswith('Designator'))
    hdr = next(csv.reader([lines[hi]])); ci, di = hdr.index('Comment'), hdr.index('Description')
    changed = 0
    for i in range(hi + 1, len(lines)):
        if not lines[i].strip(): continue
        row = next(csv.reader([lines[i]])); c = comps.get(row[0])
        if not c: continue
        new = list(row)
        if c['comment'] and row[ci] != c['comment']: new[ci] = c['comment']
        if c['desc'] and row[di] != c['desc']: new[di] = c['desc']
        if new != row:
            print('  %s: %r -> %r, %s -> %s' % (row[0], row[ci], new[ci], row[di], new[di]))
            lines[i] = ','.join('"%s"' % x for x in new); changed += 1
    if changed and not a.dry_run: open(a.pnp, 'wb').write(nl.join(lines).encode('latin1'))
    print('%d row(s) %s' % (changed, 'would change' if a.dry_run else 'changed'))


if __name__ == '__main__': main()
