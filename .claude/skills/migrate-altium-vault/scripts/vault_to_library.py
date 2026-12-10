"""Relink every schematic component from the Altium vault to the project libraries.

  symbol    -> the project SchLibs (first match in --schlib order), by DesignItemId / LibReference,
               vault hash references mapped to the CMP-* symbol the vault parts with that hash use
  footprint -> project PcbLibs ("any library", as the local parts already are): vault links removed
  alternates not in any project PcbLib -> deleted (OwnerIndex renumbered, header Weight updated)

  python3 vault_to_library.py [--write] [--schlib MAIN.SchLib --schlib OTHER.SchLib] *.SchDoc
  run in the project folder; dry run without --write; default --schlib: every SchLib there
"""
import sys, os, re, glob, struct
sys.path.insert(0, os.path.expanduser('~/.claude/skills/edit-altium-schematic/scripts'))
import olefile
from altium_sch_edit import load, dump, setkey
from altium_sch_edit import kv as _kv


def kv(b):
    return _kv(b.rstrip(b"\x00"))
from cfb_rewrite import rewrite

VAULT_SYM = [b'VaultGUID', b'ItemGUID', b'RevisionGUID', b'SymbolVaultGUID', b'SymbolItemGUID', b'SymbolRevisionGUID']
VAULT_FP = [b'ModelVaultGUID', b'ModelItemGUID', b'ModelRevisionGUID', b'UseComponentLibrary', b'DatalinksLocked',
            b'DatabaseDatalinksLocked']
HASH = re.compile(rb'^[0-9a-f]{31,32}$')


def delkey(b, key):
    return re.sub(rb'\|' + re.escape(key) + rb'=[^|\x00]*', b'', b, count=1)


def schlib_names(path):
    h = kv(load_lib(path)[0][1])
    return {v for k, v in h.items() if k.startswith(b'LibRef')}


def load_lib(path):
    d = olefile.OleFileIO(path).openstream('FileHeader').read(); recs = []; i = 0
    while i + 4 <= len(d):
        l = struct.unpack_from('<I', d, i)[0]; ln = l & 0xFFFFFF; recs.append([l >> 24, d[i + 4:i + 4 + ln]]); i += 4 + ln
    return recs


def pcblib_names():
    out = set()
    for f in glob.glob('*.PcbLib'):
        o = olefile.OleFileIO(f)
        for s in o.listdir(streams=True, storages=False):
            if len(s) == 2 and s[1] == 'Parameters':
                p = kv(o.openstream(s).read()[4:])
                out.add(p.get(b'PATTERN', s[0].encode()).rstrip(b'\x00'))
    return out


def main():
    args = sys.argv[1:]
    write = '--write' in args
    libs = [args[i + 1] for i, a in enumerate(args) if a == '--schlib']
    sheets = [a for i, a in enumerate(args) if not a.startswith('--') and (i == 0 or args[i - 1] != '--schlib')]
    if not libs:
        libs = sorted(f for f in os.listdir('.') if f.lower().endswith('.schlib'))
    syms = [(f.encode(), schlib_names(f)) for f in libs]
    L = syms[0][1]                                  # hash-mapped symbols come from the main one
    F = pcblib_names()
    # vault hash -> CMP symbol in LEAKCAM.SCHLIB, from the vault parts that carry both
    hmap = {}
    for sheet in sheets:
        for t, b in load(sheet):
            if b.startswith(b'|RECORD=1|'):
                k = kv(b); lr, di = k.get(b'LibReference', b''), k.get(b'DesignItemId', b'')
                if HASH.match(lr) and di in L:
                    hmap.setdefault(lr, di)
    missing, total = {}, {'sym': 0, 'fp': 0, 'deleted': 0}
    for sheet in sheets:
        recs = load(sheet)
        comp = {i for i, (t, b) in enumerate(recs) if b.startswith(b'|RECORD=1|')}
        des = {}
        for i, (t, b) in enumerate(recs):
            if b.startswith(b'|RECORD=34|'):
                o = int(kv(b)[b'OwnerIndex']) + 1
                if o in comp: des[o] = kv(b).get(b'Text', b'?').decode('latin1')
        lists = {i: int(kv(b)[b'OwnerIndex']) + 1 for i, (t, b) in enumerate(recs) if b.startswith(b'|RECORD=44|')}
        drop = set()
        for i in sorted(comp):
            b = recs[i][1]; k = kv(b)
            lr, di = k.get(b'LibReference', b''), k.get(b'DesignItemId', b'')
            hit = next(((n, f) for f, names in syms for n in (di, lr) if n and n in names), None)
            if hit is None and lr in hmap:
                hit = (hmap[lr], syms[0][0])
            if hit:
                name, lib = hit
            else:
                missing.setdefault((lr or di).decode('latin1'), []).append(f"{sheet.split('.')[0]}:{des.get(i)}")
                continue
            for key in VAULT_SYM:
                b = delkey(b, key)
            b = setkey(b, b'LibReference', name)
            b = setkey(b, b'DesignItemId', name)
            b = setkey(b, b'SourceLibraryName', lib)
            b = setkey(b, b'LibraryPath', b'*')
            if b != recs[i][1]:
                total['sym'] += 1
            recs[i][1] = b
        for i, (t, b) in enumerate(recs):
            if not b.startswith(b'|RECORD=45|'):
                continue
            k = kv(b)
            if k.get(b'ModelType') != b'PCBLIB' or lists.get(int(k[b'OwnerIndex']) + 1) not in comp:
                continue
            if k.get(b'IsCurrent') != b'T' and k.get(b'ModelName') not in F:
                drop.add(i)
                continue
            assert k.get(b'ModelName') in F, (sheet, k.get(b'ModelName'))
            nb = b
            for key in VAULT_FP:
                nb = delkey(nb, key)
            if nb != b:
                total['fp'] += 1
            recs[i][1] = nb
        # a dropped footprint takes its children along (pin map RECORD=46, parameters RECORD=48)
        grew = True
        while grew:
            grew = False
            for i, (t, b) in enumerate(recs):
                if i not in drop and b'|OwnerIndex=' in b and int(kv(b)[b'OwnerIndex']) + 1 in drop:
                    assert not b.startswith((b'|RECORD=1|', b'|RECORD=44|')), (sheet, i)
                    drop.add(i)
                    grew = True
        nfp = sum(1 for i in drop if recs[i][1].startswith(b'|RECORD=45|'))
        keep = [i for i in range(len(recs)) if i not in drop]
        new_index = {old: new for new, old in enumerate(keep)}
        out = []
        for old in keep:
            t, b = recs[old]
            m = re.search(rb'\|OwnerIndex=(-?\d+)', b)
            if m and int(m.group(1)) >= 0:
                b = b[:m.start(1)] + str(new_index[int(m.group(1)) + 1] - 1).encode() + b[m.end(1):]
            out.append([t, b])
        out[0][1] = setkey(out[0][1], b'Weight', str(len(out) - 1).encode())
        total['deleted'] += nfp
        # checks: every owner exists, components intact, one current footprint each
        ncomp = sum(1 for t, b in out if b.startswith(b'|RECORD=1|'))
        assert ncomp == len(comp), sheet
        cur = {}
        l2 = {i: int(kv(b)[b'OwnerIndex']) + 1 for i, (t, b) in enumerate(out) if b.startswith(b'|RECORD=44|')}
        for i, (t, b) in enumerate(out):
            m = re.search(rb'\|OwnerIndex=(-?\d+)', b)
            if m and int(m.group(1)) >= 0:
                assert int(m.group(1)) + 1 < len(out), (sheet, i)
            if b.startswith(b'|RECORD=45|') and kv(b).get(b'ModelType') == b'PCBLIB' and kv(b).get(b'IsCurrent') == b'T':
                c = l2.get(int(kv(b)[b'OwnerIndex']) + 1)
                cur[c] = cur.get(c, 0) + 1
        comps_out = [i for i, (t, b) in enumerate(out) if b.startswith(b'|RECORD=1|')]
        assert all(cur.get(c) == 1 for c in comps_out), (sheet, [c for c in comps_out if cur.get(c) != 1])
        print(f"{sheet}: {len(recs)} -> {len(out)} records, {nfp} alternate footprints dropped")
        if write:
            rewrite(sheet, {'FileHeader': dump(out)}, sheet)
            assert len(load(sheet)) == len(out), 'write-back verification failed'
    print(f"symbols relinked {total['sym']}, footprints unlinked from the vault {total['fp']}, "
          f"alternates dropped {total['deleted']}")
    print('symbols in no project library (left as they are):')
    for name, where in sorted(missing.items()):
        print(f"  {name:36s} {len(where):2d}  {' '.join(where)}")


main()
