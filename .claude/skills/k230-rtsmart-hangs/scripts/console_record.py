#!/usr/bin/env python3
"""console_record.py PORT MINUTES [--every S] [cmd ...]: record a serial console with timestamps (relative s) to stdout,
sending the commands in turn every S seconds (default 5) until MINUTES pass or trouble shows; trouble = a boot banner,
trap/exception/panic/assert text. Keeps the lines BEFORE a reset, which a read-after-command loop loses.
115200 8N1 (any rate on the BL616 CDC port), no flow control, DTR untouched. Example (K230 console = the BL616 port /dev/ttyACM1):
    console_record.py /dev/ttyACM1 12 "bl616_bench 2000 1514" "bl616_bench 2000 512"
"""
import os, re, select, sys, termios, time

def open_port(path, baud=termios.B115200):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
    a = termios.tcgetattr(fd)
    a[0] = a[1] = a[3] = 0
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[4] = a[5] = baud
    termios.tcsetattr(fd, termios.TCSANOW, a)
    return fd

TROUBLE = re.compile(r"U-Boot SPL|SDK VERSION|OpenSBI v|exception|panic|assert|mcause|Unhandled|backtrace", re.I)
args = sys.argv[1:]
every = 5.0
if "--every" in args:
    i = args.index("--every"); every = float(args[i + 1]); del args[i:i + 2]
port, minutes, cmds = args[0], float(args[1]), args[2:]
fd = open_port(port); t0 = time.time(); end = t0 + minutes * 60; buf = b""; n = 0; nxt = t0
trouble_at = None
while time.time() < end and (trouble_at is None or time.time() - trouble_at < 20):
    if cmds and time.time() >= nxt and trouble_at is None:
        os.write(fd, cmds[n % len(cmds)].encode() + b"\r\n"); n += 1; nxt = time.time() + every
    r, _, _ = select.select([fd], [], [], 0.2)
    if r:
        buf += os.read(fd, 4096)
        *lines, buf = buf.split(b"\n")
        for ln in lines:
            s = ln.decode(errors="replace").rstrip()
            print(f"{time.time() - t0:8.2f} {s}", flush=True)
            if trouble_at is None and TROUBLE.search(s) and time.time() - t0 > 2:
                trouble_at = time.time(); print(f"--- trouble at {trouble_at - t0:.2f} s (recording 20 s more)", flush=True)
print(f"--- end, {n} commands sent, {time.time() - t0:.0f} s")
