---
name: k230-kpu
description: Run and debug neural nets on the K230/K230D KPU under RT-Smart with nncase (LEAKCAM change net): model loading, kernel config, minimal known-output test, quantisation speed, compiling kmodels under qemu. Use when a kmodel hangs, returns NaN/zeros/constant output, is slow, or a new model goes onto the board.
---

# K230 KPU with nncase (RT-Smart)

Learned on LEAKCAM rev 1 (2026-10-18/19, tests/test013-kpu-change-net). nncase 2.11 compiler and runtime.

## Must-haves on the board

- **Load kmodels through a stream**: `interpreter::load_model(std::istream&)` (an `ifstream`, or a read-only
  `streambuf` over bytes already in memory, see `firmware/k230_capture/change.cc`). From a memory span
  (`load_model({ptr, len})`) the runtime runs the caller's heap pages in place; the KPU uses physical addresses and
  reads garbage: NaN, all-zero or input-independent output, or a 6 s stall. No error is reported.
- **Kernel config `CONFIG_RT_USING_REGULATOR=y`**: without it `pm_core_init()` finds no `regulator_cpu/kpu`, stops
  before powering and clocking the KPU, and the first inference waits forever in `poll()` on `/dev/gnne_device`.
  Check: `ps` lists `thermal_detect_thread` once the power manager runs.
- Treat a non-finite result as a failure explicitly: NaN fails every comparison and slips through thresholds.

## The KPU's job on LEAKCAM: the photographer (DESIGN.md 5.3.21, 2026-11-19)

Change detection moved to the server (5.3.30); the KPU decides the capture settings from the probe frame of both
cameras (user: "KPU should replace human photographer", "to always achieve best settings", "KPU decision is to adjust
picture taking settings", "with lights into camera we should do best job on KPU side"): the light-source mask per
block, metering weights, exposure (time, gain), LEDs on and their power (fill light against a lamp in view),
white balance per block, later bracketing. Labels come from bench sweeps (tests/test158: settings tried, pictures
scored on the room's blocks against the reference pictures), the probe rules are the first labels and its sanity
bound. Prior work (DESIGN.md): LSMI's per-pixel illuminant U-Net (CC BY-NC: fine, non-commercial hobby project), FC4
(MIT) for white balance; nothing ready for exposure or the lamp mask. Fit check for any candidate: compile with
nncase, count the plain ops left on the CPU (below), time it on the board.

## A net beside the cameras: load, run, unload, shrink (LEAKCAM 2026-12-20, tests/test164 HISTORY)

- The runtime takes the model and its tensors from the media memory (MMZ, `/proc/media-mem` blocks named
  "allocate"; MobileNetV2 int8: 2.6 MB + 0.25 MB), the same memory the cameras, the JPEG and the video encoder use
  (72 MB, ~0.5 MB spare during a video).
- `delete interpreter` does not give it back: nncase keeps freed blocks in its own pool (mmz_allocator). Call
  `nncase::runtime::shrink_memory_pool()` (nncase/runtime/util.h) after the delete; check with `cat /proc/media-mem`.
- Never load the net while a video's stream pools are open: the load itself fails (the allocation wrapper ends the
  program). The net runs for pictures only.
- The kmodel is a ROMFS file beside the program (`/app/photonet.kmodel`, `std::ifstream`), not `.incbin` in the
  program: the program is copied into RT-Smart pages, and 2.7 MB less there left the second H.265 channel without
  pages for its page tables (`mvx_mmu_alloc_page: fail`, LEAKCAM tests/test164 2026-12-20).
- A net's test must include the largest other memory user (the leak record's video), not only the net's own run.

## The change net's outputs (DESIGN.md 5.3.12, 5.3.17)

Besides change / light, a third output **`unreliable`**: the picture cannot be judged (out of focus, fog, smudge,
covered lens). Train it with those augmentations (defocus blur at each strength, fog, smudges, an occluder) on the
same pairs; `unreliable` gates the verdict (that camera's changed / same is not trusted, the app asks for the focus
tuning). Test: tests/test146 step 6.

## Debug order (cheapest first)

1. Is the KPU alive? Canaan's `examples/ai/usage_kpu/yolov8_run_image` with its `best.kmodel` + `test.jpg`
   (build with its `build_app.sh` in the build container). Its decoder assumes 3 classes but the model has 80
   (output 1x84x2100): take the class count from the output shape, print the top scores. Expect banana / orange /
   apple around 0.8-0.9.
2. Is our I/O path right? A **one-layer model with known output** (TF Keras: one 1x1 Conv2D with fixed weights,
   input 1x8x8x4 float), compiled like the real one; run inputs A, B, A on the board and compare with the nncase
   simulator: must match to the last digit, and A twice must be identical. Takes minutes; separates platform
   problems from model problems.
3. Only then the real model, against reference outputs (simulator or TensorFlow).
- Clock/power facts if needed (read via `/dev/mem` mmap from user space): CMU 0x91100008 bit0 AI clock on, bit2
  PLL3/2; PLL3 at 0x91102030 (24 MHz x (fb+1)/(ref+1)/(out+1)); AI power state at PWR 0x9110302c.

## Quantisation (MobileNetV2-0.35 to block_13, 240x320x1, 69 MMAC)

- int16 activations + weights: correct, but 6.3 s per inference: nncase left 40 of the convolutions in float32,
  which run on the CPU (reference kernels); only 9 layer groups went to the KPU.
- int8 (shipped) or uint8: whole net on the KPU, 0.5 ms per inference; vs TensorFlow mean 0.03, max 0.15 per pair,
  same decisions. Set thresholds from the 8-bit model's own distances measured on the KPU, not TensorFlow's.

## Which layers run on the CPU? (a slow kmodel)

1. **On the board, watch the KPU while one inference runs.** A second thread reads the KPU registers through
   `/dev/mem` (map 0x80400000; registers at +0xF0 + offset: status u64 at +0x40, busy = bits 14-15, e.g. 0x14c33
   busy / 0xc00 idle; PC u32 at +0x50; timeout u32 at +0xA0, the runtime sets 200000 itself) every 0.5 ms and prints
   each change with a timestamp. Short busy bursts with long idle gaps = the CPU runs layers between the KPU
   segments. (The offsets come from the runtime's own `gnne_get_status/pc/time_out` in
   `libnncase.rt_modules.k230.a`; disassemble it in the build container with the RISC-V `objdump`.)
2. **At compile time, read the IR.** `CompileOptions.dump_ir = True` (and `dump_asm`); after the compile, open
   `<dump_dir>/6_QuantizePass/1_LowerFakeMain/main/End_main.il` and count the ops:
   `grep -o -E "\b[A-Z][A-Za-z0-9]+\(" End_main.il | sort | uniq -c`. `GNNELoad/GNNEActivation/GNNEStore`
   groups run on the KPU; plain `Conv2D(...)` etc. with `f32[...]` weights stay float and run on the CPU.
   Goal: no plain compute ops left (only Reshape/Transpose/Concat/Dequantize around the edges).

## Compiling kmodels (x86 nncase under qemu, `firmware/k230_nn/run_x86.sh`)

- Set `input_shape` (and `swapRB`) in `CompileOptions`, else the compiler aborts at once in
  `CompileOptionsSetInputShape` (qemu prints `uncaught target signal 6`, core dump).
- A crashed qemu can leave the container running: give it `--name`, stop it with `docker stop <name>`; `timeout`
  around `docker run` kills only the client. Use `-w /tmp` so core dumps don't land in the repo.
- Compile ~100 s for this net; the simulator is much slower under qemu.

## Test programs

Temporary test code goes into the SDK copy (`src/applications/leakcam/` after install.sh), never the repo; the next
`install.sh` run wipes it. Link nncase programs with `$(LDFLAGS) $(NNCASE_LDFLAGS) $(LIB_LDFLAGS)` (MPP libs again
after nncase; repeating `$(LDFLAGS)` fails on the linker script). Results go to tests/testNNN-*/ (skill board-bringup).
