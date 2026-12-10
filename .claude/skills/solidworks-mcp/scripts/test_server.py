#!/usr/bin/env python3
"""Test tools/solidworks-mcp/solidworks_mcp.py on Linux, without SolidWorks: fake COM (fakecom.py),
the real server on a free port, an MCP client over Streamable HTTP calling every tool.

  <venv with mcp>/bin/python test_server.py ~/k230d-hw/LEAKCAM/tools/solidworks-mcp

Exits 1 on the first wrong answer. Extend fakecom.py whenever real SolidWorks behaves differently
from it (that is how the RevisionNumber-as-property and COM-object-is-callable bugs got through).
"""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.abspath(sys.argv[1])


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


GENPY = tempfile.mkdtemp(prefix="fake_genpy_")
RUNDIR = tempfile.mkdtemp(prefix="fake_mcp_run_")       # the server's cwd: test files never land in the repo
LOGFILE = os.path.join(RUNDIR, "solidworks_mcp.log")
STALE = os.path.join(GENPY, "83A33D31-27C5-11CE-BFD4-00400513BB57x0x34x0.py")   # an old makepy of sldworks.tlb


def start(port):
    open(STALE, "w").close()
    code = ("import sys; sys.path[:0] = [%r, %r]; import fakecom, solidworks_mcp; "
            "sys.argv = ['x', '--host', '127.0.0.1', '--port', '%d', '--busy-wait', '1']; solidworks_mcp.main()"
            % (HERE, SERVER_DIR, port))
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         cwd=RUNDIR, env=dict(os.environ, FAKE_GENPY=GENPY, SOLIDWORKS_MCP_LOG=LOGFILE))
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return p
        except OSError:
            time.sleep(0.2)
    p.kill()
    raise SystemExit("server did not start:\n" + p.stdout.read())


PART_A = os.path.join(tempfile.gettempdir(), "hot_a.sldprt")
PART_B = os.path.join(tempfile.gettempdir(), "fan_b.sldprt")
ASM = os.path.join(tempfile.gettempdir(), "fan_duct.sldasm")


async def calls(port):
    from mcp import Client
    checks = [
        ("sw_info", {}, "SolidWorks 34."),
        ("open_document", {"path": r"C:\x\MIFA.step"}, "opened MIFA"),
        ("sw_info", {}, "MIFA"),
        ("run_python", {"code": 'print(get(sw, "RevisionNumber")); result = get(model, "GetTitle")'}, "result: 'MIFA'"),
        ("run_python", {"code": 'result = type(get(sw, "GetMathUtility")).__name__'}, "MathUtility"),
        ("run_python", {"code": 'result = get(sw.TestSurface, "IsCylinder")'}, "result: True"),
        ("run_python", {"code": "1/0"}, "ZeroDivisionError"),
        ("snapshot", {}, "image/png"),
        ("snapshot", {"box": [17.6, 1.8, 25.8, 20.8, 5.8, 29.6]}, "image/png"),
        ("run_python", {"code": "result = [round(v * 1000, 1) for v in model.zoom_box]"}, "[17.6, 1.8, 25.8, 20.8, 5.8, 29.6]"),
        ("snapshot", {"box": [1, 2, 3]}, "box needs 6 numbers"),
        ("run_python", {"code": "import os; result = (os.environ['GIT_TERMINAL_PROMPT'], os.environ['GCM_INTERACTIVE'])"},
         "result: ('0', 'Never')"),
        ("run_python", {"code": "result = transform([1, 0, 0, 0, 0, 1, 0, -1, 0], [0.001, 0, 0]).ArrayData[9]"},
         "result: 0.001"),
        ("run_python", {"code": "result = members('IInterference')[0]"}, "'Volume'"),
        ("run_python", {"code": "result = members('IInterference')[1]"}, "['GetInterferenceBody', 'IGetComponents']"),
        ("interference", {}, "not an assembly"),
        ("run_python", {"code": "sw.OpenAssembly(); result = 1"}, "result: 1"),
        ("sw_info", {}, "(+2 documents loaded without a window)"),
        ("interference", {}, "base-1 / camera-1: 0.146 mm3, box [-1.0, -7.2, 2.0, 1.0, -7.18, 3.0]"),
        ("close_all", {}, "closed 3 documents"),
        ("import_part", {"step": r"C:\x\hotend.step", "path": r"C:\x\hotend.SLDPRT"}, "imported C:\\x\\hotend.step as"),
        ("import_part", {"step": r"C:\x\hotend.step", "path": r"C:\x\hotend.SLDASM"}, "imported as a part; save it as .sldprt"),
        ("new_assembly", {"parts": [PART_A], "path": ASM}, "default assembly template missing"),
        ("run_python", {"code": "import os, tempfile; d = tempfile.gettempdir(); open(os.path.join(d, 'fake.asmdot'), 'w').close(); sw.SetTemplate(os.path.join(d, 'fake.asmdot'))\n"
                                "for n in ('hot_a.sldprt', 'fan_b.sldprt'): open(os.path.join(d, n), 'w').close()\nresult = 1"}, "result: 1"),
        ("new_assembly", {"parts": [PART_A, r"C:\nope\x.step"], "path": ASM}, "not a saved part or assembly"),
        ("new_assembly", {"parts": [PART_A, PART_B], "path": ASM}, "hot_a-1, fan_b-1"),
        ("run_python", {"code": "result = [c.Name2 for c in model.GetComponents(True)]"}, "['hot_a-1', 'fan_b-1']"),
        ("run_python", {"code": "result = [c.Transform2.ArrayData[9:12] for c in model.GetComponents(True)]"},
         "[[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]"),
        ("dismiss_dialog", {}, "no SolidWorks dialog open"),
        ("sw_info", {}, "SolidWorks 34.0.0"),
        ("run_python", {"code": "sw.Close(); result = 'closed'"}, "result: 'closed'"),     # the user closes SolidWorks:
        ("run_python", {"code": "result = get(sw, 'RevisionNumber')"}, "result: '34.0.0'"),   # the next call starts it
    ]
    fails = 0
    if True:
        async with Client(f"http://127.0.0.1:{port}/mcp") as s:
            # the 2026-07-28 protocol keeps Claude Code connected while the PC sleeps (legacy gave up)
            ok = s.protocol_version == "2026-07-28"
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} protocol {s.protocol_version}")
            tools = sorted(t.name for t in (await s.list_tools()).tools)
            print("tools:", tools)
            ok = "restart" in tools      # runs schtasks/taskkill: checked on the PC, not here
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} restart tool listed")
            for name, args, want in checks:
                res = await s.call_tool(name, args)
                c = res.content[0]
                got = getattr(c, "text", None) or f"{c.type} {getattr(c, 'mime_type', None) or getattr(c, 'mimeType', '')}"
                ok = want in got
                fails += not ok
                print(f"{'ok  ' if ok else 'FAIL'} {name} {args} -> {got[:120]!r}")
            # a long tool call must not hold up other requests: Claude Code lists the tools again
            # after a reconnect and drops the server when that times out
            slow = asyncio.create_task(s.call_tool("run_python", {"code": "import time; time.sleep(3)"}))
            await asyncio.sleep(0.3)
            t0 = time.monotonic()
            await s.list_tools()
            dt = time.monotonic() - t0
            st = (await s.call_tool("status", {})).content[0].text
            ok = "busy with run_python: import time; time.sleep(3)" in st
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} status during it -> {st[:90]!r}")
            ok = "now in (innermost last):" in st and "run_python line 1: import time; time.sleep(3)" in st
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} status names the line it hangs in -> {st[st.find('now in'):][:90]!r}")
            t0 = time.monotonic()
            other = (await s.call_tool("sw_info", {})).content[0].text
            wait = time.monotonic() - t0
            ok = "busy with run_python" in other and "not started" in other and wait < 2.5
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} sw_info while busy (busy-wait 1 s) -> {wait:.1f} s {other[:80]!r}")
            await slow
            ok = dt < 1.0
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} tools/list during a 3 s run_python -> {dt:.2f} s")
            # background job: returns at once, output readable while it runs and after
            r = (await s.call_tool("run_python", {"code": "import time\nprint('step 1')\ntime.sleep(2)\nresult = 42",
                                                   "wait": False})).content[0].text
            jid = int(r.split()[1])
            await asyncio.sleep(0.5)
            mid = (await s.call_tool("job", {"id": jid})).content[0].text
            await asyncio.sleep(2.5)
            end = (await s.call_tool("job", {"id": jid})).content[0].text
            ok = r.startswith("job ") and "running" in mid and "step 1" in mid and "finished" in end and "result: 42" in end
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} background job -> {r!r} / {mid[:40]!r} / {end[-30:]!r}")
            # a call blocked by a SolidWorks dialog: status names it, dismiss_dialog presses Cancel
            r = (await s.call_tool("run_python", {"code": "sw.ShowDialog()\nresult = sw.WaitDialog()", "wait": False})).content[0].text
            djid = int(r.split()[1])
            await asyncio.sleep(0.5)
            st = (await s.call_tool("status", {})).content[0].text
            ok = "waiting on a dialog: 'SOLIDWORKS': Save changes? [buttons: &Yes, No, Cancel]" in st
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} status names the dialog -> {st[:140]!r}")
            dm = (await s.call_tool("dismiss_dialog", {})).content[0].text
            await asyncio.sleep(0.5)
            end = (await s.call_tool("job", {"id": djid})).content[0].text
            ok = dm == "'SOLIDWORKS': pressed Cancel" and "result: 'dialog gone'" in end
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} dismiss_dialog -> {dm!r} / {end[-30:]!r}")
            st = (await s.call_tool("status", {})).content[0].text
            ok = st == "SolidWorks is idle"
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} status after it -> {st!r}")
            # a runaway loop (once 20 min over the board's faces): timeout ends it, keeping the output,
            # and the code's own "except Exception" does not swallow the stop
            t0 = time.monotonic()
            r = (await s.call_tool("run_python", {"code": "print('looping')\nwhile True:\n    try:\n        pass\n    except Exception:\n        pass",
                                                   "timeout": 1})).content[0].text
            dt = time.monotonic() - t0
            ok = "looping" in r and "stopped: timeout reached" in r and dt < 3
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} run_python timeout -> {dt:.1f} s {r!r}")
            # a one-line comprehension calling get() (no line events while it runs; 48 min deaf to stop and
            # timeout over MIFA's bodies, 2026-10-20): the timeout ends it, and so does stop as a job
            t0 = time.monotonic()
            r = (await s.call_tool("run_python", {"code": "print('compr')\nresult = [get(sw, 'RevisionNumber') for _ in range(10**9)]",
                                                   "timeout": 1})).content[0].text
            dt = time.monotonic() - t0
            ok = "compr" in r and "stopped: timeout reached" in r and dt < 3
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} run_python timeout in a comprehension -> {dt:.1f} s {r!r}")
            r = (await s.call_tool("run_python", {"code": "result = [get(sw, 'RevisionNumber') for _ in range(10**9)]", "wait": False})).content[0].text
            cjid = int(r.split()[1])
            await asyncio.sleep(0.5)
            sp = (await s.call_tool("stop", {})).content[0].text
            end = (await s.call_tool("job", {"id": cjid})).content[0].text
            ok = sp.startswith("stopped run_python") and "stopped: stop was called" in end
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} stop in a comprehension -> {sp!r} / {end[-30:]!r}")
            # stop ends a background job at once and frees SolidWorks for the next call
            r = (await s.call_tool("run_python", {"code": "n = 0\nwhile True:\n    n += 1", "wait": False})).content[0].text
            sjid = int(r.split()[1])
            await asyncio.sleep(0.5)
            st = (await s.call_tool("status", {})).content[0].text
            sp = (await s.call_tool("stop", {})).content[0].text
            end = (await s.call_tool("job", {"id": sjid})).content[0].text
            after = (await s.call_tool("run_python", {"code": "result = 'free'"})).content[0].text
            ok = "stop ends it" in st and sp.startswith("stopped run_python") and "stopped: stop was called" in end and "result: 'free'" in after
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} stop -> {st[-40:]!r} / {sp!r} / {end[-30:]!r} / {after!r}")
            log_ = open(LOGFILE).read() if os.path.exists(LOGFILE) else ""
            ok = "start run_python: import time; time.sleep(3)" in log_ and "end   run_python: import time" in log_ \
                and "output of run_python" in log_ and "stopped: stop was called" in log_
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} log file -> {len(log_.splitlines())} lines {log_.splitlines()[:1]!r}")
            sp = (await s.call_tool("stop", {})).content[0].text
            ok = sp == "SolidWorks is idle: nothing to stop"
            fails += not ok
            print(f"{'ok  ' if ok else 'FAIL'} stop when idle -> {sp!r}")
    return fails


def main():
    port = free_port()
    p = start(port)
    try:
        fails = asyncio.run(calls(port))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", data=b"{}", headers={
            "Host": f"evil.example:{port}", "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"})
        try:
            urllib.request.urlopen(req, timeout=5)
            code = 200
        except urllib.error.HTTPError as e:
            code = e.code
        ok = code == 421
        fails += not ok
        print(f"{'ok  ' if ok else 'FAIL'} foreign Host header refused -> {code}")
        ok = not os.path.exists(STALE) and os.path.exists(os.path.join(GENPY, "rebuilt"))
        fails += not ok
        print(f"{'ok  ' if ok else 'FAIL'} stale sldworks.tlb makepy cache removed at start, gen_py rebuilt")
    finally:
        p.kill()
    print("solidworks-mcp:", "FAIL" if fails else "all checks pass")
    sys.exit(1 if fails else 0)


main()
