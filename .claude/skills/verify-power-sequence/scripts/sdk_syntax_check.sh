#!/usr/bin/env bash
# Compile embedded C sources to objects (not linked) against a vendor SDK's real headers, on a
# host that has no vendor toolchain (LEAKCAM: aarch64 box, Bouffalo's T-Head GCC is x86-64 only).
# Uses the clang inside the `ziglang` pip package, installed into a throwaway venv.
#
#   sdk_syntax_check.sh SDK_DIR TARGET "DEFINES" SRC_DIR file.c [file.c ...]
#   sdk_syntax_check.sh ~/bsdk riscv32-linux-musl "-DBL616 -DARCH_RISCV" fw/bl616_pwrmgr main.c k230_power.c
#
# Missing headers are resolved by searching SDK_DIR (up to 40 rounds per file). Diagnostics are
# printed only for SRC_DIR files; SDK-internal warnings are suppressed. Exit 1 on any error.
# Target: use <arch>-linux-musl rather than -freestanding, so libc headers (stdio.h) exist.
set -u
SDK=$1; TARGET=$2; DEFS=$3; SRC=$4; shift 4
VENV=${ZIG_VENV:-/tmp/zigvenv}
[ -x "$VENV/bin/python3" ] || { python3 -m venv "$VENV" && "$VENV/bin/pip" -q install ziglang; } || exit 2
ZIG="$VENV/bin/python3 -m ziglang cc"
INC=""
rc=0
OBJ=$(mktemp -d)            # zig ignores -o /dev/null and drops .o files in the cwd otherwise
trap 'rm -rf "$OBJ"' EXIT
for f in "$@"; do
    for _ in $(seq 1 40); do
        out=$(cd "$OBJ" && $ZIG -target "$TARGET" -c -o "$OBJ/out.o" -Wall -Wextra -Wno-#warnings $DEFS -I"$SRC" $INC "$SRC/$f" 2>&1)
        miss=$(printf '%s\n' "$out" | grep -oE "'[A-Za-z0-9_./-]+\.h' file not found" | head -1 | cut -d"'" -f2)
        [ -z "$miss" ] && break
        hit=$(find "$SDK" -path "*/$miss" -print -quit)
        [ -z "$hit" ] && { echo "$f: $miss not in SDK (sparse checkout too narrow?)"; break; }
        INC="$INC -I${hit%/$miss}"
    done
    ours=$(printf '%s\n' "$out" | grep -E "^[A-Za-z0-9_./-]+\.[ch]:[0-9]+:[0-9]+: (error|warning)" | grep -v "^$SDK")
    if printf '%s\n' "$out" | grep -q "error"; then
        echo "FAIL $f"; printf '%s\n' "$out" | grep -E "error" | head -10; rc=1
    else
        echo "ok   $f"; [ -n "$ours" ] && printf '%s\n' "$ours"
    fi
done
exit $rc
