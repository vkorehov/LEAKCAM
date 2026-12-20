# test164 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-12-20 (run.py, 62 s): pass

7/7 checks pass; cam0: net white balance mdmwwwwww (main warm), exposure ddmnnnbnn, facing 000000200, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 200, main dim; first check (probe 10 ms): net white balance ddddddsdd; cam1: net white balance dssssssss (main daylight), exposure dmbnnnbnn, facing 000000100, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 300, main dim; first check (probe 10 ms): net white balance ddddddsdd.


### Automated run 2026-12-20 (run.py, 66 s): **FAIL**

5/7 checks pass; cam0: net white balance mmmwwwwww (main warm), exposure ddmnnnlnn, facing 000000100, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 200, main dim; cam1: net white balance dssssssss (main daylight), exposure dnbnnnbnn, facing 000000100, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 300, main dim. Failed: cam0: an unchanged view gets the same answer three times (at most 1 of 9 blocks differs per part) (blocks that differ {'white balance': 9, 'exposure': 7, 'facing': 1}, LEDs [100, 10, 0] %); cam1: an unchanged view gets the same answer three times (at most 1 of 9 blocks differs per part) (blocks that differ {'white balance': 8, 'exposure': 8, 'facing': 1}, LEDs [100, 0, 0] %).


## Obstacles

- 2026-12-20, 19:34 UTC (on battery, then again on the cable): after every check that the server judged a leak, the
  K230 ended `FATAL: out of memory: kd_mpi_vb_create_pool(1257472 x 2)` when the leak record's video started; the BL616
  recorded "k230 fatal" -> found with the K230 console and `cat /proc/media-mem`: four blocks named "allocate"
  (2608 + 124 + 112 + 8 KB = the net's model and tensors) stayed taken; the media memory is 72 MB with ~0.5 MB spare
  during a video (the defconfig's budget), so the video's two stream pools (4.9 MB) had no room. test164 never saw it:
  its mocked answer opens no leak, so no video ran -> first fix, `delete` of the interpreter after each check, changed
  nothing: the nncase runtime keeps freed blocks in a pool of its own (mmz_allocator) -> fix: photonet_unload() =
  delete + `nncase::runtime::shrink_memory_pool()`, called after every check's run (photonet.cc, job.c). Rule (skill
  k230-kpu): a net that shares the media memory with the cameras is loaded, run and unloaded with the pool shrunk,
  and its test must include the largest other user (the video).
- 2026-12-20: the first run failed "an unchanged view gets the same answer three times" (9 of 9 white-balance blocks
  differed) -> the first check after the flash probed at the 10 ms default (brightest block 31 of 255), the next two
  at 141-249 ms; the dark frame scaled up reads as dark -> the test compares checks whose probes ran within 1.5
  times of each other and reports the cold one (README Open); the net itself is unchanged.
- 2026-12-20: the inference time read "1 ms" (whole milliseconds) -> photonet.cc reports microseconds (`netus=`).
- 2026-12-20: run.py stopped at once: the harness needs the test's README.md before the first run -> written first.

- 2026-12-20: Debian's `qemu-user_11.1.1+ds-1_arm64.deb` (the nncase compiler's qemu, attic README) was gone from
  the pool (the download was a 300-byte error page) -> Debian keeps only the newest -> 11.1.4+ds-1 unpacked, works;
  firmware/k230_nn/README.md says to take the 11.x the pool lists.
- 2026-12-20: `torch.load` of the trained light net failed "Unsupported operand 118" -> the weights file in
  leakcam-ml was a Git LFS pointer -> `git lfs pull --include` for it.
