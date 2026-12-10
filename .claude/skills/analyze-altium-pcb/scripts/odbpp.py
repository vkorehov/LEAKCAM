#!/usr/bin/env python3
"""Review a PCB from its ODB++ export (Altium: File > Fabrication Outputs > ODB++,
lands in "Project Outputs for <project>/<board>.tgz"). Plain text, documented,
and it carries what the .PcbDoc binary parser cannot give: copper SURFACES
(planes/pours) with vertices, component pins with nets, and a net->feature map.
Prefer this over altium_pcb.py whenever the .tgz exists.

Usage:
  odbpp.py BOARD.tgz                    # summary: layers, planes, unplaced, vias
  odbpp.py BOARD.tgz --power 0V8 1V1    # per-net copper per layer, min width, IPC current, vias
  odbpp.py BOARD.tgz --planes           # every surface: layer, net, area, bbox
  odbpp.py BOARD.tgz --decouple U3      # each power pin of U3 -> nearest same-net capacitor pin
  odbpp.py BOARD.tgz --near U3 12       # components within 12 mm of U3
  odbpp.py BOARD.tgz --comps            # placement list
  odbpp.py BOARD.tgz --edge [0.3]       # outer-layer copper closer than N mm to the outline
  odbpp.py BOARD.tgz --pairs            # *_P/*_N pairs: length per layer, skew
  odbpp.py BOARD.tgz --return           # signal traces vs the GND plane under them; GND vias at layer changes
  odbpp.py BOARD.tgz --check            # self-test: line ends on vias must share the via net

FORMAT NOTES (ODB++ 8.x from Altium, 2026-09-14):
  * every file is CRLF; strip \\r or none of your regexes match
  * units: UNITS=MM in each file. Standard symbol names (r152.4, rect325x270)
    are in MICRONS when UNITS=MM (r152.4 = 6 mil)
  * matrix/matrix: layer ROWs in physical order with TYPE (SIGNAL, DIELECTRIC,
    SOLDER_MASK, ...); physical copper order comes from here, NOT from eda/data
  * steps/pcb/eda/data: "LYR a b c ..." gives the layer index space used by
    FID records; "NET name" blocks own SNT/FID lines: "FID C|H <lyr_idx> <feat_idx>" (C = copper feature, H = hole in a drill layer)
    feat_idx = 0-based count of L/P/A/S records in that layer's features file
    (an S record with its OB/OS/OC/OE lines counts once); "SNT TOP T|B <cmp> <pin>"
    binds a toeprint (component pin) to the net
  * steps/pcb/layers/comp_+_top|bot/components: "CMP pkg x y rot N|M ref part"
    then "TOP pin x y rot N|M net_idx subnet toeprint" -- net_idx is the NET order
    in eda/data (0 = $NONE$); side = which file it came from
  * features: "L x1 y1 x2 y2 sym pol dcode", "P x y sym pol dcode orient",
    "A x1 y1 x2 y2 xc yc sym pol dcode cw", "S pol dcode" + "OB x y I|H",
    "OS x y", "OC ..." arc segment, "OE"; "$n name" symbol table at top
  * drill layer name "drill_plated_<from>-<to>" holds vias/holes as P records,
    symbol r<dia_um>; net via FID like any feature
  * steps/pcb/profile: board outline as an S surface
"""
import sys, os, re, math, tarfile, tempfile, glob, collections
from collections import defaultdict

def rl(path):
    with open(path, 'rb') as f:
        return [l.decode('latin1').rstrip('\r\n') for l in f]

def sym_size(name):
    """(kind, w, h) in mm from a standard symbol name; None if unknown"""
    m = re.match(r'^r([\d.]+)$', name)
    if m: d = float(m.group(1))/1000; return ('round', d, d)
    m = re.match(r'^(?:rect|sq)([\d.]+)(?:x([\d.]+))?', name)
    if m:
        w = float(m.group(1))/1000; h = float(m.group(2))/1000 if m.group(2) else w
        return ('rect', w, h)
    m = re.match(r'^s([\d.]+)$', name)
    if m: d = float(m.group(1))/1000; return ('square', d, d)
    m = re.match(r'^oval([\d.]+)x([\d.]+)', name)
    if m: return ('oval', float(m.group(1))/1000, float(m.group(2))/1000)
    return None

class Odb:
    def __init__(self, tgz):
        self.tmp = tempfile.mkdtemp(prefix='odb_')
        with tarfile.open(tgz) as t: t.extractall(self.tmp)
        root = glob.glob(os.path.join(self.tmp, '*'))[0]
        self.root = root
        self.step = glob.glob(os.path.join(root, 'steps', '*'))[0]
        self._matrix(); self._eda(); self._components(); self._features(); self._profile()

    # ---- matrix: physical layer order + types
    def _matrix(self):
        self.layers = []   # dicts in physical order
        cur = None
        for l in rl(os.path.join(self.root, 'matrix', 'matrix')):
            s = l.strip()
            if s.startswith('LAYER'): cur = {}; self.layers.append(cur)
            elif cur is not None and '=' in s:
                k, v = s.split('=', 1); cur[k.strip()] = v.strip()
        self.signal = [L['NAME'].lower() for L in self.layers if L.get('TYPE') == 'SIGNAL']
        self.drill = [L['NAME'].lower() for L in self.layers if L.get('TYPE') == 'DRILL']

    # ---- eda/data: nets and FID map
    def _eda(self):
        self.nets = []; self.fid = {}   # (lyr_name, feat_idx) -> net_idx
        lyr = []
        cur = -1
        for l in rl(os.path.join(self.step, 'eda', 'data')):
            if l.startswith('LYR '): lyr = l.split()[1:]
            elif l.startswith('NET '):
                self.nets.append(l.split(None, 1)[1].split(';')[0].strip()); cur = len(self.nets)-1
            elif l.startswith('FID ') and cur >= 0:
                p = l.split(); li = int(p[2]); fi = int(p[3])
                if li < len(lyr): self.fid[(lyr[li].lower(), fi)] = cur
        self.eda_lyr = [x.lower() for x in lyr]

    # ---- components with pins
    def _components(self):
        self.comps = []
        for side, d in (('TOP', 'comp_+_top'), ('BOTTOM', 'comp_+_bot')):
            f = os.path.join(self.step, 'layers', d, 'components')
            if not os.path.exists(f): continue
            c = None
            for l in rl(f):
                if l.startswith('CMP '):
                    p = l.split(';')[0].split()
                    c = {'desig': p[6], 'part': p[7] if len(p) > 7 else '', 'x': float(p[2]), 'y': float(p[3]),
                         'rot': float(p[4]), 'side': side, 'pins': []}
                    self.comps.append(c)
                elif l.startswith('TOP ') and c is not None:
                    p = l.split()
                    c['pins'].append({'name': p[8] if len(p) > 8 else p[1], 'x': float(p[2]), 'y': float(p[3]),
                                      'net': int(p[6])})

    # ---- features per copper/drill layer
    def _features(self):
        self.feat = {}   # layer -> list of dicts
        for lname in self.signal + self.drill:
            f = os.path.join(self.step, 'layers', lname, 'features')
            if not os.path.exists(f): continue
            syms = {}; out = []; i = -1; surf = None
            for l in rl(f):
                if l.startswith('$'):
                    k, v = l[1:].split(None, 1); syms[int(k)] = v.strip()
                elif l.startswith('L '):
                    p = l.split(';')[0].split(); i += 1
                    s = sym_size(syms.get(int(p[5]), ''))
                    out.append({'t': 'L', 'i': i, 'x1': float(p[1]), 'y1': float(p[2]), 'x2': float(p[3]), 'y2': float(p[4]),
                                'w': s[1] if s else 0, 'sym': syms.get(int(p[5]), '')})
                elif l.startswith('P '):
                    p = l.split(';')[0].split(); i += 1
                    s = sym_size(syms.get(int(p[3]), ''))
                    out.append({'t': 'P', 'i': i, 'x': float(p[1]), 'y': float(p[2]), 'w': s[1] if s else 0,
                                'h': s[2] if s else 0, 'sym': syms.get(int(p[3]), '')})
                elif l.startswith('A '):
                    p = l.split(';')[0].split(); i += 1
                    s = sym_size(syms.get(int(p[7]), ''))
                    out.append({'t': 'A', 'i': i, 'x1': float(p[1]), 'y1': float(p[2]), 'x2': float(p[3]), 'y2': float(p[4]),
                                'xc': float(p[5]), 'yc': float(p[6]), 'w': s[1] if s else 0})
                elif l.startswith('S '):
                    i += 1; surf = {'t': 'S', 'i': i, 'pts': [], 'holes': 0, 'polys': [], 'pol': l.split()[1]}; out.append(surf)
                elif surf is not None and l.startswith('OB '):
                    p = l.split(); loop = [(float(p[1]), float(p[2]))]
                    if p[3] == 'H':
                        surf['holes'] += 1; surf['_hole'] = True
                        if surf['polys']: surf['polys'][-1]['holes'].append(loop)
                    else:
                        surf['_hole'] = False; surf['polys'].append({'outer': loop, 'holes': []})
                    surf['_cur'] = loop
                elif surf is not None and (l.startswith('OS ') or l.startswith('OC ')):
                    p = l.split(); surf['_cur'].append((float(p[1]), float(p[2])))
                elif l.startswith('SE') and surf is not None:
                    surf['pts'] = [q for poly in surf['polys'] for q in poly['outer']]
                    for poly in surf['polys']:
                        for loop in [poly['outer']] + poly['holes']:
                            xs = [q[0] for q in loop]; ys = [q[1] for q in loop]
                            loop.append(None); loop[-1] = (min(xs), min(ys), max(xs), max(ys))  # bbox stored as last element
                    surf.pop('_cur', None); surf = None
            for fe in out:
                fe['net'] = self.fid.get((lname, fe['i']), 0)
                if fe['t'] == 'S':
                    pts = fe['pts']; a = 0.0
                    for k in range(len(pts)):
                        x1, y1 = pts[k]; x2, y2 = pts[(k+1) % len(pts)]; a += x1*y2 - x2*y1
                    fe['area'] = abs(a)/2
                    if pts:
                        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                        fe['bbox'] = (min(xs), min(ys), max(xs), max(ys))
            self.feat[lname] = out

    def _profile(self):
        pts = []
        for l in rl(os.path.join(self.step, 'profile')):
            if l.startswith('OB ') or l.startswith('OS '):
                p = l.split(); pts.append((float(p[1]), float(p[2])))
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        self.outline = (min(xs), min(ys), max(xs), max(ys)) if pts else None

    def nn(self, i): return self.nets[i] if 0 <= i < len(self.nets) else '?'
    def net_idx(self, name):
        for i, n in enumerate(self.nets):
            if n == name: return i
        return None

def _pip(x, y, loop):
    """point in polygon; loop = vertices + trailing bbox tuple"""
    bb = loop[-1]
    if not (bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3]): return False
    pts = loop[:-1]; inside = False; n = len(pts)
    for k in range(n):
        x1, y1 = pts[k]; x2, y2 = pts[(k+1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if xi > x: inside = not inside
    return inside

def plane_contains(surfaces, x, y):
    for sf in surfaces:
        for poly in sf['polys']:
            if _pip(x, y, poly['outer']):
                if not any(_pip(x, y, h) for h in poly['holes']): return True
    return False

def return_path_report(o, min_gap=1.0):
    """Signal traces sampled every 0.2 mm against the GND plane they reference.
    Reference assumption: outer layer -> adjacent inner plane; inner signal layer -> the
    nearest layer that carries a GND surface. Reports uncovered runs longer than min_gap."""
    gnd = o.net_idx('GND')
    planes = {ln: [f for f in o.feat[ln] if f['t'] == 'S' and f['net'] == gnd and f.get('area', 0) > 500] for ln in o.signal}
    plane_layers = [ln for ln in o.signal if planes[ln]]
    print('\n=== return path: GND plane layers %s ===' % plane_layers)
    power = {n for n in o.nets if any(ch.isdigit() for ch in n) and ('V' in n or n in ('VBAT', 'VUSB', 'BAT'))} | {'GND', '$NONE$'}
    idx = {ln: k for k, ln in enumerate(o.signal)}
    for ln in o.signal:
        if planes[ln]:
            tl = collections.defaultdict(float)
            for f in o.feat[ln]:
                if f['t'] == 'L' and o.nn(f['net']) not in power: tl[f['net']] += math.hypot(f['x2'] - f['x1'], f['y2'] - f['y1'])
            if tl:
                print('  %-12s is a GND plane layer; %.0f mm of signal traces on it rely on coplanar return only. Longest: %s'
                      % (ln, sum(tl.values()), ', '.join('%s %.1f' % (o.nn(n), L) for n, L in sorted(tl.items(), key=lambda t: -t[1])[:8])))
            continue
        k = idx[ln]
        refs = sorted(plane_layers, key=lambda r: abs(idx[r] - k))
        ref = refs[0] if refs else None
        if ref is None: continue
        far = abs(idx[ref] - k) > 1
        gaps = collections.defaultdict(float); total = collections.defaultdict(float)
        for f in o.feat[ln]:
            if f['t'] != 'L' or o.nn(f['net']) in power: continue
            L = math.hypot(f['x2'] - f['x1'], f['y2'] - f['y1']); n = max(1, int(L / 0.2))
            total[f['net']] += L; run = 0.0
            for q in range(n + 1):
                x = f['x1'] + (f['x2'] - f['x1']) * q / n; y = f['y1'] + (f['y2'] - f['y1']) * q / n
                if plane_contains(planes[ref], x, y):
                    if run >= min_gap: gaps[f['net']] += run
                    run = 0.0
                else: run += L / n
            if run >= min_gap: gaps[f['net']] += run
        print('  %-12s references %s%s: %d signal nets, %.0f mm routed' % (ln, ref, ' (NOT adjacent)' if far else '', len(total), sum(total.values())))
        for net, g in sorted(gaps.items(), key=lambda t: -t[1])[:25]:
            print('     %-14s %5.1f of %5.1f mm without plane under it' % (o.nn(net), g, total[net]))
    # layer-change return vias
    vias = [f for f in o.feat[o.drill[0]] if f['t'] == 'P']
    gv = [v for v in vias if v['net'] == gnd]
    print('  signal vias with no GND via within 1.5 mm:')
    rows = []
    for v in vias:
        if v['net'] == gnd or o.nn(v['net']) in power: continue
        d = min(math.hypot(v['x'] - g['x'], v['y'] - g['y']) for g in gv)
        if d > 1.5: rows.append((d, o.nn(v['net']), v['x'], v['y']))
    for d, n, x, y in sorted(rows, reverse=True)[:30]: print('     %-14s (%.1f,%.1f) nearest GND via %.2f mm' % (n, x, y, d))
    print('     %d of %d signal vias flagged' % (len(rows), sum(1 for v in vias if v['net'] != gnd and o.nn(v['net']) not in power)))

def ipc_current(width_mm, oz, dT=10, external=True):
    k = 0.048 if external else 0.024
    A = (width_mm/0.0254) * (1.378*oz)   # mil^2
    return k * dT**0.44 * A**0.725

def report(o, argv):
    OL = o.outline
    inside = lambda x, y: OL and OL[0] <= x <= OL[2] and OL[1] <= y <= OL[3]
    if not argv or '--comps' in argv:
        print('=== board ===')
        if OL: print('  outline %.1f x %.1f mm  (X %.1f..%.1f, Y %.1f..%.1f)' % (OL[2]-OL[0], OL[3]-OL[1], OL[0], OL[2], OL[1], OL[3]))
        top = sum(1 for c in o.comps if c['side'] == 'TOP')
        print('  components %d (top %d, bottom %d), nets %d' % (len(o.comps), top, len(o.comps)-top, len(o.nets)-1))
        off = [c['desig'] for c in o.comps if not inside(c['x'], c['y'])]
        print('  outside outline (unplaced): %d %s' % (len(off), ' '.join(sorted(off))))
        print('  copper layers, physical order: %s' % ' > '.join(o.signal))
    if not argv or '--layers' in argv or '--planes' in argv:
        print('\n=== copper per layer ===')
        for ln in o.signal:
            fs = o.feat.get(ln, [])
            L = [f for f in fs if f['t'] == 'L']; S = [f for f in fs if f['t'] == 'S']; P = [f for f in fs if f['t'] == 'P']
            tl = sum(math.hypot(f['x2']-f['x1'], f['y2']-f['y1']) for f in L)
            nets = {o.nn(f['net']) for f in L}
            print('  %-14s lines %4d (%6.0f mm) pads %4d surfaces %2d  nets on lines: %s'
                  % (ln, len(L), tl, len(P), len(S), ', '.join(sorted(nets))[:90]))
            for s in S:
                if s.get('area', 0) > 1:
                    b = s['bbox']
                    print('      surface net=%-10s area %7.0f mm2  bbox %.1f..%.1f x %.1f..%.1f%s'
                          % (o.nn(s['net']), s['area'], b[0], b[2], b[1], b[3], '  (%d holes)' % s['holes'] if s['holes'] else ''))
        for dl in o.drill:
            fs = [f for f in o.feat.get(dl, []) if f['t'] == 'P']
            sizes = defaultdict(int)
            for f in fs: sizes[round(f['w'], 2)] += 1
            print('  %-14s %d holes, diameters(mm): %s' % (dl, len(fs), dict(sorted(sizes.items()))))
    if '--power' in argv:
        want = argv[argv.index('--power')+1:]
        print('\n=== power audit (1 oz outer, 0.5 oz inner assumed) ===')
        for n in want:
            ni = o.net_idx(n)
            if ni is None: print('  %s: not found' % n); continue
            print('  %s' % n)
            for ln in o.signal:
                ext = ln in (o.signal[0], o.signal[-1]); oz = 1.0 if ext else 0.5
                w = defaultdict(float); area = 0.0
                for f in o.feat.get(ln, []):
                    if f['net'] != ni: continue
                    if f['t'] == 'L': w[round(f['w'], 3)] += math.hypot(f['x2']-f['x1'], f['y2']-f['y1'])
                    elif f['t'] == 'S': area += f.get('area', 0)
                for ww, L in sorted(w.items(), key=lambda x: -x[1]):
                    print('     %-14s %5.2f mm (%4.1f mil) x %6.1f mm -> %.2f A @10C, %.2f A @20C'
                          % (ln, ww, ww/0.0254, L, ipc_current(ww, oz, 10, ext), ipc_current(ww, oz, 20, ext)))
                if area: print('     %-14s pour/plane %7.1f mm2' % (ln, area))
            nv = sum(1 for dl in o.drill for f in o.feat.get(dl, []) if f['net'] == ni)
            print('     vias/holes: %d' % nv)
    if '--decouple' in argv:
        ref = argv[argv.index('--decouple')+1]
        c0 = [c for c in o.comps if c['desig'] == ref]
        if c0:
            c0 = c0[0]
            pwr = defaultdict(list)
            for p in c0['pins']:
                n = o.nn(p['net'])
                if n not in ('GND', '$NONE$') and not n.startswith('Net') and any(ch.isdigit() for ch in n) and 'V' in n.upper():
                    pwr[n].append(p)
            cappins = defaultdict(list)
            for c in o.comps:
                if c['desig'].startswith('C') and c is not c0:
                    for p in c['pins']:
                        cappins[p['net']].append((c['desig'], p['x'], p['y'], c['side'], inside(c['x'], c['y'])))
            print('\n=== %s power pins -> nearest same-net capacitor pin ===' % ref)
            for n in sorted(pwr):
                ni = o.net_idx(n); cps = [c for c in cappins[ni] if c[4]]
                print('  %s: %d pins, %d placed caps (%s)' % (n, len(pwr[n]), len({c[0] for c in cps}), ' '.join(sorted({c[0] for c in cps}))))
                for p in sorted(pwr[n], key=lambda p: p['name']):
                    if cps:
                        d, c = min(((math.hypot(p['x']-c[1], p['y']-c[2]), c) for c in cps), key=lambda t: t[0])
                        flag = '' if d <= 3 else ('  <-- far' if d <= 6 else '  <-- NONE NEAR')
                        print('     pin %-5s nearest %-5s %5.2f mm %s%s' % (p['name'], c[0], d, c[3][:3], flag))
                    else: print('     pin %-5s NO CAP ON NET' % p['name'])
    if '--near' in argv:
        k = argv.index('--near'); ref = argv[k+1]; rad = float(argv[k+2]) if len(argv) > k+2 else 10
        c0 = [c for c in o.comps if c['desig'] == ref]
        if c0:
            c0 = c0[0]
            print('\n=== within %.1f mm of %s ===' % (rad, ref))
            for d, c in sorted(((math.hypot(c['x']-c0['x'], c['y']-c0['y']), c) for c in o.comps if c is not c0), key=lambda t: t[0]):
                if d > rad: break
                print('  %6.2f mm  %-6s %-28s %s' % (d, c['desig'], c['part'][:28], c['side']))

    if '--edge' in argv:
        k = argv.index('--edge'); lim = float(argv[k+1]) if len(argv) > k+1 and not argv[k+1].startswith('--') else 0.3
        print('\n=== outer-layer copper closer than %.2f mm to the outline (negative = over the edge) ===' % lim)
        for ln in (o.signal[0], o.signal[-1]):
            for f in o.feat.get(ln, []):
                if f['t'] == 'P':
                    d = min(f['x']-f['w']/2-OL[0], OL[2]-f['x']-f['w']/2, f['y']-f['h']/2-OL[1], OL[3]-f['y']-f['h']/2)
                    if d < lim: print('  %-12s pad  %-22s (%.2f,%.2f) net %-10s %.2f mm' % (ln, f['sym'], f['x'], f['y'], o.nn(f['net']), d))
                elif f['t'] == 'L':
                    d = min(min(x-OL[0], OL[2]-x, y-OL[1], OL[3]-y) for x, y in ((f['x1'], f['y1']), (f['x2'], f['y2']))) - f['w']/2
                    if d < lim: print('  %-12s line w%.2f (%.2f,%.2f)-(%.2f,%.2f) net %-10s %.2f mm' % (ln, f['w'], f['x1'], f['y1'], f['x2'], f['y2'], o.nn(f['net']), d))
    if '--pairs' in argv:
        print('\n=== differential pairs: routed length per layer, P minus N skew ===')
        def netlen(ni):
            r = {}
            for ln in o.signal:
                L = sum(math.hypot(f['x2']-f['x1'], f['y2']-f['y1']) for f in o.feat.get(ln, []) if f['t'] == 'L' and f['net'] == ni)
                if L: r[ln] = round(L, 1)
            return r
        for b in sorted(n[:-2] for n in o.nets if n.endswith('_P') and n[:-2]+'_N' in o.nets):
            lp = netlen(o.net_idx(b+'_P')); ln_ = netlen(o.net_idx(b+'_N'))
            print('  %-10s P %s  N %s  skew %.2f mm' % (b, lp, ln_, sum(lp.values())-sum(ln_.values())))
    if '--return' in argv:
        return_path_report(o)
    if '--check' in argv:
        vias = [(f['x'], f['y'], f['net']) for dl in o.drill for f in o.feat.get(dl, []) if f['t'] == 'P']
        print('\n=== self-check: line endpoints sitting on a via must carry the via net ===')
        for ln in o.signal:
            ok = bad = 0
            for f in o.feat.get(ln, []):
                if f['t'] != 'L': continue
                for x, y in ((f['x1'], f['y1']), (f['x2'], f['y2'])):
                    for vx, vy, vn in vias:
                        if abs(vx-x) < 0.02 and abs(vy-y) < 0.02:
                            ok, bad = (ok+1, bad) if vn == f['net'] else (ok, bad+1); break
            print('  %-12s ok=%d bad=%d%s' % (ln, ok, bad, '  <-- FID mapping broken' if bad else ''))

if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    report(Odb(sys.argv[1]), sys.argv[2:])
