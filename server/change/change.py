#!/usr/bin/env python3
"""The LEAKCAM server's change service (DESIGN.md 5.3.30): what changed between a camera's slot "before" picture and
the picture from now?

The board no longer compares anything: it uploads both cameras' full pictures and the server asks this service about
each one against the camera's "before" of that slot. The answer is a change score per place of the frame; the server
alone decides what to do with it (light only, a candidate, follow-ups, the water judge).

  change.py [--port 8092]              serve on 127.0.0.1
  change.py --check BEFORE.jpg NOW.jpg one answer on the command line, with the times

  POST /v1/change   X-Base-Length: <bytes of the first JPEG>; body: the JPEG from before, then the JPEG from now;
                    X-Before: <dev>-cam<N>-<slot> (optional): the first JPEG is that slot's "before", its features
                    kept on disk under the name (the server's warm-up sends before, before). The pictures alone: no
                    sun or time inputs (DESIGN.md 5.3.30, user 2026-11-20)
  -> {"score": 0..1, "row": r, "col": c, "unrel": 0..1, "ms": ..., "kept": the before's features were kept}
     score: the hottest place's P(change that is not light) on the 120x160 map of the whole frame (8x8 tiles of
            15x20 cells), at row r, col c; unrel: the mean over the tiles of P(the picture cannot be judged: out of
            focus, fogged, covered)

The net: DINOv2-small with its last 4 blocks trained and a comparison head (leakcam-ml/step4-change-long-train,
model_train_long_dinov2.py; ML.txt 4.11, decided 2026-11-18), exported by model_export_onnx.py in two parts:
change-feats.onnx (the backbone, once per picture) and change-head.onnx (the pair), run with OpenVINO (on the bench
PC's i7-7700K 15.5 s for a picture's 64 tiles against onnxruntime's 24.2 s, the same features to 1e-4; 2026-11-18).
Every picture's features are kept in memory (the last 8, by the picture's SHA-256: a picture judged "same" is the
next "before"), and every named "before" on disk (kept/, one file per before, ~39 MB): the memory alone lost them by
the slot's next check (2026-11-19). The pair's difference channels are the training's own code
(lib -> ../../../leakcam-ml/lib: the ML repository cloned beside this one, since 2026-12-14; copied with the
service on deploy).
Needs: numpy, opencv-python-headless, openvino.
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import openvino

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import change_net as t  # noqa: E402

t.ENC = "pgl-rgb"                 # the training's pair encoding (model_train_long_dinov2.py)
FW, FH = 2560, 1920               # the frame the net was trained and tested on (lib/tiles.py set_frame(2560))
TW, TH = 320, 240                 # a tile: 8 x 8 of them
IW, IH = 560, 420                 # a tile into the backbone (14-pixel patches: 40 x 30)
GH, GW = 30, 40                   # the backbone's grid; the change map is 15 x 20 per tile
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
MAX = 32 << 20
KEEP = 8                          # pictures whose features are kept in memory (39 MB each: 64 x 128 x 30 x 40 f32)
# every slot's "before" also on disk, one file per before (its name from the server, X-Before): in memory it had
# gone by the slot's next check (8 kept, 17 befores, two new pictures a check), which then took both pictures'
# features (~27 s a camera) and left the other camera unjudged past the server's 42 s (2026-11-19 06:59 UTC)
STORE = os.path.join(HERE, "kept")
NAME = re.compile(r"[0-9A-Za-z-]{1,64}")

core = openvino.Core()   # f32 pinned: on an ARM host OpenVINO runs f16 by default and the scores moved (0.9639 for
                         # 0.9590, 2026-11-18); the threshold 0.957 is f32's
# the backbone in parallel streams over every hardware thread: on the bench PC (4 cores, 8 threads) 4 streams took
# 13.6 s for a picture's 64 tiles against one stream's 17.9 s (2026-11-18)
feats = core.compile_model(os.path.join(HERE, "change-feats.onnx"), "CPU",
                           {"PERFORMANCE_HINT": "THROUGHPUT", "INFERENCE_PRECISION_HINT": "f32"})
queue = openvino.AsyncInferQueue(feats, feats.get_property("OPTIMAL_NUMBER_OF_INFER_REQUESTS"))
head = core.compile_model(os.path.join(HERE, "change-head.onnx"), "CPU", {"PERFORMANCE_HINT": "LATENCY", "INFERENCE_PRECISION_HINT": "f32"})
lock = threading.Lock()           # one judgement at a time: each takes every core
kept = OrderedDict()              # SHA-256 of a "before" JPEG -> its tiles' features
os.makedirs(STORE, exist_ok=True)
stored = {open(os.path.join(STORE, f)).read().strip(): f[:-4]     # SHA-256 -> the before's name on disk
          for f in os.listdir(STORE) if f.endswith(".sha")}


def tiles(jpeg):
    """JPEG bytes -> the 64 RGB tiles of the 2560x1920 frame (as lib/tiles.py frame() + tiles())"""
    im = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError("not a picture")
    im = cv2.cvtColor(cv2.resize(im, (FW, FH), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    return np.stack([im[r * TH:(r + 1) * TH, c * TW:(c + 1) * TW] for r in range(FH // TH) for c in range(FW // TW)])


def features(x):
    """64 RGB tiles -> their backbone features, the tiles split over the parallel streams"""
    x = np.stack([cv2.resize(a, (IW, IH), interpolation=cv2.INTER_LINEAR) for a in x]).astype(np.float32)
    x = ((x / 255 - MEAN) / STD).transpose(0, 3, 1, 2)
    step = -(-len(x) // len(queue))                                    # the tiles split over the streams
    out = {}
    queue.set_callback(lambda req, i: out.__setitem__(i, req.get_output_tensor(0).data.copy()))
    for i in range(0, len(x), step):
        queue.start_async(np.ascontiguousarray(x[i:i + step]), userdata=i)
    queue.wait_all()
    return np.concatenate([out[i] for i in sorted(out)])


def diffs(refs, curs):
    """the pair's two difference channels, pooled to the backbone's grid (mean and max), as the training's prep()"""
    e = t.encode_pair(refs, curs)[..., 3:].astype(np.float32)
    d = (np.abs(e - 128) / 128).transpose(0, 3, 1, 2)                        # N x 2 x 240 x 320
    b = d.reshape(len(d), 2, GH, TH // GH, GW, TW // GW)
    return np.concatenate([b.mean((3, 5)), b.max((3, 5))], 1).astype(np.float32)


def store(key, f, name):
    """the before's features on disk under its name, the name's earlier ones replaced (the .sha last: a file whose
    .sha is there is whole)"""
    for k in [k for k, v in stored.items() if v == name]:
        del stored[k]
    p = os.path.join(STORE, name)
    if os.path.exists(p + ".sha"):
        os.remove(p + ".sha")
    with open(p + ".tmp", "wb") as o:
        np.save(o, f)
    os.replace(p + ".tmp", p + ".npy")
    with open(p + ".sha.tmp", "w") as o:
        o.write(key)
    os.replace(p + ".sha.tmp", p + ".sha")
    stored[key] = name


def cached(jpeg, x, name=None):
    """the picture's features, kept (memory, then disk) or computed (and kept); name: the picture is that "before",
    its features also on disk; lock held -> (features, was kept)"""
    key = hashlib.sha256(jpeg).hexdigest()
    f = kept.pop(key, None)
    if f is None and key in stored:
        f = np.load(os.path.join(STORE, stored[key] + ".npy"))
    hit = f is not None
    if f is None:
        f = features(x)
    kept[key] = f
    while len(kept) > KEEP:
        kept.popitem(last=False)
    if name and stored.get(key) != name:
        store(key, f, name)
    return f, hit


def judge(base, now, name=None):
    t0 = time.time()
    refs, curs = tiles(base), tiles(now)
    with lock:
        pr, hit = cached(base, refs, name)
        pc, _ = cached(now, curs)
        out = head({"pr": pr, "pc": pc, "dif": diffs(refs, curs)})
        ch, un = out[0], out[1]
    m = ch.reshape(8, 8, 15, 20).transpose(0, 2, 1, 3).reshape(120, 160)    # the whole frame's map
    r, c = np.unravel_index(int(m.argmax()), m.shape)
    return {"score": round(float(m[r, c]), 4), "row": int(r), "col": int(c), "unrel": round(float(un.mean()), 4),
            "ms": int((time.time() - t0) * 1000), "kept": hit}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/change":
            return self.answer(404, {"error": "no such path"})
        try:
            n, k = int(self.headers.get("Content-Length", "0")), int(self.headers.get("X-Base-Length", "0"))
            if not 0 < k < n <= MAX:
                return self.answer(400, {"error": "X-Base-Length and Content-Length do not fit"})
            name = self.headers.get("X-Before")    # the base is this slot's "before": its features kept on disk
            if name is not None and not NAME.fullmatch(name):
                return self.answer(400, {"error": "X-Before: letters, digits and -"})
            body = self.rfile.read(n)
            self.answer(200, judge(body[:k], body[k:], name))
        except Exception as e:  # noqa: BLE001 (any bad picture is the caller's 400)
            self.answer(400, {"error": str(e)})

    def answer(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), fmt % args))


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--check":
        base, now = (open(p, "rb").read() for p in sys.argv[2:])
        print(json.dumps(judge(base, now)))
        print(json.dumps(judge(base, now)))   # the second with the "before" kept
        return
    port = int(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "--port" else 8092
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"change service on 127.0.0.1:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
