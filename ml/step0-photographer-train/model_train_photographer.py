#!/usr/bin/env python3
"""The photographer net (DESIGN.md 5.3.21 "The photographer net"): probe frame -> per block (3x3) the white-balance
profile, the exposure profile and the facing; per frame the LED power. Trained on the permutation grid's scenes
(ML.txt 3c, step2-change-synthetic/output/scenes) relit per block on the fly (lib/photo_light.py: the labels known
by construction); judged on scenes held out by surface (never seen in training).

Backbones (user 2026-11-20: "take as a basis some proven net", "maybe add some pre-trained net as experiment"):
  mnv2       MobileNetV2 1.0, ImageNet weights (torchvision): the planned base, proven on the KPU (test013)
  mnv2-raw   the same, random weights: what the pre-training buys
  resnet18   ResNet-18, ImageNet weights: another proven, KPU-friendly base (plain conv + ReLU)
The head: a 1x1 conv on the last feature grid, average-pooled into the 3x3 blocks (FC4-style per-cell estimates
pooled per region), and a global pool -> LED power. Losses: cross-entropy, summed.

    model_train_photographer.py --net mnv2 [--epochs 8] [--steps 150] [--batch 16]
CPU (this box, 5 cores); the result line per epoch: held-out accuracy of wb / exposure / facing per block, led.
"""
import argparse
import glob
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from lib import photo_light as P  # noqa: E402

SCENES = os.path.join(HERE, "..", "step2-change-synthetic", "output", "scenes")
OUT = os.path.join(HERE, "output")
W, H = 224, 168
HELD_OUT = ("gloss-dark", "brick-red", "osb", "putty-raw")   # surfaces never trained on: the test


def load_scenes():
    tr, te = [], []
    for f in sorted(glob.glob(os.path.join(SCENES, "nano-banana-scene-*.jpg"))):
        a = np.asarray(Image.open(f).convert("RGB").resize((W, H), Image.BILINEAR))
        (te if any(f"-{s}-" in f for s in HELD_OUT) else tr).append(a)
    return tr, te


def batch(scenes, n, rng):
    xs, wb, ex, fa, led = [], [], [], [], []
    for _ in range(n):
        light = P.draw(rng)
        img = P.render(scenes[rng.integers(len(scenes))], light, rng)
        if rng.random() < 0.5:                       # the cameras hang either way round (DESIGN.md)
            img, light = img[::-1, ::-1].copy(), tuple(list(v[::-1]) for v in light)
        w_, e_, f_, l_ = P.labels(light)
        xs.append(img); wb.append(w_); ex.append(e_); fa.append(f_); led.append(l_)
    x = torch.from_numpy(np.stack(xs)).permute(0, 3, 1, 2).float() / 255.0
    x = (x - torch.tensor([0.485, 0.456, 0.406])[:, None, None]) / torch.tensor([0.229, 0.224, 0.225])[:, None, None]
    return x, torch.tensor(wb), torch.tensor(ex), torch.tensor(fa), torch.tensor(led)


class Net(nn.Module):
    def __init__(self, kind):
        super().__init__()
        import torchvision.models as tm
        if kind.startswith("mnv2"):
            m = tm.mobilenet_v2(weights=None if kind == "mnv2-raw" else tm.MobileNet_V2_Weights.IMAGENET1K_V1)
            self.body, ch = m.features, 1280
        elif kind == "resnet18":
            m = tm.resnet18(weights=tm.ResNet18_Weights.IMAGENET1K_V1)
            self.body, ch = nn.Sequential(*list(m.children())[:-2]), 512
        else:
            raise SystemExit(f"unknown net {kind}")
        self.mid = nn.Sequential(nn.Conv2d(ch, 128, 1), nn.ReLU(inplace=True))
        self.cells = nn.Conv2d(128, len(P.WB_KINDS) + len(P.EXPOSURES) + len(P.FACINGS), 1)
        self.led = nn.Linear(128, len(P.LED_POWERS))

    def forward(self, x):
        f = self.mid(self.body(x))
        c = F.adaptive_avg_pool2d(self.cells(f), P.GRID).flatten(2).transpose(1, 2)   # B x 9 x classes
        nw, ne = len(P.WB_KINDS), len(P.EXPOSURES)
        return c[..., :nw], c[..., nw:nw + ne], c[..., nw + ne:], self.led(f.mean((2, 3)))


def loss_acc(out, wb, ex, fa, led):
    pw, pe, pf, pl = out
    loss = (F.cross_entropy(pw.reshape(-1, pw.shape[-1]), wb.reshape(-1))
            + F.cross_entropy(pe.reshape(-1, pe.shape[-1]), ex.reshape(-1))
            + F.cross_entropy(pf.reshape(-1, pf.shape[-1]), fa.reshape(-1))
            + F.cross_entropy(pl, led))
    acc = [(pw.argmax(-1) == wb).float().mean().item(), (pe.argmax(-1) == ex).float().mean().item(),
           (pf.argmax(-1) == fa).float().mean().item(), (pl.argmax(-1) == led).float().mean().item()]
    return loss, acc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="mnv2")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--steps", type=int, default=150)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    tr, te = load_scenes()
    print(f"scenes: {len(tr)} train, {len(te)} held out (surfaces {', '.join(HELD_OUT)})", flush=True)
    test = [batch(te, a.batch, np.random.default_rng(1000 + i)) for i in range(12)]   # fixed held-out frames
    net = Net(a.net)
    opt = torch.optim.AdamW(net.parameters(), lr=3e-4, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 1e-3, total_steps=a.epochs * a.steps)
    os.makedirs(OUT, exist_ok=True)
    for ep in range(a.epochs):
        net.train()
        t0, tl = time.time(), 0.0
        for _ in range(a.steps):
            x, *y = batch(tr, a.batch, rng)
            loss, _ = loss_acc(net(x), *y)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            tl += loss.item()
        net.eval()
        accs = []
        with torch.no_grad():
            for x, *y in test:
                accs.append(loss_acc(net(x), *y)[1])
        acc = np.mean(accs, 0)
        print(f"{a.net} epoch {ep + 1}/{a.epochs} loss {tl / a.steps:.3f} held-out acc wb {acc[0]:.3f} "
              f"exposure {acc[1]:.3f} facing {acc[2]:.3f} led {acc[3]:.3f} ({time.time() - t0:.0f} s)", flush=True)
    torch.save(net.state_dict(), os.path.join(OUT, f"photographer-{a.net}-seed{a.seed}.pt"))


if __name__ == "__main__":
    main()
