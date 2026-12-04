#!/usr/bin/env python3
"""The LEAKCAM server's leak judge (DESIGN.md 5.3.22): is the change a camera saw water?

A camera's "changed" is no leak by itself (a person, a lamp, a moved box). The server sends this service the camera's
picture from before and the one from now; the water model answers how much water it sees and whether the camera
looks out of order. The server alone decides what to do with the answer.

  judge.py [--port 8091]              serve on 127.0.0.1
  judge.py --check BASE.jpg NOW.jpg   one answer on the command line

  POST /v1/judge   X-Base-Length: <bytes of the first JPEG>; body: the JPEG from before, then the JPEG from now
  -> {"severity": 0..1, "inop": 0..1}   severity: 0 dry, ~0.1 drops, ~0.5 about 1 mm of standing water, 1 about 1 cm;
                                        inop: the model's P(camera inoperational: moved, covered, blurred)

The model is leak.onnx: ~/leakcam step5-leak-train/output/leak.keras, exported as a SavedModel and converted with
tf2onnx (opset 17; the conversion from leak.tflite gave a model that does not load). stack() is
that project's lib/preprocess.py stack() and must stay the same as the model was trained with. The model was trained
on a fixed camera over a cement floor (640x480, the wall in the top quarter), not on LEAKCAM's fisheye pictures.
Needs: numpy, opencv-python-headless, onnxruntime.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import onnxruntime

WALL_CROP = 120
H, W = 90, 160
FRAME = (640, 480)
MAX = 16 << 20

onnxruntime.set_default_logger_severity(3)   # errors only: the converted model's Resize attribute warns at every start
session = onnxruntime.InferenceSession(os.path.join(os.path.dirname(os.path.abspath(__file__)), "leak.onnx"),
                                       providers=["CPUExecutionProvider"])


def gray_norm(rgb):
    return cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))


def stack(cur, base):
    a = gray_norm(cur)[WALL_CROP:]
    b = gray_norm(base)[WALL_CROP:]
    diff = cv2.absdiff(a, b)
    g_cur = cv2.cvtColor(cur, cv2.COLOR_RGB2GRAY).astype(np.float32)
    g_base = cv2.cvtColor(base, cv2.COLOR_RGB2GRAY).astype(np.float32)
    wall_delta = g_cur[:WALL_CROP].mean() - g_base[:WALL_CROP].mean()
    dark = np.clip(128.0 + (g_cur[WALL_CROP:] - g_base[WALL_CROP:]) - wall_delta, 0, 255)
    s = np.dstack([a, diff, b, dark]).astype(np.float32) / 255.0
    return cv2.resize(s, (W, H), interpolation=cv2.INTER_AREA)


def frame(jpeg):
    im = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError("not a picture")
    return cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2RGB), FRAME, interpolation=cv2.INTER_AREA)


def judge(base, now):
    x = stack(frame(now), frame(base))[None]
    out = dict(zip((o.name for o in session.get_outputs()), session.run(None, {session.get_inputs()[0].name: x})))
    # the model's outputs by their names: output_0 the severity, output_1 P(inoperational)
    return {"severity": round(float(out["output_0"].ravel()[0]), 4), "inop": round(float(out["output_1"].ravel()[0]), 4)}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            n, nb = int(self.headers["Content-Length"]), int(self.headers["X-Base-Length"])
            if self.path != "/v1/judge" or not 0 < nb < n <= MAX:
                raise ValueError("POST /v1/judge, X-Base-Length inside Content-Length")
            body = self.rfile.read(n)
            code, ans = 200, judge(body[:nb], body[nb:])
        except (ValueError, TypeError, KeyError) as e:
            code, ans = 400, {"error": str(e)}
        data = json.dumps(ans).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *a):
        print(self.log_date_time_string(), fmt % a, flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        print(judge(open(sys.argv[2], "rb").read(), open(sys.argv[3], "rb").read()))
    else:
        port = int(sys.argv[2]) if sys.argv[1:2] == ["--port"] else 8091
        print(f"judge: on 127.0.0.1:{port}", flush=True)
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
