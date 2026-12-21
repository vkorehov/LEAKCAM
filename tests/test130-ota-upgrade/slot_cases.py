#!/usr/bin/env python3
"""The K230 slot writer on a NAND in memory (host/slot_cases.c): builds it against the real driver source and runs it.

    python3 tests/test130-ota-upgrade/slot_cases.py

Every part the writer touches, the SPL's at the chip's block 0 among them. Run it after ANY change to
firmware/k230_board/rtsmart/drivers/ota_nand, before the driver goes to a board: on 2026-12-21 the SPL's part was
erased on the bench board by a begin that then refused the write ("no block" was 0, the SPL starts at block 0); this
test fails 6 cases on that code. Exit code 0 only when every case says ok.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "..", "..", "firmware", "k230_board", "rtsmart", "drivers", "ota_nand")


def main():
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "slot_cases")
        subprocess.run(["gcc", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                        "-I", os.path.join(HERE, "host", "fake"), "-I", DRIVER,
                        os.path.join(HERE, "host", "slot_cases.c"), "-o", exe], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
    cases = [line for line in r.stdout.splitlines() if line.startswith(("ok  ", "FAIL"))]
    print("\n".join(cases))
    failed = [c for c in cases if c.startswith("FAIL")]
    print(f"{len(cases) - len(failed)} pass, {len(failed)} FAIL")
    if r.returncode != 0 or failed or not cases:
        sys.exit(1)


if __name__ == "__main__":
    main()
