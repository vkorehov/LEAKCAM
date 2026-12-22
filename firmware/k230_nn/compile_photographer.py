#!/usr/bin/env python3
"""x86-64 container side: data/photographer-light.onnx (leakcam-ml step0-photographer-train
model_export_photographer.py; copy its output/kpu/* into data/) -> the int8 kmodel
../k230_app/main/photonet.kmodel, then the check frames on the nncase simulator against the trained net's own answers.

Input: RGB uint8 NCHW 1x3x168x224; the training's mean and std are the compiler's preprocess. Outputs: the cells map
(13 classes x 6 x 7: 5 white-balance kinds, 5 exposure profiles, 3 facings) and per frame 5 LED and 3 exposure-time logits; the board pools the
cells into the 3 x 3 blocks (k230_app/main/photonet.cc). int8 activations and weights: int16 leaves layers on the CPU
(tests/test013: 6.3 s an inference).
Usage: ./run_x86.sh compile_photographer.py
"""
import os
import time

import numpy as np
import nncase

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
KMODEL = os.path.join(HERE, "..", "k230_app", "main", "photonet.kmodel")
GROUPS = (("wb", 0, 5), ("exposure", 5, 10), ("facing", 10, 13))


def blocks(cells):
    """13 x 6 x 7 -> 13 x 3 x 3 as torch's adaptive_avg_pool2d: bin i = floor(i n / 3) .. ceil((i + 1) n / 3)"""
    c, h, w = cells.shape
    out = np.zeros((c, 3, 3), np.float32)
    for i in range(3):
        for j in range(3):
            out[:, i, j] = cells[:, i * h // 3:-(-(i + 1) * h // 3), j * w // 3:-(-(j + 1) * w // 3)].mean((1, 2))
    return out


def main():
    dump = os.path.join(HERE, "build")
    os.makedirs(dump, exist_ok=True)
    cal = np.load(os.path.join(D, "calib.npy"))                  # N,3,168,224 uint8
    co = nncase.CompileOptions()
    co.target = "k230"
    co.dump_dir = dump
    co.dump_ir = True                                            # which layers stay on the CPU: skill k230-kpu
    co.input_shape = [1, 3, 168, 224]
    co.preprocess = True
    co.input_type = "uint8"
    co.input_range = [0, 1]
    co.input_layout = "NCHW"
    co.model_layout = "NCHW"
    co.mean = [0.485, 0.456, 0.406]
    co.std = [0.229, 0.224, 0.225]
    co.swapRB = False
    comp = nncase.Compiler(co)
    comp.import_onnx(open(os.path.join(D, "photographer-light.onnx"), "rb").read(), nncase.ImportOptions())
    ptq = nncase.PTQTensorOptions()
    ptq.samples_count = len(cal)
    ptq.calibrate_method = "Kld"
    ptq.quant_type = "int8"
    ptq.w_quant_type = "int8"
    ptq.set_tensor_data([[c[None]] for c in cal])
    comp.use_ptq(ptq)
    t0 = time.time()
    comp.compile()
    km = comp.gencode_tobytes()
    open(KMODEL, "wb").write(km)
    print(f"photonet.kmodel {len(km)} bytes, compile {time.time() - t0:.0f} s", flush=True)

    sim = nncase.Simulator()
    sim.load_model(km)
    check = np.load(os.path.join(D, "check.npy"))
    ref_c, ref_l = np.load(os.path.join(D, "check-cells.npy")), np.load(os.path.join(D, "check-led.npy"))
    same = {g: 0 for g, _, _ in GROUPS}
    led = tim = 0
    worst = 0.0
    for x, rc, rl in zip(check, ref_c, ref_l):
        sim.set_input_tensor(0, nncase.RuntimeTensor.from_numpy(x[None].copy()))
        sim.run()
        outs = [sim.get_output_tensor(i).to_numpy() for i in range(2)]
        c = next(o for o in outs if o.size == rc.size).reshape(rc.shape)
        l = next(o for o in outs if o.size == rl.size).reshape(rl.shape)
        worst = max(worst, float(np.abs(c - rc).max()))
        a, b = blocks(c), blocks(rc)
        for g, lo, hi in GROUPS:
            same[g] += int((a[lo:hi].argmax(0) == b[lo:hi].argmax(0)).sum())
        l, rl = l.ravel(), rl.ravel()
        led += int(l[:5].argmax() == rl[:5].argmax())
        tim += int(l[5:].argmax() == rl[5:].argmax())
    n = len(check)
    print("kmodel on the simulator against the trained net, %d check frames: " % n
          + ", ".join(f"{g} {same[g]} of {n * 9} blocks" for g, _, _ in GROUPS)
          + f", led {led} of {n}, time {tim} of {n}; worst cell logit off by {worst:.2f}", flush=True)


if __name__ == "__main__":
    main()
