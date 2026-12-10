#!/usr/bin/env python3
"""boot_time.py [RUNS] [--bl616 /dev/ttyACM0] [--k230 /dev/ttyACM1] [--off S] [--timeout S] [--log FILE]

LEAKCAM K230 cold-boot breakdown with the BL616 test firmware (bl616_powertest): per run `pt_off`, rails off for
--off s (default 5), `pt_on`, then `pt_run` = t0 (reset released); the K230 console is recorded with timestamps until
the agent's READY (or --timeout, default 30 s). Prints each milestone's time after t0 per run, and min / median / max.
Needs NAND boot (pt_boot1 low) and both ports writable (sudo setfacl -m u:$USER:rw <port> after re-enumeration).
"""
import os, re, select, statistics, sys, termios, time

MILESTONES = [            # (name, regex on the K230 console), in boot order
    ("SPL banner", r"U-Boot SPL"),
    ("DDR trained", r"Firmware run has completed"),
    ("OpenSBI", r"OpenSBI v"),
    ("RT-Smart banner", r"Thread Smart Operating System"),
    ("/bin, /sdcard mounted", r"tree: DIR \d+, FILE \d+, DATA \d+"),   # the second UFFS mount's tree line
    ("media stack up", r"gnne_device_init done|SDK VERSION"),
    ("msh prompt", r"msh />"),
    ("agent READY", r"READY not answered|link> .*READY|READY,"),
]

def open_port(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
    a = termios.tcgetattr(fd)
    a[0] = a[1] = a[3] = 0
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[4] = a[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, a)
    return fd

def drain(fd, secs):
    end = time.time() + secs; out = b""
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.05)
        if r:
            out += os.read(fd, 4096)
    return out

def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

runs = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 5
b = open_port(arg("--bl616", "/dev/ttyACM0")); k = open_port(arg("--k230", "/dev/ttyACM1"))
off_s, timeout = float(arg("--off", 5)), float(arg("--timeout", 30))
log = open(arg("--log", "/dev/null"), "a")
results = []
for n in range(runs):
    os.write(b, b"pt_off\r"); drain(b, 1.0); drain(k, off_s)
    os.write(b, b"pt_on\r"); drain(b, 0.5); drain(k, 0.1)
    os.write(b, b"pt_run\r"); t0 = time.time()
    seen, buf, i = {}, b"", 0
    while time.time() - t0 < timeout and i < len(MILESTONES):
        r, _, _ = select.select([k], [], [], 0.02)
        if not r:
            continue
        buf += os.read(k, 4096)
        *lines, buf = buf.split(b"\n")
        for ln in lines:
            s = ln.decode(errors="replace").rstrip()
            t = time.time() - t0
            log.write(f"run {n + 1} {t:8.3f} {s}\n")
            for j in range(i, len(MILESTONES)):     # milestones in order; a later one also completes the earlier
                if re.search(MILESTONES[j][1], s):
                    for jj in range(i, j + 1):
                        seen.setdefault(MILESTONES[jj][0], t)
                    i = j + 1
                    break
    results.append(seen)
    print(f"run {n + 1}: " + ", ".join(f"{m} {seen[m]:.3f}" if m in seen else f"{m} -" for m, _ in MILESTONES), flush=True)
print("\nmilestone (s after reset released)      min    median     max   step (median)")
prev = 0.0
for m, _ in MILESTONES:
    v = [r[m] for r in results if m in r]
    if not v:
        print(f"  {m:32s}      -")
        continue
    med = statistics.median(v)
    print(f"  {m:32s} {min(v):7.3f} {med:8.3f} {max(v):8.3f}  +{med - prev:.3f}")
    prev = med
