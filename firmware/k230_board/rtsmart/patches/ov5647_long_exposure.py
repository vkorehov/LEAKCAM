#!/usr/bin/env python3
"""The OV5647's long exposure in the dark (install.sh; DESIGN.md 5.3.21; user 2026-11-18: "in dark environments it is
acceptable to sacrifice framerate in favour of recognizable picture").

The SDK's 2592x1944 mode keeps its frame at 2051 lines (66 ms, 15 fps) and caps the exposure at 2039 lines, so a dark
picture was 66 ms at 8x gain (camera 0 in the dark room: noise 0.45 against 0.06-0.09 lamp-lit, tests/test154).
Patched in sensor_set_intg_time_impl (ov5647.c):
  - in the 2592x1944 mode the frame (VTS) follows the exposure, from its 2051 lines up to 32000 (~1.04 s of 32.5 us
    lines), the way the SDK already does it for 640x480 / 1280x720 / 1280x960; shorter exposures keep 15 fps;
  - the exposure clamped to that frame (max_vts - 12) before the u16 cast;
  - its bits 19:16 also go to 0x3500 (the SDK writes 0x3501/0x3502 only: 4095 lines at most).
    ov5647_long_exposure.py <ov5647.c>     idempotent (the marker), fails loudly when the SDK's code changed
"""
import sys

MARK = "LEAKCAM: long exposure"
p = sys.argv[1]
s = open(p).read()
if MARK in s:
    sys.exit(0)
i = s.index("static k_s32 sensor_set_intg_time_impl")
j = s.index("static k_s32 sensor_get_exp_parm_impl", i)
f = s[i:j]
a = ("    } else {\n"
     "    \tmin_vts = max_vts;\n"
     "    }\n")
a2 = ("    } else if((2592 == width) && (1944 == height)) {\n"
      "    \t/* LEAKCAM: long exposure: the frame follows the exposure from 15 fps (2051) to 32000 lines (~1.04 s) */\n"
      "    \tmin_vts = max_vts;\n"
      "    \tmax_vts = 32000;\n"
      "    } else {\n"
      "    \tmin_vts = max_vts;\n"
      "    }\n")
b = ("        exp_line = integraion_time / current_mode->ae_info.one_line_exp_time;\n"
     "        exp_line = MIN(current_mode->ae_info.max_integraion_line, MAX(current_mode->ae_info.min_integraion_line, "
     "exp_line));\n"
     "        if (current_mode->et_line != exp_line)")
b2 = ("        /* LEAKCAM: long exposure: up to the frame's longest (max_vts - 12), clamped before the u16 cast */\n"
      "        float lines = integraion_time / current_mode->ae_info.one_line_exp_time;\n"
      "        exp_line = lines > (float)(max_vts - 12) ? (k_u16)(max_vts - 12) : (k_u16)lines;\n"
      "        exp_line = MAX(current_mode->ae_info.min_integraion_line, exp_line);\n"
      "        if (current_mode->et_line != exp_line)")
c = "ret |= sensor_reg_write(&dev->i2c_info, OV5647_REG_LONG_EXP_TIME_H, ( exp_line >> 4) & 0xff);"
c2 = ("ret |= sensor_reg_write(&dev->i2c_info, 0x3500, ( exp_line >> 12) & 0x0f);   /* LEAKCAM: long exposure bits "
      "19:16 */\n"
      "            \tret |= sensor_reg_write(&dev->i2c_info, OV5647_REG_LONG_EXP_TIME_H, ( exp_line >> 4) & 0xff);")
if f.count(a) != 1 or f.count(b) != 1 or f.count(c) != 3:
    sys.exit(f"ov5647.c changed, cannot apply the long exposure patch ({f.count(a)} {f.count(b)} {f.count(c)})")
f = f.replace(a, a2).replace(b, b2).replace(c, c2)
open(p, "w").write(s[:i] + f + s[j:])
