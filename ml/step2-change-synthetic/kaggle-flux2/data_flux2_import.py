#!/usr/bin/env python3
"""Bring the FLUX.2 batch home (ML.txt 4.18): lightness only, the label, our names.

For each item of the batch (data_flux2_batch_masks.py) the notebook's raw picture (the model's crop pasted into the
grown mask) becomes:
  - lightness only: inside the pasted area the scene's own pixels x (painted luma / scene luma), so the leak only
    darkens or brightens what is there (the LoRA's yellow / brown / green casts gone; 2026-11-30, ML.txt 4.18);
  - the label: |luma difference| > 18, opened / closed (as the test script); an item with fewer than MIN_PX label
    pixels is "nothing" (counted, not kept);
  - checked: every pixel outside the grown mask is the scene's own.
Names (naming skill: the parameters in the name, siblings, no CSV), output/leaks-flux2/ (until reviewed):
  flux2-leak-<floor|ceiling>-<kind>-<NNN>-area<AAA>-b<B>.jpg   area per 10,000, b = the 3x3 block of the label's
        centre (rows top down), as the Nano Banana leaks
  ...-base.jpg -> ../scenes/nano-banana-scene-<scene>.jpg     ...-mask.jpg  the label, quality 100

    data_flux2_import.py ITEMS OUT     ITEMS = the batch folder (masks + bases), OUT = the notebook's out/ folder
"""
import glob, os, re, sys

import numpy as np
from PIL import Image, ImageChops, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
DEST = os.path.join(HERE, "..", "output", "leaks-flux2")
SCENES = os.path.join(HERE, "..", "output", "scenes")
MODEL = "kleinbase4b-lora"
MIN_PX = 20
W = np.array([0.299, 0.587, 0.114], np.float32)


def main():
    items, out = sys.argv[1], sys.argv[2]
    os.makedirs(DEST, exist_ok=True)
    nxt = {}
    for f in os.listdir(DEST):
        m = re.match(r"flux2-leak-(.+?)-(\d{3})-area", f)
        if m:
            nxt[m.group(1)] = max(nxt.get(m.group(1), 0), int(m.group(2)))
    kept = nothing = missing = 0
    for b in sorted(glob.glob(os.path.join(items, "*-base.jpg"))):
        stem = os.path.basename(b)[:-9]
        raw = os.path.join(out, f"{stem}-{MODEL}.jpg")
        if not os.path.exists(raw):
            missing += 1
            continue
        m = re.match(r"\d+-(.+?)-area\d+-(.+)$", stem)
        kind, scene = m.group(1), m.group(2)
        link = os.path.join("..", "scenes", f"nano-banana-scene-{scene}.jpg")
        assert os.path.exists(os.path.join(SCENES, f"nano-banana-scene-{scene}.jpg")), scene
        base = np.asarray(Image.open(b).convert("RGB"), np.float32)
        g = np.asarray(Image.open(raw).convert("RGB"), np.float32)
        gm = Image.open(os.path.join(items, stem + "-mask.jpg")).convert("L").point(lambda v: 255 * (v > 96))
        gm = gm.filter(ImageFilter.MaxFilter(15))
        grow = np.asarray(gm) > 0
        # the notebook's own paste weight (data_flux2_leaks_kaggle.one): the raw picture is a JPEG, so it differs
        # from the scene a little everywhere; outside this weight the scene stays exactly as it is
        soft = np.asarray(ImageChops.darker(gm.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.GaussianBlur(3)),
                                            gm), np.float32)[..., None] / 255
        r = (((g @ W) + 1) / ((base @ W) + 1))[..., None]
        res = np.clip(base * (1 + soft * (r - 1)), 0, 255).round().astype(np.uint8)
        assert (res == base.astype(np.uint8))[~grow].all(), stem + ": changed outside the mask"
        d = np.abs(res.astype(np.float32) @ W - base @ W) > 18
        lab = np.asarray(Image.fromarray(d.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(3))
                         .filter(ImageFilter.MaxFilter(5))) > 0
        if lab.sum() < MIN_PX:
            nothing += 1
            continue
        ys, xs = np.nonzero(lab)
        h, w = lab.shape
        blk = 3 * min(2, int(ys.mean() * 3 / h)) + min(2, int(xs.mean() * 3 / w))
        nxt[kind] = nxt.get(kind, 0) + 1
        name = os.path.join(DEST, f"flux2-leak-{kind}-{nxt[kind]:03d}-area{int(round(10000 * lab.mean())):03d}-b{blk}")
        Image.fromarray(res).save(name + ".jpg", quality=95)
        Image.fromarray(lab.astype(np.uint8) * 255).save(name + "-mask.jpg", quality=100)
        os.symlink(link, name + "-base.jpg")
        kept += 1
    print(f"kept {kept}, nothing drawn {nothing}, not painted yet {missing} -> {DEST}")


if __name__ == "__main__":
    main()
