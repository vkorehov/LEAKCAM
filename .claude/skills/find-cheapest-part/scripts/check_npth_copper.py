"""Smallest copper distance to every non-plated hole of one size in a built fab zip (ODB++ copper; pads as stored,
ODB keeps them unrotated). Usage: check_npth_copper.py BOARD.tgz FAB.zip [DIA=1.0]. Prints the worst per hole line/row
and every hole closer than 0.2 mm (JLCPCB: copper >= 0.2 from drilled edges)."""
import sys, re, math, zipfile, os
sys.path.insert(0, os.path.expanduser('~/.claude/skills/analyze-altium-pcb/scripts'))
from odbpp import Odb
o = Odb(sys.argv[1]); dia = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
z = zipfile.ZipFile(sys.argv[2]); t = z.read([n for n in z.namelist() if n.endswith('RoundHoles.TXT')][0]).decode('latin1')
def lz(v):
    neg = v.startswith('-'); v = v.lstrip('-'); v = (v + '0' * 8)[:8]; return (-1 if neg else 1) * int(v) / 1e4
tools, cur, last, H = {}, None, (0, 0), []
for ln in t.splitlines():
    m = re.match(r'T(\d+)F\d+S\d+C([\d.]+)', ln)
    if m: tools[m[1]] = float(m[2]); continue
    m = re.match(r'T(\d+)$', ln)
    if m: cur = m[1]; continue
    m = re.match(r'(?:X(-?\d+))?(?:Y(-?\d+))?$', ln)
    if m and cur and (m[1] or m[2]):
        p = (lz(m[1]) if m[1] else last[0], lz(m[2]) if m[2] else last[1]); last = p
        if abs(tools[cur] - dia) < 1e-3: H.append(p)
def seg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1; L = dx * dx + dy * dy
    u = 0 if L == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L))
    return math.hypot(px - x1 - u * dx, py - y1 - u * dy)
near = {}
for L in o.signal:
    for f in o.feat[L]:
        for (hx, hy) in H:
            if f['t'] in 'LA': d = seg(hx, hy, f['x1'], f['y1'], f['x2'], f['y2']) - f['w'] / 2
            elif f['t'] == 'P':
                d = (math.hypot(max(abs(hx - f['x']) - f['w'] / 2, 0), max(abs(hy - f['y']) - f['h'] / 2, 0)) if f['h']
                     else math.hypot(hx - f['x'], hy - f['y']) - f['w'] / 2)
            elif f['t'] == 'S':
                d = min(seg(hx, hy, *a, *b) for poly in f['polys'] for lp in [poly['outer'][:-1]] for a, b in zip(lp, lp[1:] + lp[:1]))
            else: continue
            d -= dia / 2
            if d < near.get((hx, hy), (9,))[0]: near[(hx, hy)] = (d, L, f['t'], o.nn(f['net']))
print('%d holes of %.2f; worst %.3f mm' % (len(H), dia, min(v[0] for v in near.values())))
for (hx, hy), v in sorted(near.items(), key=lambda kv: kv[1][0])[:5]: print('  %.3f mm  hole (%.2f, %.2f)  %s %s %s' % ((v[0], hx, hy) + v[1:]))
bad = [k for k, v in near.items() if v[0] < 0.2]
print('holes under 0.2 mm from copper:', len(bad)); sys.exit(1 if bad else 0)
