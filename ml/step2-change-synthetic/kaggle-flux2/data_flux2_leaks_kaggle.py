"""FLUX.2 klein inpainting leak test (Kaggle GPU).

Takes the leak masks of 20 approved Nano Banana leaks (one small + one mid-size per kind) and paints water
into the same place with FLUX.2 klein 4B. Only the masked area is pasted back onto the original, so the pair
stays pixel-identical outside it, and the label is the difference mask. The local review compares the
results with the Nano Banana leaks on the same scenes.

Env: FLUX_RUN (models, comma-separated), FLUX_SIDE (crop size), FLUX_LORA (the LoRA folder), FLUX_LORA_SCALE,
FLUX_GUIDANCE, FLUX_SEED, FLUX_ONLY (item numbers), FLUX_TAG (added to the model name in the output names),
FLUX_PART ("i/n": one part of a batch), FLUX_KIND_GUIDANCE ("kind,kind:g"), FLUX_MIN_CROP (smallest crop, px of
the frame), FLUX_RETRY (new seeds when a picture came out empty). The batch (data_flux2_batch_masks.py) is painted by this same script.
Out: /kaggle/working/out/NN-<kind>-areaAAA-<model>.jpg (full frame, pasted) + -<model>-mask.jpg (difference).
"""
import glob, os, shutil, subprocess, sys, time

if len(sys.argv) == 1:                  # the parent: install, then one child process per model (below)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers==0.43.0", "transformers", "peft",
                    "accelerate"], check=True)

import numpy as np, torch
from PIL import Image, ImageChops, ImageFilter
from diffusers import Flux2KleinInpaintPipeline

DATA = os.path.dirname(glob.glob("/kaggle/input/**/*-base.jpg", recursive=True)[0])   # mount depth varies
OUT = "/kaggle/working/out"
os.makedirs(OUT, exist_ok=True)
SIDE = int(os.environ.get("FLUX_SIDE", 1024))   # the model works on a square crop around the mask at this size
LORA = os.environ.get("FLUX_LORA")              # folder with pytorch_lora_weights.safetensors (the -lora models)
LORA_SCALE = float(os.environ.get("FLUX_LORA_SCALE", 1))
GUIDANCE = os.environ.get("FLUX_GUIDANCE")       # overrides the model's own
# "kind,kind:g": guidance g for those kinds only (LoRA v2, 2026-11-30: 7 drew the faint ceiling damp 4 left empty)
KIND_GUIDANCE = os.environ.get("FLUX_KIND_GUIDANCE")
SEED = int(os.environ.get("FLUX_SEED", 0))
ONLY = os.environ.get("FLUX_ONLY")               # comma-separated item numbers ("01,09"; batch "0001,0047"), else all
TAG = os.environ.get("FLUX_TAG", "")             # appended to the model name in the output names
PART = os.environ.get("FLUX_PART")               # "i/n": every n-th item from the i-th (a batch split over runs)
# The smallest leaks came out empty (LoRA v2, 2026-11-30: 03/09/10/13, area <= 46): in a 384 px crop at 512 their
# mask is ~1 latent token (16 px) wide. A smaller crop zooms them in; FLUX_RETRY tries new seeds when the picture
# still has almost no darkening inside the mask (guidance 7 alone turned 01 from 4 px into 1213).
MIN_CROP = int(os.environ.get("FLUX_MIN_CROP", 384))
RETRY = int(os.environ.get("FLUX_RETRY", 0))

WHAT = {   # the Nano Banana prompts (data_generate_leaks.py FLOOR / CEILING), same words for both models
    "floor-single-drop": "one single small clear water drop on the floor, about 1 cm wide, with a slightly darker wet ring about 3 cm wide around it",
    "floor-drop-cluster": "three or four small clear water drops on the floor, each under 1 cm, within about 6 cm, the floor between them slightly wet and darker",
    "floor-small-puddle": "one small fresh puddle of clear water on the floor, about 5 cm across, slightly glossy, the floor under it a little darker",
    "floor-damp-spot": "one small damp spot on the floor about 8 cm wide: the floor there is wet and a little darker, with a soft edge",
    "floor-wall-trail": "a thin wet trail of water about 2 cm wide running along the bottom of the wall on the floor, a little darker and slightly glossy",
    "ceiling-hanging-drop": "one single clear water drop hanging from the ceiling, about 1 cm wide, with a damp, slightly darker halo about 3 cm wide around it",
    "ceiling-damp-spot": "one small damp spot on the ceiling about 5 cm wide: a little darker and greyer than the dry surface, with a soft edge",
    "ceiling-pinhole-halo": "the very start of a leak on the ceiling: a damp, slightly darker round halo about 4 cm wide around one tiny dark point where water comes through",
    "ceiling-seam-seep": "water seeping along a hairline crack in the ceiling: a thin damp, darker line about 1 cm wide with two tiny drops on it",
    "ceiling-fresh-ring": "a small fresh water mark on the ceiling about 10 cm wide: a damp patch clearly darker than the dry surface, with a distinctly darker wet edge",
}
STYLE = (" Photorealistic, the same photo: same lighting, colours, grain and sharpness as the surroundings. "
         "Nothing else added.")
MODELS = {   # name: (repo, steps, guidance)
    "klein4b": ("black-forest-labs/FLUX.2-klein-4B", 4, 1.0),          # step-distilled
    "kleinbase4b": ("black-forest-labs/FLUX.2-klein-base-4B", 28, 4.0),  # undistilled, with guidance
    "kleinbase4b-lora": ("black-forest-labs/FLUX.2-klein-base-4B", 28, 4.0),   # + our LoRA (FLUX_LORA)
}
# klein4b and kleinbase4b at 1024 judged 2026-11-30 (ML.txt 4.18: not usable as they come); the LoRA notebook
# runs kleinbase4b,kleinbase4b-lora at 512 (its training size), same seed, as the A/B
RUN = os.environ.get("FLUX_RUN", "kleinbase4b").split(",")


def local(repo):
    """The copy saved by the weights notebook (kernel_sources), else the Hugging Face repo."""
    for f in glob.glob("/kaggle/input/**/model_index.json", recursive=True):
        if os.path.basename(os.path.dirname(f)) == repo.split("/")[1]:
            # Copied to the local disk first: loading straight from the /kaggle/input mount took 20 min for half
            # the text encoder (safetensors reads it in small random pieces; 2026-11-29, ML.txt 4.18).
            dst = "/tmp/" + repo.split("/")[1]
            if not os.path.exists(dst):
                t = time.time()
                shutil.copytree(os.path.dirname(f), dst + ".part")
                os.rename(dst + ".part", dst)
                print("copied the weights in", round(time.time() - t), "s", flush=True)
            return dst
    return repo


def load(name, repo, dtype):
    src = local(repo)
    print("loading", src, flush=True)
    pipe = Flux2KleinInpaintPipeline.from_pretrained(src, torch_dtype=dtype)
    if name.endswith("-lora"):
        pipe.load_lora_weights(LORA, adapter_name="leak")
        pipe.set_adapters(["leak"], [LORA_SCALE])
    pipe.enable_model_cpu_offload()                 # transformer + Qwen3 text encoder do not fit one T4 together
    return pipe


def crop_box(m, w, h):
    ys, xs = np.nonzero(m)
    cx, cy = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2
    s = max(MIN_CROP, int(1.6 * max(xs.max() - xs.min(), ys.max() - ys.min())))
    s = min(s, w, h)
    x0, y0 = min(max(cx - s // 2, 0), w - s), min(max(cy - s // 2, 0), h - s)
    return x0, y0, s


def one(pipe, name, steps, guidance, stem):
    best = None
    for k in range(RETRY + 1):
        r = paint(pipe, steps, guidance, stem, SEED + k)
        if best is None or r[0] > best[0]:
            best = r
        if r[0] >= max(20, 0.1 * r[1]):   # darkening on at least a tenth of the mask: not empty
            break
    dark, area, out, lab, d, dt, grow, base = best
    out.save(f"{OUT}/{stem}-{name}.jpg", quality=95)
    lab.save(f"{OUT}/{stem}-{name}-mask.jpg", quality=100)
    same = (np.asarray(out) == np.asarray(base))[~(np.asarray(grow) > 0)].all()
    print(f"{stem} {name}: {dt:.1f} s, tries {k + 1}, dark {dark}/{area} px, label {int(d.sum())} px, "
          f"outside identical {same}", flush=True)


def paint(pipe, steps, guidance, stem, seed):
    base = Image.open(f"{DATA}/{stem}-base.jpg").convert("RGB")
    mask = np.asarray(Image.open(f"{DATA}/{stem}-mask.jpg").convert("L")) > 96
    kind = stem.split("-area")[0].split("-", 1)[1]   # NN-<kind>-area... (test) / NNNN-<kind>-area...-<scene> (batch)
    if KIND_GUIDANCE and kind in KIND_GUIDANCE.split(":")[0].split(","):
        guidance = float(KIND_GUIDANCE.split(":")[1])
    grow = Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(15))   # room for the edge
    x0, y0, s = crop_box(np.asarray(grow) > 0, *base.size)
    box = (x0, y0, x0 + s, y0 + s)
    t = time.time()
    img = pipe(prompt=WHAT[kind] + "." + STYLE, image=base.crop(box).resize((SIDE, SIDE), Image.LANCZOS),
               mask_image=grow.crop(box).resize((SIDE, SIDE), Image.NEAREST), height=SIDE, width=SIDE,
               strength=1.0, num_inference_steps=steps, guidance_scale=guidance,
               generator=torch.Generator("cpu").manual_seed(seed)).images[0]
    dt = time.time() - t
    a = np.asarray(img, np.float32)
    if not np.isfinite(a).all() or a.max() < 5:
        raise RuntimeError("black / non-finite output")   # fp16 overflow: the caller retries in another dtype
    gen = img.resize((s, s), Image.LANCZOS)
    g = grow.crop(box)
    # the soft edge stays INSIDE the grown mask: a plain blur spread ~9 px past it and broke the pixel-identical
    # check outside (2026-11-29, first Kaggle run, ML.txt 4.18)
    soft = ImageChops.darker(g.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.GaussianBlur(3)), g)
    out = base.copy()
    out.paste(Image.composite(gen, base.crop(box), soft), box)   # outside the grown mask: the original, exactly
    d = np.abs(np.asarray(out.convert("L"), np.int16) - np.asarray(base.convert("L"), np.int16)) > 18
    lab = Image.fromarray(d.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(5))
    bl = np.asarray(base.convert("L"), np.int16)
    dark = int(((bl - np.asarray(out.convert("L"), np.int16) > 18) & mask).sum())   # what lightness-only keeps
    return dark, int(mask.sum()), out, lab, d, dt, grow, base


stems = sorted(f[:-9] for f in map(os.path.basename, glob.glob(f"{DATA}/*-base.jpg")))
if ONLY:
    stems = [s for s in stems if s.split("-")[0] in ONLY.split(",")]
if PART:
    i, n = map(int, PART.split("/"))
    stems = stems[i - 1::n]
if len(sys.argv) == 1:
    # Each model in its own process: loading the second model in the same process was killed for RAM (the first
    # one's CPU-offloaded weights were still held; 2026-11-29, ML.txt 4.18).
    print(torch.cuda.get_device_name(0), len(stems), "scenes", flush=True)
    for name in RUN:
        subprocess.run([sys.executable, os.path.abspath(__file__), name])
    sys.exit(0)
name = sys.argv[1]
repo, steps, guidance = MODELS[name]
guidance = float(GUIDANCE) if GUIDANCE else guidance
out_name = name + TAG
t0 = time.time()
for dtype in (torch.float16, torch.bfloat16, torch.float32):
    pipe = load(name, repo, dtype)
    try:
        one(pipe, out_name, steps, guidance, stems[0])
        break
    except RuntimeError as e:
        print(name, dtype, "failed:", e, flush=True)
        del pipe; torch.cuda.empty_cache()
print(name, "dtype", dtype, "load + first", f"{time.time() - t0:.0f} s", flush=True)
for stem in stems[1:]:
    one(pipe, out_name, steps, guidance, stem)
print(name, "total", f"{time.time() - t0:.0f} s", flush=True)
