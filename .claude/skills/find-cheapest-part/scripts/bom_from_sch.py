#!/usr/bin/env python3
"""Build the order lists from the schematic itself: every component whose Description is an
LCSC C-number is grouped by that number; quantity = designator count x boards; price, MPN,
stock and MOQ come from the JLCPCB parts API. Footprint from the pick-and-place file if given.

  bom_from_sch.py --sheets "*.SchDoc" --boards 1 --pnp "Project Outputs for X/Pick Place for X.csv" \\
      --txt BOM_LCSC.txt --xlsx BOM_LCSC.xlsx --jlc BOM_JLCPCB.csv --cart JLCPCB_parts_cart.csv \\
      --assembly BOM_ASSEMBLY.csv --skip S1,S2,S3      # upload file for JLCPCB PCBA, template header, hand-soldered parts left out

Components without a C-number Description are listed at the end as NO PART (pads, test points, antenna).
"""
import sys, os, re, glob, csv, struct, argparse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import olefile
from lcsc_search import search, tiers, price_at

def sheet_components(path):
    d = olefile.OleFileIO(path).openstream('FileHeader').read(); recs = []; i = 0
    while i + 4 <= len(d):
        l = struct.unpack_from('<I', d, i)[0]; ln = l & 0xFFFFFF; recs.append(d[i+4:i+4+ln]); i += 4 + ln
    kv = lambda b: dict(x.split(b'=', 1) for x in b.split(b'|') if b'=' in x)
    params = collections.defaultdict(dict)
    for b in recs:
        if b.startswith(b'|RECORD=41|') and b'|OwnerIndex=' in b:
            k = kv(b); params[int(k[b'OwnerIndex']) + 1][k.get(b'Name', b'').decode()] = k.get(b'Text', b'').decode('utf-8', 'replace')
    out = {}
    for b in recs:
        if b.startswith(b'|RECORD=34|'):
            k = kv(b); own = int(k[b'OwnerIndex']) + 1; c = kv(recs[own])
            if not recs[own].startswith(b'|RECORD=1|'): continue
            out[k.get(b'Text', b'').decode()] = {'comment': params[own].get('Comment', ''), 'desc': c.get(b'ComponentDescription', b'').decode('utf-8', 'replace'), 'lib': c.get(b'LibReference', b'').decode()}
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--sheets', default='*.SchDoc'); ap.add_argument('--boards', type=int, default=1); ap.add_argument('--pnp')
    ap.add_argument('--txt'); ap.add_argument('--xlsx'); ap.add_argument('--jlc'); ap.add_argument('--cart'); ap.add_argument('--assembly', help='JLCPCB assembly BOM (template header), only placed parts'); ap.add_argument('--skip', default='', help='designators not placed by the machine, e.g. S1,S2,S3'); ap.add_argument('--cap', type=int, default=100); a = ap.parse_args()
    comps = {}
    for s in sorted(glob.glob(a.sheets)): comps.update(sheet_components(s))
    fp = {}
    if a.pnp:
        # Altium writes the pick-and-place as fixed-width TXT or as quoted CSV; take either
        from jlc_assembly_files import read_altium_pnp
        if a.pnp.lower().endswith('.csv'):
            rows, _ = read_altium_pnp(a.pnp)
            for r in rows: fp[r['Designator'].strip()] = (r.get('Footprint') or '').strip()
        else:
            t = open(a.pnp, encoding='latin1').read().splitlines(); hi = [i for i, l in enumerate(t) if l.startswith('Designator')][0]; h = t[hi]
            cols = [m.start() for m in re.finditer(r'\S+', h)]; names = h.split()
            for l in t[hi+1:]:
                if l.strip():
                    r = dict(zip(names, [l[cols[i]:cols[i+1]].strip() if i+1 < len(cols) else l[cols[i]:].strip() for i in range(len(cols))])); fp[r['Designator']] = r.get('Footprint', '')
    groups = collections.defaultdict(list); nopart = []
    for d, c in comps.items():
        if re.fullmatch(r'C\d+', c['desc']): groups[c['desc']].append(d)
        else: nopart.append((d, c['comment'], c['desc'][:40]))
    key = lambda s: (re.sub(r'\d', '', s), int(re.sub(r'\D', '', s) or 0))
    rows = []
    for code, ds in groups.items():
        hits = [c for c in search(code, 1, 10) if c['componentCode'] == code]
        c = hits[0] if hits else {}
        t = tiers(c) if c else []; need = len(ds) * a.boards; moq = int(c.get('minPurchaseNum') or 1) if c else 1
        q = max(need, moq, t[0][0] if t else 1)
        base = price_at(t, q) if t else 0
        # a higher tier is taken only when its TOTAL is lower and its unit price is plausible (>= 25% of the base price; the API sometimes returns stray tiers)
        opts = [q] + [s for s, _ in t if q < s <= max(a.cap, q) and price_at(t, s) >= 0.25 * base]
        if t: q = min(opts, key=lambda x: price_at(t, x) * x)
        u = price_at(t, q) if t else 0.0
        comments = sorted({comps[d]['comment'] for d in ds})
        rows.append({'code': code, 'qty': q, 'need': need, 'value': ' / '.join(comments), 'refs': ' '.join(sorted(ds, key=key)), 'mpn': c.get('componentModelEn', '?'), 'brand': c.get('componentBrandEn', ''),
                     'pkg': c.get('componentSpecificationEn', ''), 'lib': 'Basic' if c.get('componentLibraryType') == 'base' else ('Promo' if c.get('preferredComponentFlag') else 'Extended'), 'stock': c.get('stockCount', 0), 'moq': moq, 'unit': u, 'total': u * q,
                     'desc': (c.get('describe') or '')[:120], 'fp': fp.get(ds[0], comps[ds[0]]['lib']), 'url': 'https://www.lcsc.com/product-detail/%s.html' % code})
    rows.sort(key=lambda r: (r['fp'], r['value']))
    total = sum(r['total'] for r in rows)
    print('%d lines, %d designators, %d without part, total %.2f USD for %d board(s); fee-free lines %d (Basic %d, Promotional %d), Extended %d' % (len(rows), sum(len(g) for g in groups.values()), len(nopart), total, a.boards, sum(r['lib'] != 'Extended' for r in rows), sum(r['lib'] == 'Basic' for r in rows), sum(r['lib'] == 'Promo' for r in rows), sum(r['lib'] == 'Extended' for r in rows)))
    if a.txt:
        out = ['LCSC order list, %d board(s), generated from the schematic Descriptions; prices JLCPCB/LCSC parts API' % a.boards, '', '%-5s %-11s %-9s %-28s %-50s %s' % ('qty', 'LCSC#', 'Basic/Ext', 'value', 'link', 'MPN  (designators)'), '']
        for r in rows: out.append('%-5s %-11s %-9s %-28s %-50s %s  (%s)%s' % (r['qty'], r['code'], r['lib'], r['value'][:28], r['url'], r['mpn'], r['refs'], '  ## need %d, JLCPCB MOQ %d; LCSC may sell fewer' % (r['need'], r['moq']) if r['qty'] > r['need'] and r['moq'] > r['need'] else ''))
        out += ['', 'NO PART: ' + ', '.join('%s %s' % (d, cm) for d, cm, _ in sorted(nopart, key=lambda x: key(x[0]))), '', 'TOTAL %.2f USD' % total]
        open(a.txt, 'w').write('\n'.join(out) + '\n')
    if a.xlsx:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'BOM LCSC'
        ws.append(['Designators', 'Qty/board', 'Needed (%d boards)' % a.boards, 'Value', 'Footprint', 'LCSC #', 'Chosen MPN', 'Manufacturer', 'Package', 'Basic/Ext', 'Stock', 'MOQ', 'Order qty', 'Unit USD', 'Total USD', 'LCSC link', 'Description'])
        for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDDDDD')
        for r in rows:
            ws.append([r['refs'], len(r['refs'].split()), r['need'], r['value'], r['fp'], r['code'], r['mpn'], r['brand'], r['pkg'], r['lib'], r['stock'], r['moq'], r['qty'], r['unit'], round(r['total'], 4), r['url'], r['desc']])
            cell = ws.cell(row=ws.max_row, column=16); cell.hyperlink = r['url']; cell.font = Font(color='0563C1', underline='single')
        for d, cm, ds in nopart: ws.append([d, 1, a.boards, cm, '', '', 'NO PART', '', '', '', '', '', '', '', '', '', ds])
        ws.append([]); ws.append(['TOTAL'] + [None] * 13 + [round(total, 2)])
        for col, w in zip('ABCDEFGHIJKLMNOPQ', [30, 9, 10, 26, 26, 11, 26, 20, 12, 9, 9, 6, 9, 9, 10, 46, 60]): ws.column_dimensions[col].width = w
        ws.freeze_panes = 'A2'; wb.save(a.xlsx)
    JLC_HDR = ['Comment', 'Designator', 'Footprint', 'JLCPCB Part #（optional）']   # JLCPCB's own BOM template header
    if a.jlc:
        with open(a.jlc, 'w', newline='') as f:
            w = csv.writer(f); w.writerow(JLC_HDR)
            for r in rows: w.writerow([r['value'], ','.join(r['refs'].split()), r['fp'], r['code']])
    if a.assembly:
        skip = {x for x in a.skip.split(',') if x}
        with open(a.assembly, 'w', newline='') as f:
            w = csv.writer(f); w.writerow(JLC_HDR)
            for r in rows:
                ds = [d for d in r['refs'].split() if d not in skip]
                if ds: w.writerow([r['value'], ','.join(ds), r['fp'], r['code']])
    if a.cart:
        with open(a.cart, 'w', newline='') as f:
            w = csv.writer(f); w.writerow(['LCSC Part Number', 'Quantity']); [w.writerow([r['code'], r['qty']]) for r in rows]

if __name__ == '__main__': main()
