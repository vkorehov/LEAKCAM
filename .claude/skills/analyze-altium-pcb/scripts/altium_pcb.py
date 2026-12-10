#!/usr/bin/env python3
"""Read an Altium .PcbDoc without Altium and report on placement, routing and power.

Usage:
  altium_pcb.py FILE.PcbDoc                 # full report
  altium_pcb.py FILE.PcbDoc --comps         # component placement
  altium_pcb.py FILE.PcbDoc --layers        # copper usage per layer
  altium_pcb.py FILE.PcbDoc --power VBAT 0V8 1V1   # width/via/current audit for nets
  altium_pcb.py FILE.PcbDoc --net GND       # every primitive on a net
  altium_pcb.py FILE.PcbDoc --near U3 500   # what sits within 500 mil of a part

Needs 7z (p7zip) to unpack the OLE compound file.

BINARY FORMAT NOTES (each one cost a wrong answer the first time, 2026-09-11):
  * all coordinates are int32 in 1/10000 mil; divide by 10000 for mil, *0.0254 for mm
  * layer ids: 1=Top, 2..31=Mid-Layer 1..30, 32=Bottom, 33+=overlay/paste/mech.
    A 6-layer board uses 1,2,3,4,5,32 -- NOT 1..6.
  * Nets6 / Components6 / Polygons6 are TEXT records: u32 little-endian length
    then that many bytes of "|KEY=VALUE|..." (same encoding as .SchDoc)
  * Components6 X/Y are text with a "mil" suffix; the designator is SOURCEDESIGNATOR
  * Tracks6 / Vias6 are BINARY records: u8 type + u32 length + payload
      track payload: layer u8@0, net u16@3, component u16@7,
                     x1,y1,x2,y2,width i32@13,17,21,25,29
      via payload:   net u16@3, x,y,dia,hole i32@13,17,21,25,
                     start layer u8@29, end layer u8@30
  * Pads6 records are u8 type + [u32 len + name] + THREE more length-prefixed
    blocks + u32 len + payload + a TRAILER whose size depends on the Altium save:
    either 4 bytes, or a length-prefixed per-layer size array (651 bytes seen).
    Probe it by checking where the next 0x02 lands, else the parser stops after
    one pad and every distance you compute afterwards is wrong.
      pad payload: layer u8@0, net u16@3, component u16@7,
                   x,y,xsize,ysize i32@13,17,21,25
  * net index 65535 means "no net"; otherwise it indexes Nets6 in order
"""
import struct, sys, os, math, subprocess, tempfile
from collections import defaultdict

MIL = 10000.0
LAYER = {1:'L1 Top', 32:'L6 Bottom'}
for i in range(2, 32):
    LAYER[i] = 'L%d Mid%d' % (i, i-1)

def unpack(path):
    tmp = tempfile.mkdtemp(prefix='pcb_')
    r = subprocess.run(['7z','x','-y','-o'+tmp,path], capture_output=True)
    if not os.path.isdir(os.path.join(tmp,'Nets6')):
        sys.exit('could not unpack (install p7zip): '+r.stderr.decode()[:200])
    return tmp

def kv(s):
    d = {}
    for p in s.split('|'):
        if '=' in p:
            k, v = p.split('=', 1); d[k.upper()] = v
    return d

def mil(s):
    return float(s[:-3]) if s.endswith('mil') else float(s or 0)

class Pcb:
    def __init__(self, path):
        self.d = unpack(path)
        self.nets = [kv(t).get('NAME','?') for t in self._text('Nets6')]
        self.comps = []
        for t in self._text('Components6'):
            c = kv(t)
            self.comps.append({'desig': c.get('SOURCEDESIGNATOR', c.get('NAME','?')),
                               'x': mil(c.get('X','0mil')), 'y': mil(c.get('Y','0mil')),
                               'layer': c.get('LAYER','?'), 'pat': c.get('PATTERN','?'),
                               'rot': c.get('ROTATION','0')})
        self.polys = [kv(t) for t in self._text('Polygons6')]
        self.tracks, self.vias, self.pads = [], [], []
        for p in self._bin('Tracks6', 0x04):
            if len(p) < 33: continue
            x1,y1,x2,y2,w = struct.unpack_from('<iiiii', p, 13)
            self.tracks.append({'layer': p[0], 'net': struct.unpack_from('<H',p,3)[0],
                                'x1':x1/MIL,'y1':y1/MIL,'x2':x2/MIL,'y2':y2/MIL,'w':w/MIL})
        for p in self._bin('Vias6', 0x03):
            if len(p) < 31: continue
            x,y,dia,hole = struct.unpack_from('<iiii', p, 13)
            self.vias.append({'net': struct.unpack_from('<H',p,3)[0],'x':x/MIL,'y':y/MIL,
                              'dia':dia/MIL,'hole':hole/MIL,'l1':p[29],'l2':p[30]})
        self._pads()

    def _raw(self, name):
        f = os.path.join(self.d, name, 'Data')
        return open(f,'rb').read() if os.path.exists(f) else b''

    def _text(self, name):
        data, out, i = self._raw(name), [], 0
        while i+4 <= len(data):
            ln = struct.unpack_from('<I', data, i)[0]; i += 4
            if ln == 0 or i+ln > len(data): break
            out.append(data[i:i+ln].rstrip(b'\x00').decode('latin1')); i += ln
        return out

    def _bin(self, name, rtype):
        data, out, i = self._raw(name), [], 0
        while i+5 <= len(data):
            t = data[i]; ln = struct.unpack_from('<I', data, i+1)[0]
            p = data[i+5:i+5+ln]; i += 5+ln
            if t == rtype and len(p) == ln: out.append(p)
        return out

    def _pads(self):
        data, i = self._raw('Pads6'), 0
        while i+5 < len(data):
            if data[i] != 0x02: break
            i += 1
            ln = struct.unpack_from('<I',data,i)[0]; i += 4
            name = data[i+1:i+ln].decode('latin1','replace') if ln else ''
            i += ln
            for _ in range(3):
                l = struct.unpack_from('<I',data,i)[0]; i += 4+l
            l = struct.unpack_from('<I',data,i)[0]; i += 4
            p = data[i:i+l]; i += l
            # trailing block: newer saves append a length-prefixed per-layer array,
            # older ones just 4 bytes. Probe which, by where the next 0x02 lands.
            if i+4 <= len(data):
                t = struct.unpack_from('<I', data, i)[0]
                if t and i+4+t <= len(data) and (i+4+t == len(data) or data[i+4+t] == 0x02):
                    i += 4 + t
                else:
                    i += 4
            if len(p) >= 29:
                x,y,xs,ys = struct.unpack_from('<iiii', p, 13)
                self.pads.append({'name':name,'layer':p[0],'net':struct.unpack_from('<H',p,3)[0],
                                  'comp':struct.unpack_from('<H',p,7)[0],
                                  'x':x/MIL,'y':y/MIL,'xs':xs/MIL,'ys':ys/MIL})

    def nn(self, i):
        return self.nets[i] if 0 <= i < len(self.nets) else ('NONE' if i == 65535 else '?%d' % i)

    def outline(self):
        import re
        b = self._raw('Board6')[:8000].decode('latin1','replace')
        m = re.findall(r'VX(\d+)=([-\d.]+mil)\|VY\1=([-\d.]+mil)', b)
        if not m: return None
        xs=[float(a[1][:-3]) for a in m]; ys=[float(a[2][:-3]) for a in m]
        return min(xs),max(xs),min(ys),max(ys)

def ipc_current(width_mil, thick_mil, dT=10, external=True):
    """IPC-2221 current for a given trace, amps."""
    k = 0.048 if external else 0.024
    A = width_mil * thick_mil
    return k * dT**0.44 * A**0.725

def report(pcb, argv):
    OUT = pcb.outline()
    cu_layers = sorted({t['layer'] for t in pcb.tracks if t['layer'] in LAYER})
    if '--comps' in argv or not argv:
        print('=== board ===')
        if OUT:
            print('  outline X %.0f..%.0f  Y %.0f..%.0f mil  (%.1f x %.1f mm)'
                  % (OUT[0],OUT[1],OUT[2],OUT[3],(OUT[1]-OUT[0])*0.0254,(OUT[3]-OUT[2])*0.0254))
        n_top = sum(1 for c in pcb.comps if c['layer']=='TOP')
        print('  components %d (top %d, bottom %d), nets %d, tracks %d, vias %d, pads %d'
              % (len(pcb.comps), n_top, len(pcb.comps)-n_top, len(pcb.nets),
                 len(pcb.tracks), len(pcb.vias), len(pcb.pads)))
        if OUT:
            off = [c['desig'] for c in pcb.comps
                   if not (OUT[0]<=c['x']<=OUT[1] and OUT[2]<=c['y']<=OUT[3])]
            print('  NOT YET PLACED (outside outline): %d' % len(off))
            if off: print('   ', ' '.join(sorted(off)))
    if '--layers' in argv or not argv:
        print('\n=== copper per layer ===')
        agg = defaultdict(lambda: [0, 0.0, set()])
        for t in pcb.tracks:
            if t['layer'] not in LAYER: continue
            a = agg[t['layer']]
            a[0] += 1; a[1] += math.hypot(t['x2']-t['x1'], t['y2']-t['y1'])
            a[2].add(pcb.nn(t['net']))
        for l in sorted(agg):
            print('  %-12s %5d tracks %8.0f mil  %3d nets' % (LAYER[l], agg[l][0], agg[l][1], len(agg[l][2])))
            print('       nets: %s' % ', '.join(sorted(agg[l][2])[:24]))
        if pcb.polys:
            print('  polygons:')
            for p in pcb.polys:
                print('    layer=%-8s net=%s' % (p.get('LAYER'), pcb.nn(int(p.get('NET','65535')))))
    if '--power' in argv:
        want = argv[argv.index('--power')+1:]
        print('\n=== power audit ===')
        for n in want:
            idx = [i for i,x in enumerate(pcb.nets) if x == n]
            if not idx: print('  %s: not found' % n); continue
            ni = idx[0]
            w = defaultdict(float)
            for t in pcb.tracks:
                if t['net'] == ni and t['layer'] in LAYER:
                    w[(t['layer'], round(t['w'],1))] += math.hypot(t['x2']-t['x1'], t['y2']-t['y1'])
            nv = sum(1 for v in pcb.vias if v['net'] == ni)
            print('  %s: %d vias' % (n, nv))
            for (l, ww), L in sorted(w.items(), key=lambda x: -x[1]):
                ext = l in (1, 32)
                th = 1.378 if ext else 0.5984
                print('     %-12s %5.1f mil wide, %6.0f mil long -> %.2f A @10C, %.2f A @20C'
                      % (LAYER[l], ww, L, ipc_current(ww, th, 10, ext), ipc_current(ww, th, 20, ext)))
    if '--net' in argv:
        n = argv[argv.index('--net')+1]
        idx = [i for i,x in enumerate(pcb.nets) if x == n]
        if idx:
            ni = idx[0]
            for t in pcb.tracks:
                if t['net'] == ni:
                    print('  track %-12s (%.1f,%.1f)-(%.1f,%.1f) w=%.1f'
                          % (LAYER.get(t['layer'], t['layer']), t['x1'],t['y1'],t['x2'],t['y2'],t['w']))
            for v in pcb.vias:
                if v['net'] == ni:
                    print('  via   (%.1f,%.1f) dia=%.2f hole=%.2f L%d-L%d' % (v['x'],v['y'],v['dia'],v['hole'],v['l1'],v['l2']))
    if '--near' in argv:
        k = argv.index('--near'); ref = argv[k+1]; rad = float(argv[k+2]) if len(argv) > k+2 else 300
        c0 = [c for c in pcb.comps if c['desig'] == ref]
        if c0:
            c0 = c0[0]
            near = sorted(((math.hypot(c['x']-c0['x'], c['y']-c0['y']), c) for c in pcb.comps
                           if c is not c0), key=lambda t: t[0])
            print('\n=== within %.0f mil of %s ===' % (rad, ref))
            for d, c in near:
                if d > rad: break
                print('  %6.0f mil (%5.1f mm)  %-6s %-24s %s' % (d, d*0.0254, c['desig'], c['pat'][:24], c['layer']))

if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    report(Pcb(sys.argv[1]), sys.argv[2:])
