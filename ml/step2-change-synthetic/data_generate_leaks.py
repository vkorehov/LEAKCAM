#!/usr/bin/env python3
"""Small leaks on the permutation grid's scenes (ML.txt 3c), painted by Nano Banana 2.1 and kept only through their
difference mask (user 2026-11-20: "while google generates bases, we need to make leaks", "yes, start with 10 leaks").

The way of data_generate_board.py (2026-11-14, on the old camera's pictures), on the new scenes: the model gets the
dry scene and "add <kind> <where>"; it redraws the whole picture, so only the difference (leak_mask: the blurred
colour difference over its noise floor, the strongest area for a small kind) goes into the dry scene: every pixel
outside the leak is the scene's own. A down-looking scene gets a floor leak, an up-looking one a ceiling leak (the
cameras' typical orientation, DESIGN.md 5.3.31). Small kinds only for now (a leak's first hour; ML.txt "small leaks
first").

Checks (skill genai-image-edit): the scene outside the mask did not move (1 - NCC of the blurred luma < DRIFT); the
leak is there and small (mask share between AREA_MIN and AREA_MAX). Rejected: tried again (TRIES), then skipped.

Names (ml-naming: the parameters in the name, siblings, no CSV), output/leaks/:
  nano-banana-leak-<floor|ceiling>-<kind>-<NNN>-sev<SSS>-area<AAA>-b<B>.jpg   the wet picture; area = the mask's
        share in permille x 10 (per 10,000), b = the 3x3 block (0-8, rows top down) holding the mask's centre
  ...-base.jpg   a link to the dry scene (../scenes/<scene>.jpg)
  ...-mask.jpg   the hard mask, quality 100

    data_generate_leaks.py --n 10            N leaks now, one call at a time (standard price, ~0.034 USD each)
    data_generate_leaks.py --submit [--per 6] the batch (half price): PER asks a scene (kinds and blocks spread; about
                                             half pass the checks: user 2026-11-20 "send leak batch"); the scenes
                                             and requests to its own temporary bucket
    data_generate_leaks.py --fetch           the answers checked and kept as above, then the bucket deleted
Account and project: only those of the skill ml-cloud-vm; text and made scenes only (never a picture with a person).
"""
import argparse
import base64
import json
import glob
import io
import os
import re
import sys
import time

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import data_generate_board as board    # noqa: E402  leak_mask, luma
import data_generate_scenes as scenes  # noqa: E402  client, MODEL

SCENES = os.path.join(HERE, "output", "scenes")
OUT = os.path.join(HERE, "output", "leaks")
DRIFT = 0.06                                        # as data_generate_board (calibrated there on the old camera)
AREA_MIN, AREA_MAX = 0.00002, 0.02                  # a 1 cm drop 3 m away is a few pixels; a 15 cm puddle at 15 cm
TRIES = 3                                           #   fills a lot: bounds wide, the kind's own size in the prompt
PACE_S = 15

KEEP = ("Edit this photo as a simple 2D overlay. Do NOT change anything else: do NOT move the camera, do NOT change "
        "the perspective, the lighting, the colours, the sharpness or any object.")
WHERE = ["in the top left", "at the top in the middle", "in the top right", "on the left in the middle",
         "in the very middle", "on the right in the middle", "in the bottom left", "at the bottom in the middle",
         "in the bottom right"]                     # the 3x3 blocks, rows top down: every leak asked for a block
FLOOR = [   # (kind, severity, what the model paints on the floor)
    ("single-drop", 3, "one single small clear water drop on the floor, about 1 cm wide, with a slightly darker wet "
                       "ring about 3 cm wide around it. Nothing bigger"),
    ("drop-cluster", 5, "three or four small clear water drops on the floor, each under 1 cm, within about 6 cm, the "
                        "floor between them slightly wet and darker"),
    ("small-puddle", 8, "one small fresh puddle of clear water on the floor, about 5 cm across, slightly glossy, the "
                        "floor under it a little darker. No wider than 5 cm"),
    ("damp-spot", 6, "one small damp spot on the floor about 8 cm wide: the floor there is wet and a little DARKER, "
                     "with a soft edge; never lighter"),
    ("wall-trail", 10, "a thin wet trail of water about 2 cm wide and 20 cm long running along the bottom of the wall "
                       "on the floor, a little darker and slightly glossy"),
]
CEILING = [
    ("hanging-drop", 3, "one single clear water drop hanging from the ceiling, about 1 cm wide, with a damp, slightly "
                        "darker halo about 3 cm wide around it. Nothing bigger"),
    ("damp-spot", 5, "one small damp spot on the ceiling about 5 cm wide: a little DARKER and greyer than the dry "
                     "surface, with a soft edge; never lighter"),
    ("pinhole-halo", 6, "the very start of a leak on the ceiling: a damp, slightly darker round halo about 4 cm wide "
                        "around one tiny dark point where water comes through"),
    ("seam-seep", 8, "water seeping along a hairline crack in the ceiling: a thin damp, darker line about 1 cm wide "
                     "and 20 cm long with two tiny drops on it"),
    ("fresh-ring", 8, "a small fresh water mark on the ceiling about 10 cm wide, clearly visible: a damp patch "
                      "clearly DARKER than the dry surface, with a distinctly darker wet edge. No wider than 10 cm"),
]


def edit(c, base, prompt):
    from google.genai.types import GenerateContentConfig, ImageConfig, Part
    buf = io.BytesIO()
    base.save(buf, "JPEG", quality=95)
    for wait in (0, 65):                            # 429: a full window (the skill)
        time.sleep(wait)
        try:
            r = c.models.generate_content(model=scenes.MODEL, contents=[
                Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"), prompt],
                config=GenerateContentConfig(response_modalities=["TEXT", "IMAGE"],
                                             image_config=ImageConfig(aspect_ratio="4:3")))
        except Exception as e:                      # noqa: BLE001 - quota or a refused prompt: reported, tried again
            print(f"    call failed: {str(e)[:120]}", flush=True)
            continue
        for p in (r.candidates[0].content.parts if r.candidates and r.candidates[0].content else []):
            if p.inline_data:
                return Image.open(io.BytesIO(p.inline_data.data)).convert("RGB").resize(base.size, Image.LANCZOS)
        print("    no picture in the answer", flush=True)
    return None


BUCKET = f"gs://{scenes.PROJECT}-leaks-tmp"           # its own: --fetch of the scenes deletes theirs
JOB_FILE = os.path.join(OUT, "batch-job.txt")


def asks(per, seed):
    """(key, scene, up, kind, sev, what, block) for every scene, per asks each: the kinds in turn, blocks spread"""
    rng = np.random.default_rng(seed)
    out = []
    for sp in sorted(glob.glob(os.path.join(SCENES, "nano-banana-scene-*.jpg"))):
        scene = os.path.basename(sp)[:-4]
        up = "-up-" in scene
        kinds = CEILING if up else FLOOR
        blocks = rng.permutation(9)
        for j in range(per):
            kind, sev, what = kinds[(j + rng.integers(len(kinds))) % len(kinds)]
            out.append((f"{scene}|{kind}|{blocks[j % 9]}|{j}", scene, up, kind, sev, what, int(blocks[j % 9])))
    return out


def keep(base, got, scene, up, kind, sev, blk):
    """the checks and the files of one answer -> the name kept, or why not"""
    soft, hard = board.leak_mask(base, got, small=True)
    share = float(hard.mean())
    out = 1.0 - board.ncc(*(board.luma(im, 3)[hard == 0] for im in (base, got)))
    if not AREA_MIN <= share <= AREA_MAX or out >= DRIFT:
        return None, f"area {share:.5f}, drift {out:.3f}"
    ys, xs = np.nonzero(hard)
    b = int(min(2, ys.mean() * 3 // hard.shape[0]) * 3 + min(2, xs.mean() * 3 // hard.shape[1]))
    wet = Image.fromarray((np.asarray(base, np.float32) * (1 - soft[..., None])
                           + np.asarray(got, np.float32) * soft[..., None]).round().astype(np.uint8))
    prefix = f"nano-banana-leak-{'ceiling' if up else 'floor'}-{kind}"
    name = f"{prefix}-{next_index(prefix):03d}-sev{sev:03d}-area{round(share * 1e4):03d}-b{b}"
    wet.save(os.path.join(OUT, name + ".jpg"), quality=95)
    Image.fromarray(hard * 255).save(os.path.join(OUT, name + "-mask.jpg"), quality=100)
    os.symlink(os.path.join("..", "scenes", scene + ".jpg"), os.path.join(OUT, name + "-base.jpg"))
    return name, f"asked block {blk}, drift {out:.3f}"


def submit(per, seed):
    from google.genai.types import CreateBatchJobConfig
    os.makedirs(OUT, exist_ok=True)
    if scenes.gcloud("storage", "buckets", "describe", BUCKET, check=False).returncode != 0:
        scenes.gcloud("storage", "buckets", "create", BUCKET, f"--location={scenes.REGION}",
                      "--uniform-bucket-level-access")
    a = asks(per, seed)
    scenes.gcloud("storage", "cp", *sorted({os.path.join(SCENES, x[1] + ".jpg") for x in a}), f"{BUCKET}/scenes/")
    req = os.path.join(OUT, "batch-requests.jsonl")
    with open(req, "w") as f:
        for key, scene, up, kind, sev, what, blk in a:
            f.write(json.dumps({"key": key, "request": {"contents": [{"role": "user", "parts": [
                {"fileData": {"fileUri": f"{BUCKET}/scenes/{scene}.jpg", "mimeType": "image/jpeg"}},
                {"text": f"{KEEP} Add {what}, {WHERE[blk]} of the picture."}]}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"],
                                     "imageConfig": {"aspectRatio": "4:3"}}}}) + "\n")
    scenes.gcloud("storage", "cp", req, f"{BUCKET}/requests.jsonl")
    c = scenes.client(scenes.BATCH_LOCATION)          # held (an unnamed client closes before its request)
    job = c.batches.create(model=scenes.MODEL, src=f"{BUCKET}/requests.jsonl",
                           config=CreateBatchJobConfig(dest=f"{BUCKET}/out"))
    open(JOB_FILE, "w").write(job.name + "\n")
    print(f"batch job {job.name} {job.state}: {len(a)} asks", flush=True)


def fetch():
    c = scenes.client(scenes.BATCH_LOCATION)
    job = c.batches.get(name=open(JOB_FILE).read().strip())
    print("batch job", job.name, job.state, flush=True)
    if "SUCCEEDED" not in str(job.state):
        return 1
    tmp = os.path.join(OUT, "batch-out")
    os.makedirs(tmp, exist_ok=True)
    scenes.gcloud("storage", "cp", "-r", f"{BUCKET}/out", tmp)
    table = {(up, k): (sev, what) for up, kinds in ((False, FLOOR), (True, CEILING)) for k, sev, what in kinds}
    made = bad = 0
    for root, _, files in os.walk(tmp):
        for fn in files:
            if not fn.endswith(".jsonl"):
                continue
            for line in open(os.path.join(root, fn)):
                r = json.loads(line)
                parts = ((r.get("response") or {}).get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                data = next((p["inlineData"]["data"] for p in parts if "inlineData" in p), None)
                scene, kind, blk, _ = r["key"].split("|")     # the key carries the ask (scenes may be added later)
                up, blk = "-up-" in scene, int(blk)
                if not data or (up, kind) not in table:
                    bad += 1
                    continue
                sev = table[(up, kind)][0]
                base = Image.open(os.path.join(SCENES, scene + ".jpg")).convert("RGB")
                got = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB").resize(base.size, Image.LANCZOS)
                name, why = keep(base, got, scene, up, kind, sev, blk)
                made, bad = (made + 1, bad) if name else (made, bad + 1)
    print(f"kept {made} leaks, {bad} rejected or without a picture", flush=True)
    scenes.gcloud("storage", "rm", "-r", BUCKET)        # the temporary bucket gone
    import shutil
    shutil.rmtree(tmp)
    return 0


def next_index(prefix):
    n = [int(m.group(1)) for f in glob.glob(os.path.join(OUT, f"{prefix}-*.jpg"))
         for m in [re.match(rf"{re.escape(prefix)}-(\d+)", os.path.basename(f))] if m]
    return max(n, default=0) + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--per", type=int, default=6)
    ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args()
    if a.submit:
        submit(a.per, a.seed + 1)
        return 0
    if a.fetch:
        return fetch()
    rng = np.random.default_rng(a.seed)
    os.makedirs(OUT, exist_ok=True)
    pool = sorted(glob.glob(os.path.join(SCENES, "nano-banana-scene-*.jpg")))
    rng.shuffle(pool)
    c = scenes.client("global")
    made = skipped = 0
    for k, sp in enumerate(pool):
        if made >= a.n:
            break
        scene = os.path.basename(sp)[:-4]
        up = "-up-" in scene
        kind, sev, what = (CEILING if up else FLOOR)[k % len(CEILING if up else FLOOR)]
        blk = int(rng.integers(9))
        base = Image.open(sp).convert("RGB")
        prompt = f"{KEEP} Add {what}, {WHERE[blk]} of the picture."
        for t in range(TRIES):
            got = edit(c, base, prompt)
            time.sleep(PACE_S)
            if got is None:
                continue
            soft, hard = board.leak_mask(base, got, small=True)
            share = float(hard.mean())
            out = 1.0 - board.ncc(*(board.luma(im, 3)[hard == 0] for im in (base, got)))
            if not AREA_MIN <= share <= AREA_MAX or out >= DRIFT:
                print(f"  {scene} {kind} try {t + 1}: rejected (area {share:.5f}, drift {out:.3f})", flush=True)
                continue
            ys, xs = np.nonzero(hard)
            b = int(min(2, ys.mean() * 3 // hard.shape[0]) * 3 + min(2, xs.mean() * 3 // hard.shape[1]))
            wet = Image.fromarray((np.asarray(base, np.float32) * (1 - soft[..., None])
                                   + np.asarray(got, np.float32) * soft[..., None]).round().astype(np.uint8))
            prefix = f"nano-banana-leak-{'ceiling' if up else 'floor'}-{kind}"
            name = f"{prefix}-{next_index(prefix):03d}-sev{sev:03d}-area{round(share * 1e4):03d}-b{b}"
            wet.save(os.path.join(OUT, name + ".jpg"), quality=95)
            Image.fromarray(hard * 255).save(os.path.join(OUT, name + "-mask.jpg"), quality=100)
            os.symlink(os.path.join("..", "scenes", scene + ".jpg"), os.path.join(OUT, name + "-base.jpg"))
            print(f"  {name} <- {scene} (asked block {blk}, drift {out:.3f})", flush=True)
            made += 1
            break
        else:
            skipped += 1
    print(f"made {made}, skipped {skipped}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
