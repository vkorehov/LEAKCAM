#!/usr/bin/env python3
"""Check a JLCPCB CPL the way JLCPCB will place it, before ordering.

  verify_jlc_cpl.py CPL.csv BOM.csv BOARD_ODB.tgz [--pinmap MAP.csv] [--offline] [--all]

JLCPCB puts each part's raw EasyEDA footprint (from its LCSC number) with the footprint origin
on the CPL Mid X/Y. Top: turned CCW by the CPL angle. Bottom: turned, then mirrored left-right.
Every EasyEDA pad must then land on the board pad (ODB++ component pins) with the same function:

  position  each EasyEDA pad centre within its own half-width of a board pin
  function  EasyEDA pad number == board pin name; for 2-pad non-polar parts (R, C, L, FB with
            no A/K/+/- symbol pins) either way round; numbering that differs by design is listed
            in --pinmap (lcsc,ee_pad,our_pad[,reason])

A failing part gets the rotation that would fit, if any (add it to the rotation corrections).

EasyEDA footprints are cached in ~/.cache/easyeda/<C-number>.json. A number is fetched only if it
is not in the cache; error pages are never cached; the first rate-limit error stops all fetching
(rerun later, or --offline to check what is cached). Exit code 1 when any part fails.
"""
import csv, json, math, os, re, sys, time, urllib.request

sys.path.insert(0, os.path.expanduser('~/.claude/skills/analyze-altium-pcb/scripts'))
from odbpp import Odb

CACHE = os.path.expanduser('~/.cache/easyeda')
URL = 'https://easyeda.com/api/products/%s/components?version=6.4.19.5'
HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
           'Referer': 'https://easyeda.com/editor', 'Accept': 'application/json, text/javascript, */*; q=0.01',
           'X-Requested-With': 'XMLHttpRequest'}
POLAR_NAMES = {'A', 'K', 'C', '+', '-', 'ANODE', 'CATHODE'}
fetch_blocked = False
NO_FOOTPRINT = 'none'               # EasyEDA answered, the part has no footprint: JLCPCB places it by hand


def answer(data):
    """a parsed API answer: the component, or NO_FOOTPRINT ({"success":false,"code":404} included)"""
    r = data.get('result') if isinstance(data, dict) else None
    return r if isinstance(r, dict) and r.get('packageDetail') else NO_FOOTPRINT


seen = {}                                        # one lookup per C-number and run


def easyeda(code, offline):
    """cached EasyEDA component JSON, NO_FOOTPRINT, or None (not cached, not fetched)"""
    if code not in seen:
        seen[code] = lookup(code, offline)
    return seen[code]


def lookup(code, offline):
    global fetch_blocked
    path = os.path.join(CACHE, code + '.json')
    if os.path.exists(path):
        try:
            return answer(json.load(open(path)))
        except ValueError:                       # not JSON: an error page saved by an older tool
            os.remove(path)
    if offline or fetch_blocked:
        return None
    try:
        time.sleep(3)                            # the API rate-limits after ~20 quick requests
        req = urllib.request.Request(URL % code, headers=HEADERS)
        body = urllib.request.urlopen(req, timeout=30).read()
        data = json.loads(body)                  # an HTML error page (rate limit) fails here
    except Exception as e:
        print('  fetch %s failed (%s); no more fetching this run' % (code, e), file=sys.stderr)
        fetch_blocked = True
        return None
    os.makedirs(CACHE, exist_ok=True)
    open(path, 'wb').write(body)                 # also a valid answer without a footprint
    return answer(data)


def footprint(r):
    """pads [(number, x mm, y mm, half of the smaller pad side)] relative to the footprint origin,
    y up; and symbol pin number -> name"""
    ds = r['packageDetail']['dataStr']
    ox, oy = float(ds['head']['x']), float(ds['head']['y'])
    pads = []
    for s in ds['shape']:
        if s.startswith('PAD~'):
            f = s.split('~')
            pads.append((f[8], (float(f[2]) - ox) * 0.254, -(float(f[3]) - oy) * 0.254,
                         min(float(f[4]), float(f[5])) * 0.254 / 2))
    names = {}
    for s in r.get('dataStr', {}).get('shape', []):
        if s.startswith('P~'):
            parts = s.split('^^')
            num = parts[0].split('~')[3]
            t = [x.split('~')[4] for x in parts[1:] if x.startswith(('0~', '1~')) and len(x.split('~')) > 4]
            if t:
                names[num] = t[0]
    return pads, names


def place(pads, x0, y0, rot, top):
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for n, x, y, h in pads:
        X, Y = x * ca - y * sa, x * sa + y * ca
        if not top:
            X = -X
        out.append((n, x0 + X, y0 + Y, h))
    return out


def check(placed, pins, nonpolar, pmap):
    """(position ok, function ok, worst miss mm, [(ee pad, board pin)])"""
    worst, pos_ok, got = 0.0, True, []
    for n, x, y, h in placed:
        q = min(pins, key=lambda p: (p['x'] - x) ** 2 + (p['y'] - y) ** 2)
        d = math.hypot(q['x'] - x, q['y'] - y)
        worst = max(worst, d)
        pos_ok &= d <= max(h, 0.05)
        got.append((n, str(q['name'])))
    numbered = [(pmap.get(n, n), b) for n, b in got if n]
    fn_ok = all(e == b for e, b in numbered)
    if not fn_ok and nonpolar and len(set(b for _, b in got)) == len(got) == 2:
        fn_ok = True                             # a plain 2-pad part fits either way round
    return pos_ok, fn_ok, worst, got


def hand_placed(c, x0, y0, rot):
    """a part without an EasyEDA footprint is placed from the CPL alone: for a 2-pad part the CPL
    point must be the pad midpoint and the angle must run along the pads (0/180 = pads along X)"""
    pins = c['pins']
    if len(pins) != 2:
        return 'not a 2-pad part: check its placement in the JLCPCB DFM view'
    mx, my = (pins[0]['x'] + pins[1]['x']) / 2, (pins[0]['y'] + pins[1]['y']) / 2
    axis = math.degrees(math.atan2(pins[1]['y'] - pins[0]['y'], pins[1]['x'] - pins[0]['x'])) % 180
    off = math.hypot(mx - x0, my - y0)
    turn = abs((rot % 180) - axis)
    turn = min(turn, 180 - turn)
    why = []
    if off > 0.05:
        why.append('CPL point %.2f mm from the pad midpoint' % off)
    if turn > 1:
        why.append('CPL angle %g but pads run at %.0f degrees' % (rot, axis))
    return '; '.join(why)


def num(s):
    return float(re.sub(r'[^0-9.+-]', '', s))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    offline, show_all = '--offline' in sys.argv, '--all' in sys.argv
    if len(args) < 3:
        sys.exit(__doc__)
    cpl_path, bom_path, odb_path = args[:3]
    pinmaps = {}
    if '--pinmap' in sys.argv:
        for r in csv.reader(open(sys.argv[sys.argv.index('--pinmap') + 1])):
            if r and not r[0].startswith('#') and r[0].lower() != 'lcsc':
                pinmaps.setdefault(r[0].strip(), {})[r[1].strip()] = r[2].strip()

    rows = list(csv.reader(open(cpl_path, encoding='utf-8-sig')))
    h = [c.strip().lower() for c in rows[0]]
    col = lambda *names: next(i for i, c in enumerate(h) if c in names)
    iD, iX, iY, iL, iR = col('designator'), col('mid x', 'mid_x', 'posx'), col('mid y', 'mid_y', 'posy'), col('layer'), col('rotation', 'rot')
    brows = list(csv.reader(open(bom_path, encoding='utf-8-sig')))
    bh = [c.strip().lower() for c in brows[0]]
    bD = next(i for i, c in enumerate(bh) if c.startswith('designator'))
    bC = next(i for i, c in enumerate(bh) if 'lcsc' in c or 'jlcpcb part' in c)
    code_of = {}
    for r in brows[1:]:
        for d in re.split(r'[,\s]+', r[bD]):
            if d:
                code_of[d] = r[bC].strip()

    comps = {c['desig']: c for c in Odb(odb_path).comps}
    fails, nodata, nofp, ok = [], [], [], 0
    for r in rows[1:]:
        d = r[iD].strip()
        if not d:
            continue
        code = code_of.get(d)
        if not code:
            continue                             # not assembled (no LCSC number in the BOM)
        c = comps.get(d)
        if not c:
            fails.append((d, code, 'not on the board (ODB++)'))
            continue
        ee = easyeda(code, offline)
        if ee == NO_FOOTPRINT:
            nofp.append((d, code))
            why = hand_placed(c, num(r[iX]), num(r[iY]), num(r[iR]))
            if why:
                fails.append((d, code, why + ' (no EasyEDA footprint)'))
            continue
        if not ee:
            nodata.append((d, code))
            continue
        pads, names = footprint(ee)
        top, rot, x0, y0 = r[iL].strip().lower().startswith('t'), num(r[iR]), num(r[iX]), num(r[iY])
        side_ok = top == (c['side'] == 'TOP')
        polar = bool({v.strip().upper() for v in names.values()} & POLAR_NAMES) or re.match(r'^(D|LED)\d', d)
        nonpolar = not polar and re.match(r'^(R|C|L|FB)[A-Z]*\d', d) is not None
        pmap = pinmaps.get(code, {})
        pos_ok, fn_ok, worst, got = check(place(pads, x0, y0, rot, top), c['pins'], nonpolar, pmap)
        if side_ok and pos_ok and fn_ok:
            ok += 1
            if show_all:
                print('  ok   %-7s %-10s %-6s rot %6.1f  worst %.3f mm' % (d, code, 'top' if top else 'bottom', rot, worst))
            continue
        why = []
        if not side_ok:
            why.append('CPL layer %s, board %s' % (r[iL], c['side']))
        if not pos_ok:
            why.append('pad off by %.2f mm' % worst)
        if pos_ok and not fn_ok:
            why.append('pads swapped: ' + ' '.join('%s->%s' % (a, b) for a, b in got if a)
                       + ('  (EasyEDA pins %s)' % ', '.join('%s=%s' % kv for kv in sorted(names.items())) if names else ''))
        fit = [dr for dr in (90, 180, 270)
               if all(check(place(pads, x0, y0, rot + dr, top), c['pins'], nonpolar, pmap)[:2])]
        if fit:
            why.append('fits at CPL rotation %+d (-> %g)' % (fit[0], (rot + fit[0]) % 360))
        fails.append((d, code, '; '.join(why)))

    print('%d placements: %d ok, %d fail, %d without an EasyEDA footprint, %d not cached'
          % (ok + len(fails) + len(nofp) + len(nodata), ok, len(fails), len(nofp), len(nodata)))
    for d, code, why in fails:
        print('  FAIL %-7s %-10s %s' % (d, code, why))
    by = {}
    for d, code in nofp:
        by.setdefault(code, []).append(d)
    for code, ds in sorted(by.items()):
        print('  no footprint %-10s (checkerboard in the JLCPCB preview; placed from X/Y/angle, midpoint and axis checked): %s'
              % (code, ' '.join(sorted(ds, key=lambda x: (re.sub(r'\d', '', x), int(re.sub(r'\D', '', x) or 0))))))
    if nodata:
        print('  not checked, not cached%s: %s' % (' (fetching stopped: rerun later)' if fetch_blocked else '',
              ' '.join('%s(%s)' % x for x in nodata)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
