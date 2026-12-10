#!/usr/bin/env python3
"""Build the fabrication zip from an Altium output folder.

The gerbers and drill files are packed EXACTLY as Altium wrote them. The one file this
script generates is the board outline, written fresh from the ODB++ profile, because
Altium's Keep-Out and mechanical layers also carry footprint courtyards and small cutouts
that a fab can read as internal millings.

It also REPORTS small round cutouts left on the outline layer (connector locating pegs and
the like). It does not touch the drill files: a fab mills internal openings with a 1.0 mm
bit and cannot cut a 0.6 mm circle, so those openings must become non-plated pads in the
footprint (pad with a hole, Plated unticked) and be re-exported. Never patch NC files by
hand; the next export would silently drop the change. Pass --move-cutouts only if the user
has explicitly asked for a one-off zip with them drilled.

  build_fab_zip.py "Project Outputs for X" X.tgz out.zip [--max-cutout 1.0] [--move-cutouts]
                   [--vcut x=23.6[:0:53.36]] [--notch=x0,y0,x1,y1 ...]
                   [--rails 5,2,X0,X1 --tabs-bottom x,x.. --tabs-top x,x..]

Panel cuts (JLCPCB, read 2026-11-18 from jlcpcb.com/blog/v-cut-panelization-standards and the capabilities page):
--vcut x=X | y=Y draws a V-score line straight across the whole panel on the outline layer with the text "V-CUT"
beside it outside the board (JLC: "Mark ... V-cut areas 'V-CUT' on the outline layer"; the groove runs edge to edge,
copper >= 0.4 mm from it, 1.0 recommended; a V-cut panel must be >= 70 x 70). --notch x0,y0,x1,y1 cuts a rectangle that
touches the panel edge out of the outline (a routed slot between boards, >= 1.0 wide, 1.6-2 recommended), marked "CNC".
Copper must stay >= 0.2 mm from routed edges. --rails adds SMT rails above and below the boards (JLC: 5 mm tooling
edges, 2 mm tooling holes, 1 mm fiducials 3.85 mm from the panel edges; mouse bites: >= 5 holes of 0.6, tab >= 5 mm):
rails RAIL wide, a GAP milled gap (0: the rails join the boards along a V-groove, --vcut y=..), tabs with 5 holes of 0.6
at 0.95 pitch (their edges on the board edge; none when no --tabs-*), three 2.0 tooling holes 3.85 from the rails' ends
and three fiducials, all in the rails' middle (NPTH appended to the drill file; 1.0 copper on GTL, 2.0 mask opening on GTS,
appended to those Gerbers). This and --vcut / --notch are the only places the script adds to Altium's files; they are
generated every run from the arguments, so a re-export loses nothing.
"""
import sys, os, re, math, zipfile, argparse, glob, collections

def odb_profile(tgz):
    import tarfile, tempfile
    d = tempfile.mkdtemp(); tarfile.open(tgz).extractall(d)
    prof = glob.glob(os.path.join(d, '*', 'steps', '*', 'profile'))[0]
    pts = []
    for l in open(prof, encoding='latin1'):
        l = l.strip()
        if l.startswith(('OB ', 'OS ')): p = l.split(); pts.append((float(p[1]), float(p[2])))
    rout = glob.glob(os.path.join(d, '*', 'steps', '*', 'layers', 'rout', 'features'))
    segs = []
    if rout:
        for l in open(rout[0], encoding='latin1'):
            if l.startswith(('L ', 'A ')):
                p = l.split(); segs.append((float(p[1]), float(p[2]), float(p[3]), float(p[4])))
    return pts, segs

def cutouts(segs, profile_pts, max_size):
    """closed groups of rout segments that are not the board edge, returned as (cx, cy, dia)"""
    xs = [p[0] for p in profile_pts]; ys = [p[1] for p in profile_pts]
    inner = [s for s in segs if min(s[0], s[2]) > min(xs) + 0.5 and max(s[0], s[2]) < max(xs) - 0.5
             and min(s[1], s[3]) > min(ys) + 0.5 and max(s[1], s[3]) < max(ys) - 0.5]
    groups = []
    for s in inner:
        for g in groups:
            if any(abs(s[0]-t[0]) < 1 and abs(s[1]-t[1]) < 1 for t in g): g.append(s); break
        else: groups.append([s])
    out = []
    for g in groups:
        gx = [v for s in g for v in (s[0], s[2])]; gy = [v for s in g for v in (s[1], s[3])]
        w, h = max(gx)-min(gx), max(gy)-min(gy)
        if max(w, h) <= max_size: out.append(((min(gx)+max(gx))/2, (min(gy)+max(gy))/2, round(max(w, h), 2)))   # snap to 0.01 mm: the rout path is the cutter centreline, not an exact circle
    return out

def gerber_outline(pts, keep_cutouts=(), extra=(), loops=None):
    """board edge (or the panel's loops), plus any cutouts we are NOT moving into the drill file, drawn as circles"""
    body = ''
    for pts in (loops or [pts]):
        body += ''.join('X%dY%dD0%d*\r\n' % (round(x*10000), round(y*10000), 1 if i else 2) for i, (x, y) in enumerate(pts))
        if pts[0] != pts[-1]: body += 'X%dY%dD01*\r\n' % (round(pts[0][0]*10000), round(pts[0][1]*10000))   # the ODB profile usually repeats its first point
    import math as _m
    for cx, cy, dia in keep_cutouts:
        r = dia / 2; n = 48
        pts2 = [(cx + r * _m.cos(2 * _m.pi * k / n), cy + r * _m.sin(2 * _m.pi * k / n)) for k in range(n + 1)]
        body += ''.join('X%dY%dD0%d*\r\n' % (round(x * 10000), round(y * 10000), 1 if i else 2) for i, (x, y) in enumerate(pts2))
    for pl in extra:                                     # V-cut lines and the V-CUT / CNC notes
        body += ''.join('X%dY%dD0%d*\r\n' % (round(x * 10000), round(y * 10000), 1 if i else 2) for i, (x, y) in enumerate(pl))
    return ('G04 board outline from the ODB++ profile%s*\r\n%%FSLAX44Y44*%%\r\n%%MOMM*%%\r\n'
            '%%ADD10C,0.1000*%%\r\nD10*\r\nG01*\r\n' % (', plus %d cutouts' % len(keep_cutouts) if keep_cutouts else '')
            + body + 'M02*\r\n')

STROKE = {   # minimal stroke font, 1 x 1.6 cells: lists of polylines
    'V': [[(0, 1.6), (0.5, 0), (1, 1.6)]], '-': [[(0.15, 0.8), (0.85, 0.8)]],
    'C': [[(1, 1.6), (0, 1.6), (0, 0), (1, 0)]], 'U': [[(0, 1.6), (0, 0), (1, 0), (1, 1.6)]],
    'T': [[(0, 1.6), (1, 1.6)], [(0.5, 1.6), (0.5, 0)]], 'N': [[(0, 0), (0, 1.6), (1, 0), (1, 1.6)]],
}

def text_strokes(txt, x, y, h=1.6, vertical=False):
    """polylines of txt at (x, y) (lower left), cell height h; vertical = reading upwards"""
    out, k = [], h / 1.6
    for i, ch in enumerate(txt):
        for pl in STROKE[ch]:
            if vertical: out.append([(x - (py * k), y + (i * 1.4 + px) * k) for px, py in pl])
            else: out.append([(x + (i * 1.4 + px) * k, y + py * k) for px, py in pl])
    return out

def notch_outline(pts, notches):
    """cut rectangles x0,y0,x1,y1 out of the outline where x0 is the panel's left edge (min x); a notch may run up to
    the panel's top edge (it then takes that corner off)"""
    if pts[0] == pts[-1]: pts = pts[:-1]
    xl = min(p[0] for p in pts); ytop = max(p[1] for p in pts)
    for x0, y0, x1, y1 in notches:
        if abs(x0 - xl) > 1e-6: raise SystemExit('notch %s must start at the left edge x %.3f' % ((x0, y0, x1, y1), xl))
    out, n = [], len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if abs(a[0] - xl) < 1e-6 and abs(b[0] - xl) < 1e-6 and b[1] > a[1]:          # the left edge, going up
            out.append(a)
            top_cut = None
            for x0, y0, x1, y1 in sorted(notches, key=lambda r: r[1]):
                if not (a[1] < y0 < b[1] + 1e-6): raise SystemExit('notch %s is not on the left edge' % ((x0, y0, x1, y1),))
                if abs(y1 - ytop) < 1e-6: out += [(xl, y0), (x1, y0)]; top_cut = x1      # runs to the top: corner gone
                else: out += [(xl, y0), (x1, y0), (x1, y1), (xl, y1)]
            if top_cut is None: continue
            out.append((top_cut, ytop))
            j = (i + 1) % n                                                         # skip the old top-left corner
            assert abs(pts[j][0] - xl) < 1e-6 and abs(pts[j][1] - ytop) < 1e-6
            pts = pts[:j] + pts[j + 1:] if j else pts[1:]
            out += [p for p in pts[i + 1:]] if j else []
            return out + [out[0]]
        else:
            out.append(a)
    return out + [out[0]]

def _pip(x, y, poly):
    inside, n = False, len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1): inside = not inside
    return inside

def union_loops(polys, rects):
    """outline loops of the union of rectilinear polygons and rectangles (x0, y0, x1, y1), material on the left of each
    loop (outer boundary counter-clockwise, holes clockwise). Coordinates are compressed to the shapes' own x / y values,
    so every cell is wholly inside or outside."""
    xs = sorted({round(p[0], 4) for pl in polys for p in pl} | {round(v, 4) for r in rects for v in (r[0], r[2])})
    ys = sorted({round(p[1], 4) for pl in polys for p in pl} | {round(v, 4) for r in rects for v in (r[1], r[3])})
    fill = {}
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            fill[i, j] = any(_pip(cx, cy, pl) for pl in polys) or any(r[0] < cx < r[2] and r[1] < cy < r[3] for r in rects)
    f = lambda i, j: fill.get((i, j), False)
    edges = collections.defaultdict(list)                # directed boundary edges, material on the left
    for (i, j), v in fill.items():
        if not v: continue
        if not f(i, j - 1): edges[(i, j)].append((i + 1, j))                  # bottom edge, going +x
        if not f(i + 1, j): edges[(i + 1, j)].append((i + 1, j + 1))          # right edge, going +y
        if not f(i, j + 1): edges[(i + 1, j + 1)].append((i, j + 1))          # top edge, going -x
        if not f(i - 1, j): edges[(i, j + 1)].append((i, j))                  # left edge, going -y
    loops = []
    while edges:
        start = next(iter(edges)); loop = [start]; cur = start
        while True:
            outs = edges[cur]; b = outs.pop()
            if not outs: del edges[cur]
            if b == start: break
            loop.append(b); cur = b
        pts = [(xs[i], ys[j]) for i, j in loop]
        clean = []                                       # drop points in the middle of straight runs
        for k, pt in enumerate(pts):
            a, c = pts[k - 1], pts[(k + 1) % len(pts)]
            if not ((a[0] == pt[0] == c[0]) or (a[1] == pt[1] == c[1])): clean.append(pt)
        loops.append(clean + [clean[0]])
    return loops

def panel_rails(prof, rail, gap, span, tabs_bottom, tabs_top, tab_w, grow_bottom=0.0, polys=None):
    """rails above and below the boards: (outline loops, mouse-bite holes, tooling holes, fiducials)"""
    allp = [q for pl in polys for q in pl] if polys else prof
    py0, py1 = min(p[1] for p in allp), max(p[1] for p in allp)
    x0, x1 = span
    rects = []
    if grow_bottom:                                     # a strip of plain board under the boards' bottom edge (moves the groove off the copper)
        rects.append((min(p[0] for p in prof), py0 - grow_bottom, max(p[0] for p in prof), py0)); py0 -= grow_bottom
    rects += [(x0, py0 - gap - rail, x1, py0 - gap), (x0, py1 + gap, x1, py1 + gap + rail)]
    rects += [(x - tab_w / 2, py0 - gap, x + tab_w / 2, py0) for x in tabs_bottom]
    rects += [(x - tab_w / 2, py1, x + tab_w / 2, py1 + gap) for x in tabs_top]
    loops = union_loops(polys or [[(x, y) for x, y in prof[:-1]]], rects)
    bites = []                                          # 5 x 0.6 at 0.95 pitch, edges on the board edge (centres 0.3 into the tab)
    for xs, yc in ((tabs_bottom, py0 - 0.3), (tabs_top, py1 + 0.3)):
        for x in xs: bites += [(x + (k - 2) * 0.95, yc, 0.6) for k in range(5)]
    yb, yt = py0 - gap - rail / 2, py1 + gap + rail / 2          # rail middles: 1.5 mm from a V-groove and from the edge (5 mm rail)
    tooling = [(x0 + 3.85, yb, 2.0), (x1 - 3.85, yb, 2.0), (x0 + 3.85, yt, 2.0)]
    fiducials = [(x0 + 10.0, yb), (x1 - 10.0, yb), (x1 - 10.0, yt)]
    return loops, bites, tooling, fiducials

def add_fiducials(gerber_text, pts, dia):
    """flash dia circles at pts on a 4.4 mm Gerber (copper: 1.0, solder mask: 2.0 opening), dark polarity"""
    t = gerber_text.rstrip()
    assert t.endswith('M02*'), 'Gerber does not end with M02*'
    add = '%%ADD998C,%.4f*%%\r\n%%LPD*%%\r\nD998*\r\n' % dia + ''.join('X%dY%dD03*\r\n' % (round(x * 10000), round(y * 10000)) for x, y in pts)
    return t[:-4] + 'G04 rail fiducials (build_fab_zip.py --rails)*\r\n' + add + 'M02*\r\n'

def _lz(v):
    """4.4 leading-zero drill coordinate: the sign, then always 8 digits (-0.3 -> -00003000; '%08d' gave -0003000 = -3.0)"""
    n = round(v * 10000); return ('-' if n < 0 else '') + '%08d' % abs(n)

def add_npth(drill_text, holes):
    """append holes (x, y, dia) to the NON_PLATED section of an Altium 4:4 metric drill file"""
    t = drill_text.replace('\r\n', '\n')
    tools = {int(m.group(1)): (float(m.group(2))) for m in re.finditer(r'T(\d+)F\d+S\d+C([\d.]+)', t)}
    npth = t.index(';TYPE=NON_PLATED') if ';TYPE=NON_PLATED' in t else None
    if npth is None: raise SystemExit('drill file has no NON_PLATED section; export it from Altium first')
    by_dia = collections.defaultdict(list)
    for x, y, d in holes: by_dia[round(d, 4)].append((x, y))
    hdr, body = t.split('%\n', 1)
    nxt = max(tools) + 1
    for d, hs in sorted(by_dia.items()):
        hdr += 'T%02dF00S00C%.4f\n' % (nxt, d)
        body += 'T%02d\n' % nxt + ''.join('X%sY%s\n' % (_lz(x), _lz(y)) for x, y in hs)
        nxt += 1
    body = body.replace('M30\n', '') + 'M30\n'
    return (hdr + '%\n' + body).replace('\n', '\r\n')

def tile_gerber(text, offs):
    """the drawing of an Altium 4.4 mm Gerber repeated at each (dx, dy) of offs: header once, the body per copy with
    both coordinates written out (modal X / Y would carry the previous copy's offset), dark polarity and linear
    interpolation set again at each copy's start. Arc centres (I / J) are relative and stay."""
    t = text.replace('\r\n', '\n')
    assert '%FSLAX44Y44*%' in t and '%MOMM*%' in t, 'not an Altium 4.4 mm Gerber'
    lines = t.split('\n'); start = None; in_param = False
    for i, l in enumerate(lines):
        if in_param: in_param = not l.rstrip().endswith('%'); continue
        if l.startswith('%'): in_param = not (len(l) > 1 and l.rstrip().endswith('%')); continue
        if l.startswith('G04') or l in ('', 'G01*', 'G75*', 'G71*', 'G70*', 'G90*'): continue
        start = i; break
    end = lines.index('M02*')
    body = lines[start:end]
    assert not any(l.startswith(('%AD', '%AM')) for l in body), 'aperture defined inside the drawing'
    rx = re.compile(r'^(G0[123])?(?:X(-?\d+))?(?:Y(-?\d+))?(.*)$')
    out = lines[:start]
    for dx, dy in offs:
        out += ['G04 copy at %+.4f %+.4f*' % (dx, dy), '%LPD*%', 'G01*']
        cx = cy = 0; ox, oy = round(dx * 10000), round(dy * 10000)
        for l in body:
            m = rx.match(l)
            if l.startswith(('G04', '%')) or not m or (m.group(2) is None and m.group(3) is None): out.append(l); continue
            if m.group(2) is not None: cx = int(m.group(2))
            if m.group(3) is not None: cy = int(m.group(3))
            out.append('%sX%dY%d%s' % (m.group(1) or '', cx + ox, cy + oy, m.group(4)))
    return '\r\n'.join(out + ['M02*', ''])

def _lzread(s):
    """4.4 leading-zero drill coordinate (trailing zeros left out) -> mm"""
    neg = s.startswith('-'); d = s.lstrip('-').ljust(8, '0'); return (-1 if neg else 1) * int(d) / 10000

def tile_drill(text, offs):
    """an Altium 4:4 metric LZ drill file (holes or G85-free slot moves) repeated at each (dx, dy) of offs"""
    t = text.replace('\r\n', '\n')
    assert 'METRIC,LZ' in t and ';FILE_FORMAT=4:4' in t, 'not an Altium 4:4 metric LZ drill file'
    hdr, body = t.split('%\n', 1)
    body = [l for l in body.split('\n') if l and l not in ('M30', 'M17')]
    rx = re.compile(r'^(G0[01])?(?:X(-?\d+))?(?:Y(-?\d+))?$')
    out = []
    for dx, dy in offs:
        cx = cy = 0.0
        for l in body:
            m = rx.match(l)
            if not m or (m.group(2) is None and m.group(3) is None): out.append(l); continue
            if m.group(2) is not None: cx = _lzread(m.group(2))
            if m.group(3) is not None: cy = _lzread(m.group(3))
            out.append('%sX%sY%s' % (m.group(1) or '', _lz(cx + dx), _lz(cy + dy)))
    tail = (['M17'] if 'M17\n' in t else []) + ['M30', '']
    return (hdr + '%\n' + '\n'.join(out + tail)).replace('\n', '\r\n')

def panel_place_files(pnp, bom, offs):
    """JLCPCB CPL + BOM for a customer panel: every part once per copy, designators D_1 .. D_n (copy order = offs)"""
    import csv
    rows = list(csv.reader(open(pnp, encoding='utf-8-sig')))
    out = [rows[0]]
    for k, (dx, dy) in enumerate(offs, 1):
        for r in rows[1:]:
            x, y = float(r[1].replace('mm', '')), float(r[2].replace('mm', ''))
            out.append([r[0] + '_%d' % k, '%.4fmm' % (x + dx), '%.4fmm' % (y + dy)] + r[3:])
    b = list(csv.reader(open(bom, encoding='utf-8-sig')))
    bo = [b[0]] + [[r[0], ','.join('%s_%d' % (d.strip(), k) for k in range(1, len(offs) + 1) for d in r[1].split(',') if d.strip())] + r[2:] for r in b[1:]]
    for src, data in ((pnp, out), (bom, bo)):
        dst = src[:-4] + '_panel.csv'
        with open(dst, 'w', newline='', encoding='utf-8') as f: csv.writer(f).writerows(data)
        print('wrote %s (%d rows)' % (dst, len(data) - 1))

def vcut_pieces(axis, val, a, b, loops):
    """a V-cut line from a to b at x (axis 'x') or y = val, left out where it would lie on an outline edge: a slot ending
    on a copy's edge must stay a closed loop of its own (the line drawn over its end merged with it, 2026-11-18)"""
    cover = []
    for lp in loops:
        for (x1, y1), (x2, y2) in zip(lp, lp[1:] + lp[:1]):
            if axis == 'x' and abs(x1 - val) < 1e-6 and abs(x2 - val) < 1e-6: cover.append(tuple(sorted((y1, y2))))
            if axis == 'y' and abs(y1 - val) < 1e-6 and abs(y2 - val) < 1e-6: cover.append(tuple(sorted((x1, x2))))
    out, cur = [], a
    for c0, c1 in sorted(cover):
        if c1 <= cur or c0 >= b: continue
        if c0 > cur: out.append((cur, c0))
        cur = max(cur, c1)
    if cur < b: out.append((cur, b))
    return [[(val, p), (val, q)] if axis == 'x' else [(p, val), (q, val)] for p, q in out]

def add_npth_slots(drill_text, routes, dia):
    """routed slots ((x0, y0), (x1, y1)) of width dia in the NON_PLATED section of an Altium 4:4 metric slot file
    (Altium's own route form: G00 to the start, M15 tool down, G01 to the end, M16 tool up)"""
    t = drill_text.replace('\r\n', '\n')
    assert ';TYPE=NON_PLATED' in t, 'slot file has no NON_PLATED section'
    hdr, body = t.split('%\n', 1)
    nxt = max(int(m) for m in re.findall(r'T(\d+)F\d+S\d+C', hdr)) + 1
    hdr = hdr.rstrip('\n') + '\nT%02dF00S00C%.4f\n' % (nxt, dia)
    tail = [l for l in ('M17', 'M30') if l + '\n' in body]
    for l in tail: body = body.replace(l + '\n', '')
    body += 'T%02d\n' % nxt + ''.join('G00X%sY%s\nM15\nG01X%sY%s\nM16\n' % (_lz(a[0]), _lz(a[1]), _lz(b[0]), _lz(b[1])) for a, b in routes)
    return (hdr + '%\n' + body + '\n'.join(tail) + '\n').replace('\n', '\r\n')

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('outdir'); ap.add_argument('tgz'); ap.add_argument('zip')
    ap.add_argument('--max-cutout', type=float, default=1.0); ap.add_argument('--board', default='MIFA'); ap.add_argument('--move-cutouts', action='store_true', help='one-off: also drill the small cutouts as NPTH instead of only reporting them')
    ap.add_argument('--vcut', action='append', default=[], help='x=X[:Y0:Y1] or y=Y[:X0:X1]: V-score straight across the panel (ends where it meets a routed edge)')
    ap.add_argument('--notch', action='append', default=[], help='x0,y0,x1,y1: routed rectangle touching the panel edge')
    ap.add_argument('--rails', help='RAIL,GAP,X0,X1: rails RAIL wide above and below the boards, GAP milled, spanning X0..X1')
    ap.add_argument('--tabs-bottom', default='', help='x,x,..: tab centres to the lower rail (5 mm, 5 mouse bites)')
    ap.add_argument('--tabs-top', default='', help='x,x,..: tab centres to the upper rail')
    ap.add_argument('--repeat', help='NX,NY: customer panel of NX x NY copies of the unit (pitch = the unit outline), V-cuts at the copies\' edges, the unit --vcut lines repeated across the whole panel')
    ap.add_argument('--panel-place', help='PNP.csv,BOM.csv: with --repeat, also write PNP_panel.csv / BOM_panel.csv (every part once per copy)')
    ap.add_argument('--slot-vcut-clear', type=float, default=0.5, help='MM: slot edges stay this far from a V-cut line (user: no holes in the V-cut area); the board left there is a bridge snapped by hand')
    ap.add_argument('--slot-perf-clear', type=float, help='MM: the same for a slot end on a --perf line (e.g. -0.2: the slot runs 0.2 past the line so the board breaks there); default --slot-vcut-clear')
    ap.add_argument('--nc-slots', type=float, default=0.0, help='DIA: each --notch becomes a non-plated routed slot of this width in the slot drill file (centre line along the notch, rounded ends; open end run to the panel edge) instead of an outline cut: JLCPCB\'s viewer ignores holes inside the outline (2026-11-18)')
    ap.add_argument('--cheese', help='DIA,WEB: each --notch becomes a row of non-plated DIA holes along its middle, WEB mm of board left between neighbours (snapped by hand; holes always show in the fab\'s viewer), first and last hole tangent to the notch ends')
    ap.add_argument('--perf', action='append', default=[], help='x=X:Y0:Y1,DIA,WEB[,LO:HI ...] (or y=..): LO:HI = no hole centre in that range (copper beside the line; its ends are holes); a break line of non-plated DIA holes ("cheese") centred on the line, WEB of board between holes and at both ends; holes that would reach a --notch band (+0.25) are left out. For a unit too small to V-cut (JLCPCB: 70 x 70)')
    ap.add_argument('--grow-bottom', type=float, default=0.0, help='MM: plain board strip added under the boards (the lower groove moves down by it)')
    a = ap.parse_args()
    prof, segs = odb_profile(a.tgz)
    extra = []
    if a.notch and not (a.nc_slots or a.cheese):
        prof = notch_outline(prof, [tuple(float(v) for v in n.split(',')) for n in a.notch])
    loops = bites = tooling = fids = None
    if a.grow_bottom and (a.repeat or not a.rails):                  # no rails: the strip joins the boards' own outline (copper off the edge JLCPCB cuts)
        y0 = min(p[1] for p in prof)
        prof = union_loops([prof], [(min(p[0] for p in prof), y0 - a.grow_bottom, max(p[0] for p in prof), y0)])[0]
    offs = [(0.0, 0.0)]; unit = None
    if a.repeat:
        nx, ny = (int(v) for v in a.repeat.split(','))
        ux0, uy0 = min(p[0] for p in prof), min(p[1] for p in prof); ux1, uy1 = max(p[0] for p in prof), max(p[1] for p in prof)
        upx, upy = ux1 - ux0, uy1 - uy0; unit = (ux0, uy0, upx, upy, nx, ny)
        offs = [(i * upx, j * upy) for j in range(ny) for i in range(nx)]
        polys = [[(x + dx, y + dy) for x, y in prof[:-1]] for dx, dy in offs]
        print('repeat: %d x %d copies of %.2f x %.2f' % (nx, ny, upx, upy))
    if a.rails:
        rw, gp, rx0, rx1 = (float(v) for v in a.rails.split(','))
        tb = [float(v) for v in a.tabs_bottom.split(',') if v]; tt = [float(v) for v in a.tabs_top.split(',') if v]
        if a.repeat: rx0, rx1 = ux0, ux0 + nx * upx                   # rails along the whole panel
        loops, bites, tooling, fids = panel_rails(prof, rw, gp, (rx0, rx1), tb, tt, 5.0, 0.0 if a.repeat else a.grow_bottom,
                                                  polys=polys if a.repeat else None)
        print('rails: %d outline loops, %d mouse bites, %d tooling holes, %d fiducials' % (len(loops), len(bites), len(tooling), len(fids)))
    elif a.repeat:
        loops = union_loops(polys, [])
        print('panel: %d outline loops' % len(loops))
    allpts = [p for l in (loops or [prof]) for p in l]
    px0, px1 = min(p[0] for p in allpts), max(p[0] for p in allpts); py0, py1 = min(p[1] for p in allpts), max(p[1] for p in allpts)
    vcuts = list(a.vcut)
    if a.repeat:                                     # unit lines repeated, full panel length; copies' edges; rail joints
        vcuts = ['x=%r' % (float(v.split('=')[1].split(':')[0]) + i * upx) for v in a.vcut if v.startswith('x') for i in range(nx)]
        vcuts += ['y=%r' % (float(v.split('=')[1].split(':')[0]) + j * upy) for v in a.vcut if v.startswith('y') for j in range(ny)]
        vcuts += ['x=%r' % (ux0 + i * upx) for i in range(1, nx)] + ['y=%r' % (uy0 + j * upy) for j in range(1, ny)]
        if a.rails and gp == 0: vcuts += ['y=%r' % uy0, 'y=%r' % (uy0 + ny * upy)]
    for v in vcuts:
        k, rest = v.split('='); f = [float(t) for t in rest.split(':')]; val = f[0]
        if k == 'x':
            ya, yb = (f[1], f[2]) if len(f) == 3 else (py0, py1)       # ends: where the panel has material on both sides
            extra += vcut_pieces('x', val, ya, yb, loops or [prof]); extra += text_strokes('V-CUT', val + 1.0, py0 - 2.6)
        else:
            xa, xb = (f[1], f[2]) if len(f) == 3 else (px0, px1)
            extra += vcut_pieces('y', val, xa, xb, loops or [prof]); extra += text_strokes('V-CUT', px1 + 1.0, val - 0.8)
    for n in ([] if (a.nc_slots or a.cheese) else a.notch):
        x0, y0, x1, y1 = (float(v) for v in n.split(','))
        for dy in sorted({o[1] for o in offs}):
            extra += text_strokes('CNC', px0 - 5.2, dy + (y0 + min(y1, y0 + 2.0)) / 2 - 0.8)      # beside the panel, at the slot's mouth
    if vcuts or a.notch:
        print('panel: %.2f x %.2f mm%s' % (px1 - px0, py1 - py0, '' if (px1 - px0 >= 70 and py1 - py0 >= 70) or not a.vcut else
              '  WARNING: JLCPCB wants a V-cut panel >= 70 x 70'))
    print('V-cuts: %s' % ' '.join(v for v in vcuts))
    holes = cutouts(segs, prof, a.max_cutout)
    print('board outline: %d points, %.2f x %.2f mm' % (len(prof), max(p[0] for p in prof)-min(p[0] for p in prof), max(p[1] for p in prof)-min(p[1] for p in prof)))
    if holes:
        print('SMALL CUTOUTS ON THE OUTLINE LAYER (cannot be milled, a router bit is 1.0 mm):')
        for x, y, d in holes: print('   %.3f, %.3f  dia %.2f mm' % (x, y, d))
        print('   fix in the footprint: pad with a %.2f mm hole, Plated unticked, pad size = hole; then re-export.' % holes[0][2])
        if not a.move_cutouts: print('   left in the outline file as they are (--move-cutouts would drill them instead).')
    else:
        print('no small cutouts on the outline layer')
    gko = gerber_outline(prof, [] if a.move_cutouts else holes, extra, loops)
    drill = open(os.path.join(a.outdir, '%s-RoundHoles.TXT' % a.board), encoding='latin1').read()
    if a.repeat: drill = tile_drill(drill, offs)
    drill_new = add_npth(drill, holes) if (holes and a.move_cutouts) else drill
    if a.rails: drill_new = add_npth(drill_new, bites + tooling)
    perf_c = a.slot_vcut_clear if a.slot_perf_clear is None else a.slot_perf_clear
    perf_x = [float(sp.split(',')[0].split('=')[1].split(':')[0]) for sp in a.perf if sp.startswith('x=')]      # unit coordinates
    end_clear = lambda xe: perf_c if any(abs(xe - v) <= 1.0 for v in perf_x) else a.slot_vcut_clear       # an end on a perf line or a V-cut
    def spread(fixed, pitch, gaps=()):
        """hole centres from sorted fixed points (ends, junctions, keep-out ends), each gap split into equal steps >= pitch
        (web >= the set web); a gap that is a keep-out (lo, hi) gets no hole inside"""
        out = [fixed[0]]
        for p, q in zip(fixed, fixed[1:]):
            if any(abs(p - lo) < 1e-9 and abs(q - hi) < 1e-9 for lo, hi in gaps): out.append(q); continue
            n = max(1, math.floor((q - p) / pitch + 1e-9)); out += [p + (q - p) * i / n for i in range(1, n + 1)]
        return out
    def report(name, cs, dia):
        webs = [b - a - dia for a, b in zip(cs, cs[1:])]
        print('%s: %d holes of %.2f, webs %.2f .. %.2f mm' % (name, len(cs), dia, min(webs), max(webs)))
    holes_p, joints = [], {}                         # cheese rows that end on a perf line: one shared hole there (user 2026-11-20)
    if a.cheese:
        cd, cweb = (float(v) for v in a.cheese.split(','))
        for n in a.notch:
            x0, y0, x1, y1 = (float(v) for v in n.split(','))
            jx = [v for v in perf_x if abs(x1 - v) <= 1.0]
            ya = (y0 + y1) / 2
            xb = jx[0] if jx else x1 - a.slot_vcut_clear - cd / 2
            if jx: joints.setdefault(jx[0], []).append(ya)
            xs = spread([x0 + a.slot_vcut_clear + cd / 2, xb], cd + cweb)       # 0.5 of board at the outer end: the panel edge or a copy's V-cut
            if jx: xs = xs[:-1]                                                  # the joint hole comes with the perf line
            report('cheese row y %.2f' % ya, xs + ([xb] if jx else []), cd)
            holes_p += [(x, ya, cd) for x in xs]
    for spec in a.perf:
        line, dia, web, *keep = spec.split(','); dia, web = float(dia), float(web)
        k, rest = line.split('='); val, c0, c1 = (float(t) for t in rest.split(':'))
        gaps = [tuple(float(t) for t in g.split(':')) for g in keep]   # LO:HI: no hole centre between (copper beside the line)
        gaps = [(lo, max(hi, lo + dia + web)) for lo, hi in gaps]       # a keep-out shorter than one step: its far hole one step on
        fixed = sorted([c0 + web + dia / 2, c1 - web - dia / 2] + (joints.get(val, []) if k == 'x' else []) + [v for g in gaps for v in g])
        cs = spread(fixed, dia + web, gaps)
        pts = [((val, c) if k == 'x' else (c, val)) for c in cs]
        if not a.cheese:                             # slots or outline notches: no perf hole within 0.25 of their band
            bands = [tuple(float(v) for v in n.split(',')) for n in a.notch]
            pts = [(x, y) for x, y in pts if not any(bx0 - 0.25 < x + dia / 2 and x - dia / 2 < bx1 + 0.25 and
                                                     by0 - 0.25 < y + dia / 2 and y - dia / 2 < by1 + 0.25 for bx0, by0, bx1, by1 in bands)]
        report('perf %s' % line, [y if k == 'x' else x for x, y in pts], dia); holes_p += [(x, y, dia) for x, y in pts]
    if holes_p: drill_new = add_npth(drill_new, [(x + dx, y + dy, d) for x, y, d in holes_p for dx, dy in offs])
    names = ['GTL', 'G1', 'G2', 'G3', 'G4', 'GBL', 'GTS', 'GBS', 'GTO', 'GBO', 'GTP', 'GBP']
    with zipfile.ZipFile(a.zip, 'w', zipfile.ZIP_DEFLATED) as z:
        for n in names:
            f = os.path.join(a.outdir, '%s.%s' % (a.board, n))
            if n.startswith('G') and n[1:].isdigit() and not os.path.exists(f): continue      # inner layers: only those the board has
            g = open(f, encoding='latin1').read()
            if a.repeat: g = tile_gerber(g, offs)
            if fids and n in ('GTL', 'GTS'): g = add_fiducials(g, fids, 1.0 if n == 'GTL' else 2.0)
            if g == open(f, encoding='latin1').read(): z.write(f, '%s.%s' % (a.board, n))
            else: z.writestr('%s.%s' % (a.board, n), g)
        z.writestr('%s.GKO' % a.board, gko)
        z.writestr('%s-RoundHoles.TXT' % a.board, drill_new)
        slots = os.path.join(a.outdir, '%s-SlotHoles.TXT' % a.board)
        if os.path.exists(slots):
            st = open(slots, encoding='latin1').read()
            if a.repeat: st = tile_drill(st, offs)
            if a.nc_slots:
                r = a.nc_slots / 2; routes = []
                for n in a.notch:
                    x0, y0, x1, y1 = (float(v) for v in n.split(','))
                    assert abs((y1 - y0) - a.nc_slots) < 1e-6, 'notch %s is not %.2f high' % (n, a.nc_slots)
                    for dx, dy in offs:
                        cl = end_clear
                        xa = x0 + dx if abs(x0 + dx - px0) < 1e-6 else x0 + dx + r + cl(x0)     # open end on the panel edge: run to it
                        routes.append(((xa, y0 + dy + r), (x1 + dx - r - cl(x1), y0 + dy + r)))
                st = add_npth_slots(st, routes, a.nc_slots)
                print('NC slots: %d of %.2f mm (non-plated, rounded ends)' % (len(routes), a.nc_slots))
            if st == open(slots, encoding='latin1').read(): z.write(slots, '%s-SlotHoles.TXT' % a.board)
            else: z.writestr('%s-SlotHoles.TXT' % a.board, st)
        elif a.nc_slots: raise SystemExit('no slot drill file from Altium to add the NC slots to')
    if a.repeat and a.panel_place: panel_place_files(*a.panel_place.split(','), offs)
    # verify
    with zipfile.ZipFile(a.zip) as z:
        d = z.read('%s-RoundHoles.TXT' % a.board).decode('latin1').replace('\r\n', '\n')
        tools = re.findall(r'T(\d+)F\d+S\d+C([\d.]+)', d)
        secs = {}
        cur = None
        for l in d.split('\n'):
            m = re.match(r';TYPE=(\w+)', l)
            if m: cur = m.group(1)
            m = re.match(r'T(\d+)F', l)
            if m: secs[m.group(1)] = cur
        print('drill tools now: %s' % [(t, dia, secs.get(t)) for t, dia in tools])
        print('zip contents: %s' % ' '.join(z.namelist()))

if __name__ == '__main__': main()
