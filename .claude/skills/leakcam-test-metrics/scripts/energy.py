#!/usr/bin/env python3
"""energy.py --ma <mA>[,<mA>...] --s <seconds> [--vbat 3.8] [--per-day N] [--idle-ma <mA>] [--usb]

Power and energy of one tested activity from current readings (meter at USB VBUS or in the battery lead):
  power   P = I x VBAT (mW)       (at USB: the board's current x VBAT, not x 5 V: the linear charger's drop is
                                    not paid on battery; give --usb to be reminded the reading must be with D1 off)
  energy  E = P x t (mJ), and the charge from the cell Q = I x t (uAh)
  --idle-ma subtracts the idle baseline: the activity's own extra cost
  --per-day N: per day (N repetitions) in mAh and as a share of one 1000 mAh cell per month
Several --ma values are averaged (readings taken through the activity).
"""
import sys

def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

ma = [float(x) for x in arg("--ma").split(",")]
s = float(arg("--s")); vbat = float(arg("--vbat", 3.8)); idle = float(arg("--idle-ma", 0)); n = float(arg("--per-day", 0))
i = sum(ma) / len(ma); extra = i - idle
for label, cur in (("total", i), ("over idle", extra)) if idle else (("total", i),):
    p_mw = cur * vbat
    print(f"{label:10s} I {cur:8.1f} mA  P {p_mw:8.1f} mW  over {s:g} s: E {p_mw * s:9.1f} mJ, Q {cur * s / 3.6:9.1f} uAh")
    if n:
        mah_day = cur * s / 3600 * n
        print(f"{'':10s} x {n:g}/day: {mah_day:.2f} mAh/day = {mah_day * 30:.1f} mAh/month = {mah_day * 30 / 10:.1f} % of a 1000 mAh cell per month")
if "--usb" in sys.argv:
    print("(at USB: valid only with the cell charged, D1 off, and this cable the only power path)")
