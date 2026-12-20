# test164 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-12-20 (run.py, 62 s): pass

7/7 checks pass; cam0: net white balance mdmwwwwww (main warm), exposure ddmnnnbnn, facing 000000200, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 200, main dim; first check (probe 10 ms): net white balance ddddddsdd; cam1: net white balance dssssssss (main daylight), exposure dmbnnnbnn, facing 000000100, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 300, main dim; first check (probe 10 ms): net white balance ddddddsdd.


### Automated run 2026-12-20 (run.py, 66 s): **FAIL**

5/7 checks pass; cam0: net white balance mmmwwwwww (main warm), exposure ddmnnnlnn, facing 000000100, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 200, main dim; cam1: net white balance dssssssss (main daylight), exposure dnbnnnbnn, facing 000000100, LEDs 0 %; rules: kinds mmmmmmmmmmmm, lamps 300, main dim. Failed: cam0: an unchanged view gets the same answer three times (at most 1 of 9 blocks differs per part) (blocks that differ {'white balance': 9, 'exposure': 7, 'facing': 1}, LEDs [100, 10, 0] %); cam1: an unchanged view gets the same answer three times (at most 1 of 9 blocks differs per part) (blocks that differ {'white balance': 8, 'exposure': 8, 'facing': 1}, LEDs [100, 0, 0] %).


## Obstacles

- 2026-12-20, 20:04-20:44 UTC (leak record and a Take video over the server, no cable): with the media memory
  fixed (below) the video started and ended `vicap: dev 1 no video frame within 1132 ms (frame 0)`, `FATAL: job:
  camera grab failed (-1)`; at the server camera 1's file held 2 frames, camera 2's none -> found only once the
  K230's console came over the check-in link (DESIGN.md 5.3.11): `mvx_mmu_alloc_page: fail`, `HEVCENC: MMU ABORT`,
  `h265: cam 1 no frame within 1000 ms` -> the second H.265 channel got no pages for its page tables. They come
  from RT-Smart's page allocator, not the media memory (skill leakcam-product-build 13), and the net had been put
  inside the program (.incbin, 2.7 MB): the program is copied from the slot's ROMFS into its own pages, so the net
  took RT-Smart memory twice -> fix: the net is its own ROMFS file `/app/photonet.kmodel`, read through a stream
  (rtsmart/rom_c.py, photonet.cc); a `memory:` line before every video. No video had run with the
  net in the program before: the test of a net must include the leak record's video.
  **That fix was not enough (21:16 UTC, image ...202612202108, both cameras again MMU ABORT on the second
  channel).** Measured by the `memory:` lines (/dev/sysstat; `/proc/meminfo` and `/dev/canmv_misc` do not exist
  on this image: two images went out whose lines said only "not read"): the page pool is 33.8 MB (27.9 MB free at
  the start, 21.3 MB with the cameras open), one channel takes 12.9 MB, two do not fit by 4.5-6 MB. The pool was
  ~41 MB when videos worked (2026-11-13, firmware/VIDEO.txt 6b): the difference is the slot's ROMFS, the program
  and the net held in the kernel image's RAM beside the program's own pages (8.1 MB), since the K230 image carries
  its program (DESIGN.md 5.3.7). With one camera the video is whole (225 frames). OPEN: not fixed.
  Decided the same evening (user: "separate image for video capture which will be super light boot", "bl616 can
  tell which image to boot at startup", "give another slot"): a video image of its own, DESIGN.md 5.3.14 "The video
  image". Built so far: the SPL's choice (install.sh, `LEAKCAM: the video image`) and the NAND slot `rtt_v`
  (spinand_parts.h); not built: the BL616's `V` at power-on, the video program, the second image's build, its
  over-the-air writer, the server's second file. Nothing of it has run.
- 2026-12-20, 20:57-21:13 UTC, my own mistakes while measuring over the air (each cost an image, ~10 min a turn):
  (1) the first `memory:` line read `/proc/meminfo`, the second `/dev/canmv_misc` (the SDK's misc.c has the ioctls,
  the device is not in our image): both said "not read" -> the reading already existed, `/dev/sysstat` (the STATUS
  frame's): look for what the program already reads before adding a reader. (2) A text splice of leakcam.c doubled
  30 lines (the function's end marker also stood earlier in the file as a forward declaration) -> caught by counting
  the definitions before the build; splice between markers only after checking each marker is unique. (3) The
  watcher that waits for the new `kver` gave up after 5 min and went on with the old image's video (its result was
  read as the new image's for a moment) -> a watcher prints which version it ended on, and the reader checks it.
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
