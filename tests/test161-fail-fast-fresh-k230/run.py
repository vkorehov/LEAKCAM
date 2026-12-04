#!/usr/bin/env python3
"""test161: the K230's program fails fast and the leak check runs again on a fresh K230 (DESIGN.md 5.3.3, DECIDED
2026-11-19: no camera reopen inside one program run; every failed allocation is fatal; fatal errors leave a crash
record). Whole product flow on the product firmware, USB power, no hand, the server's answer mocked.

Two cases, each by a one-shot K230 test token (job.c; its marker in /sdcard/leakcam makes it fire once):
  grabfail  the check's grab fails  -> FATAL "camera grab failed (test token grabfail)"
  nomem     the next allocation of 64 KB or more fails (alloc.c) -> FATAL "out of memory: malloc(...)"
For each: `leak check`; the program ends with its FATAL; the BL616's crash record holds the line; the check is asked
again at once on a fresh K230 and its DONE comes with both pictures sent; one check counted, not two.
    tests/test161-fail-fast-fresh-k230/run.py
"""
import os
import re
import sys
import time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "test-runner"))
from harness import Run, bl   # noqa: E402
from board import K230_PORT, cmd, log, openp   # noqa: E402
from phone import board_id, firmware   # noqa: E402

SIM = "/sdcard/leakcam/sim"
CASES = [("grabfail", "camera grab failed (test token grabfail)"), ("nomem", "out of memory: ")]
DONE_S = 60               # the FATAL, the fresh K230's boot (~5 s) and its check (~10 s): 2-3x measured to come
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def clean(s):
    return re.sub(r"\x1b\[[0-9;]*m", "", s)


def leak_state():
    """(checks, last result, a check running) from the BL616's `leak`"""
    o = clean(bl("leak", 2))
    m = re.search(r"checks (\d+), wet edges \d+, last (\S+?)(, one running)?,? reference", o)
    return (int(m.group(1)), m.group(2), bool(m.group(3))) if m else (None, None, None)


def record():
    o = clean(bl("crash", 3, r"crash: no record|crash #[^\n]*"))
    return o if "crash #" in o else ""


def k230(c, secs=1):
    """a K230 console command (its port opened afresh: a FATAL's new session takes the old one)"""
    fd = openp(K230_PORT)
    try:
        return cmd(fd, c, secs)
    finally:
        os.close(fd)


def wait(pred, secs, step=0.5):
    t0 = time.time()
    while time.time() - t0 < secs:
        v = pred()
        if v:
            return time.time() - t0, v
        time.sleep(step)
    return None, None


def sim_reset():
    """the sim file back to the image's (no tokens) and the one-shot markers gone"""
    k230(f"rm {SIM}")
    k230(f"cp /sdcard/revision.txt {SIM}")
    for tok, _ in CASES:
        k230(f"rm /sdcard/leakcam/{tok}.done")


def token(tok):
    """the sim file reset, the token appended and read back: True once it is there"""
    sim_reset()
    k230(f"echo {tok} {SIM}")
    return tok in k230(f"cat {SIM}")


r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
bl("crash clear", 1)
times = []
try:
    for tok, words in CASES:
        # the token written and read back: the runner's BL616 reset before the test boots the K230 again and the
        # commands sent before its msh answers are lost (2026-11-20: grabfail never fired, a plain check instead)
        took, _ = wait(lambda: token(tok), 30, 1)
        if took is None:
            check(f"{tok}: the token in {SIM}", False, "not written within 30 s")
            continue
        n0, _, _ = leak_state()
        t0 = time.time()
        bl("leak check", 1)
        took, rec = wait(lambda: words in record() and record(), DONE_S)
        check(f"{tok}: the program's FATAL in the BL616's crash record", rec, (rec or "none").strip()[:160])
        # done = the count went up and none running (the last result alone repeats: two cases' "sent,sent,n=-1,c=60"
        # were equal and the wait never ended, 2026-11-20)
        took, st = wait(lambda: (lambda s: s if s[0] is not None and not s[2] and s[0] > (n0 or 0) else None)(
            leak_state()), DONE_S)
        dt = time.time() - t0
        n1, last1, _ = st or (None, None, None)
        check(f"{tok}: the check asked again on a fresh K230, its DONE with both pictures sent",
              last1 is not None and last1.startswith("sent,sent"), f"{last1} {dt:.1f} s after the ask")
        check(f"{tok}: one check counted (the retry is the same check)", n1 == (n0 or 0) + 1, f"checks {n0} -> {n1}")
        times.append(f"{tok} {dt:.1f} s")
        bl("crash clear", 1)
finally:
    sim_reset()
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated; ask -> DONE after the FATAL: " + ", ".join(times))
failed = [c for c in checks if not c[1]]
summary = f"{len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
