#!/usr/bin/env python3
"""Reconstruct a netlist from an Altium .SchDoc without Altium.

Usage:
  altium_sch_netlist.py FILE.SchDoc                 # components + nets + unconnected pins
  altium_sch_netlist.py FILE.SchDoc U3 U7           # per-pin report for the named designators
  altium_sch_netlist.py FILE.SchDoc --net 3V3       # every pin on nets whose name contains 3V3

Needs 7z (p7zip) on PATH to unpack the OLE compound file; falls back to the
'olefile' module if present.

Why this exists (2026-09-07, LEAKCAM review): the only way to review a
schematic delivered as .SchDoc on a Linux box with no Altium is to parse the
binary. Lessons baked in below, each one cost a wrong netlist the first time:
  * record keys are MIXED case (Location.X, OwnerIndex) -> compare uppercase
  * OwnerIndex counts records AFTER the header record -> drop recs[0]
  * PartCount is stored as (parts + 1); PartCount=2 means a single-part symbol
  * PinConglomerate bits 0-1 = rotation (0 right, 1 up, 2 left, 3 down); the
    connectable end is Location + PinLength along that direction
  * coordinates carry optional *_FRAC fields; scale everything by 100 first
  * a wire may end in the MIDDLE of another wire (T junction) with no junction
    record -> test every endpoint against every segment
  * a net label or power port anywhere on a segment names the whole net
  * pins that end on the same point with no wire ARE connected in Altium
  * multi-part symbols carry ALL parts' pins in each placed instance; keep only
    pins whose OwnerPartId == the instance's CurrentPartId, or hidden pins of the
    other part land on nearby wires and invent shorts (false "NC shorted to EN")
  * symbols with multiple display modes store a pin set per mode (OwnerPartDisplayMode);
    keep only the set matching the component's DisplayMode or pins list twice
"""
import os, re, sys, subprocess, tempfile
from collections import defaultdict

def read_fileheader(path):
    try:
        import olefile
        return olefile.OleFileIO(path).openstream('FileHeader').read()
    except ImportError:
        pass
    tmp = tempfile.mkdtemp(prefix='sch_')
    r = subprocess.run(['7z', 'x', '-y', '-o' + tmp, path], capture_output=True)
    fh = os.path.join(tmp, 'FileHeader')
    if not os.path.exists(fh):
        sys.exit('could not extract FileHeader (install p7zip or python olefile): ' + r.stderr.decode())
    return open(fh, 'rb').read()

def records(data):
    recs = []; i = 0
    while i < len(data) - 4:
        ln = int.from_bytes(data[i:i+2], 'little'); typ = data[i+3]; i += 4
        rec = data[i:i+ln]; i += ln
        recs.append(rec.rstrip(b'\x00').decode('latin1', 'replace') if typ == 0 else '')
    return recs

def kv(r):
    d = {}
    for part in r.split('|'):
        if '=' in part:
            k, v = part.split('=', 1); d[k.upper()] = v
    return d

def loc(d, px='LOCATION.X', py='LOCATION.Y'):
    x = int(d.get(px, '0')); y = int(d.get(py, '0'))
    fx = d.get(px + '_FRAC'); fy = d.get(py + '_FRAC')
    return (x * 100 + (int(fx) if fx else 0), y * 100 + (int(fy) if fy else 0))

def build(path):
    R = [kv(r) for r in records(read_fileheader(path))][1:]   # drop header record
    comps = {}
    for i, d in enumerate(R):
        if d.get('RECORD') == '1':
            comps[i] = {'lib': d.get('LIBREFERENCE', ''), 'desig': '?', 'params': {},
                        'parts': int(d.get('PARTCOUNT', '2')) - 1, 'part': d.get('CURRENTPARTID', '1'),
                        'dispmode': d.get('DISPLAYMODE', '0')}
    for d in R:
        o = d.get('OWNERINDEX')
        if o is None or int(o) not in comps: continue
        o = int(o)
        if d.get('RECORD') == '34': comps[o]['desig'] = d.get('TEXT', '?')
        if d.get('RECORD') == '41': comps[o]['params'][d.get('NAME', '?')] = d.get('TEXT', '')
    pins = []
    for d in R:
        if d.get('RECORD') != '2': continue
        owner = int(d.get('OWNERINDEX', '-1'))
        # multi-part symbols store EVERY part's pins in EVERY placed instance;
        # only the current part's pins are on the sheet (LEAKCAM U9 false NC short, 2026-09-08)
        if owner in comps and d.get('OWNERPARTID', '1') != comps[owner]['part']:
            continue
        # symbols with several display modes carry one pin set per mode; keep the shown one
        # (LEAKCAM 'CAP' symbol listed every pin twice, 2026-09-08)
        if owner in comps and d.get('OWNERPARTDISPLAYMODE', '0') != comps[owner]['dispmode']:
            continue
        x, y = loc(d); ln = int(d.get('PINLENGTH', '0')) * 100
        rot = int(d.get('PINCONGLOMERATE', '0')) & 3
        dx, dy = [(1, 0), (0, 1), (-1, 0), (0, -1)][rot]
        pins.append({'comp': int(d.get('OWNERINDEX', '-1')), 'name': d.get('NAME', ''),
                     'num': d.get('DESIGNATOR', ''), 'end': (x + dx * ln, y + dy * ln),
                     'hidden': bool(int(d.get('PINCONGLOMERATE', '0')) & 4)})
    segs = []
    for d in R:
        if d.get('RECORD') == '27':
            n = int(d.get('LOCATIONCOUNT', '0'))
            pts = [loc(d, 'X%d' % k, 'Y%d' % k) for k in range(1, n + 1)]
            segs += list(zip(pts, pts[1:]))
    labels = [{'text': d.get('TEXT', ''), 'pt': loc(d), 'kind': d['RECORD']}
              for d in R if d.get('RECORD') in ('25', '17')]      # 25 net label, 17 power port
    parent = {}
    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb: parent[ra] = rb
    def on_seg(p, a, b):
        (x, y), (x1, y1), (x2, y2) = p, a, b
        if x1 == x2: return x == x1 and min(y1, y2) <= y <= max(y1, y2)
        if y1 == y2: return y == y1 and min(x1, x2) <= x <= max(x1, x2)
        return False
    for a, b in segs: union(a, b)
    pts = [p['end'] for p in pins] + [l['pt'] for l in labels] + [e for s in segs for e in s]
    for p in pts:
        for a, b in segs:
            if on_seg(p, a, b): union(p, a)
    nets = defaultdict(lambda: {'pins': [], 'names': set()})
    for p in pins: nets[find(p['end'])]['pins'].append(p)
    for l in labels: nets[find(l['pt'])]['names'].add(l['text'])
    # merge fragments that share a net name (labels connect them logically)
    byname = defaultdict(list)
    for k, n in nets.items():
        for nm in n['names']: byname[nm].append(k)
    merged = {}
    for k, n in nets.items():
        key = tuple(sorted(n['names'])) if n['names'] else ('#%d' % id(n),)
        m = merged.setdefault(key, {'pins': [], 'names': set(n['names'])})
        m['pins'] += n['pins']
    return comps, pins, merged

def pinstr(comps, p):
    c = comps.get(p['comp'], {'desig': '?'})
    return f"{c['desig']}.{p['num']}({p['name']})"

def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    path = sys.argv[1]; args = sys.argv[2:]
    comps, pins, nets = build(path)
    if args and args[0] == '--net':
        pat = args[1].upper()
        for key, n in sorted(nets.items()):
            nm = '/'.join(n['names'])
            if pat in nm.upper():
                print(f"{nm}: " + ', '.join(pinstr(comps, p) for p in n['pins']))
        return
    if args:
        pin2net = {}
        for key, n in nets.items():
            for p in n['pins']: pin2net[id(p)] = n
        for p in pins:
            c = comps.get(p['comp'], {'desig': '?'})
            if c['desig'] in args:
                n = pin2net[id(p)]
                nm = '/'.join(sorted(n['names'])) or (f"(joined {len(n['pins'])} pins)" if len(n['pins']) > 1 else 'UNCONNECTED')
                print(f"{c['desig']}.{p['num']:<6} {p['name']:<24} {nm}{'  [hidden pin]' if p['hidden'] else ''}")
        return
    print('=== COMPONENTS ===')
    for i, c in sorted(comps.items(), key=lambda x: x[1]['desig']):
        val = c['params'].get('Value') or c['params'].get('Comment') or ''
        multi = f"  [part {c['part']} of {c['parts']}]" if c['parts'] > 1 else ''
        print(f"{c['desig']:>6}  {c['lib']:<40} {val}{multi}")
    print('\n=== NETS (named, then unnamed multi-pin) ===')
    rows = []
    for key, n in nets.items():
        nm = '/'.join(sorted(n['names']))
        if not nm and len(n['pins']) < 2: continue
        rows.append((nm or '(unnamed)', ', '.join(pinstr(comps, p) for p in n['pins'])))
    for nm, s in sorted(rows, key=lambda r: (r[0] == '(unnamed)', r[0])): print(f"{nm}: {s}")
    print('\n=== UNCONNECTED PINS (by component) ===')
    unc = defaultdict(list)
    for key, n in nets.items():
        if not n['names'] and len(n['pins']) == 1:
            p = n['pins'][0]; unc[comps.get(p['comp'], {'desig': '?'})['desig']].append(f"{p['num']}:{p['name']}")
    for d, l in sorted(unc.items()): print(f"{d} ({len(l)}): " + ' '.join(l))

if __name__ == '__main__':
    main()
