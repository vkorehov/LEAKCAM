"""The check pictures the server keeps (media/check on the PC) and what is measured on them, for the camera tests
(test154 the dark room's colour, test155 the long exposure). DESIGN.md 5.3.21.

measure(path) on a full picture (the board's 2592x1936 JPEG):
  rg, bg    R/G and B/G over the lit pixels (above the 20th percentile of brightness, no channel clipped): 1.00 / 1.00
            is a grey scene under a right white balance (the tests' white ceiling)
  mean      the picture's brightness (0-255)
  noise     the mean difference between neighbour pixels on the flat half of the picture (the half of 8x8 blocks with
            the least coarse gradient): grain; a soft picture also reads low
  contrast  the 98th minus the 2nd percentile of brightness: haze or a film on the lens lifts the darks
  sharp     the variance of a Laplacian at half size: detail, but grain counts as detail (gain 8 read 13, gain 1 about
            1 on the same ceiling, 2026-11-19): not a blur measure
  edge      the steepest edges' slope (99.9th percentile of the gradient after a 1.5 px blur that takes the grain out)
            per 100 grey levels of contrast: blur lowers it (the reference cam0 9.97, blurred 2 px 7.33, 5 px 3.73),
            grain does not raise it (+0.17 for sigma 3); depends on the view: compare a camera with itself, same view
  halo      the clipped share (luma >= 250) of the whole picture: a lamp's blown-out area and its flare
measure(path, skip) leaves the blocks in skip (the shot line's lamp= bits) out of every measure but halo
fetch(dev, tmp) the newest check's two pictures and their shot lines (X-Cam<N>-Shot, kept beside each as .shot)
sim_tokens(fd, setting) the capture setting as the K230's test tokens (/sdcard/leakcam/sim), read back
shoot(dev, tmp, name) one leak check and its two pictures as <name>-cam<N>.jpg / .shot (test158, test159)
lamp_bits(pic) the shot line's lamp= blocks
"""
import os
import re
import shutil
import subprocess
import time

import numpy as np
from PIL import Image

from phone import PC

MEDIA = r"C:\hw\leakcam-server\media\check"


def room_mask(shape, skip, gh=3, gw=4):
    """True on the pixels outside the blocks in `skip` (the shot line's lamp= bits, bit r * gw + c of the probe's
    gh x gw map, vicap_cap.c): the room without the lamps in view"""
    h, w = shape
    keep = np.ones((h, w), bool)
    for b in range(gh * gw):
        if (skip >> b) & 1:
            r, c = divmod(b, gw)
            keep[r * h // gh:(r + 1) * h // gh, c * w // gw:(c + 1) * w // gw] = False
    return keep if keep.any() else np.ones((h, w), bool)


def measure(path, skip=0):
    """the measures above; skip: blocks left out of all of them (a lamp in view, lamp=), `halo` the clipped share of
    the whole picture (a lamp's blown-out area and its flare)"""
    from PIL import ImageFilter
    a = np.asarray(Image.open(path).convert("RGB"), np.float32)
    y = a.mean(2)
    keep = room_mask(y.shape, skip)
    yk = y[keep]
    m = (y > np.percentile(yk, 20)) & (a.max(2) < 250) & keep
    r, g, b = (a[..., i][m].mean() for i in range(3))
    d = np.abs(np.diff(y, axis=1))
    # the flat half by the picture's coarse gradient (8x8 blocks), not by d itself: d is mostly whole grey levels, its
    # median 0 left nothing below it (test154's first run read 0.0 / nan, 2026-11-18)
    hb, wb = (d.shape[0] // 8) * 8, (d.shape[1] // 8) * 8
    blk = y[:hb, :wb].reshape(hb // 8, 8, wb // 8, 8).mean((1, 3))
    kb = keep[:hb, :wb].reshape(hb // 8, 8, wb // 8, 8).all((1, 3))
    grad = np.abs(np.diff(blk, axis=1))[:-1, :] + np.abs(np.diff(blk, axis=0))[:, :-1]
    kb = kb[:-1, :-1]
    flat = np.kron((grad <= np.percentile(grad[kb], 50)) & kb, np.ones((8, 8), bool))
    d = d[:flat.shape[0], :flat.shape[1]]
    small = y[::2, ::2]
    lap = small[1:-1, 1:-1] * 4 - small[:-2, 1:-1] - small[2:, 1:-1] - small[1:-1, :-2] - small[1:-1, 2:]
    lk = keep[::2, ::2][1:-1, 1:-1]
    ys = np.asarray(Image.open(path).convert("L").filter(ImageFilter.GaussianBlur(1.5)), np.float32)
    eg = np.hypot(np.abs(np.diff(ys, axis=1))[:-1, :], np.abs(np.diff(ys, axis=0))[:, :-1])
    contrast = float(np.percentile(yk, 98) - np.percentile(yk, 2))
    return {"rg": float(r / g), "bg": float(b / g), "mean": float(yk.mean()), "noise": float(d[flat].mean()),
            "contrast": contrast, "sharp": float(lap[lk].var()),
            "edge": float(100 * np.percentile(eg[keep[:-1, :-1]], 99.9) / max(contrast, 1.0)),
            "halo": float((y >= 250).mean())}


def shot_fields(line):
    """`profile=dark time=528.0 gain=1.00 ...` -> {"profile": "dark", "time": 528.0, ...} (numbers as float)"""
    out = {}
    for kv in line.split():
        k, _, v = kv.partition("=")
        try:
            out[k] = float(v)
        except ValueError:
            out[k] = v
    return out


def newest(dev):
    """the names of the newest check's two pictures on the server"""
    ps = (f"Get-ChildItem {MEDIA}\\{dev}-*-cam*.jpg | Sort-Object LastWriteTime | Select-Object -Last 2 | "
          "ForEach-Object Name")
    return sorted(subprocess.run(["ssh", "-o", "BatchMode=yes", PC, f'powershell -NoProfile -Command "{ps}"'],
                                 capture_output=True, text=True, timeout=30).stdout.split())


def fetch(dev, tmp, before=None):
    """the newest check's pictures (camera 0, 1) and their shot fields ({} when the board sent none); before: the
    names newest() gave before the check: the same ones again means the check sent nothing -> ([], [])"""
    names = newest(dev)
    if before is not None and names == before:
        return [], []
    pics, shots = [], []
    for n in names:
        dst = os.path.join(tmp, n)
        subprocess.run(["scp", "-q", "-o", "BatchMode=yes", f"{PC}:{MEDIA}/{n}".replace("\\", "/"), dst],
                       check=True, timeout=60)
        pics.append(dst)
        sh = dst[:-4] + ".shot"
        got = subprocess.run(["scp", "-q", "-o", "BatchMode=yes", f"{PC}:{MEDIA}/{n[:-4]}.shot".replace("\\", "/"), sh],
                             timeout=30).returncode == 0
        shots.append(shot_fields(open(sh).read()) if got else {})
    return pics, shots


SIM = "/sdcard/leakcam/sim"
SIM_KEYS = ("lit", "target", "tmax", "ledpct", "stack", "afstep", "afmerge", "af")   # no key may end in another (2026-12-20: `afstack=3` read as stack=3 here and in job.c, renamed afmerge)


def sim_tokens(fd, setting):
    """the setting (dict of SIM_KEYS) as the last tokens of the K230's sim file (the last of each counts); a missing
    file is made by a cp of another first (a NAND flash erases it, test155 2026-11-18); read back: every token must be the
    last of its key (2026-11-19, test158 window-side: the first `echo` into an erased file failed before its "open
    file" came back, setting 1 ran lit=auto with the LEDs instead of lit=room)"""
    from board import cmd
    if "failed" in cmd(fd, f"cat {SIM}", 1):
        # msh's echo only appends to a file that exists; right after a NAND flash /sdcard/leakcam is empty (no exposure
        # file either, 2026-11-19 test159): the image's own revision.txt is copied (the K230 reads the file's last
        # 256 bytes, the tokens come after it)
        cmd(fd, f"cp /sdcard/leakcam/exposure {SIM}", 1)
        if "failed" in cmd(fd, f"cat {SIM}", 1):
            cmd(fd, f"cp /sdcard/revision.txt {SIM}", 1)
    for k, v in setting.items():
        cmd(fd, f"echo {k}={v} {SIM}", 1)
    bad = {}
    for _ in (1, 2):
        # as the K230 reads them (job.c sim_curve): msh's echo appends without a newline (`lit=autotarget=105...`), so
        # a value is a word it knows or a number; the console's NULs taken out first (they split tokens)
        text = cmd(fd, f"cat {SIM}", 1).replace("\x00", "")
        got = dict(re.findall(r"(" + "|".join(SIM_KEYS) + r")=(room|led|auto|\d+)", text))
        bad = {k: v for k, v in setting.items() if got.get(k) != str(v)}
        if not bad:
            return
        for k, v in bad.items():
            cmd(fd, f"echo {k}={v} {SIM}", 1)
    raise RuntimeError(f"the sim file does not hold {bad}")


def lamp_bits(pic):
    """the shot line's lamp= blocks (hex; shot_fields would read 440 as a number)"""
    try:
        m = re.search(r"\blamp=([0-9a-fA-F]+)", open(pic[:-4] + ".shot").read())
        return int(m.group(1), 16) if m else 0
    except OSError:
        return 0


def shoot(dev, tmp, name, check_s=75):
    """one leak check (the server's answer mocked by the caller) and its two pictures, kept in tmp as
    <name>-cam<N>.jpg with the shot line beside as .shot -> (pictures, shot fields, seconds); ([], [], s) when the
    check sent none"""
    from board import bl
    before = newest(dev)
    t0 = time.time()
    bl("leak check", check_s, r"leak: DONE [^\n]*\n")
    took = time.time() - t0
    t_up = time.time()                          # the pictures may land after DONE
    while newest(dev) == before and time.time() - t_up < 15:
        time.sleep(0.5)
    pics, shots = fetch(dev, tmp, before)
    if len(pics) != 2:
        return [], [], took
    kept = []
    for c, p in enumerate(pics):
        dst = os.path.join(tmp, f"{name}-cam{c}.jpg")
        shutil.move(p, dst)
        if os.path.exists(p[:-4] + ".shot"):
            shutil.move(p[:-4] + ".shot", dst[:-4] + ".shot")
        kept.append(dst)
    return kept, shots, took
