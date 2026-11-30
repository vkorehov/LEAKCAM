"""Make the FLUX.2 LoRA training set for Kaggle (ML.txt 4.18).

Every approved Nano Banana leak in output/leaks except the 20 of the test set (data_flux2_test_set.test_picks),
as the same square crop around its mask that the test paints into, at SIDE x SIDE, with the test's own prompt
(WHAT[kind] + STYLE, read from data_flux2_leaks_kaggle.py) as the caption in metadata.jsonl (a Hugging Face
imagefolder). The test script goes into the same folder: the training notebook runs it after training.
Only synthetic scenes (Nano Banana) go up, no real captures.

  python3 data_flux2_lora_set.py OUTDIR      # then: kaggle datasets create -p OUTDIR (needs dataset-metadata.json)
"""
import ast, json, os, re, shutil, sys

import numpy as np
from PIL import Image, ImageFilter

from data_flux2_test_set import LEAKS, test_picks

HERE = os.path.dirname(os.path.abspath(__file__))
TEST = os.path.join(HERE, "data_flux2_leaks_kaggle.py")
SIDE = 512
# The faint kinds the first LoRA still did not draw (ML.txt 4.18, 2026-11-30): each crop in 3 times (as copies:
# an imagefolder takes each file name once)
REPEAT = {"ceiling-damp-spot": 3, "ceiling-fresh-ring": 3, "ceiling-seam-seep": 3}


def prompts():
    """WHAT and STYLE from the test script (one copy of the prompts; it imports torch, so it is parsed, not run)."""
    found = {}
    for node in ast.parse(open(TEST).read()).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) in ("WHAT", "STYLE"):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    return found["WHAT"], found["STYLE"]


def crop_box(m, w, h):   # the test script's crop_box, same numbers
    ys, xs = np.nonzero(m)
    cx, cy = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2
    s = max(384, int(1.6 * max(xs.max() - xs.min(), ys.max() - ys.min())))
    s = min(s, w, h)
    return min(max(cx - s // 2, 0), w - s), min(max(cy - s // 2, 0), h - s), s


def main():
    out = sys.argv[1]
    os.makedirs(os.path.join(out, "train"), exist_ok=True)
    what, style = prompts()
    held = {f for _, _, f in test_picks()}
    rows = []
    for f in sorted(os.listdir(LEAKS)):
        m = re.match(r"nano-banana-leak-(\w+-[\w-]+?)-\d{3}-.*\.jpg$", f)
        if not m or f.endswith(("-base.jpg", "-mask.jpg")) or f in held:
            continue
        img = Image.open(os.path.join(LEAKS, f)).convert("RGB")
        mask = Image.open(os.path.join(LEAKS, f[:-4] + "-mask.jpg")).convert("L").point(lambda v: 255 * (v > 96))
        x0, y0, s = crop_box(np.asarray(mask.filter(ImageFilter.MaxFilter(15))) > 0, *img.size)
        crop = img.crop((x0, y0, x0 + s, y0 + s)).resize((SIDE, SIDE), Image.LANCZOS)
        for r in range(REPEAT.get(m.group(1), 1)):
            name = f if r == 0 else f"{f[:-4]}-r{r}.jpg"
            crop.save(os.path.join(out, "train", name), quality=95)
            rows.append({"file_name": name, "text": what[m.group(1)] + "." + style})
    with open(os.path.join(out, "train", "metadata.jsonl"), "w") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in rows)
    shutil.copy(TEST, out)
    print(len(rows), "training crops (repeats included),", len(held), "held out for the test")


if __name__ == "__main__":
    main()
