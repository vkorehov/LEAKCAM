#!/usr/bin/env python3
"""Find the cheapest LCSC-stocked part for a BOM line, using JLCPCB's public parts
search (same warehouse as lcsc.com; it returns the LCSC C-number, stock, MOQ,
Basic/Extended flag and price tiers).  lcsc.com itself blocks scripted access
(403 on its API, JS-rendered search page); this endpoint does not.

  POST https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList
  {"currentPage":1,"pageSize":50,"keyword":"...","searchSource":"search","componentLibraryType":""}

Usage
  lcsc_search.py --mpn TPS62823DLCR --qty 10
  lcsc_search.py --value 100n --pkg 0402 --type C --volt 50 --economic   # Basic + Promotional Extended only ($0 loading fee)
  lcsc_search.py --value 10k --pkg 0402 --type R --tol 1 --qty 100
  lcsc_search.py --value 100n --pkg 0201 --type C --volt 16 --qty 300
  lcsc_search.py --bom bom.json --boards 5 --xlsx BOM_LCSC.xlsx --txt BOM_LCSC.txt [--cap 100]

Selection rule: candidates must match package, value, tolerance (<=), voltage (>=)
and be in stock for the order quantity.  Order quantity = max(needed, MOQ); if a
higher price tier (up to --cap) makes the TOTAL cheaper, that tier is used.  The
cheapest total wins; ties go to Basic parts (no JLCPCB loading fee).
Price fields: 'buyComponentPrices' are the LCSC store tiers when present,
'componentPrices' the JLCPCB assembly tiers.  Both in USD.
Pseudo-parts with brand 'JLCPCB Assembly' or stock 0 are skipped.
"""
import json, re, sys, time, argparse, urllib.request

API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"

def search(kw, pages=2, size=50, economic=False):
    """economic=True restricts to JLCPCB 'Basic & Promotional Extended' parts: $0 feeder loading fee in
    Economic PCBA. That is the filter behind jlcpcb.com/parts/basic_parts (1586 parts on 2026-09-16):
    componentLibraryType='base' + preferredComponentFlag=True + searchType=2 (the flag is ignored without
    searchType). Hits carry componentLibraryType 'base' (Basic) or 'expand' with preferredComponentFlag True."""
    out = []
    for pg in range(1, pages + 1):
        body = {"currentPage": pg, "pageSize": size, "keyword": kw, "searchSource": "search", "componentLibraryType": ""}
        if economic: body.update({"componentLibraryType": "base", "preferredComponentFlag": True, "searchType": 2, "presaleType": "", "stockFlag": False, "componentAttributes": []})
        req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
        for attempt in range(3):
            try:
                d = json.load(urllib.request.urlopen(req, timeout=40))['data']['componentPageInfo']; break
            except Exception as e:
                if attempt == 2: print('search failed:', kw, e, file=sys.stderr); return out
                time.sleep(2)
        out += d.get('list') or []
        if len(out) >= (d.get('total') or 0): break
        time.sleep(0.3)
    return out

# ---------- value parsing
MULT = {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'µ': 1e-6, 'm': 1e-3, 'k': 1e3, 'M': 1e6, '': 1}
def parse_value(s, kind):
    """'100n' '4.7k' '200R' '33.2k' '1uF' '12p' '10R' '1.1k (1.5A)' -> float (F or ohm)"""
    s = s.split('(')[0].strip().replace('Ω', '').replace('ohm', '')
    m = re.match(r'^(\d+(?:\.\d+)?)\s*([pnuµmkMR]?)(F|f)?', s)
    if not m:
        m = re.match(r'^(\d+)([pnuµmkMR])(\d+)$', s)   # 4k7 style
        if m: return float(m.group(1) + '.' + m.group(3)) * MULT[m.group(2).replace('R', '')]
        return None
    mult = m.group(2); mult = '' if mult == 'R' else mult
    return float(m.group(1)) * MULT.get(mult, 1)

def desc_cap(desc):
    m = re.search(r'(\d+(?:\.\d+)?)(pF|nF|uF|µF)', desc); return float(m.group(1)) * MULT[m.group(2)[0]] if m else None
def desc_res(desc):
    m = re.search(r'(\d+(?:\.\d+)?)(m|k|M)?Ω', desc); return float(m.group(1)) * MULT.get(m.group(2) or '', 1) if m else None
def desc_volt(desc):
    vs = [float(v) for v in re.findall(r'(\d+(?:\.\d+)?)\s*V(?![A-Za-z])', desc)]; return max(vs) if vs else None
def desc_tol(desc):
    m = re.search(r'±(\d+(?:\.\d+)?)%', desc); return float(m.group(1)) if m else None
def desc_diel(desc):
    m = re.search(r'\b(X5R|X7R|X7S|X6S|X5S|C0G|NP0|NPO|Y5V|Z5U|X8R)\b', desc); return m.group(1).replace('NPO', 'NP0') if m else None

def tiers(c):
    t = c.get('buyComponentPrices') or c.get('componentPrices') or []
    return sorted(((int(p['startNumber']), float(p['productPrice'])) for p in t if p.get('productPrice')), key=lambda x: x[0])

def price_at(t, q):
    u = None
    for start, p in t:
        if q >= start: u = p
    return u if u is not None else (t[0][1] if t else None)

def best_qty(c, needed, cap):
    """order quantity and total that minimise cost while covering `needed` (respecting MOQ, cap, stock)"""
    t = tiers(c)
    if not t: return None
    moq = int(c.get('minPurchaseNum') or 1)
    q0 = max(needed, moq, t[0][0])
    options = [q0] + [s for s, _ in t if q0 < s <= max(cap, q0)]
    options = [q for q in options if q <= (c.get('stockCount') or 0)]
    if not options: return None
    best = min(options, key=lambda q: price_at(t, q) * q)
    return best, price_at(t, best), price_at(t, best) * best

def norm(s): return re.sub(r'[^A-Z0-9]', '', (s or '').upper())

def pick(cands, needed, cap, kind=None, value=None, pkg=None, tol=None, volt=None, diel=None, mpn=None, tol_rel=0.02, min_stock=0):
    ok = []
    for c in cands:
        if c.get('componentBrandEn') == 'JLCPCB Assembly' or not c.get('stockCount'): continue
        d = c.get('describe') or ''
        if mpn:
            base = norm(mpn)
            if not (norm(c.get('componentModelEn')).startswith(base) or base.startswith(norm(c.get('componentModelEn')))): continue
        if pkg and norm(c.get('componentSpecificationEn')) != norm(pkg): continue
        if kind == 'C':
            v = desc_cap(d)
            if v is None or value is None or abs(v - value) > tol_rel * value: continue
            if volt and (desc_volt(d) or 0) < volt: continue
            if tol and (desc_tol(d) or 99) > tol: continue
            dl = desc_diel(d)
            if diel and dl not in diel: continue
        if kind == 'R':
            v = desc_res(d)
            if v is None or value is None or abs(v - value) > tol_rel * value: continue
            if tol and (desc_tol(d) or 99) > tol: continue
        bq = best_qty(c, needed, cap)
        if not bq: continue
        q, unit, total = bq
        ok.append({'code': c['componentCode'], 'mpn': c.get('componentModelEn'), 'brand': c.get('componentBrandEn'),
                   'pkg': c.get('componentSpecificationEn'), 'lib': 'Basic' if c.get('componentLibraryType') == 'base' else ('Promo' if c.get('preferredComponentFlag') else 'Extended'),
                   'stock': c.get('stockCount'), 'moq': c.get('minPurchaseNum'), 'qty': q, 'unit': unit, 'total': total,
                   'desc': d[:120], 'url': 'https://www.lcsc.com/product-detail/%s.html' % c['componentCode']})
    # parts below min_stock sort last: a slightly dearer part with deep stock beats a 5-piece remnant
    ok.sort(key=lambda r: (r['stock'] < min_stock, round(r['total'], 4), r['lib'] == 'Extended', r['lib'] != 'Basic', -r['stock']))
    return ok

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mpn'); ap.add_argument('--value'); ap.add_argument('--pkg'); ap.add_argument('--type', choices=['R', 'C', 'L', 'X'])
    ap.add_argument('--tol', type=float); ap.add_argument('--volt', type=float); ap.add_argument('--diel', help='comma list, e.g. X5R,X7R or C0G,NP0')
    ap.add_argument('--qty', type=int, default=1); ap.add_argument('--cap', type=int, default=100); ap.add_argument('--keyword')
    ap.add_argument('--top', type=int, default=5); ap.add_argument('--json', action='store_true'); ap.add_argument('--min-stock', type=int, default=0); ap.add_argument('--economic', action='store_true', help='only Basic + Promotional Extended parts (no loading fee)')
    a = ap.parse_args()
    kw = a.keyword or a.mpn or ' '.join(x for x in (a.value, a.pkg) if x)
    cands = search(kw, economic=a.economic)
    val = parse_value(a.value, a.type) if a.value else None
    diel = a.diel.split(',') if a.diel else None
    rows = pick(cands, a.qty, a.cap, kind=a.type, value=val, pkg=a.pkg, tol=a.tol, volt=a.volt, diel=diel, mpn=a.mpn, min_stock=a.min_stock)
    if a.json: print(json.dumps(rows[:a.top], indent=1)); return
    print('%d candidates, %d match' % (len(cands), len(rows)))
    for r in rows[:a.top]:
        print('%-11s %-8s %-28s %-18s stock %-7d qty %4d @ %.4f = %7.2f USD  %s\n            %s' % (r['code'], r['lib'], (r['mpn'] or '')[:28], (r['brand'] or '')[:18], r['stock'], r['qty'], r['unit'], r['total'], r['url'], r['desc'][:100]))


# ---------- BOM driver -----------------------------------------------------------
PKG = {'CAP_0201': '0201', 'CAP_0402': '0402', 'RES_0402': '0402', 'FP-SR0603-MFG': '0603', 'FP-GRM188-0_15-MFG': '0603',
       'FP-GRM188-0_2-IPC_C': '0603', 'FP-1206-L_3_2_0_2-W_1_6_0-IPC_B': '1206', 'CAPC2013X145X50NL20T20': '0805'}
NOPART = {'TESTP', 'CON_2P', 'MIFI', 'MIFA_MAGUS', 'IFA_MAGUS'}
SPECIAL = {  # footprint/part -> (keyword, mpn filter, note)
    'k230d': ('K230D', 'K230D', ''),
    'ai-m62-cbs(blifn4)': ('Ai-M62-CBS(BLIFN4)', 'Ai-M62-CBS(BLIFN4)', ''),
    '54548-2271': ('545482271', '545482271', 'Molex 54548-2271: check stock, LCSC often shows 0'),
    'YLED0402B': ('XL-1005UYC', 'XL-1005UYC', 'yellow 0402 LED 590nm, replaces generic YLED0402B'),
    'DMG2302UK-7': ('DMG2302UK', 'DMG2302UK', 'clone brands accepted; Diodes original is C460977'),
    'DMG2301LK-7': ('DMG2301L', 'DMG2301L', ''),
    'ABS07-32.768KHZ-T': ('ABS07-32.768KHZ-T', 'ABS07-32.768KHZ-T', 'generic 3215 12.5pF alternative: C22386770 SXTF321532768A20F ~0.13 USD'),
    '4R': ('4.02Ω 0603', None, '4R is not an E-series value; 4.02 ohm E96 used'),
    'PRTR5V0U2F,115': ('PRTR5V0U2F', 'PRTR5V0U2F', ''),
    'SM05B-NSHSS-TB(LF)(SN)': ('SM05B-NSHSS-TB', 'SM05B-NSHSS-TB', ''),
    'S2B-PH-K-S(LF)(SN)': ('S2B-PH-K-S', 'S2B-PH-K-S', ''),
}
def bom_line_query(L):
    fp = L['footprint']; c = L['comment'].strip('"'); part = L['part']
    if fp in NOPART: return None
    q = {'kind': None, 'keyword': None, 'mpn': None, 'pkg': None, 'value': None, 'tol': None, 'volt': None, 'diel': None, 'note': ''}
    if fp in PKG and (fp.startswith('CAP') or 'GRM' in fp or '1206' in fp):
        v = c.split()[0]; val = parse_value(v, 'C'); q.update(kind='C', pkg=PKG[fp], value=val)
        vr = re.search(r'(\d+(?:\.\d+)?)', L['vrating'] or ''); q['volt'] = float(vr.group(1)) if vr else (16 if val and val < 1e-6 else 10)
        if not vr: q['note'] = 'no voltage rating in schematic, assumed %gV' % q['volt']
        t = re.search(r'(\d+(?:\.\d+)?)', L['tol'] or ''); q['tol'] = (float(t.group(1)) if t and float(t.group(1)) > 1 else (float(t.group(1)) * 100 if t else None)) if L['tol'] else None
        if val and val < 1e-9: q['diel'] = ['C0G', 'NP0']; q['tol'] = q['tol'] or 5
        else: q['diel'] = ['X5R', 'X7R', 'X7S', 'X6S']; q['tol'] = q['tol'] or (20 if val and val >= 1e-5 else 10)
        unit = 'pF' if val < 1e-9 else ('nF' if val < 1e-6 else 'uF'); num = val / MULT[unit[0]]
        q['keyword'] = '%g%s %s %gV' % (num, unit, q['pkg'], q['volt'])
    elif fp in PKG and fp.startswith(('RES', 'FP-SR')):
        val = parse_value(c, 'R'); q.update(kind='R', pkg=PKG[fp], value=val, tol=1)
        if c in SPECIAL: kw, _, note = SPECIAL[c]; q.update(keyword=kw, value=4.02 if c == '4R' else val, note=note); return q
        num = val; unit = 'Ω'
        if val >= 1e6: num, unit = val / 1e6, 'MΩ'
        elif val >= 1e3: num, unit = val / 1e3, 'kΩ'
        q['keyword'] = '%g%s %s' % (num, unit, q['pkg'])
    else:
        key = part if part in SPECIAL else c if c in SPECIAL else None
        if key: kw, mpn, note = SPECIAL[key]; q.update(keyword=kw, mpn=mpn, note=note)
        else:
            mpn = re.sub(r'=P\d$|,\d+$|\(LF\)\(SN\)$', '', part).strip(); q.update(keyword=mpn, mpn=mpn)
    return q

def run_bom(path, boards, cap, xlsx=None, csv_path=None, txt=None, min_stock=0, pages=2):
    lines = json.load(open(path)); rows = []
    for L in lines:
        q = bom_line_query(L)
        needed = L['qty'] * boards
        base = {'refs': L['refs'], 'per_board': L['qty'], 'needed': needed, 'value': L['comment'].strip('"'), 'footprint': L['footprint'], 'part': L['part']}
        if q is None: rows.append({**base, 'note': 'no purchased part (pad / test point / antenna)'}); continue
        cands = search(q['keyword'], pages=pages)
        picks = pick(cands, needed, cap, kind=q['kind'], value=q['value'], pkg=q['pkg'], tol=q['tol'], volt=q['volt'], diel=q['diel'], mpn=q['mpn'], min_stock=min_stock)
        if not picks and q['mpn'] and not q['kind']:   # retry looser: any brand, contains
            picks = pick(cands, needed, cap, min_stock=min_stock)
            picks = [r for r in picks if norm(q['mpn'])[:8] in norm(r['mpn'])]
            if picks: q['note'] += ' loose MPN match'
        if not picks and q['kind'] == 'R':   # nearest E96 value
            picks = pick(cands, needed, cap, kind='R', value=q['value'], pkg=q['pkg'], tol=1, tol_rel=0.06, min_stock=min_stock)
            if picks: q['note'] += ' nearest E96 value used'
        if not picks and q['keyword'] == '545482271':   # Molex 54548-2271 is discontinued; offer a same-type part
            cands = search('05B20L22P'); picks = pick(cands, needed, cap, mpn='05B20L22P', min_stock=min_stock)
            q['note'] = 'Molex 54548-2271 DISCONTINUED (LCSC: no longer manufactured). Same type (0.5mm 22P bottom-contact slide-lock, right angle) offered; FOOTPRINT MUST BE VERIFIED against its drawing'
        if picks:
            r = picks[0]; alt = picks[1] if len(picks) > 1 else None
            if min_stock and r['stock'] < min_stock: q['note'] = (q['note'] + ' LOW STOCK %d, no candidate with >= %d' % (r['stock'], min_stock)).strip()
            rows.append({**base, **r, 'note': q['note'], 'query': q['keyword'], 'alt': '%s %s %.2f USD' % (alt['code'], alt['mpn'], alt['total']) if alt else ''})
        else:
            rows.append({**base, 'note': ('NOT FOUND / out of stock: ' + q['note']).strip(), 'query': q['keyword']})
        print('%-40s -> %s' % (base['value'][:40], rows[-1].get('code', 'NOT FOUND')), file=sys.stderr)
    cols = ['refs', 'per_board', 'needed', 'value', 'footprint', 'part', 'code', 'mpn', 'brand', 'pkg', 'lib', 'stock', 'moq', 'qty', 'unit', 'total', 'url', 'desc', 'alt', 'note', 'query']
    if csv_path:
        import csv
        with open(csv_path, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore'); w.writeheader(); [w.writerow(r) for r in rows]
    if xlsx:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'BOM LCSC'
        head = ['Designators', 'Qty/board', 'Needed (%d boards)' % boards, 'Value', 'Footprint', 'Schematic part', 'LCSC #', 'Chosen MPN', 'Manufacturer', 'Package', 'Basic/Ext', 'Stock', 'MOQ', 'Order qty', 'Unit USD', 'Total USD', 'LCSC link', 'Description', 'Runner-up', 'Note']
        ws.append(head)
        for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDDDDD')
        for r in rows:
            ws.append([r.get(k) for k in cols[:16]] + [r.get('url', ''), r.get('desc', ''), r.get('alt', ''), r.get('note', '')])
            if r.get('url'):
                cell = ws.cell(row=ws.max_row, column=17); cell.hyperlink = r['url']; cell.value = r['url']; cell.font = Font(color='0563C1', underline='single')
        n = ws.max_row
        ws.append([]); ws.append(['TOTAL', None, None, None, None, None, None, None, None, None, None, None, None, None, None, '=SUM(P2:P%d)' % n])
        for col, wdt in zip('ABCDEFGHIJKLMNOPQRST', [28, 9, 10, 22, 26, 22, 11, 26, 20, 12, 9, 9, 6, 9, 9, 10, 46, 60, 34, 40]): ws.column_dimensions[col].width = wdt
        ws.freeze_panes = 'A2'; wb.save(xlsx)
    if txt:
        out = ['LCSC order list, %d board(s), prices USD' % boards, '', '%-5s %-11s %-28s %-50s %s' % ('qty', 'LCSC#', 'value', 'link', 'MPN  ## note'), '']
        tot = 0
        for r in sorted(rows, key=lambda r: (not r.get('code'), r['footprint'], r['value'])):
            if not r.get('code'): out.append('%-5s %-11s %-28s %s  NO PART (%s)' % (r['per_board'], '-', r['value'], r['refs'], r.get('note', ''))); continue
            tot += r['total']
            out.append('%-5s %-11s %-28s %-50s %s%s' % (r['qty'], r['code'], r['value'], r['url'], r['mpn'], ('   ## ' + r['note']) if r.get('note') else ''))
        out += ['', 'TOTAL %.2f USD' % tot]
        open(txt, 'w').write('\n'.join(out) + '\n')
    print('total %.2f USD for %d boards (%d lines priced, %d not found)' % (sum(r.get('total', 0) or 0 for r in rows), boards, sum(1 for r in rows if r.get('code')), sum(1 for r in rows if 'NOT FOUND' in r.get('note', ''))))
    return rows

if __name__ == '__main__':
    if '--bom' in sys.argv:
        ap = argparse.ArgumentParser(); ap.add_argument('--bom'); ap.add_argument('--boards', type=int, default=5); ap.add_argument('--cap', type=int, default=100)
        ap.add_argument('--xlsx'); ap.add_argument('--csv'); ap.add_argument('--txt'); ap.add_argument('--min-stock', type=int, default=0); ap.add_argument('--pages', type=int, default=2); a = ap.parse_args()
        run_bom(a.bom, a.boards, a.cap, a.xlsx, a.csv, a.txt, a.min_stock, a.pages)
    else: main()
