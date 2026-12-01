#!/usr/bin/env python3
"""The scenes of the permutation grid (ML.txt 3c) as the new 120 degree camera would take them, made by Nano Banana
(user, 2026-11-20: "target our new 120 degree lens ... control nanobanana produces similar artificial pictures,
this is very important", "use nanobanana batch to produce all these", "lets try with bases first"; 5 pictures a
scene chosen; the model Nano Banana 2.1, user 2026-11-20: "use google Nano Banana 2.1").

A scene = a base (BASES) x a surface (SURFACES); VIEWS framings each: 9 x 24 x 5 = 1,080 pictures. The views follow
the unit's typical orientation (DESIGN.md 5.3.31, user 2026-11-20): one camera mostly down, the other mostly up. Every picture is
lit evenly and softly with no light source in view: the light of each permutation is put on afterwards by our own
relighting (ML.txt 3c: albedo and shading from Marigold-IID, depth from Depth Anything V2, our sources per block),
so the scene must carry no light of its own. Everything in focus (ML.txt D10): blur is only ever a failure mode.

Names (ml-naming: the parameters in the name, no CSV):
nano-banana-scene-<base>-<surface>-<crowded|spacious>-<down|up>-<NNN>.jpg (DENSITY, the camera's direction, NNN the
view in VIEWS order), output/scenes/.

    data_generate_scenes.py --dry-run                 the prompts, no call
    data_generate_scenes.py --pilot N                 N pictures now, one by one (standard price, ~0.034 USD each)
    data_generate_scenes.py --submit                  the batch: requests to a temporary bucket, the job started
    data_generate_scenes.py --fetch                   the job's pictures into output/scenes, then the bucket deleted
Account and project: only those of the skill ml-cloud-vm; never a picture with a person (none is sent: text only).
"""
import argparse
import base64
import io
import json
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "scenes")
ACCOUNT = "vladislavs.korehovs@gmail.com"
PROJECT = "project-329ca7a0-00bf-4502-8ff"
MODEL = "gemini-nano-banana-2.1"             # GA on Vertex (model card checked 2026-11-20); was 2.5 flash image
REGION = "us-central1"                         # the bucket's region
BATCH_LOCATION = "global"                       # Nano Banana 2.1 batches only here: us-central1 answers
                                                # MODEL_NOT_SUPPORTED_FOR_BATCH (2026-11-20)
BUCKET = f"gs://{PROJECT}-scenes-tmp"           # made by --submit, deleted by --fetch (user: a temporary bucket)
JOB_FILE = os.path.join(OUT, "batch-job.txt")   # the job's name, between --submit and --fetch

BASES = {
    "basement": "an unfinished basement",
    "room": "a living room or a hallway of a flat",
    "attic": "an attic under a sloping roof",
    "outdoor-roof": "outdoors under a roof canopy (a carport or a porch)",
    "chamber-small-pipes": "a small utility closet with water pipes and valves",
    "chamber-large-pipes": "a large boiler room with many water and heating pipes",
    "chamber-tiny": "a tiny service hatch or riser shaft, about 50 cm across",
    "electrical-small": "a small electrical cabinet niche with cables and a fuse box",
    "electrical-pipes-small": "a small technical niche with both electrical cables and water pipes",
}
SURFACES = {
    "concrete-raw": "raw unpolished grey concrete", "concrete-polished": "polished grey concrete",
    "woodtile-mosaic": "small mosaic parquet wood tiles", "woodtile-plank": "long wooden floor planks",
    "woodtile-large": "large wooden tiles", "wood-bare": "bare untreated wooden boards",
    "plaster-polished": "smooth polished plaster", "plaster-raw": "rough unpolished plaster",
    "putty-polished": "smooth sanded putty", "putty-raw": "uneven unsanded putty",
    "ceiling-paint": "matte white ceiling paint", "gloss-white": "glossy white paint",
    "gloss-light": "glossy light-coloured paint (beige, light blue or light green)",
    "gloss-dark": "glossy dark paint (dark grey, brown or dark green)",
    "gloss-textured": "glossy textured (orange-peel or roller) paint",
    "block-ceramic": "bare ceramic hollow blocks with mortar joints", "block-silicate": "bare white silicate blocks",
    "block-woodfilled": "wood-concrete filled blocks", "block-cinder": "grey cinder blocks",
    "brick-red": "red brick", "tile-glazed": "glazed ceramic tiles", "linoleum": "linoleum flooring",
    "epoxy": "a seamless epoxy floor coating", "osb": "OSB boards",
}
# (direction, framing): the down camera sees the floor, the up camera the ceiling; "mostly": tilted 10-30 degrees off
# vertical, so the lower or upper part of a wall shows at one edge (user 2026-11-20: "1 mostly down and second camera
# mostly up"); distances at the ends and middle of the user's ranges: down 15 cm - 1 m, up 40 cm - 3 m (2026-11-20)
VIEWS = (
    ("down", "taken by a camera only about 15 cm above the floor, pointing straight down: about 42 x 31 cm of floor in "
             "the frame"),
    ("down", "taken by a camera about 50 cm above the floor, pointing mostly down at the floor, tilted about 30 degrees "
             "towards a corner where the walls meet the floor: about 1.4 m of floor across the frame"),
    ("down", "taken by a camera about 1 m above the floor, pointing mostly straight down at the floor, tilted about "
             "15 degrees, the bottom of one wall along one edge of the frame: about 2.8 m of floor across the frame"),
    ("up", "taken by a camera about 40 cm below the ceiling, pointing mostly up at the ceiling, tilted about 30 "
           "degrees towards a corner where the walls meet the ceiling: about 1.1 m of ceiling across the frame"),
    ("up", "taken by a camera about 3 m below the ceiling, pointing mostly straight up at the ceiling, tilted about "
           "15 degrees, the top of one wall along one edge of the frame: about 8.3 m of ceiling across the frame"),
)
# The lens: no distortion simulated, only the same FIELD OF VIEW (user 2026-11-20: "120 degrees wont distort that
# much, just need to simulate similar FoV"). Calculated 2026-11-20 from the OV5647's 3.63 x 2.72 mm (2592 x 1944 x
# 1.4 um), 120 degrees taken as the diagonal: f = 1.31 mm, 108 x 92 degrees, a 12.5 mm lens on a full-frame camera;
# in view at distance d: 2.77 d across, 2.08 d along (if the seller's 120 is horizontal: 120 x 105, 3.46 d; measure).
# The prompt names that lens and the surface in view at the view's distance. Never "fisheye" or "120 degree": asked so, the model drew square round fisheye pictures with
# black corners (pilot 2026-11-20, 6 of 6, rejected). A typical picture of our camera (REF_DIR/<down|up>.jpg, when
# the cameras are here) goes with every request for the field of view, sharpness, noise and colour (user 2026-11-20:
# "pass typical camera picture"). PAUSED until the cameras arrive: run nothing before ML.txt 3c step 1.
REF_DIR = os.path.join(HERE, "camera-ref")
REF = ("The attached picture was taken by our camera. Make a new photo as if taken by exactly the same camera: the "
       "same wide field of view, the same sharpness, noise, contrast and colour, the same 4:3 frame; but of a "
       "different place, nothing of the attached picture's content kept. ")
CAMERA = ("A plain, sharp, ultra-wide photograph, as taken with a 12 mm lens on a full-frame camera (about 108 "
          "degrees across, 92 degrees top to bottom), filling the whole 4:3 frame edge to edge: no fisheye, no circular image, no black borders. "
          "Everything in focus from near to far. ")
LIGHT = ("Lit evenly by soft diffuse neutral light from no visible source: no lamp, no light fixture, no window "
         "and no glowing or shiny highlight anywhere in the frame, no strong shadows. ")
# variation (user 2026-11-20, basement batch "too empty and alike": "add more variation in that direction"): each
# picture gets fixed things of its base and, looking up, one ceiling kind, chosen by its name (repeatable); loose
# things stay out (they would move between a pair's two pictures)
FIXED = {
    "basement": ["a gas or oil boiler with its flue pipe", "a water heater tank", "metal shelving with storage boxes",
                 "copper and plastic water pipes along the wall", "a sump pit with its cover", "a washing machine",
                 "a water meter with valves", "an electrical panel", "a chest freezer", "heating pipes and a pump"],
    "room": ["a radiator under the window wall", "a sofa", "a wardrobe", "a shoe cabinet", "a bookshelf",
             "a floor lamp switched off", "a skirting board with cables", "a doorway", "a dining table and chairs"],
    "attic": ["roof rafters and insulation", "stored suitcases and boxes on a shelf", "a chimney stack",
              "a roof window closed with its blind down", "a water expansion tank", "ventilation ducts"],
    "outdoor-roof": ["a parked bicycle", "garden furniture", "a drainpipe", "an outdoor tap", "firewood stacked",
                     "a garage door", "a wheelie bin"],
    "chamber-small-pipes": ["water pipes with valves", "a water meter", "a pressure reducer", "a filter housing",
                            "a manifold with red and blue valves", "pipe insulation"],
    "chamber-large-pipes": ["a large boiler", "circulation pumps", "an expansion vessel", "insulated heating pipes",
                            "gauges and valves", "a hot water cylinder", "steel pipe brackets"],
    "chamber-tiny": ["a riser pipe", "a stop valve", "a water meter", "a drain pipe", "pipe brackets"],
    "electrical-small": ["a fuse box with breakers", "cable trays", "a router", "junction boxes",
                         "an electricity meter", "conduit pipes"],
    "electrical-pipes-small": ["a fuse box", "water pipes with valves", "cable trays", "a water meter",
                               "junction boxes", "a small water heater"],
}
CEILINGS = ["a bare concrete slab", "exposed wooden joists", "painted drywall", "ducts and pipes under a concrete "
            "slab", "suspended ceiling tiles", "a plastered ceiling with a crack", "corrugated metal decking",
            "a vaulted brick ceiling"]
CEILINGS_OF = {"room": ["painted plaster", "painted drywall with a hairline crack", "wooden panelling",
                        "a stretch ceiling", "plaster with a cornice"],
               "attic": ["the underside of the roof boards between rafters", "insulation between rafters behind foil",
                         "plasterboard on the rafters"]}
GLOSSY = ("gloss-", "tile-glazed", "epoxy", "concrete-polished")   # asked satin: a reflection fights the relighting
NOT = ("No people, no animals, no loose objects lying on the floor, no text, no water, no stains, no leaks. "
       "Photorealistic, not a rendering.")


def ref(d):
    """the camera's typical picture for direction d (down / up), or None before the cameras arrive"""
    p = os.path.join(REF_DIR, d + ".jpg")
    return p if os.path.exists(p) else None


# crowded or spacious, half and half (user 2026-11-20: "generate crowded and spatios images 50% by 50% distribution
# ... need to boost variety"): alternating over surface and view, so every scene has both and the whole grid is even;
# in the name after the surface (ml-naming)
DENSITY = {"crowded": ("A cramped, crowded space: {fixed}, filling much of the frame along the walls and the edges "
                       "of the surface, all fixed in place."),
           "spacious": ("A spacious, mostly empty space: lots of open surface; at most {fixed}, far from the camera, "
                        "fixed in place.")}


def items():
    """(name, prompt, reference picture or None). The camera's direction and distance come first in the prompt:
    with more in the scene the model kept the view less well (crowded check 2026-11-20: up views looked across)"""
    for b, bd in BASES.items():
        for si, (s, sd) in enumerate(SURFACES.items()):
            for i, (d, v) in enumerate(VIEWS):
                den = "crowded" if (si + i) % 2 == 0 else "spacious"
                r, name = ref(d), f"nano-banana-scene-{b}-{s}-{den}-{d}-{i + 1:03d}"
                rnd = random.Random(name)
                things = rnd.sample(FIXED[b], 4 if den == "crowded" else 1)
                fixed = ", ".join(things[:-1]) + " and " + things[-1] if len(things) > 1 else things[0]
                extra = " " + DENSITY[den].format(fixed=fixed)
                if d == "up":
                    extra += f" The ceiling: {rnd.choice(CEILINGS_OF.get(b, CEILINGS))}."
                if s.startswith(GLOSSY):
                    extra += " The finish is satin, with no mirror-like reflections."
                look = ("Looking UP at the ceiling" if d == "up" else "Looking DOWN at the floor")
                yield (name, (REF if r else CAMERA) + f"{look}: the photo is {v}. The place: {bd}, the main surface "
                       f"in view {sd}." + extra + " " + LIGHT + NOT, r)


def gcloud(*a, check=True):
    return subprocess.run(["gcloud", f"--account={ACCOUNT}", f"--project={PROJECT}", "--quiet", *a],
                          capture_output=True, text=True, check=check)


def client(location):
    from google import genai
    from google.oauth2.credentials import Credentials
    token = subprocess.run(["gcloud", "auth", "print-access-token", ACCOUNT], capture_output=True, text=True,
                           check=True).stdout.strip()
    return genai.Client(vertexai=True, project=PROJECT, location=location, credentials=Credentials(token=token))


def save(name, data):
    from PIL import Image
    os.makedirs(OUT, exist_ok=True)
    Image.open(io.BytesIO(data)).convert("RGB").save(os.path.join(OUT, name + ".jpg"), quality=95)


def pilot(n, only="", size="1K"):
    from google.genai.types import GenerateContentConfig, ImageConfig, Part
    c = client("global")
    its = [i for i in items() if only in i[0]] if only else list(items())[::len(VIEWS) * 7 + 1]  # else spread out
    for name, prompt, rp in its[:n]:
        contents = ([Part.from_bytes(data=open(rp, "rb").read(), mime_type="image/jpeg")] if rp else []) + [prompt]
        r = c.models.generate_content(model=MODEL, contents=contents,
                                      config=GenerateContentConfig(response_modalities=["TEXT", "IMAGE"],
                                                                  image_config=ImageConfig(aspect_ratio="4:3",
                                                                                          image_size=size)))
        data = next((p.inline_data.data for p in r.candidates[0].content.parts if p.inline_data), None)
        print(name, "ok" if data else "NO IMAGE", flush=True)
        if data:
            save(name, data)
        time.sleep(15)                              # paced (genai-image-edit: 429s on fast calls)


def submit(only=""):
    """one batch: the pictures whose names contain only (e.g. basement-: one base, 120 pictures), reviewed on a
    contact sheet before the next is sent (user 2026-11-20: "review each batch please to ensure we dont overpay")"""
    from google.genai.types import CreateBatchJobConfig
    os.makedirs(OUT, exist_ok=True)
    req = os.path.join(OUT, "batch-requests.jsonl")
    if gcloud("storage", "buckets", "describe", BUCKET, check=False).returncode != 0:
        gcloud("storage", "buckets", "create", BUCKET, f"--location={REGION}", "--uniform-bucket-level-access")
    for d in sorted({d for d, _ in VIEWS}):        # the reference pictures once in the bucket, named in each request
        if ref(d):
            gcloud("storage", "cp", ref(d), f"{BUCKET}/ref/{d}.jpg")
    with open(req, "w") as f:
        for name, prompt, rp in items():
            if not any(o in name for o in only.split(",")) or os.path.exists(os.path.join(OUT, name + ".jpg")):
                continue                            # only this batch, never a picture already made
            ref_part = ([{"fileData": {"fileUri": f"{BUCKET}/ref/{os.path.basename(rp)}", "mimeType": "image/jpeg"}}]
                        if rp else [])
            f.write(json.dumps({"key": name, "request": {
                "contents": [{"role": "user", "parts": ref_part + [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"],
                                     "imageConfig": {"aspectRatio": "4:3"}}}}) + "\n")
    gcloud("storage", "cp", req, f"{BUCKET}/requests.jsonl")
    c = client(BATCH_LOCATION)                      # held: an unnamed client is closed before its request (genai 2.17)
    job = c.batches.create(model=MODEL, src=f"{BUCKET}/requests.jsonl",
                                        config=CreateBatchJobConfig(dest=f"{BUCKET}/out"))
    open(JOB_FILE, "w").write(job.name + "\n")
    print("batch job", job.name, job.state, flush=True)


def fetch():
    c = client(BATCH_LOCATION)
    job = c.batches.get(name=open(JOB_FILE).read().strip())
    print("batch job", job.name, job.state, flush=True)
    if "SUCCEEDED" not in str(job.state):
        return 1
    tmp = os.path.join(OUT, "batch-out")
    os.makedirs(tmp, exist_ok=True)
    gcloud("storage", "cp", "-r", f"{BUCKET}/out", tmp)
    got = bad = 0
    for root, _, files in os.walk(tmp):
        for fn in files:
            if not fn.endswith(".jsonl"):
                continue
            for line in open(os.path.join(root, fn)):
                r = json.loads(line)
                parts = ((r.get("response") or {}).get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                data = next((p["inlineData"]["data"] for p in parts if "inlineData" in p), None)
                if data:
                    save(r["key"], base64.b64decode(data))
                    got += 1
                else:
                    bad += 1
    print(f"saved {got} pictures, {bad} without a picture", flush=True)
    gcloud("storage", "rm", "-r", BUCKET)          # the temporary bucket gone (user: no bucket kept)
    subprocess.run(["rm", "-rf", tmp])
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pilot", type=int, default=0)
    ap.add_argument("--size", default="1K", help="1K / 2K / 4K: ignored by gemini-nano-banana-2.1, which returns 1200x896 "
                    "at every size (pilot 2026-11-20, ML.txt 3c STATUS); kept for a model that honours it")
    ap.add_argument("--only", default="", help="pilot: only the names containing this (e.g. basement-concrete-raw)")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args()
    if a.dry_run:
        its = list(items())
        print(len(its), "pictures; reference pictures:", {d: ref(d) for d, _ in VIEWS}, "\n", its[0][1])
        sys.exit(0)
    if a.pilot:
        pilot(a.pilot, a.only, a.size)
    elif a.submit:
        submit(a.only)
    elif a.fetch:
        sys.exit(fetch())
