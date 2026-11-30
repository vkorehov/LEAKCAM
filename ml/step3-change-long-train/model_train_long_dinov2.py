"""Server-side long-gap change net on a pretrained, FROZEN DINOv2 with a trained head (DESIGN.md 5.3.30, ML.txt
4.11; the recipe of Lin et al. 2024, "Robust Scene Change Detection Using Visual Foundation Models and Cross-
Attention Mechanisms": a frozen DINOv2, only the comparison trained). Untrained DINOv2 features failed (ML.txt 4.11
PoC 1: light moves them as much as water); here the head learns from the same made pairs as the board-era net
what to ignore.

Same data (lib/tiles.batch: made light, floor water, made ceiling leaks, geom), same labels (15x20 cells of a
240x320 tile), same test and report (lib/tiles.report on output/test-2560). PyTorch; a GPU if there is one.

The net: each RGB tile resized to 420x560 (DINOv2, 14-pixel patches; DINOv3 480x640, 16-pixel) -> 30x40, both through the frozen backbone; per patch
the two feature vectors projected (1x1, 128), joined with |difference| and product; with --diffs also the
board-era net's two difference channels (pgl: gradient direction, locally normalised; lib.change_net.encode_pair)
pooled to 30x40 (mean and max of their distance from "no change"); two 3x3 convolutions at 30x40, 2x2 average
pool -> 15x20 "change"; global pool -> "unreliable".

The pictures alone (user, 2026-11-20: "lets abandon sun input by time. always better judge by picture"; ML.txt 4.13:
the sun inputs and the history picture lost to the pair alone on the use cases): --timed makes every pair's light
change as strong as its two moments make it (lib/daylight.scene), --gap days trains on made rooms over days
(lib/rooms: the sun patch, clouds, lamps by the clock); the net gets no time or sun. --gap short / both trains on the
follow-ups (15 s - 5 min) or on both gaps in one net. --test names the test sets to report on.
"""
import argparse
import os
import random
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import change_net as t  # noqa: E402
from lib import tiles as m  # noqa: E402

K = 2                           # --scale: the backbone's patch grid is K x the 15x20 map (2: 30x40 patches)
P = 14                          # patch size: DINOv2 14 (420x560 in), DINOv3 16 (480x640 in)
TH, TW = 15 * P * K, 20 * P * K  # the tile's size into the backbone
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def model_of(name, diffs, tune=0, lora=0):
    import torch
    import torch.nn as nn
    from transformers import AutoModel

    class ChangeNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.bb = AutoModel.from_pretrained(name).eval()
            for p in self.bb.parameters():
                p.requires_grad = False
            self.tune = tune                    # the last `tune` transformer blocks trained too (low rate)
            blocks = self.bb.encoder.layer if hasattr(self.bb, "encoder") else self.bb.model.layer   # DINOv2 / DINOv3
            for blk in blocks[len(blocks) - tune:] if tune else []:
                for p in blk.parameters():
                    p.requires_grad = True
            if tune:
                for p in (self.bb.layernorm if hasattr(self.bb, "layernorm") else self.bb.norm).parameters():
                    p.requires_grad = True
            if lora:                            # LoRA on every block's query and value (PeftCD 2025: r 8, alpha 32)
                from peft import LoraConfig, get_peft_model
                self.bb = get_peft_model(self.bb, LoraConfig(r=lora, lora_alpha=4 * lora, target_modules=["q_proj", "v_proj"]))
            self.adapt = tune > 0 or lora > 0
            c = self.bb.config.hidden_size
            self.proj = nn.Conv2d(c, 128, 1)
            nin = 128 * 4 + (4 if diffs else 0)
            self.head = nn.Sequential(nn.Conv2d(nin, 128, 3, padding=1), nn.ReLU(),
                                      nn.Conv2d(128, 128, 3, padding=1), nn.ReLU())
            self.change = nn.Conv2d(128, 1, 1)
            self.unrel = nn.Linear(256, 1)

        def feats(self, x):
            with torch.set_grad_enabled(self.adapt and self.training):
                h = self.bb(pixel_values=x).last_hidden_state[:, -(TH // P) * (TW // P):, :]   # patches after CLS (+ DINOv3's 4 registers)
            n, _, c = h.shape
            return h.transpose(1, 2).reshape(n, c, TH // P, TW // P)

        def forward(self, ref, cur, dif):
            pr, pc = self.proj(self.feats(ref)), self.proj(self.feats(cur))
            x = [pr, pc, (pr - pc).abs(), pr * pc]
            if diffs:
                x.append(dif)
            h = self.head(torch.cat(x, 1))
            ch = torch.sigmoid(nn.functional.avg_pool2d(self.change(h), K))       # K x 15x20 -> 15x20
            u = torch.cat([h.mean((2, 3)), h.amax((2, 3))], 1)
            return ch[:, 0], torch.sigmoid(self.unrel(u))[:, 0]
    return ChangeNet()


def prep(refs, curs, dev):
    """N x 240 x 320 x 3 uint8 RGB tiles -> backbone inputs and the pooled difference channels"""
    import cv2
    import torch

    def norm(x):
        x = np.stack([cv2.resize(a, (TW, TH), interpolation=cv2.INTER_LINEAR) for a in x]).astype(np.float32)
        return torch.from_numpy(((x / 255 - MEAN) / STD).transpose(0, 3, 1, 2)).to(dev)
    e = t.encode_pair(refs, curs)[..., 3:].astype(np.float32)                 # the two difference channels
    d = torch.from_numpy(np.abs(e - 128) / 128).permute(0, 3, 1, 2).to(dev)   # distance from "no change"
    g = (15 * K, 20 * K)
    dif = torch.cat([torch.nn.functional.adaptive_avg_pool2d(d, g), torch.nn.functional.adaptive_max_pool2d(d, g)], 1)
    return norm(refs), norm(curs), dif


class Batches:
    """endless training batches, made in worker processes (the pairs are made on the CPU)"""

    def __init__(self, src, seed):
        self.src, self.seed = src, seed

    def __call__(self, wid):
        rng = random.Random(self.seed * 1000 + wid)
        np.random.seed(self.seed * 1000 + wid)
        while True:
            (refs, curs), (y, u) = m.batch(self.src, 16, rng)
            yield refs, curs, y, u


def worker(gen, wid, q):
    for b in gen(wid):
        q.put(b)


class Judge:
    """lib.tiles.report's interface: predict([ref tiles, cur tiles]) -> [maps N x 15 x 20 x 1, unreliable]"""

    def __init__(self, net, dev):
        self.net, self.dev = net, dev

    def predict(self, pair, verbose=0, batch_size=16):
        import torch
        out, uns = [], []
        self.net.eval()
        with torch.no_grad():
            for i in range(0, len(pair[0]), batch_size):
                r, c, d = prep(pair[0][i:i + batch_size], pair[1][i:i + batch_size], self.dev)
                with torch.autocast(self.dev.split(":")[0], dtype=torch.bfloat16, enabled=self.dev != "cpu"):
                    ch, un = self.net(r, c, d)
                out.append(ch.float().cpu().numpy())
                uns.append(un.float().cpu().numpy())
        return [np.concatenate(out)[..., None], np.concatenate(uns)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", default="facebook/dinov2-small", help="facebook/dinov2-small | -base | -large")
    ap.add_argument("--diffs", type=int, default=1, help="1: the board-era difference channels into the head too")
    ap.add_argument("--tune", type=int, default=0, help="the last N transformer blocks trained too (lr 1e-5)")
    ap.add_argument("--lora", type=int, default=0, help="LoRA rank on every block's query/value (0: none; lr 1e-4)")
    ap.add_argument("--scale", type=int, default=2, help="patch grid = scale x the 15x20 map (2: 30x40, 3: 45x60)")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--steps", type=int, default=147, help="batches of 16 per epoch (as the board-era net)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--bblr", type=float, default=0, help="the backbone's learning rate (0: 1e-5 tuned, 1e-4 LoRA)")
    ap.add_argument("--gap", default="long", choices=("long", "short", "both", "days"), help="the pairs' gap (lib/tiles.GAP)")
    ap.add_argument("--timed", type=int, default=0, help="1: the light's change by the pair's two moments (lib/daylight)")
    ap.add_argument("--events", type=float, default=0.5, help="short pairs: the share of light-only ones with something "
                    "happening (lamp, cloud, sun edge; lib/tiles.EVENTS)")
    ap.add_argument("--test", nargs="+", default=["test-2560"], help="test sets in output/ to report on")
    ap.add_argument("--load", help="a saved model (output/<tag>.pt): no training, only the report (a run cut short)")
    ap.add_argument("--smoke", action="store_true", help="a check of the machinery: no model saved, no report")
    a = ap.parse_args()
    global K, P, TH, TW
    K = a.scale
    P = 16 if "dinov3" in a.model else 14
    TH, TW = 15 * P * K, 20 * P * K
    import multiprocessing as mp
    import torch
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    t.ENC, t.CELL = "pgl-rgb", 16
    t.GH, t.GW = t.H // t.CELL, t.W // t.CELL
    m.set_frame(2560)
    m.GAP, m.TIMED, m.EVENTS = a.gap, bool(a.timed), a.events
    random.seed(a.seed)
    np.random.seed(a.seed)
    torch.manual_seed(a.seed)
    t0 = time.time()
    rng = random.Random(a.seed)
    src = m.Sources(m.dry_files()[0], m.leak_files()[0], m.floor_pairs(400, rng), rng, unrel=m.unreliable_files()[0])
    print(f"{dev}: {len(src.dry)} dry pictures, {len(src.patches)} water patches, read in {time.time() - t0:.0f} s",
          flush=True)
    ctx = mp.get_context("fork")
    q = ctx.Queue(maxsize=4 * a.workers)
    procs = [ctx.Process(target=worker, args=(Batches(src, a.seed), w, q), daemon=True) for w in range(a.workers)]
    for p in procs:
        p.start()
    net = model_of(a.model, bool(a.diffs), a.tune, a.lora).to(dev)
    bbp = [p for p in net.bb.parameters() if p.requires_grad]
    head = [p for n, p in net.named_parameters() if p.requires_grad and not n.startswith("bb.")]
    opt = torch.optim.Adam([{"params": head, "lr": 1e-3}] + ([{"params": bbp, "lr": a.bblr or (1e-4 if a.lora else 1e-5)}] if bbp else []))
    tag = f"change-{a.gap}-{a.model.split('/')[-1]}" + ("-timed" if a.timed else "") + ("" if a.diffs else "-nodiffs") + (f"-tune{a.tune}" if a.tune else "") + (f"-lora{a.lora}" if a.lora else "") + (f"-lr{a.bblr:g}" if a.bblr else "") + \
        (f"-scale{a.scale}" if a.scale != 2 else "") + \
        (f"-ep{a.epochs}" if a.epochs != 12 else "") + (f"-seed{a.seed}" if a.seed else "")
    print(f"{tag}: trained {sum(p.numel() for p in net.parameters() if p.requires_grad)} weights, frozen "
          f"{sum(p.numel() for p in net.bb.parameters() if not p.requires_grad)}", flush=True)
    if a.load:
        net.load_state_dict(torch.load(os.path.join(m.OUT, a.load), map_location=dev), strict=False)
    for ep in range(0 if a.load else a.epochs):
        t0, losses, wait = time.time(), [], 0.0
        net.train()
        net.bb.eval()
        for _ in range(a.steps):
            w0 = time.time()
            refs, curs, y, u = q.get()
            wait += time.time() - w0
            r, c, d = prep(refs, curs, dev)
            y, u = torch.from_numpy(y).to(dev), torch.from_numpy(u[:, 0]).to(dev)
            with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev != "cpu"):
                ch, un = net(r, c, d)
            p = ch.float().clamp(1e-6, 1 - 1e-6)
            lab, wt = y[..., 0], y[..., 1]
            bce = -(lab * torch.log(p) * t.POS_WEIGHT + (1 - lab) * torch.log(1 - p))
            loss = (bce * wt).sum() / (wt.sum() + 1) + 0.5 * torch.nn.functional.binary_cross_entropy(
                un.float().clamp(1e-6, 1 - 1e-6), u)
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(loss.item())
        print(f"epoch {ep + 1}/{a.epochs}: loss {np.mean(losses):.4f}, {time.time() - t0:.0f} s "
              f"(waiting for pairs {wait:.0f} s)", flush=True)
        if not a.smoke and not a.load:
            torch.save({k: v for k, v in net.state_dict().items() if a.tune or a.lora or not k.startswith("bb.")},
                       os.path.join(m.OUT, tag + ".pt"))
    for p in procs:
        p.terminate()
    if a.smoke:
        r, c, d = prep(refs[:2], curs[:2], dev)
        print("smoke ok: maps", tuple(net(r, c, d)[0].shape), "memory", torch.cuda.max_memory_allocated() // 2**20
              if dev == "cuda" else "-", "MB")
        return
    print(f"\n===== {tag}, {a.epochs} epochs =====")
    for name in a.test:
        t0 = time.time()
        m.TEST = os.path.join(m.OUT, name)
        m.report(Judge(net, dev))
        print(f"report {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
