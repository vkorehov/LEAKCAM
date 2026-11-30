#!/usr/bin/env python3
"""Export the server's long-gap change net (DINOv2-small, last 4 blocks trained; ML.txt 4.11) to ONNX for the
server's change service (server/change/change.py, DESIGN.md 5.3.30), in two parts so the slot's "before" picture
is run through the backbone once and kept:

  change-feats.onnx  x (N, 3, 420, 560) normalised RGB tile        -> f (N, 128, 30, 40)  backbone + projection
  change-head.onnx   pr, pc (N, 128, 30, 40), dif (N, 4, 30, 40)   -> change (N, 15, 20), unrel (N)

  model_export_onnx.py [--pt output/change-long-dinov2-small-tune4-seed1.pt] [--out ../../server/change]
                       [--check N]   compare the ONNX parts with the PyTorch net on N test pairs (max |diff|)

Needs torch, transformers, onnx (the bench machine's python3); the backbone's start weights come from Hugging Face
(facebook/dinov2-small, Apache 2.0) and are overwritten by the .pt.
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model_train_long_dinov2 as d  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("--pt", default=os.path.join(here, "output", "change-long-dinov2-small-tune4-seed1.pt"))
    ap.add_argument("--out", default=os.path.join(here, "..", "..", "server", "change"))
    ap.add_argument("--check", type=int, default=4)
    a = ap.parse_args()
    import torch
    sd = torch.load(a.pt, map_location="cpu")
    net = d.model_of("facebook/dinov2-small", diffs=1, tune=4)
    missing, unexpected = net.load_state_dict(sd, strict=False)
    if unexpected or [k for k in missing if not k.startswith("bb.")]:
        raise SystemExit(f"the .pt does not fit the net: missing {missing[:5]}, unexpected {unexpected[:5]}")
    if missing:
        raise SystemExit(f"backbone weights missing from the .pt ({len(missing)}): not a tune4 model")
    net.eval()
    for p in net.parameters():           # the trained blocks come out of model_of() trainable: the tracer refuses those
        p.requires_grad_(False)

    class Feats(torch.nn.Module):
        def forward(self, x):
            return net.proj(net.feats(x))

    class Head(torch.nn.Module):
        def forward(self, pr, pc, dif):
            h = net.head(torch.cat([pr, pc, (pr - pc).abs(), pr * pc, dif], 1))
            ch = torch.sigmoid(torch.nn.functional.avg_pool2d(net.change(h), d.K))
            u = torch.cat([h.mean((2, 3)), h.amax((2, 3))], 1)
            return ch[:, 0], torch.sigmoid(net.unrel(u))[:, 0]

    os.makedirs(a.out, exist_ok=True)
    fo, ho = os.path.join(a.out, "change-feats.onnx"), os.path.join(a.out, "change-head.onnx")
    g = (15 * d.K, 20 * d.K)
    with torch.no_grad():
        torch.onnx.export(Feats(), (torch.zeros(2, 3, d.TH, d.TW),), fo, input_names=["x"], output_names=["f"],
                          dynamic_axes={"x": {0: "n"}, "f": {0: "n"}}, opset_version=17, dynamo=False)
        z = torch.zeros(2, 128, *g)
        ins = ["pr", "pc", "dif"]
        torch.onnx.export(Head(), (z, z, torch.zeros(2, 4, *g)), ho, input_names=ins, output_names=["change", "unrel"],
                          dynamic_axes={k: {0: "n"} for k in ins + ["change", "unrel"]}, opset_version=17, dynamo=False)
    print(f"written {fo} ({os.path.getsize(fo) >> 20} MB), {ho} ({os.path.getsize(ho) >> 10} KB)")

    if a.check:
        import onnxruntime as ort
        from lib import change_net as t
        from lib import tiles as m
        t.ENC = "pgl-rgb"
        m.set_frame(2560)
        sf, sh = ort.InferenceSession(fo), ort.InferenceSession(ho)
        worst = 0.0
        for cur, base in [x for v in m.test_items().values() for x in v][::97][:a.check]:
            refs, curs = m.tiles(m.frame(base)), m.tiles(m.frame(cur))
            r, c, dif = d.prep(refs, curs, "cpu")
            with torch.no_grad():
                want = net(r, c, dif)[0].numpy()
            pr, pc = sf.run(None, {"x": r.numpy()})[0], sf.run(None, {"x": c.numpy()})[0]
            got = sh.run(None, {"pr": pr, "pc": pc, "dif": dif.numpy()})[0]
            worst = max(worst, float(np.abs(got - want).max()))
            print(f"{os.path.basename(cur)}: max {want.max():.4f} torch, {got.max():.4f} onnx")
        print(f"largest difference of any cell: {worst:.2e}")
        if worst > 1e-3:
            raise SystemExit("the ONNX parts differ from the PyTorch net")


if __name__ == "__main__":
    main()
