#!/usr/bin/env python3
"""Leaks on a ceiling and walls, and light-only changes, made on real LEAKCAM board pictures with Nano Banana 2
(user 2026-11-14: "train better change net, produce more training data if needed, use nanobanana in my gcp",
"produce artificial leaks on ceiling", "could be good cohort of training data, ceiling with leaks").

Bases: the board's own native pictures (2592x1936, ../step1-change-real/board-<date>/, taken from the
LEAKCAM server's media: the bench under a ceiling and walls). Never a picture with a person in it: the list is named below.

New ceilings (user 2026-11-14: "you can ask nanobanana to generate different ceilings, inspired by our current
ceiling and camera specifics"): `--new-ceilings N` makes N pictures of other rooms' ceilings as this camera would
take them (a real board picture given as the reference for the camera's look),
nano-banana-ceiling-room-<kind>-<NNN>.jpg
(a made original: no -base). `--on-new` then makes the leaks and the light changes on those, as on the real scenes.

Names, by the project's rule (the naming skill: generator first, then the cohort, the number, the measurements;
-base.jpg and -mask.jpg siblings with the same name). The cohort's name says the kind (user 2026-11-14: "include
kind into filenames", "ceiling-drops-and-drip-trails-xxx", "same prefix should be used for baseline", "if training
data has mask include that mask also with same prefix"):
  nano-banana-ceiling-<kind>-<NNN>-sev<SSS>-area<AAA>.jpg   a leak painted by the model, put into the base through its
        difference mask (so every pixel outside the leak is the camera's); -mask.jpg: that mask; -base.jpg: a link
        to the picture it was made from; sev by the kind of leak (KINDS), area: the mask's share of the frame in
        permille. Small kinds first (SMALL: a leak's first hour, a few cm): single-hanging-drop, small-damp-spot,
        hairline-drip-trail, small-drop-cluster, pinhole-wet-halo, seam-seep, small-fresh-ring; then drops-and-drip-trails, dried-ring-stain, thin-wet-film, fresh-patch-with-rim,
        blister-with-droplets (large-spreading-stain, 80 cm, was dropped
        2026-11-14: "we dont care about whole wet area")
  nano-banana-ceiling-light-<kind>-<NNN>.jpg                the same scene under another light, no leak (dry by
        construction: no -sev, no mask), -base.jpg: the scene; the model's whole picture, checked to keep the
        scene's edges. Kinds: evening-lamp, person-shadow, bright-sun
  nano-banana-ceiling-room-<kind>-<NNN>.jpg                 another room's ceiling as this camera would take it (a
        made original: no -base); the leaks and lights made on it link to it

Checks before a picture is kept (the skill genai-image-edit): the scene outside the mask did not move (1 - NCC of
the blurred luma below DRIFT), the leak is there (the mask between AREA_MIN and AREA_MAX of the frame); a light
picture keeps the edges (NCC of the gradient magnitudes above EDGES). Rejected ones are tried again (TRIES), then
skipped and counted.

    data_generate_board.py --dry-run            what would be made, no call
    data_generate_board.py [--only N] [--light-only | --wet-only]
Account: only vladislavs.korehovs@gmail.com, its project (the skill's rule); ~0.1 USD a picture at 2K (an estimate, not checked on the bill).
"""
import argparse
import glob
import io
import os
import random
import re
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ACCOUNT = "vladislavs.korehovs@gmail.com"
PROJECT = "project-329ca7a0-00bf-4502-8ff"
MODEL = "gemini-3.1-flash-image"            # Nano Banana 2 (listed in the project 2026-11-14)
BASES = os.path.join(HERE, "..", "step1-change-real", "board-2026-11-14")
OUT = os.path.join(HERE, "output", "images")
# the scenes without a person (looked at one by one, 2026-11-14): ceiling, walls, a window, lamps
SCENES = """7C3E8262B149-1794474960-p1 7C3E8262B149-1794479085-p1 7C3E8262B149-1794479456-p1
7C3E8262B149-1794480054-p1 7C3E8262B149-1794482958-p3 7C3E8262B149-1794488508-p3
7C3E8262B149-1794508113-p1 7C3E8262B149-1794550587-p3 7C3E8262B149-1794603612-p3
7C3E8262B149-1794605892-p1 7C3E8262B149-1794637603-p1 7C3E8262B149-1794655797-p1""".split()
DRIFT, EDGES = 0.06, 0.55
AREA_MIN, AREA_MAX = 0.0015, 0.30
SMALL_MIN, SMALL_MAX = 0.00008, 0.004        # a small kind's mask: bigger is not what was asked, rejected
TRIES = 3
SIZE = "2K"                                 # the model's answer: 2400x1792, made 8 % larger to the camera's frame.
                                            # "4K" (4800x3584) works and costs 1.5 times as much (2520 billed image
                                            # tokens against 1680, 29 s against 16: one call each, 2026-11-14); the
                                            # user decided: "keep 2k". Only a leak's own pixels come from the model
PACE_S = 12                                 # 4 s ran into 429 (the trial, 2026-11-14)

KEEP = ("Edit this photo as a simple 2D overlay. Do NOT change anything else: do NOT move the camera, do NOT change "
        "the perspective, the lighting, the colours, the blur or any object; keep the same soft, slightly hazy, "
        "low-contrast look of this camera.")
WHERE = ["in the left third of the picture", "in the middle of the picture", "in the right third of the picture",
         "in the upper part of the picture", "in the lower part of the picture", "near a corner of the picture"]
# Small leaks first (user, 2026-11-14: "concentrate on small leak detection ... big leaks means our device is useless
# already"): the kinds in SMALL are a leak's first hour, are made before the others and are most of the wet pictures.
SMALL = ("single-hanging-drop", "small-damp-spot", "hairline-drip-trail", "small-drop-cluster", "small-fresh-ring",
         "seam-seep", "pinhole-wet-halo")
KINDS = [   # (the kind in the name, severity in the name, what the model paints on the plain painted surface)
    ("single-hanging-drop", 3,
     "one single clear water drop hanging from the surface, about 1 cm wide, with a damp, slightly darker halo about "
     "3 cm wide around it. Nothing bigger"),
    ("small-damp-spot", 5,
     "one small damp spot about 5 cm wide: the paint there is wet and a little DARKER and greyer than the dry paint, "
     "with a soft edge. Small: no wider than 5 cm, never lighter than the paint"),
    ("hairline-drip-trail", 5,
     "one single thin wet drip trail, about 5 mm wide and 15 cm long, a little darker than the dry paint, ending in "
     "one small drop. Nothing else"),
    ("small-drop-cluster", 6,
     "three or four small clear water drops, each under 1 cm, close together inside an area about 6 cm wide, with "
     "the paint between them slightly damp and darker"),
    ("pinhole-wet-halo", 6,
     "the very start of a leak: a damp, slightly darker round halo about 4 cm wide around one tiny dark point where "
     "water comes through the paint"),
    ("seam-seep", 8,
     "water seeping along a hairline crack: a thin damp, darker line about 1 cm wide and 20 cm long with slightly "
     "blurred wet edges and two tiny drops on it"),
    ("small-fresh-ring", 8,
     "a small fresh water mark about 10 cm wide: a faint damp patch, a little darker than the paint, with a thin "
     "darker wet edge. No wider than 10 cm"),
    ("drops-and-drip-trails", 10,
     "a few fresh water drops and two thin wet drip trails, each about 1 cm wide and 30 cm long, darker than the dry "
     "paint"),
    ("dried-ring-stain", 15,
     "an old dried water stain about 30 cm wide: a yellowish-brown ring, darker than the paint, with a slightly "
     "tinted middle, the mark water leaves on white paint after it has dried"),
    ("thin-wet-film", 20,
     "a damp area about 25 cm wide: the paint there is wet and therefore a little DARKER and greyer than the dry "
     "paint around it, with a soft uneven edge. It must be darker, never lighter or whiter"),
    ("fresh-patch-with-rim", 30,
     "a fresh water leak: an irregular damp patch about 40 cm wide, DARKER and greyer than the dry paint, with an "
     "even darker wet rim and two thin drip trails running from it. Never lighter than the paint"),
    ("blister-with-droplets", 40,
     "a water leak with hanging droplets: a damp grey patch about 30 cm wide, darker than the paint, with a paint "
     "blister bulging in its middle and several small water droplets hanging from it"),
]
LIGHTS = [
    ("evening-lamp", "Show exactly the same scene in the evening: the daylight is gone and the room is lit only by a "
     "warm ceiling lamp outside the picture. Darker, warmer, with soft shadows."),
    ("person-shadow", "Show exactly the same scene with the soft shadow of a person standing outside the picture "
     "falling across the surface. Nothing else changes."),
    ("bright-sun", "Show exactly the same scene on a bright sunny day: stronger light from the window side, brighter "
     "surfaces, a sharp-edged patch of sunlight and harder shadows."),
]
ROOMS = [   # (the kind in the name, the other ceiling the board may look at)
    ("plaster-lamp", "a plain white plaster ceiling with a round ceiling lamp and the top of a door frame"),
    ("office-tiles", "an office suspended ceiling of square white tiles in a metal grid, with a flat LED panel and a ventilation grille"),
    ("bathroom", "a bathroom ceiling of white painted plaster with two recessed spotlights, a round extractor fan and the top of a tiled wall"),
    ("basement-concrete", "a basement ceiling of bare grey concrete with water pipes and a cable tray running under it"),
    ("wooden-beams", "a wooden ceiling of light pine boards with two dark beams"),
    ("kitchen-corner", "a kitchen ceiling corner with white upper cabinets, a cornice and a smoke detector"),
    ("attic-slanted", "an attic room: a slanted white ceiling with a roof window and a wooden beam"),
    ("laundry-pipes", "a laundry room ceiling with exposed copper and plastic pipes, a boiler's top and a bare bulb"),
    ("textured-old", "an old textured (popcorn) white ceiling with a hairline crack and a ceiling rose"),
    ("garage", "a garage ceiling of white painted concrete slabs with a fluorescent tube lamp and a garage door rail"),
    ("hallway", "a hallway ceiling with a crown moulding, an attic hatch and a pendant lamp"),
    ("utility-meter", "a utility room: the underside of a white shelf, a wall with a water meter and pipes, and the ceiling above"),
]
ROOM_LIGHT = ["in soft daylight from a window outside the picture", "in the evening under a warm lamp",
              "on an overcast day, dim and flat", "at night, lit only by a weak cold light from the camera's side"]
ROOM_STYLE = ("Use the attached photo ONLY as the reference for the camera: a small wide-angle camera lying on the "
              "floor or a shelf, looking up at an angle; soft, slightly hazy and low-contrast, mild noise, a faint "
              "colour cast and darkening towards the corners, 4:3. Do NOT copy its room or its objects. Make a NEW "
              "photo, as this same camera would take it, of a DIFFERENT room: ")


LIGHT_KEEP = ("Do NOT move the camera, do NOT change the perspective, do NOT add, remove or move any object, do NOT "
              "add water, stains or dirt; only the light changes. Keep the same soft, slightly hazy look of this "
              "camera.")


def client():
    from google import genai
    from google.oauth2.credentials import Credentials
    token = subprocess.run(["gcloud", "auth", "print-access-token", ACCOUNT], capture_output=True, text=True,
                           check=True).stdout.strip()
    return genai.Client(vertexai=True, project=PROJECT, location="global",
                        credentials=Credentials(token=token, quota_project_id=PROJECT))


def edit(c, base, prompt):
    from google.genai.types import GenerateContentConfig, ImageConfig, Part
    buf = io.BytesIO()
    base.save(buf, "JPEG", quality=92)
    for wait in (0, 65, 65):                    # 429: a full window, not seconds (the skill)
        time.sleep(wait)
        try:
            r = c.models.generate_content(
                model=MODEL, contents=[prompt, Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")],
                config=GenerateContentConfig(response_modalities=["TEXT", "IMAGE"], candidate_count=1,
                                             image_config=ImageConfig(aspect_ratio="4:3", image_size=SIZE)))
        except Exception as e:                  # noqa: BLE001 - quota or a refused prompt: reported, tried again
            print(f"    call failed: {str(e)[:120]}", flush=True)
            continue
        for p in (r.candidates[0].content.parts if r.candidates and r.candidates[0].content else []):
            if p.inline_data:
                return Image.open(io.BytesIO(p.inline_data.data)).convert("RGB").resize(base.size, Image.LANCZOS)
        print("    no picture in the answer", flush=True)
    return None


def new_ceilings(c, n, rng):
    """n other rooms' ceilings, each after a real board picture's look -> nano-banana-ceilingbase-<NNN>.jpg"""
    refs = sorted(glob.glob(os.path.join(BASES, "*.jpg")))
    refs = [r for r in refs if os.path.basename(r)[:-4] in SCENES]
    made = 0
    for i in range(n):
        ref = Image.open(rng.choice(refs)).convert("RGB")
        (kind, room), lit = ROOMS[i % len(ROOMS)], rng.choice(ROOM_LIGHT)
        if next_index("nano-banana-ceiling-room-" + kind) > i // len(ROOMS) + 1:
            continue                            # this round's room of that kind is there (a stopped run goes on)
        e = edit(c, ref, f"{ROOM_STYLE}{room}, {lit}. No people, no text, no water, no stains.")
        time.sleep(PACE_S)
        if e is None:
            print(f"  skipped: a new ceiling ({room[:40]})", flush=True)
            continue
        same = ncc(luma(ref, 12), luma(e, 12))
        if same > 0.8:                          # the reference's room again, not a new one
            print(f"    rejected: the reference's own scene (NCC {same:.2f})", flush=True)
            continue
        name = f"nano-banana-ceiling-room-{kind}-{next_index('nano-banana-ceiling-room-' + kind):03d}"
        e.save(os.path.join(OUT, name + ".jpg"), quality=93)
        print(f"  {name}: {room[:60]}, {lit[:30]}", flush=True)
        made += 1
    print(f"new ceilings made: {made} of {n}")


def luma(im, blur):
    return np.asarray(im.convert("L").filter(ImageFilter.GaussianBlur(blur)), np.float32)


def ncc(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) or 1))


def leak_mask(base, edited, small=False):
    """where the model changed the picture: the colour difference of the blurred pictures above its own noise floor,
    closed and filled, small specks dropped -> float mask 0..1 (feathered), its hard version. small: a small kind,
    whose leak is one place: lower floors for its size, and only the area with the strongest difference is kept
    (the lower floors alone would let a lamp's shifted glow into the mask)"""
    import cv2
    a = np.asarray(base.filter(ImageFilter.GaussianBlur(5)), np.float32)
    b = np.asarray(edited.filter(ImageFilter.GaussianBlur(5)), np.float32)
    d = np.abs(a - b).max(axis=2)
    med = float(np.median(d))
    thr = max(6.0, 3.0 * med + 2.0)
    seed = thr + 4.0                            # a faint leak differs by 15-25 of 255 at most (trial: p99 24)
    m = (d > thr).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (121, 121)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    # the holes filled (a stain's middle looks like the dry paint; its rim is what differs: trial 2026-11-14)
    n0, lab0, st0, _ = cv2.connectedComponentsWithStats(m)
    hull = np.zeros_like(m)
    for i in range(1, n0):                      # a ring whose border the model left open: its convex hull, when the
        if st0[i, cv2.CC_STAT_AREA] < 0.0005 * m.size:      # ring is thin against it (review 2026-11-14)
            continue
        pts = cv2.findNonZero((lab0 == i).astype(np.uint8))
        h = cv2.convexHull(pts)
        if st0[i, cv2.CC_STAT_AREA] < 0.45 * cv2.contourArea(h) and (d[lab0 == i] > thr + 4.0).sum() >= 1500:
            cv2.fillConvexPoly(hull, h, 1)
    m = m | hull
    ff = m.copy()
    cv2.floodFill(ff, np.zeros((m.shape[0] + 2, m.shape[1] + 2), np.uint8), (0, 0), 1)
    m = m | (1 - ff)
    # only areas that hold a strong difference (the model also shifts a lamp's glow a little: a weak blob away from
    # the leak was in the first trial's mask), and not specks
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    keep = np.zeros_like(m)
    share, strong = (0.00006, 150) if small else (0.0005, 1500)
    best = 0
    for i in range(1, n):
        hot = (d[lab == i] > seed).sum()
        if stats[i, cv2.CC_STAT_AREA] >= share * m.size and hot >= strong:
            if not small:
                keep[lab == i] = 1
            elif hot > best:
                best, keep = hot, (lab == i).astype(np.uint8)
    soft = cv2.GaussianBlur(cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))).astype(np.float32),
                            (0, 0), 8)
    return soft, keep


def next_index(prefix):
    """the next number of the pictures named <prefix>-<NNN>...: after the largest there is (deleted ones leave
    holes: never the count)"""
    n = [int(m.group(1)) for f in glob.glob(os.path.join(OUT, f"{prefix}-*.jpg"))
         for m in [re.match(rf"{re.escape(prefix)}-(\d+)", os.path.basename(f))] if m]
    return max(n, default=0) + 1


def base_path(scene):
    """a real board picture (step1-change-real) or a made ceiling (this stage's output)"""
    return os.path.join(OUT if scene.startswith("nano-banana-ceiling-room-") else BASES, scene + ".jpg")


def link_base(name, scene):
    dst = os.path.join(OUT, name + "-base.jpg")
    if os.path.lexists(dst):
        os.remove(dst)
    os.symlink(scene + ".jpg" if scene.startswith("nano-banana-ceiling-room-") else
               os.path.join("..", "..", "..", "step1-change-real", "board-2026-11-14", scene + ".jpg"), dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", type=int, default=0, help="at most this many pictures (a trial)")
    ap.add_argument("--wet-only", action="store_true")
    ap.add_argument("--light-only", action="store_true")
    ap.add_argument("--small-only", action="store_true", help="of the leaks only the small kinds (SMALL)")
    ap.add_argument("--scenes", default="", help="a file with the scenes' names instead of the built-in list")
    ap.add_argument("--new-ceilings", type=int, default=0, help="make this many other rooms' ceilings, nothing else")
    ap.add_argument("--on-new", action="store_true", help="the leaks and lights on the made ceilings, not the real scenes")
    a = ap.parse_args()
    rng = random.Random(20261114 + a.new_ceilings + a.on_new)
    if a.new_ceilings:
        print(f"{a.new_ceilings} new ceilings, ~{a.new_ceilings * 0.1:.0f} USD")
        if not a.dry_run:
            os.makedirs(OUT, exist_ok=True)
            new_ceilings(client(), a.new_ceilings, rng)
        return
    scenes = open(a.scenes).read().split() if a.scenes else SCENES
    if a.on_new:
        scenes = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(OUT, "nano-banana-ceiling-room-*.jpg")))
    scenes = [s[:-4] if s.endswith(".jpg") else s for s in scenes]
    missing = [s for s in scenes if not os.path.exists(base_path(s))]
    if missing:
        sys.exit(f"missing bases: {missing}")
    jobs = []
    for s in scenes:
        if not a.light_only:
            jobs += [("wet", s, (k, sev), what, rng.choice(WHERE)) for k, sev, what in KINDS
                     if not a.small_only or k in SMALL]
        if not a.wet_only:
            jobs += [("light", s, (k, 0), what, "") for k, what in LIGHTS]
    # what is there already is not made again (a stopped run goes on): the scene from the -base link, the kind from
    # the name
    have = set()
    for f in glob.glob(os.path.join(OUT, "nano-banana-ceiling-*-base.jpg")):
        m = re.match(r"nano-banana-ceiling-(.+?)-\d{3}", os.path.basename(f))
        if m and os.path.islink(f):
            have.add((os.path.basename(os.readlink(f))[:-4], m.group(1)))
    todo = [j for j in jobs if (j[1], ("light-" if j[0] == "light" else "") + j[2][0]) not in have]
    if len(todo) < len(jobs):
        print(f"{len(jobs) - len(todo)} of them are there already")
    jobs = sorted(todo, key=lambda j: not (j[0] == "wet" and j[2][0] in SMALL))     # small leaks first (stable)
    if a.only:
        jobs = rng.sample(jobs, min(a.only, len(jobs)))
    print(f"{len(scenes)} scenes, {len(jobs)} pictures to make, ~{len(jobs) * 0.1:.0f} USD")
    if a.dry_run:
        for j in jobs[:12]:
            print("  ", j[0], j[1], j[2], j[3][:50], j[4])
        return
    os.makedirs(OUT, exist_ok=True)
    c = client()
    t_token = time.time()
    made = rejected = 0
    for kind, scene, (sub, sev), what, where in jobs:
        if time.time() - t_token > 40 * 60:     # the access token lasts an hour
            c, t_token = client(), time.time()
        base = Image.open(base_path(scene)).convert("RGB")
        ok = False
        for attempt in range(TRIES):
            if kind == "wet":
                prompt = (f"{KEEP} Add to the painted ceiling or wall surface, {where}: {what}. Put it ONLY on a "
                          "plain, empty painted area: it must NOT touch or cover any object, decoration, lattice, "
                          "lamp, pipe, shelf or window.")
                if sub in SMALL:                # the trial's first drop came out 7 % of the picture's width
                    prompt += (" It is seen from a few metres away, so it is TINY in the picture: no wider than "
                               "about 2 % of the picture's width.")
            else:
                prompt = f"{what} {LIGHT_KEEP}"
            e = edit(c, base, prompt)
            time.sleep(PACE_S)
            if e is None:
                continue
            if kind == "wet":
                lo, hi = (SMALL_MIN, SMALL_MAX) if sub in SMALL else (AREA_MIN, AREA_MAX)
                soft, hard = leak_mask(base, e, sub in SMALL)
                area = float(hard.mean())
                out = luma(base, 6)[hard == 0], luma(e, 6)[hard == 0]
                drift = 1 - ncc(out[0], out[1])
                if not lo <= area <= hi or drift > DRIFT:
                    print(f"    rejected ({scene} sev {sev}): area {area:.4f}, drift {drift:.3f}", flush=True)
                    rejected += 1
                    continue
                n = next_index("nano-banana-ceiling-" + sub)
                name = f"nano-banana-ceiling-{sub}-{n:03d}-sev{sev:03d}-area{int(round(area * 1000)):03d}"       # permille: 000 = under 0.05 %
                b, x = np.asarray(base, np.float32), np.asarray(e, np.float32)
                fin = b * (1 - soft[..., None]) + x * soft[..., None]
                Image.fromarray(fin.clip(0, 255).astype(np.uint8)).save(os.path.join(OUT, name + ".jpg"), quality=93)
                Image.fromarray(hard * 255).save(os.path.join(OUT, name + "-mask.jpg"), quality=100)
                print(f"  {name}: area {area:.4f}, drift {drift:.3f}", flush=True)
            else:
                ga, gb = luma(base, 3), luma(e, 3)
                ea = np.hypot(*np.gradient(ga))
                eb = np.hypot(*np.gradient(gb))
                edges = ncc(ea, eb)
                change = float(np.abs(ga - gb).mean())
                if edges < EDGES or change < 4:
                    print(f"    rejected ({scene} light): edges {edges:.2f}, mean change {change:.1f}", flush=True)
                    rejected += 1
                    continue
                n = next_index("nano-banana-ceiling-light-" + sub)
                name = f"nano-banana-ceiling-light-{sub}-{n:03d}"
                e.save(os.path.join(OUT, name + ".jpg"), quality=93)
                print(f"  {name}: edges kept {edges:.2f}, mean change {change:.1f}", flush=True)
            link_base(name, scene)
            made += 1
            ok = True
            break
        if not ok:
            print(f"  skipped: {kind} {scene} sev {sev}", flush=True)
    print(f"made {made}, rejected tries {rejected}, of {len(jobs)} asked")


if __name__ == "__main__":
    main()
