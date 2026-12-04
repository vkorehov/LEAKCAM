#!/usr/bin/env python3
"""test153 (USB part): the leak check's answer reaches the BL616 at once (DESIGN.md 5.3.30). On USB power (the bench;
no hand, no phone), the server's answers fixed by the test (PUT check-answer: no real net, user 2026-11-18: "use mock
answers for server", "only few tests do real net"):
  1. answered at once (next -1, checkin 20): DONE,sent,sent,n=-1,c=20, the BL616's check-in interval 20 s
  2. next 120: the BL616 sets its RTC wake for the follow-up (`leak` says next in ~120 s)
  3. next 15: the K230 stays on, takes the follow-up itself 15 s after the answer, a second DONE (next -1 then)
  4. a slow server (30 s): the K230 waits (45 s on the bench PC), DONE sent
  5. no server: DONE,noserver,noserver,n=-1,c=-1 after the K230's tries, the interval kept
  6. 8 checks: no memory growth on either chip
The battery steps (the RTC wake from HBN, the cut, a reset between) need the relay box: README "Open".
    tests/test153-check-answer-sets-wake/run.py
"""
import atexit
import os
import re
import sys
import time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "test-runner"))
from harness import Run, bl   # noqa: E402
from board import BL_PORT, K230_PORT, cmd, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware, intervals, server_start, server_stop, server_up   # noqa: E402

CHECKIN = 20            # the check-in interval the mocked answers carry (c=)
CHECK_S = 75            # a check at most: capture, upload, the K230's 45 s wait for the answer (bench PC, 2026-11-18)
DONE_RE = r"leak: DONE [^\n]*\n"
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def done_of(out):
    m = re.search(r"leak: DONE (\S+) (\d+) ms after the ask", out)
    return (m.group(1), int(m.group(2))) if m else (None, None)


def leak_check(secs=CHECK_S):
    """`leak check` on the BL616 -> (DONE's fields, ms CHECK -> DONE, the BL616's lines)"""
    out = re.sub(r"\x1b\[[0-9;]*m", "", bl("leak check", secs, r"leak: DONE [^\n]*\n[^\n]*\n"))
    r.clog_write("BL616 leak check", out)
    return done_of(out) + (out,)


def bl_free():
    m = re.search(r"free (\d+) largest \d+ min (\d+)", bl("mem", 1.5))
    return (int(m.group(1)), int(m.group(2))) if m else None


def k230_lines(secs=1):
    new = cmd(r.fd, None, secs)
    r.console += new
    r.clog_write("K230", new)
    return new


r = Run(__file__)
dev = board_id()
fw = firmware()
if fw != "full":
    r.finish(f"not run: the board runs {fw or 'nothing'}, not the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)


def restore():
    """the server up, its answers judged again and the board's intervals back to the default on every way out"""
    try:
        server_start()
        check_answer(dev)
        intervals(dev)
    except Exception as e:
        log(f"restore: {e!r}")


atexit.register(restore)
intervals(dev, checkin=CHECKIN)

# 1. answered at once
check_answer(dev, -1, CHECKIN)
res, ms, out = leak_check()
up = re.findall(r"job: (\S+) \((\S+), slot (\S+)\): status (-?\d+), upload \+ answer (\d+) ms, total (\d+) ms",
                k230_lines(2))
check("answered at once: DONE sent,sent,n=-1,c=%d" % CHECKIN, res == f"sent,sent,n=-1,c={CHECKIN}", f"{res} in {ms} ms")
check("the BL616 took c= as its check-in interval", f"every {CHECKIN} s" in bl("presence", 2))
if up:
    r.set("Answer -> DONE at the BL616", f"CHECK -> DONE {ms} ms on the BL616 (capture, JPEGs, bridge, upload, the "
          f"mocked answer); on the K230 upload + answer {up[-1][4]} ms of {up[-1][5]} ms")

# 2. next 120: the follow-up's RTC wake
check_answer(dev, 120, CHECKIN)
res, ms, out = leak_check()
nxt = re.search(r"next in (\d+) s", bl("leak", 2))
check("next 120: DONE n=120 and the BL616's RTC wake set for it",
      res == f"sent,sent,n=120,c={CHECKIN}" and "follow-up in 120 s (RTC)" in out and nxt and
      100 <= int(nxt.group(1)) <= 120, f"{res}; leak: next in {nxt.group(1) if nxt else '?'} s")

# 3. next 15: the K230 kept on, the follow-up taken by the K230 itself, its own DONE
check_answer(dev, 15, CHECKIN)
bfd = openp(BL_PORT)                         # one reader for both DONEs (the second comes without a command)
try:
    out = re.sub(r"\x1b\[[0-9;]*m", "", cmd(bfd, "leak check", CHECK_S, r"leak: DONE [^\n]*\n[^\n]*\n"))
    t_first = time.time()
    check_answer(dev, -1, CHECKIN)           # the follow-up is answered "no more"
    out2 = re.sub(r"\x1b\[[0-9;]*m", "", cmd(bfd, None, 15 + CHECK_S, DONE_RE))
    gap = time.time() - t_first
finally:
    os.close(bfd)
r.clog_write("BL616 follow-up", out + out2)
k = k230_lines(2)
res1, _ = done_of(out)
res2, _ = done_of(out2)
check("next 15: DONE n=15, the K230 kept on", res1 == f"sent,sent,n=15,c={CHECKIN}" and "kept on" in out, f"{res1}")
check("the K230 took the follow-up itself (no new session): a second DONE n=-1 after 15 s + one check",
      res2 == f"sent,sent,n=-1,c={CHECKIN}" and "(follow, slot -)" in k and 15 <= gap <= 15 + CHECK_S and
      "session" not in out2, f"{res2} after {gap:.0f} s")

# 4. a slow server: the K230 waits for the answer
check_answer(dev, -1, CHECKIN, delay_ms=30000)
res, ms, out = leak_check()
check("a 30 s judgement waited for: DONE sent,sent", res == f"sent,sent,n=-1,c={CHECKIN}" and ms and ms >= 30000,
      f"{res} in {ms} ms")
check_answer(dev, -1, CHECKIN)

# 5. no server
server_stop()
res, ms, out = leak_check()
check("no server: DONE noserver,noserver,n=-1,c=-1", res == "noserver,noserver,n=-1,c=-1", f"{res} in {ms} ms")
check("no server: the check-in interval kept", f"every {CHECKIN} s" in bl("presence", 2))
server_start()
check("the server back", server_up(20) is not None)
check_answer(dev, -1, CHECKIN)               # the server keeps the mocks in memory: set again after its start

# 6. repeated: memory on both chips
mem0 = bl_free()
times, mems, results = [], [], []
for i in range(8):
    res, ms, _ = leak_check()
    times += [ms] if ms else []
    results.append(res)
    k230_lines(1)
    mems.append(bl_free())                   # per cycle: a leak grows with the count, a one-off settles
log("per check", results, mems)
mem1 = bl_free()
HEAP_RE = r"job: done: t \d+ ms, heap \+(-?\d+) B"
heaps = [int(x) for x in re.findall(HEAP_RE, r.console)]
check("8 checks: all answered", len(times) == 8 and all(x == f"sent,sent,n=-1,c={CHECKIN}" for x in results),
      results[-1])
check("8 checks: the K230 program's heap does not grow", len(heaps) >= 8 and heaps[-1] <= heaps[-8],
      f"heap + {heaps[-8:]} B")
check("8 checks: the BL616's free heap does not shrink", mem0 and mem1 and mem1[0] >= mem0[0] - 512, f"{mem0} -> {mem1}")
sizes = re.findall(r"JPEG (\d+) / (\d+) B, (\d+) ms", r.console)
if times:
    r.set("Check on battery: wake / READY / capture / upload / answer / DONE / rails off",
          f"on USB, mocked answer: CHECK -> DONE {min(times)}-{max(times)} ms (median {sorted(times)[len(times) // 2]}); "
          f"capture + JPEGs {sizes[-1][2] if sizes else '?'} ms, JPEGs {sizes[-1][0] if sizes else '?'} / "
          f"{sizes[-1][1] if sizes else '?'} B; battery steps open")
r.set("Memory BL616 / K230 (start / min / end), leak", f"BL616 free {mem0} -> {mem1} over 8 checks, per check {mems}; "
      f"K230 heap {heaps[-8:]} B")
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated")
failed = [c for c in checks if not c[1]]
summary = f"USB part: {len(checks) - len(failed)}/{len(checks)} checks pass."
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
