#!/usr/bin/env python3
"""Rewrite an OLE2 / CFB compound file (Altium .SchDoc/.PcbDoc/.PcbLib) with one or
more streams replaced by data of a DIFFERENT length.  olefile can only overwrite a
stream in place with the same size; this re-serialises the whole container while
keeping the original directory tree (names, sibling/child links, CLSIDs, state
bits, timestamps), so the reader sees exactly the same structure.

    from cfb_rewrite import rewrite
    rewrite('X.SchDoc', {'FileHeader': new_bytes}, 'X.SchDoc')     # path string 'Storage/Data' for nested streams

Layout produced: v3, 512-byte sectors, 64-byte mini sectors, streams < 4096 bytes in
the mini stream (as the spec requires), FAT chains sequential, DIFAT in the header
(enough for files up to ~6.8 MB of FAT coverage = ~ 870 MB; DIFAT sectors are
written if more are needed).  Verified by round-tripping Altium files: 7z and
olefile read the result, byte-identical stream contents.
"""
import struct, sys, olefile

ENDOFCHAIN = 0xFFFFFFFE; FREESECT = 0xFFFFFFFF; FATSECT = 0xFFFFFFFD; DIFSECT = 0xFFFFFFFC
SS = 512; MS = 64; CUTOFF = 4096

def rewrite(src, replacements, dst):
    ole = olefile.OleFileIO(src)
    entries = ole.direntries                      # index == sid
    data = {}
    for sid, e in enumerate(entries):
        if e is None or e.entry_type != olefile.STGTY_STREAM: continue
        path = '/'.join(_path(ole, sid))
        data[sid] = replacements.get(path, ole.openstream(path).read())
    # --- lay out mini stream (streams < CUTOFF) and big streams
    mini = bytearray(); mini_start = {}; minifat = []
    for sid, d in data.items():
        if len(d) < CUTOFF and len(d) > 0:
            start = len(mini) // MS; n = (len(d) + MS - 1) // MS
            mini += d + b'\0' * (n * MS - len(d)); mini_start[sid] = start
            minifat += list(range(start + 1, start + n)) + [ENDOFCHAIN]
    sectors = []                                   # list of 512-byte payloads (excluding header)
    fat = []
    def add_chain(blob):
        n = (len(blob) + SS - 1) // SS
        if n == 0: return ENDOFCHAIN
        first = len(sectors)
        for k in range(n):
            sectors.append(blob[k*SS:(k+1)*SS].ljust(SS, b'\0')); fat.append(first + k + 1 if k < n - 1 else ENDOFCHAIN)
        return first
    big_start = {}
    for sid, d in data.items():
        if len(d) >= CUTOFF: big_start[sid] = add_chain(d)
    # mini FAT and mini stream as regular chains
    minifat_blob = b''.join(struct.pack('<I', v) for v in minifat)
    minifat_blob += b'\xff' * ((-len(minifat_blob)) % SS)
    minifat_first = add_chain(minifat_blob) if minifat else ENDOFCHAIN
    n_minifat = (len(minifat_blob) + SS - 1) // SS if minifat else 0
    mini_first = add_chain(bytes(mini)) if mini else ENDOFCHAIN
    # directory: rebuild entries with new starts/sizes
    dir_entries = []
    for sid, e in enumerate(entries):
        if e is None:
            dir_entries.append(b'\0' * 128); continue
        name = e.name.encode('utf-16-le') + b'\0\0'
        if e.entry_type == olefile.STGTY_STREAM:
            size = len(data[sid]); start = mini_start.get(sid, big_start.get(sid, ENDOFCHAIN)) if size else ENDOFCHAIN
        elif e.entry_type == olefile.STGTY_ROOT:
            size = len(mini); start = mini_first
        else:
            size = 0; start = ENDOFCHAIN
        clsid = e.clsid.encode() if False else _clsid_bytes(e)
        dir_entries.append(name.ljust(64, b'\0')[:64] + struct.pack('<HBBIII', len(name), e.entry_type, e.color, _sid(e.sid_left), _sid(e.sid_right), _sid(e.sid_child))
                           + clsid + struct.pack('<IQQIIH', e.dwUserFlags or 0, e.createTime or 0, e.modifyTime or 0, start, size & 0xFFFFFFFF, 0)
                           + b'\0\0')
    dir_blob = b''.join(dir_entries)
    dir_blob += b'\0' * ((-len(dir_blob)) % SS)
    # pad so unused entries in the last sector are valid "unallocated" entries
    dir_first = add_chain(dir_blob)
    # --- FAT sectors: each holds 128 entries; they are also marked in the FAT
    total = len(sectors); n_fat = 0
    while True:
        n_fat_new = (total + n_fat + 127) // 128
        if n_fat_new == n_fat: break
        n_fat = n_fat_new
    n_difat = 0 if n_fat <= 109 else ((n_fat - 109) + 126) // 127
    fat_first = total
    fat_entries = fat + [FATSECT] * n_fat + [DIFSECT] * n_difat
    fat_entries += [FREESECT] * ((-len(fat_entries)) % 128)
    fat_blob = b''.join(struct.pack('<I', v) for v in fat_entries)
    fat_sectors = [fat_blob[k*SS:(k+1)*SS] for k in range(n_fat)]
    assert len(fat_sectors) == n_fat
    difat = list(range(fat_first, fat_first + n_fat))
    header_difat = difat[:109] + [FREESECT] * (109 - min(109, len(difat)))
    difat_sectors = []
    rest = difat[109:]; difat_first = ENDOFCHAIN
    if rest:
        difat_first = fat_first + n_fat
        for k in range(n_difat):
            chunk = rest[k*127:(k+1)*127]; chunk += [FREESECT] * (127 - len(chunk))
            nxt = difat_first + k + 1 if k < n_difat - 1 else ENDOFCHAIN
            difat_sectors.append(b''.join(struct.pack('<I', v) for v in chunk + [nxt]))
    hdr = struct.pack('<8s16sHHHHHHIIIIIIIIII', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', b'\0'*16, 0x3E, 3, 0xFFFE, 9, 6, 0, 0,
                      0, n_fat, dir_first, 0, CUTOFF, minifat_first, n_minifat, difat_first, n_difat)
    hdr += b''.join(struct.pack('<I', v) for v in header_difat)
    assert len(hdr) == 512
    out = bytearray(hdr)
    for s in sectors: out += s
    for s in fat_sectors: out += s
    for s in difat_sectors: out += s
    open(dst, 'wb').write(out)
    return len(out)

def _sid(v): return 0xFFFFFFFF if v is None or v < 0 or v >= 0xFFFFFFFF else v
def _clsid_bytes(e):
    try:
        import uuid
        return uuid.UUID(e.clsid).bytes_le if e.clsid and e.clsid != '' else b'\0' * 16
    except Exception: return b'\0' * 16
def _path(ole, sid):
    for p in ole.listdir(streams=True, storages=True):
        if ole._find(p) == sid: return p
    return None

def verify(a, b):
    """all streams in a exist in b with identical content (except those listed)"""
    oa, ob = olefile.OleFileIO(a), olefile.OleFileIO(b); bad = []
    for p in oa.listdir(streams=True):
        if oa.openstream(p).read() != ob.openstream(p).read(): bad.append('/'.join(p))
    return bad

if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    rewrite(src, {}, dst); print('roundtrip differences:', verify(src, dst))
