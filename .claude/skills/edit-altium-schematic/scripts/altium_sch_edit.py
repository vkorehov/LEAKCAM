#!/usr/bin/env python3
"""Edit component fields in Altium .SchDoc files without Altium.

  altium_sch_edit.py SHEET.SchDoc --show C96                       # component record + parameters
  altium_sch_edit.py SHEET.SchDoc --set-comment C96 "10uF 0603"
  altium_sch_edit.py SHEET.SchDoc --set-description C96 "C5137565"
  altium_sch_edit.py SHEET.SchDoc --set-param C96 LCSC "C5137565"  # existing parameter updated, new one appended (hidden)
  altium_sch_edit.py SHEET.SchDoc --map map.csv --field description   # csv: designator,value ; field = comment|description|param:NAME
  altium_sch_edit.py "*.SchDoc" --map map.csv --field param:LCSC       # glob: every sheet, designators not on a sheet are skipped
  add --dry-run to print what would change, --out X.SchDoc to write elsewhere (default: in place)

File format facts (verified on LEAKCAM, Altium 26, 2026-09-15):
  * The sheet is an OLE compound file; stream 'FileHeader' holds the records:
    u32 header (low 24 bits = length, high byte = type 0 text / 1 binary) + pipe-delimited
    ASCII text '|RECORD=n|Key=Value|...' terminated by \\0 (inside the length).
  * Record 0 is '|HEADER=Protel for EDA 2.0|WEIGHT=<n>' where n = number of records after it.
  * RECORD=1 component: '|ComponentDescription=' (+ '|%UTF8%ComponentDescription=' duplicate when
    the text has non-ASCII; Altium DISPLAYS the UTF8 copy, so both must be set), '|LibReference=',
    '|SourceLibraryName=', '|UniqueID='.
  * RECORD=34 designator and RECORD=41 parameter: '|OwnerIndex=k' -> owner is record k+1
    (header not counted). Parameter has '|Name=', '|Text=', optional '|IsHidden=T', 'UniqueID='.
    The BOM Comment is the RECORD=41 with Name=Comment (and an optional %UTF8%Text twin).
  * Changing any length means re-serialising the stream; cfb_rewrite.rewrite() does that
    keeping the directory tree. Same-length edits could be byte-patched, but the rewriter is
    used for everything here, it is proven byte-identical on round trip.
  * A new parameter is APPENDED as the last record with OwnerIndex of its component and the
    header WEIGHT incremented; Altium attaches children by OwnerIndex, not by position.
    Treat --set-param on a missing parameter as the least-tested operation: open the sheet
    in Altium once before trusting it in a release.
"""
import sys, os, re, csv, glob, struct, random, string, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import olefile
from cfb_rewrite import rewrite

def load(path):
    d = olefile.OleFileIO(path).openstream('FileHeader').read(); recs = []; i = 0
    while i + 4 <= len(d):
        l = struct.unpack_from('<I', d, i)[0]; ln = l & 0xFFFFFF; recs.append([l >> 24, d[i+4:i+4+ln]]); i += 4 + ln
    assert i == len(d) and recs[0][1].startswith(b'|HEADER='), 'not a SchDoc FileHeader stream'
    return recs

def dump(recs): return b''.join(struct.pack('<I', len(b) | (t << 24)) + b for t, b in recs)
def kv(b): return dict(x.split(b'=', 1) for x in b.split(b'|') if b'=' in x)
def setkey(b, key, val):
    """set |key=val| in a record text; add before |UniqueID= (or at end) if absent; returns new bytes"""
    pat = re.compile(rb'\|' + re.escape(key) + rb'=[^|]*(?=\||\x00|$)')
    new = b'|' + key + b'=' + val
    if pat.search(b): return pat.sub(lambda m: new, b, 1)
    body, term = (b[:-1], b[-1:]) if b.endswith(b'\x00') else (b, b'')
    k = body.find(b'|UniqueID=')
    return (body[:k] + new + body[k:] if k >= 0 else body + new) + term

def components(recs):
    """designator -> (component record index, [parameter record indices])"""
    out = {}; params = {}
    for idx, (t, b) in enumerate(recs):
        if b.startswith(b'|RECORD=41|') and b'|OwnerIndex=' in b: params.setdefault(int(kv(b)[b'OwnerIndex']) + 1, []).append(idx)
    for idx, (t, b) in enumerate(recs):
        if b.startswith(b'|RECORD=34|'):
            k = kv(b); owner = int(k[b'OwnerIndex']) + 1
            if recs[owner][1].startswith(b'|RECORD=1|'): out[k.get(b'Text', b'').decode('latin1')] = (owner, params.get(owner, []))
    return out

def uid(): return ''.join(random.choice(string.ascii_uppercase) for _ in range(8)).encode()

def apply(recs, desig, field, value, log):
    comps = components(recs)
    if desig not in comps: return False
    ci, pids = comps[desig]; val = value.encode('utf-8')
    if field == 'description':
        b = recs[ci][1]; nb = setkey(b, b'ComponentDescription', val)
        if b'|%UTF8%ComponentDescription=' in nb: nb = setkey(nb, b'%UTF8%ComponentDescription', val)
        if nb != b: recs[ci][1] = nb; log.append('%s description -> %s' % (desig, value)); return True
        return False
    name = b'Comment' if field == 'comment' else field.split(':', 1)[1].encode()
    for pi in pids:
        b = recs[pi][1]
        if kv(b).get(b'Name') == name:
            nb = setkey(b, b'Text', val)
            if b'|%UTF8%Text=' in nb: nb = setkey(nb, b'%UTF8%Text', val)
            if nb != b: recs[pi][1] = nb; log.append('%s %s -> %s' % (desig, name.decode(), value)); return True
            return False
    # append a new hidden parameter
    comp = kv(recs[ci][1]); x = comp.get(b'Location.X', b'0'); y = comp.get(b'Location.Y', b'0')
    rec = b'|RECORD=41|OwnerIndex=%d|IndexInSheet=-1|OwnerPartId=-1|Location.X=%s|Location.Y=%s|Color=8388608|FontID=1|IsHidden=T|Text=%s|Name=%s|UniqueID=%s\x00' % (ci - 1, x, y, val, name, uid())
    recs.append([0, rec])
    h = recs[0][1]; m = re.search(rb'\|(Weight|WEIGHT)=(\d+)', h)
    if m: recs[0][1] = setkey(h, m.group(1), str(int(m.group(2)) + 1).encode())
    log.append('%s new hidden parameter %s = %s' % (desig, name.decode(), value)); return True

def show(recs, desig):
    comps = components(recs)
    if desig not in comps: print('  not on this sheet'); return
    ci, pids = comps[desig]; c = kv(recs[ci][1])
    for k in (b'LibReference', b'ComponentDescription', b'%UTF8%ComponentDescription', b'SourceLibraryName', b'CurrentPartId', b'PartCount'):
        if k in c: print('  %-28s %s' % (k.decode(), c[k].decode('utf-8', 'replace')))
    for pi in pids:
        p = kv(recs[pi][1]); print('  param %-24s = %-40s %s' % (p.get(b'Name', b'').decode('utf-8', 'replace'), p.get(b'Text', b'').decode('utf-8', 'replace')[:40], 'hidden' if p.get(b'IsHidden') == b'T' else ''))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('sheet'); ap.add_argument('--show'); ap.add_argument('--set-comment', nargs=2)
    ap.add_argument('--set-description', nargs=2); ap.add_argument('--set-param', nargs=3); ap.add_argument('--map'); ap.add_argument('--field', default='description')
    ap.add_argument('--dry-run', action='store_true'); ap.add_argument('--out'); a = ap.parse_args()
    edits = []
    if a.set_comment: edits.append((a.set_comment[0], 'comment', a.set_comment[1]))
    if a.set_description: edits.append((a.set_description[0], 'description', a.set_description[1]))
    if a.set_param: edits.append((a.set_param[0], 'param:' + a.set_param[1], a.set_param[2]))
    if a.map:
        for row in csv.reader(open(a.map)):
            if len(row) >= 2 and row[0].strip() and not row[0].startswith('#'): edits.append((row[0].strip(), a.field, row[1].strip()))
    for sheet in sorted(glob.glob(a.sheet)):
        recs = load(sheet)
        if a.show: print(sheet); show(recs, a.show); continue
        log = []
        for desig, field, value in edits: apply(recs, desig, field, value, log)
        if not log: continue
        print('%s: %d change(s)' % (sheet, len(log))); [print('   ' + l) for l in log]
        if not a.dry_run:
            rewrite(sheet, {'FileHeader': dump(recs)}, a.out or sheet)
            chk = load(a.out or sheet); assert len(chk) == len(recs), 'write-back verification failed'

if __name__ == '__main__': main()
