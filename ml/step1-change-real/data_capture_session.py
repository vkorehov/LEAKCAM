#!/usr/bin/env python3
"""A session of real small leaks under the LEAKCAM itself: the held-out set that matches the product (user,
2026-11-14: "concentrate on small leak detection"; all real water so far is floor puddles from another camera).

One person, a syringe or spray bottle and a ladder; the script takes every picture. At each step it says what to
do, waits for Enter and shoots the scene twice: with the LEDs and in the room's light alone (the board's test token
`lit=`, as tests/test150). Both pictures of each shot (one of each camera) are kept at the camera's full size.

Steps of one round (the room's light stays as it is during a round; start a new round for another light):
  dry                    nothing on the surface yet: the baseline of this round
  light-<what>           still dry, only the light differs (a lamp, a shadow, the curtain): real "no leak" pairs
  single-drop            one drop from the syringe
  drop-cluster           three or four more drops beside it
  damp-spot              a damp spot about 5 cm (one short spray, or a wet finger)
  drip-trail             a thin trail about 15 cm from it
  damp-patch             the spot grown to about 10 cm
  drying-<minutes>       nothing touched, shot again while it dries (as often as wanted)
Each leak step is done on top of the one before, at one place; the place does not matter (ceiling or wall in view).

After every leak step the same scene is shot again at +15 s, +1 min and +5 min (FOLLOW), nothing touched: real
follow-up series (DESIGN.md 5.3.26, 5.3.29: a drop still spreading, the camera's own jitter between shots).

Names (the skill ml-naming; the name is the label, no CSV), in board-<date>-small-leaks/:
  real-ceiling-<step>-<round><shot>-<leds|room>-t<unix>-p<N>.jpg  round: a letter of the room's light, shot: 01..,
                                                                  unix: the board's UTC capture time in seconds
                                                                  (user, 2026-11-16: "each image should include
                                                                  timestamp": the nets read the time between two)
  real-ceiling-<step>-...-base.jpg -> the dry picture of the same round, light and camera (a link)
The masks are measured afterwards from picture and base and reviewed (ml/step3-change-label); none is written here.

    ml/step1-change-real/data_capture_session.py --round a --light daylight      a whole round
    ml/step1-change-real/data_capture_session.py --check                         one dry shot into a scratch folder, no hand
Needs: the board on USB in the full firmware, the server on the PC (the bench as for the tests). UTC date.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "test-runner"))
from harness import bl   # noqa: E402
from board import K230_PORT, openp   # noqa: E402
from phone import SERVER, board_id, firmware   # noqa: E402

SIM = "/sdcard/leakcam/sim"
SENT_S = 120
FOLLOW = (15, 60, 300)          # seconds after a leak step's first shot: the follow-up checks
STEPS = [   # (the step in the name, what the person does; None: asked each time)
    ("dry", "Nothing on the surface. Step away from the cameras' view."),
    ("light", None),
    ("single-drop", "Put ONE drop on the surface with the syringe."),
    ("drop-cluster", "Add three or four more drops right beside it."),
    ("damp-spot", "Make a damp spot about 5 cm wide there (one short spray or a wet finger)."),
    ("drip-trail", "Draw a thin wet trail about 15 cm long from the spot."),
    ("damp-patch", "Wet the spot until it is about 10 cm wide."),
    ("drying", None),
]


def clean(s):
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", s)


def k(fd, c, secs=1.0):
    os.write(fd, c.encode() + b"\r\n")
    time.sleep(secs)


def shoot(fd, dev, lit):
    """one photo asked as the app does, with the LEDs (1) or in the room's light (0) -> the media ID's base"""
    for t in ("cam0=store", "cam1=store", f"lit={lit}", "kick=0"):      # appended: the last of each counts (test150)
        k(fd, f"echo {t} {SIM}", 0.6)
    t = time.time()
    while "one running" in bl("capture", 2) and time.time() - t < SENT_S:
        time.sleep(2)
    prev = (re.search(r"last photo ([^\s,]+)", clean(bl("capture", 2))) or [None, None])[1]
    req = urllib.request.Request(f"{SERVER}/v1/devices/{dev}/capture", json.dumps({"kind": "photo"}).encode(),
                                 {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5).read()
    bl("presence now", 1)
    t0 = time.time()
    while time.time() - t0 < SENT_S:
        s = clean(bl("capture", 1.5))
        m = re.search(r"last photo ([^\s,]+)", s)
        if m and m.group(1) != prev and "one running" not in s:
            print(f"    shot in {time.time() - t0:.0f} s", flush=True)
            return m.group(1)
        time.sleep(1)
    raise SystemExit(f"no photo within {SENT_S} s (lit={lit}): is the board in the full firmware and the server up?")


def keep(base, out, name, dry):
    """the shot's two pictures (one of each camera) -> out/<name>-p<N>.jpg, each with its -base link to the round's dry picture"""
    for n in (1, 2):                            # a photo: one picture of each camera
        with urllib.request.urlopen(f"{SERVER}/v1/media/{base}-p{n}", timeout=30) as f:
            data = f.read()
        p = os.path.join(out, f"{name}-p{n}.jpg")
        if os.path.exists(p):
            raise SystemExit(f"{p} is there already: another --round letter, or remove the old round first")
        open(p, "wb").write(data)
        if dry:
            os.symlink(f"{dry}-p{n}.jpg", p[:-4] + "-base.jpg")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--round", default="a", help="one letter per round (one light of the room)")
    ap.add_argument("--light", default="", help="the room's light of this round, for the log (daylight, lamp, dark)")
    ap.add_argument("--check", action="store_true", help="one dry shot into a scratch folder: the bench works")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    out = a.out or os.path.join(HERE, f"board-{day}-small-leaks")
    if firmware() != "full":
        raise SystemExit("the board is not in the full firmware")
    dev, fd = board_id(), openp(K230_PORT)
    os.makedirs(out, exist_ok=True)
    if a.check:
        b = shoot(fd, dev, 1)
        keep(b, out, "check-leds", None)
        print(f"the bench works: {b}, two pictures in {out}")
        return
    log = open(os.path.join(out, f"round-{a.round}.txt"), "a", buffering=1)
    log.write(f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M} UTC round {a.round}, the room's light: {a.light}\n")
    shot, dry = 0, {}
    for step, what in STEPS:
        while True:
            name = step
            if what is None:
                extra = input(f"\n[{step}] Enter = skip, or a word for it "
                              f"({'lamp-on, shadow, curtain' if step == 'light' else 'the minutes since the last wetting'}): ").strip()
                if not extra:
                    break
                name = f"{step}-{re.sub(r'[^a-z0-9]+', '-', extra.lower()).strip('-')}"
                if step == "light":
                    input("    Change ONLY the light now, keep the surface dry, step out of view. Enter when ready: ")
            else:
                input(f"\n[{step}] {what}\n    Step out of the cameras' view. Enter when ready: ")
            t0 = time.time()
            for wait in (0,) + (FOLLOW if step not in ("dry", "light", "drying") else ()):
                if wait:
                    print(f"  follow-up at +{wait} s: do not touch anything", flush=True)
                    time.sleep(max(0.0, t0 + wait - time.time()))
                shot += 1
                for lit, word in ((1, "leds"), (0, "room")):
                    b = shoot(fd, dev, lit)
                    unix = re.fullmatch(r".+-(\d{9,11})", b)
                    if not unix:
                        raise SystemExit(f"the board's picture name {b} has no time")
                    full = f"real-ceiling-{name}-{a.round}{shot:02d}-{word}-t{unix.group(1)}"
                    print(f"  {full}", flush=True)
                    keep(b, out, full, None if step == "dry" else dry[word])
                    if step == "dry":
                        dry[word] = full
                    log.write(f"{full} {b}\n")
            if what is not None:
                break                           # the light and drying steps repeat until skipped
    print(f"\nround {a.round} done: {shot} shots, {shot * 4} pictures in {out}")


if __name__ == "__main__":
    main()
