"""Server-side change net, proof of concept (DESIGN.md 5.3.30, user 2026-11-17: "try to have poc on server net
immediately and see how it compares with results we got onprem"): a frozen DINOv2 backbone, NO training. Both
pictures of a test pair through it; the change at each 14x14 patch = 1 - cosine of the two pictures' features;
the frame's score = its hottest patch. Judged by the same test set and thresholds rule as the board's net
(lib/tiles.report: strict = above every light-only frame, and at their 99 % level).

Run with the TF venv python (has torch + transformers). The frame is resized to 2576x1904 (multiples of 14) and
cut into 4x4 tiles of 644x476 (46x34 patches each).
"""
import argparse
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import tiles as m  # noqa: E402

FW, FH, GRID = 2576, 1904, 4
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def feats(model, img, layers):
    """RGB frame -> {layer: (FH/14, FW/14, C) unit feature map}"""
    import cv2
    import torch
    x = (cv2.resize(img, (FW, FH), interpolation=cv2.INTER_AREA).astype(np.float32) / 255 - MEAN) / STD
    th, tw = FH // GRID, FW // GRID
    t = np.stack([x[r * th:(r + 1) * th, c * tw:(c + 1) * tw] for r in range(GRID) for c in range(GRID)])
    with torch.no_grad():
        out = model(pixel_values=torch.from_numpy(t).permute(0, 3, 1, 2), output_hidden_states=True)
    ph, pw = th // 14, tw // 14
    res = {}
    for L in layers:
        h = out.hidden_states[L][:, 1:, :].numpy().reshape(GRID, GRID, ph, pw, -1)
        h = h.transpose(0, 2, 1, 3, 4).reshape(GRID * ph, GRID * pw, -1)
        res[L] = h / (np.linalg.norm(h, axis=-1, keepdims=True) + 1e-6)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", default="facebook/dinov2-small")
    ap.add_argument("--layers", default="6,9,12", help="hidden states scored (12 = last of the small model)")
    a = ap.parse_args()
    import torch
    from transformers import AutoModel
    torch.set_num_threads(5)
    model = AutoModel.from_pretrained(a.model).eval()
    layers = [int(v) for v in a.layers.split(",")]
    m.set_frame(2560)
    groups = m.test_items()
    n = sum(len(v) for v in groups.values())
    print(f"{a.model}: {n} test pairs, layers {layers}, frame {FW}x{FH} in {GRID}x{GRID} tiles", flush=True)
    score = {L: {} for L in layers}
    t0, done = time.time(), 0
    for g, items in groups.items():
        for cur, base in items:
            fb, fc = feats(model, m.frame(base), layers), feats(model, m.frame(cur), layers)
            for L in layers:
                score[L].setdefault(g, []).append(float((1 - (fb[L] * fc[L]).sum(-1)).max()))
            done += 1
            if done % 10 == 0:
                el = time.time() - t0
                print(f"  {done}/{n} pairs, {el / done:.1f} s a pair, {el * (n - done) / done / 60:.0f} min left",
                      flush=True)
    for L in layers:
        sc = {g: np.array(v) for g, v in score[L].items()}
        neg = np.concatenate([v for g, v in sc.items() if g.startswith("light")])
        thr, thr99 = neg.max(), np.percentile(neg, 99)
        print(f"\nLAYER {L}: light-only {len(neg)}: strict {thr:.3f}, 99 % {thr99:.3f}, median {np.median(neg):.3f}")
        for g in sorted(sc):
            v = sc[g]
            print(f"  {g:34s} {len(v):4d}  {np.mean(v > thr):4.0%} / {np.mean(v > thr99):4.0%}  ({np.median(v):.3f})")
        for name, rx in (("TINY 5-16 cm", r"^floor-water-r0(04|07|12)$"), ("SMALL 26-65 cm", r"^floor-water-r0(20|35|50)$"),
                         ("MADE ceiling leaks", r"^made-")):
            v = np.concatenate([v for g, v in sc.items() if re.search(rx, g)])
            print(f"{name} (n {len(v)}): found strict {np.mean(v > thr):.0%}, 99 % {np.mean(v > thr99):.0%}")


if __name__ == "__main__":
    main()
