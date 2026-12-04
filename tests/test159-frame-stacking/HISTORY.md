# test159 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-11-19 (run.py, 506 s): **FAIL**

0/1 checks pass. Failed: every case gave both pictures (0 of 5).


### Automated run 2026-11-19 (run.py, 83 s): **FAIL**

9/18 checks pass. Failed: led stack 4: the shot line says stack=4 ([1.0, 1.0]); led cam0: 4 frames, less grain (noise 0.175 vs 0.175 (1/sqrt(4) = 0.50, x1.00)); led cam1: 4 frames, less grain (noise 0.144 vs 0.142 (1/sqrt(4) = 0.50, x1.01)); room stack 4: the shot line says stack=4 ([1.0, 1.0]); room cam0: 4 frames, less grain (noise 0.486 vs 0.503 (1/sqrt(4) = 0.50, x0.97)); room cam1: 4 frames, less grain (noise 0.420 vs 0.431 (1/sqrt(4) = 0.50, x0.97)); room stack 8: the shot line says stack=8 ([1.0, 1.0]); room cam0: 8 frames, less grain (noise 0.487 vs 0.503 (1/sqrt(8) = 0.35, x0.97)); room cam1: 8 frames, less grain (noise 0.431 vs 0.431 (1/sqrt(8) = 0.35, x1.00)).


### Automated run 2026-11-19 (run.py, 124 s): **FAIL**

1/2 checks pass. Failed: every case gave both pictures (1 of 5).


### Automated run 2026-11-19 (run.py, 127 s): **FAIL**

1/2 checks pass. Failed: every case gave both pictures (1 of 5).


- 2026-11-19 08:21 UTC, board, 3 buffers: 0 of 5 cases with pictures (no media memory for the third buffer).
- 2026-11-19 08:08 UTC, board, the plane fix: 5 of 5 cases with pictures, none stacked (the channel's 2 buffers).
- 2026-11-19 08:03 UTC, board: the stacked cases without pictures (the UV plane), then the K230 reopen crash.
- 2026-11-19: written (stack.c, cap_stack_all, the token `stack=`, host test, run.py); host 8/8.

## Obstacles

- 2026-11-19 08:05-08:35 UTC, the board runs after the plane fix: every shot came, but none stacked (`stack=1` in
  every shot line, the grain unchanged) -> `dump dev(0)chn(0) failed`, `no frame 2 of 4 to stack`: each channel has
  2 NV12 output buffers; one held for the shot leaves the ISP the other, and the driver hands out no second one ->
  3 buffers (OUT_BUF_NUM) tried: the media memory has no room (`vb alloc new mmb from mmz: failed! ... request
  3x7532544`), then a kernel assertion in the VB pool code (`vb_inquire_pool_busy_blk_cnt`) and a hung program: no
  picture at all -> back to 2. The 128 MB split (defconfig, 2026-11-13) leaves the media pool 0.5 MB with two videos;
  15 MB for a third frame a camera is not there. **Frame stacking at the full frame does not fit this memory**; open:
  the ISP's own temporal noise reduction (3DNR: hardware averaging of frames, no frame held by the program) as the
  way to the same result. Own mistake on the way: one flash raced the build's image file (the board kept the old
  image) -> the build time on the board (/sdcard/revision.txt) is read after every flash.
- 2026-11-19 08:05-08:20 UTC, the first board run: every stacked case gave no pictures, and "led 1" (no stacking)
  after them too -> the K230 said `vicap: dev 0: the UV plane is not after the luma: no stacking` (the native frame
  is 2592x1936 inside the 1944-row mode: the UV plane does not start at stride x height) -> cap_stack_all maps the
  luma and the UV plane apart; a stacking failure now keeps the shot (the held frame is the mean so far).
  **Open, a separate and older bug:** after any failed grab, job.c closes the cameras and the next check reopens them,
  and that reopen crashed the K230 kernel right after the microphone opened: `(thread != RT_NULL) assertion failed at
  rt_thread_startup`, then a page fault inside rt_hw_backtrace (a side effect). Reproduced twice (stack3.log, the heap
  probe: checks 2 and 3 no DONE). Suspected: a thread not created (kernel heap, threads left by the camera close,
  job.c's own note of 2026-11-12); the heap readout of the probe was wrong (my parsing), not yet measured.
- 2026-11-19 ~08:00 UTC, the board run stopped at once: "the sim file does not hold ..." -> right after the NAND flash
  /sdcard/leakcam was empty: msh's `echo` only appends to a file that exists and the fallback's source (exposure) was
  gone too -> pictures.py sim_tokens copies the image's /sdcard/revision.txt when nothing else is there; then the
  read-back still failed: msh's echo appends without a newline (`lit=autotarget=105...`) and the console splits
  tokens with NULs -> NULs taken out, a value read as the K230 reads it (room/led/auto or a number).
- 2026-11-19, the host test's first run: the running mean read +0.25 of a level high after 8 frames (an exact half
  always rounded up) -> rounded up or down by `(i ^ i >> 1) & 1` (by the byte's parity alone NV12's U would go up and
  V down); my first bound (1 level) was wrong: the steps' rounding adds up to 2.2 levels at most -> the check says 2.
- 2026-11-19, run.py's first start: the harness stopped at once, no README.md yet -> written before the board run.
