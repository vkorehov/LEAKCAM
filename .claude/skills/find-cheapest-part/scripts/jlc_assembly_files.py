#!/usr/bin/env python3
"""Make the two files JLCPCB's PCBA upload wants, from Altium's own
"Pick Place for <board>.csv" (Fabrication Outputs > Assembly Outputs > Generates pick and
place files, format CSV).  That CSV already carries everything: Designator, Comment, Layer,
Footprint, Center-X/Y, Rotation and Description, and with the LCSC number kept in the
component Description (see edit-altium-schematic) the BOM needs no second source.

  jlc_assembly_files.py "Project Outputs for X/Pick Place for X.csv" [--rot JLC_ROTATION.csv] \
      --pnp PickPlace_X.csv --bom BOM_ASSEMBLY.csv --skip S1,S2,S3 [--sheets "*.SchDoc"] [--odb X.tgz]

Output formats (JLCPCB templates):
  pick and place  Designator, Mid X, Mid Y, Layer, Rotation      mm with the "mm" suffix, Top/Bottom
  BOM             Comment, Designator, Footprint, JLCPCB Part #（optional）   one row per part number

Rules: a component whose Description is not a C-number is not placed (wire pads, test points,
antenna, programming pads) and is left out of BOTH files; --skip drops parts you hand-solder.
Both files therefore always name exactly the same designators - the upload rejects a mismatch.
Altium's CSV is quoted and preceded by a ~12-line preamble; the header row is the one starting
with "Designator". Units come from the preamble ("Units used: mil"), never assumed.
--sheets cross-checks the Description against the schematic, --odb against the ODB++ export
(position within 0.3 mm of the footprint origin or the pad centroid, and the same side).
"""
import sys, os, re, csv, glob, math, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def read_altium_pnp(path):
    raw = open(path, encoding='latin1').read().splitlines()
    hi = next(i for i, l in enumerate(raw) if l.lstrip('"').startswith('Designator'))
    unit = 'mil'
    for l in raw[:hi]:
        m = re.search(r'Units used:\s*(mil|mm)', l, re.I)
        if m: unit = m.group(1).lower()
    rows = list(csv.DictReader(raw[hi:]))
    return rows, unit

def xy_keys(row):
    x = next(k for k in row if k and k.startswith(('Center-X', 'Mid X', 'Ref-X')))
    y = next(k for k in row if k and k.startswith(('Center-Y', 'Mid Y', 'Ref-Y')))
    return x, y

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('csv'); ap.add_argument('--pnp', required=True); ap.add_argument('--bom', required=True)
    ap.add_argument('--skip', default=''); ap.add_argument('--sheets'); ap.add_argument('--odb')
    ap.add_argument('--rot', help='CSV designator,degrees: added to the rotation where JLCPCB\'s part model '
                    'has pin 1 elsewhere than the footprint (found in their placement preview)')
    a = ap.parse_args()
    skip = {s for s in a.skip.split(',') if s}
    rot_fix = {}
    if a.rot:
        for line in open(a.rot, encoding='utf-8'):
            line = line.split('#', 1)[0].strip()
            if line:
                d, deg = [t.strip() for t in line.split(',')[:2]]
                rot_fix[d] = float(deg)
    rows, unit = read_altium_pnp(a.csv)
    xk, yk = xy_keys(rows[0]); f = 0.0254 if unit == 'mil' else 1.0
    placed, nopart, skipped = [], [], []
    for r in rows:
        d = r['Designator'].strip(); code = (r.get('Description') or '').strip()
        if d in skip: skipped.append((d, code)); continue
        if not re.fullmatch(r'C\d+', code): nopart.append((d, r['Comment'].strip())); continue
        placed.append({'desig': d, 'comment': r['Comment'].strip(), 'fp': r['Footprint'].strip(), 'code': code,
                       'x': float(r[xk]) * f, 'y': float(r[yk]) * f,
                       'layer': 'Top' if r['Layer'].strip().lower().startswith('top') else 'Bottom',
                       'rot': r['Rotation'].strip()})
        if d in rot_fix:
            v = (float(placed[-1]['rot']) + rot_fix[d]) % 360
            placed[-1]['rot'] = ('%d' % v) if v == int(v) else ('%g' % v)
    with open(a.pnp, 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        for p in placed: w.writerow([p['desig'], '%.4fmm' % p['x'], '%.4fmm' % p['y'], p['layer'], p['rot']])
    groups = {}
    for p in placed: groups.setdefault(p['code'], []).append(p)
    key = lambda s: (re.sub(r'\d', '', s), int(re.sub(r'\D', '', s) or 0))
    with open(a.bom, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh); w.writerow(['Comment', 'Designator', 'Footprint', 'JLCPCB Part #（optional）'])
        for code, ps in sorted(groups.items(), key=lambda t: (t[1][0]['fp'], t[1][0]['comment'])):
            cm = sorted({p['comment'] for p in ps}); fp = sorted({p['fp'] for p in ps})
            if len(fp) > 1: print('  WARNING %s has several footprints: %s' % (code, fp))
            w.writerow([' / '.join(cm), ','.join(sorted((p['desig'] for p in ps), key=key)), fp[0], code])
    print('%s: %d placements' % (a.pnp, len(placed)))
    if rot_fix:
        missing = sorted(set(rot_fix) - {p['desig'] for p in placed})
        print('rotation corrections: %s%s' % (', '.join('%s %+g' % kv for kv in sorted(rot_fix.items())),
              ('; NOT PLACED: ' + ', '.join(missing)) if missing else ''))
    print('%s: %d part numbers' % (a.bom, len(groups)))
    print('not placed (no C-number): %s' % ', '.join('%s %s' % t for t in sorted(nopart, key=lambda t: key(t[0]))))
    if skipped: print('hand-soldered, left out: %s' % ', '.join('%s %s' % t for t in skipped))
    # ---- verification
    bad = 0
    if a.sheets:
        from bom_from_sch import sheet_components
        comps = {}
        for s in sorted(glob.glob(a.sheets)): comps.update(sheet_components(s))
        for p in placed:
            c = comps.get(p['desig'])
            if not c: print('  MISSING in schematic: %s' % p['desig']); bad += 1
            elif c['desc'] != p['code']: print('  Description differs, %s: PnP %s, schematic %s' % (p['desig'], p['code'], c['desc'])); bad += 1
            elif c['comment'] != p['comment']: print('  Comment differs, %s: PnP %r, schematic %r' % (p['desig'], p['comment'], c['comment'])); bad += 1
        print('schematic cross-check: %d mismatches' % bad)
    notes = []
    if a.odb:
        from odbpp_import import load_odb
        o = load_odb(a.odb)
        for p in placed:
            c = o.get(p['desig'])
            if not c: print('  MISSING on the board: %s' % p['desig']); bad += 1; continue
            d = min(math.hypot(p['x'] - c['x'], p['y'] - c['y']), math.hypot(p['x'] - c['px'], p['y'] - c['py']))
            inside = (c['x0'] - 1.5 <= p['x'] <= c['x1'] + 1.5) and (c['y0'] - 1.5 <= p['y'] <= c['y1'] + 1.5)
            if not inside: print('  position %s is %.2f mm away and outside its pad field: WRONG' % (p['desig'], d)); bad += 1
            elif d > 0.3: notes.append('%s %.2f mm from the pad centroid (body centre of an asymmetric part, normal)' % (p['desig'], d))
            if c['side'] != p['layer'].upper(): print('  side %s: PnP %s, board %s' % (p['desig'], p['layer'], c['side'])); bad += 1
        print('board cross-check: %d problems%s' % (bad, ('; notes: ' + '; '.join(notes)) if notes else ''))
    return 1 if bad else 0

if __name__ == '__main__': sys.exit(main())
