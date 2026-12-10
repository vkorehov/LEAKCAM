---
name: migrate-altium-vault
description: Move an Altium project's schematic components off the Altium Content Vault / workspace onto the project's own file libraries (SchLib + PcbLib) from Linux without Altium - symbol links to the SchLib, footprint links to the project PcbLibs, vault GUIDs removed, unused vault alternate footprints dropped - by rewriting the .SchDoc binary records. Use when asked to switch components "from vault to library", make every symbol/footprint resolve locally, or make a project work without the Altium workspace. Uses the helpers of `edit-altium-schematic`; verify with `review-altium-schematic`'s netlist. Reference run: LEAKCAM, 269 components across 8 sheets, 2026-09-30.
---

# Migrate an Altium project from the vault to file libraries

## 1. What has to exist first (Altium, by the user)

The script only changes links. The library content must already be in the project, and only
Altium makes it exactly (footprints with their 3D models, symbols with their graphics):

1. **Footprints.** In the PcbDoc: Design -> Make PCB Library. Save it under a new name (e.g.
   `<PROJECT>.PcbLib`): the default name is the PcbDoc's and can clash with an existing
   library. Add it to the project.
2. **Symbols.** In the schematic project: Design -> Make Schematic Library, updating the
   project SchLib. Symbols missing from every SchLib are reported and left untouched.
3. **Close the sheets in Altium,** commit, push. Afterwards the user pulls (Git cannot merge
   these binaries; a concurrent Altium save loses one side).

Do not try to write SchLib/PcbLib content yourself: embedded models carry an Altium checksum
that is not CRC32/Adler, and a library with a wrong one may be rejected or broken.

## 2. Commands

```
M=~/.claude/skills/migrate-altium-vault/scripts/vault_to_library.py
cd <project folder>                       # the .SchDoc, .SchLib and .PcbLib files
python3 $M --schlib MAIN.SchLib --schlib OTHER.SchLib *.SchDoc   # dry run: counts, symbols with no library
python3 $M --write --schlib MAIN.SchLib --schlib OTHER.SchLib *.SchDoc
# --schlib in priority order (a symbol in both goes to the first); default: every SchLib in the
# folder, sorted. Hash-mapped vault symbols come from the first. Idempotent: a rerun changes nothing.
```

Verify that only the library references changed (nets, pins, values identical):

```
N=~/.claude/skills/review-altium-schematic/scripts/altium_sch_netlist.py
mkdir -p /tmp/nl/before /tmp/nl/after
for f in *.SchDoc; do python3 $N $f > /tmp/nl/before/$f.txt; done     # before --write
for f in *.SchDoc; do python3 $N $f > /tmp/nl/after/$f.txt; done      # after
mask() { sed -E 's/^( *[A-Z]+[0-9A-Z_]* +)[^ ]+ +/\1LIBREF /' "$1" | tr -s ' '; }
for f in /tmp/nl/before/*.txt; do diff <(mask $f) <(mask /tmp/nl/after/$(basename $f)) || echo "CHANGED $f"; done
```

The user then runs Design -> Update PCB Document in Altium: it must find nothing to change.

## 3. What the script does

Per component (RECORD=1), the target symbol, first match wins:
1. `DesignItemId`, then `LibReference`, in the `--schlib` libraries in order;
3. a vault symbol hash (32 hex `LibReference`) mapped to the `CMP-*` symbol that vault parts
   with the same hash carry: Make Schematic Library names symbols by `DesignItemId`, so hash
   references never match by name.

It sets `LibReference` = `DesignItemId` = the symbol name, `SourceLibraryName`, `LibraryPath=*`,
and deletes `VaultGUID ItemGUID RevisionGUID SymbolVaultGUID SymbolItemGUID SymbolRevisionGUID`.

Per footprint (RECORD=45, ModelType=PCBLIB, under the component's RECORD=44 list):
- current and alternates found in a project PcbLib: `ModelVaultGUID ModelItemGUID
  ModelRevisionGUID UseComponentLibrary DatalinksLocked DatabaseDatalinksLocked` removed. The
  link stays `ModelDatafileEntity0=<name>`, `ModelDatafileKind0=PCBLib` with no library file:
  "any project library", the form Altium writes for local parts;
- alternates in no project PcbLib (the vault's `-IPC_A/B/C` variants): deleted together with
  their children (RECORD=46 pin map, RECORD=48 parameter list).

Deleting records renumbers every `OwnerIndex` (the only cross-reference in `FileHeader`; the
`Additional` and `Storage` streams are fixed headers) and sets the header `Weight` to the record
count minus one. Checks before writing: component count unchanged, every owner exists, exactly
one current footprint per component.

## 4. Rules learned

- **Shared generic symbols.** Hash-mapped passives (all resistors on one `CMP-*` resistor symbol,
  all capacitors on one capacitor symbol) keep their own values, parameters and footprints on
  the sheet. Never run Tools -> Update From Libraries with parameter or model updates on them:
  it would copy the library symbol's parameters (Comment, Description with the LCSC number,
  footprint) onto every part. Update PCB Document is safe.
- **Missing symbols** are listed with their designators and left fully untouched (vault links
  included): make them in Altium (step 1.2), push, run the script again. It is idempotent.
- **Footprints must all resolve** before `--write`: the script asserts every current footprint
  name is in some project PcbLib.
- The same footprint name in two project PcbLibs resolves to the first in project order; that
  is fine when the copies are identical (Make PCB Library copies are).
- `kv()` of the edit skill leaves a trailing NUL on the last value: strip it before parsing
  integers (`OwnerIndex=30\x00`).

## 5. Files

- `scripts/vault_to_library.py`: the migration (imports `load`, `dump`, `setkey`, `kv` from
  `edit-altium-schematic/scripts/altium_sch_edit.py` and `rewrite` from `cfb_rewrite.py`).
