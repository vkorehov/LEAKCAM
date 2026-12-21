# test147 history

## Runs

### 2026-12-21 16:02-16:10 UTC: a video within 2 minutes of a leak check uploads nothing: the cause found

- 16:02 (run.py, 63 s after an image download): camera 1 connected at once, camera 2 `no connection` after 37 s, the
  recording started 42.9 s after the start instead of 5.4; 1 uploaded, 1 failed.
- 16:07 on purpose (a leak check, then a video at once), the PC's connections logged every 0.7 s: the leak check's
  four connections came from the K230's ports 64023-64026 and stayed on the PC in TIME_WAIT from 16:07:50 for 120 s;
  the video image, a fresh K230 start, asked from the same ports: both `no connection`, start at 55.7 s, 0 uploaded,
  2 failed.
- Cause: the K230's network stack numbers its connections the same way after every start (first port 64023, first
  sequence number ~6510): the SDK's random function for it is the C library's rand(), never seeded. A server that
  still remembers a closed connection from that port refuses the new one. It also explains run 2 under run_tests.py
  (the start 12 s late) and why plain repeats passed: a video's own connections end with a reset (the reply is not
  read to its end), which the server forgets at once; a leak check's and a download's end cleanly.
- Fix: ports and sequence numbers from the timer's count per boot (firmware/k230_board/rtsmart/net/
  leakcam_net_rand.c, install.sh's lwipopts.h patch).
- Retest on the fixed kernel, 16:16-16:19 UTC: a video 11 s after an image download: both connected at once (the
  recording from 5.4 s), both uploaded; a leak check, then a video at once (the case that gave 0 of 2): start at
  5.3 s, 225 frames each, 0 dropped, both uploaded at 16.5 / 16.9 s.
- In the first of these two the link was slow for ~3 s: 48 and 53 of 225 frames dropped in one gap each, the
  sender's backlog at its 2.5 MB limit, sending took 11.4 of the 15.6 s (the two streams are 20 Mbit/s, the bridge
  sags to ~16, tests/test100). Open: the bitrate against the bridge's slow spells.

### Automated run 2026-12-21 (run.py, 149 s): **FAIL**

6/8 checks pass. Failed: round 1: the K230 uploaded 2 videos, failed 0 (1 uploaded, 1 failed); round 1: v2 (J5) at the server (HTTP 404).


### 2026-12-21 15:04-15:58 UTC: the video image works, no cable: 11 of 11 checks (run.py alone)

Over Wi-Fi, the consoles through the server. Both videos 225 frames (15 IDR), 0 dropped, sound 375 / 374 packets,
18.9 / 19.3 MB (10.0 / 10.1 Mbit/s), stored 14.9 / 14.7 fps, every frame decodes; the K230 done 21.4-21.7 s after
its start, SENT 32.6 s after the ask; the live playlist first at 14.6 s, 23 answers; three check-ins after it 0x03.
Plain orders (no test script) before that: 9 of 9 complete; the sender's backlog peaked 0.6-2.8 MB, its sending
6.6-14.9 s of the 15.5 s. What was wrong, in the order found:

1. **The SHOOT went to the wrong image (the cause of "starts and sends nothing").** capture.c handed the SHOOT to
   the session first and asked for the video image after; the session task wakes at each call, sent the SHOOT to
   the running normal image, switched that off and started the video image with nothing to do: no SENT, 120 s.
   Found with two new log lines in the video program (`media: N cameras open, waiting for the SHOOT`, `media: SHOOT
   taken`): it waited and no SHOOT came. Fixed: the video image asked for first, in both places (a Take video, a
   leak's video). Also: an unanswered SHOOT is asked again and said on the console (`k230: SHOOT taken` / `not
   answered`), and a failed capture drops its SHOOT so a later session does not get it.
2. **The stored videos did not decode: 120 of 225 frames, `PPS id out of range: 1`.** The frames use more than one
   PPS and the server kept the last one it saw. Fixed in server/video.go: every different PPS kept, all parameter
   sets in front of each IDR in the stored sample and the live stream.
3. **The live stream could not be found without a cable.** The video's ID was only on the BL616's console, and a
   console order travels on a check-in, which the board holds while it records. The server now lists a video that
   is being recorded in the device's `media` with `"live": true`; run.py reads the ID there.

### 2026-12-21 15:20-15:36 UTC: two runs under run_tests.py: FAIL (the link slow in both), open

- Run 1: 94 and 72 of 225 frames sent (131 / 153 dropped in 3 / 7 gaps), the sending took 23.6 / 20.6 s, uploaded
  at 25.7 s; the videos 7.7 / 5.8 fps.
- Run 2 (the sender's queue at 8 MB a camera, a try): the video started 12 s late (17.2 s after the start instead
  of 5.1-5.5), 25 and 16 frames reached the server in 7 s, then `Memory exhaustion!`, `FATAL: out of memory`.
- The same order by hand passed before, between and after these (9 of 9), also with the server's device and
  console-text routes polled twice a second meanwhile, with a 1 s console window, and with two orders just before
  it. run.py started alone passes. What run_tests.py does before a test that slows the board's link is not found.

### Automated run 2026-12-21 (run.py, 99 s): pass

11/11 checks pass.


### Automated run 2026-12-21 (run.py, 94 s): **FAIL**

10/11 checks pass. Failed: round 1: live HLS of camera 1 answered while it was recorded (never).


### Automated run 2026-12-21 (run.py, 28 s): **FAIL**

not run: the board is not in the full firmware


### Automated run 2026-12-21 (run.py, 62 s): **FAIL**

not run: the board is not in the full firmware


### Automated run 2026-12-21 (run.py, 92 s): **FAIL**

8/11 checks pass. Failed: round 1: live HLS of camera 1 answered while it was recorded (never); round 1: v1 (J4) HEVC 2592x1936, 15 s, every frame decodes (18822310 B (9980 kbit/s), hevc hvc1 2592x1936, 120 frames, 15.09 s, 14.9 fps, [hevc @ 0xbd85a88fa210] PPS id out of range: 1
[hevc @ 0xbd85a93b0390] PPS id out of range: 1
[hevc @ 0xbd85a9471040] PP); round 1: v2 (J5) HEVC 2592x1936, 15 s, every frame decodes (19204364 B (10192 kbit/s), hevc hvc1 2592x1936, 120 frames, 15.07 s, 14.9 fps, [hevc @ 0xc87e365b4620] PPS id out of range: 1
[hevc @ 0xc87e37067ac0] PPS id out of range: 1
[hevc @ 0xc87e37128770] PP).


### Automated run 2026-12-21 (run.py, 82 s): **FAIL**

2/6 checks pass. Failed: round 1: the K230 uploaded 2 videos, failed 0 (no media: done line); round 1: live HLS of camera 1 answered while it was recorded (never); round 1: v1 (J4) at the server (HTTP 404); round 1: v2 (J5) at the server (HTTP 404).


### Automated run 2026-12-21 (run.py, 173 s): **FAIL**

5/11 checks pass. Failed: round 1: live HLS of camera 1 answered while it was recorded (never); round 1: v1 (J4) HEVC 2592x1936, 15 s, every frame decodes (8082843 B (4286 kbit/s), hevc hvc1 2592x1936, 49 frames, 15.09 s, 7.7 fps, [hevc @ 0xb5feaa4bafc0] PPS id out of range: 1
[hevc @ 0xb5feaaf6f440] PPS id out of range: 1
[hevc @ 0xb5feab0300f0] PP); round 1: v1 (J4) at 15 fps (the user's target; the cameras' own times) (7.7 fps); round 1: v2 (J5) HEVC 2592x1936, 15 s, every frame decodes (6916959 B (3671 kbit/s), hevc hvc1 2592x1936, 21 frames, 15.07 s, 5.8 fps, [hevc @ 0xb66537e4aff0] PPS id out of range: 1
[hevc @ 0xb665389004a0] PPS id out of range: 1
[hevc @ 0xb665389c1150] PP); round 1: v2 (J5) at 15 fps (the user's target; the cameras' own times) (5.8 fps); 3 check-ins after the videos: all reach the server (0x03) (0x03 none none).


### 2026-12-21 07:26-07:36 UTC: the first runs with the video image (its own slot, the SPL's wish): FAIL, open

- Run 1 over Wi-Fi (no cable): the video was handed over at 07:26:15, then no check-in at all; 3 failed in a row and
  the BL616 switched to the setup firmware (found only once the cable was in: evlog `switch to the setup firmware`;
  a `reboot` brought the full firmware back). Why the check-ins failed is not known: that console is lost, and over
  Wi-Fi nothing can be read from a board that does not check in.
- Run 2 with the USB console: the SPL takes the wish (`LEAKCAM: the video image asked for`), the video image starts
  (`+video`, WAKE video 1124 ms after the run, the white-balance presets, `audio: first packet`), then no line more;
  `capture: no SENT in time after SHOOT: failed` at 120 s, the K230 back in the normal image.
## Obstacles

- 2026-12-21, the sender's queue at 8 MB a camera (my try against the dropped frames) -> on a slow link the video
  image ran out of memory (`Memory exhaustion!`, FATAL, both videos lost), though 33 MB of pages showed free at
  the start -> back to 2.5 MB with the reason at `VIDEO_QUEUE` (video.c): dropped frames are the lesser loss.
- 2026-12-21, the board gone for good after a server restart (no check-in in 3 min; I first took it for the setup
  firmware again) -> the restart cuts the board's held check-in, that is one failed check-in, and the next comes a
  whole interval later (3600 s) -> brought back with the relay box (USB power out 3 s and in: a check-in at the
  plug). Open, a product question: on USB power a failed check-in could be tried again much sooner.
- 2026-12-21, run.py over Wi-Fi asked `capture` on the console every 1.5 s while the board recorded -> the orders
  waited at the server (the board holds its check-ins), took a minute to work off after SENT and used up the three
  check-ins counted at the end ("0x03 none none") -> over Wi-Fi run.py reads the server's state while the board
  records and asks `capture` only once a check-in came; the three check-ins are read with `presence`.
- 2026-12-21, run.py started right after a relay power cycle ended in 24 s with no check (the board not yet
  answering console orders) -> started again, passed. Not fixed in the harness.
- 2026-12-21, my reading of the first runs: "the video image boots and prints nothing" looked like a hang in the
  image; it was waiting, and nothing in its log could say so -> the two log lines above.
- 2026-12-21, the harness: console orders pile up (429, 8 waiting) while a board does not check in, and the run goes on to its
  end instead of stopping at the first.

## 2026-11-12: built and brought up

- First run: 2 frames, then `mvx_mmu_alloc_page: fail`: the VPU takes its working pages from RT-Smart's page
  allocator. Measured with `list_page` during a one-camera video: ~14 MB per native H.265 channel; 27.8 MB were free.
  Fixed: RT-Smart 48 -> 52 MB, MMZ 80 -> 76 MB; the leak check's 5 MB history allocated per check; the JPEG channel
  closed for a video; the stream pools smaller (H.265 w*h/8 x 3, JPEG w*h/4 x 2).
- The server read the chunked end marker as frame data ("frame 15: length 806160909" = "0\r\n\r"): a send had
  failed in the middle of a chunk and the K230 still sent the end. Fixed: after a failed send the socket is closed.
- Camera 1's upload cut after ~1 s every time: lwIP `send()` said ENOMEM at once (not a dead link). Fixed: retried
  until the 10 s I/O limit. With 2 x 4 Mbit/s the bridge then still fell behind (a 2 MB backlog, ENOMEM for 10 s):
  2 x 2 Mbit/s goes through.
- The live view never started ("SPS not received yet"): the encoder's first fetch brings VPS/SPS/PPS alone. Fixed on
  the server (the parameter sets in front of every IDR to the HLS muxer) and the K230 (the picture fetched after a
  header-only fetch: 225 frames, not 224).
- The clips played twice as fast: 7.5 fps frames stamped 15 fps. Fixed: each frame carries its own time (pts) to the
  server; a clip ends after 15 s of the frames' time.
- The board switched to the setup firmware once (3 check-ins failed after two half-finished measuring runs left
  videos queued): back with `slot switch`; with the fixes the check-ins after a video all pass.

## 2026-11-12 20:00-20:40 UTC+2: why 7.5 fps (sim-file test tokens `cams=1`, `vmode=`, `inbuf=`, job.c)

- The sensor runs 15 fps: OV5647 registers read over I2C on both buses: PLL 0x3034-0x3037 = 1a 21 69 03, HTS 2844,
  VTS 2051 (87.5 MHz pixel clock, 14.4-15 fps), output 2592x1944.
- Camera 0 alone, offline, 2 raw buffers: 7.5 fps (first run, before the sequence log): not the two cameras sharing.
- The frames' sequence numbers (time_ref, logged since): two cameras offline: 114 frames, sequence 76..189 (+1 each):
  VICAP itself puts out 7.5 fps, our loop drops none.
- Camera 0 alone, online mode: VICAP 15 fps (sequence 152..378, +2 per frame we got), but the dump loop gets 7.5.
- Camera 0 alone, offline, 4 raw buffers: **15.0 fps** (224 frames, sequence 153..376); 3 raw buffers: 15.0 fps too.
- Both cameras, 3 raw buffers: camera 1's open fails: media memory 29.5 + 14.7 MB per camera (/proc/media-mem), 31 MB
  left after camera 0.
- Camera 0 online + camera 1 offline with 3 (fits the memory): both open and the leak check works, but the light
  probe's 320x240 dumps fail on both, the encoder runs out of pages (mvx_mmu_alloc_page) and camera 0 gives no frames.
- Obstacles: the console's `echo` takes the file as its 2nd argument (`echo cams=1 /sdcard/leakcam/sim`, no `>>`); a
  NAND flash erases /sdcard (the tokens and histories go); `rm` of the sim file then `echo` cannot create it again
  (the job creates it at its next check); the VM's USB controller dropped the board once after a reboot
  (hub_ext_port_status -32): xhci_reset().

## 2026-11-12 20:45-21:15 UTC+2: raw frames 10-bit packed (user: "please try yourself 10 bit")

- The register map: VeriSilicon ISP (nxp-imx/isp-vvcam vvcam/isp/mrv_all_regs.h, the same IP): the raw writer is the
  MIV2 MCM block, 0x90001600..: miv2_mcm_fmt 0x1604 = rd / wr0 / wr1 raw bit (4 bits each, bits 0 / 4 / 8) and their
  alignment (bits 12-17, 0 = unaligned = packed); line lengths 0x1620 / 0x164c (write), 0x1674 (read DMA).
- Read on the board (kernel msh `ispreg`, sys_stat.c, experiment): fmt 0x444 (raw bit 4 = 16-bit words), line
  length 0x1440 = 2592 x 2, size 0x99c600 = 5184 x 1944: the 16-bit layout, as the SDK's buffer size says.
- The closed libraries (disassembled): user-space libisp VideoInSetMcmWrCfg -> isp_mcm_cfg_wr sets the old MCM
  control (0x1200, format code 4 for both cameras); the MIV2 format is set by the kernel side each frame.
- Written from the console with the stream running (camera 0, 2 buffers): fmt 0x111 + packed line lengths read back
  as 0x154 at once (the driver writes it again per frame), the stream stopped (dumps failed), the cameras' close
  failed (vb exit): packed raw needs the closed driver itself changed (a binary patch of the kernel library), not a
  register write. The program cannot map the ISP's registers (kd_mpi_sys_mmap refuses); an ioctl through
  /dev/sysstat returned -1 (not followed: the console way was quicker).

## 2026-11-12 21:15-23:00 UTC+2: the packed-raw patch, both cameras 15 fps

- Trace build (rawpack=2): the MCM register writes, their values and callers (firmware/VIDEO.txt section 6).
- Patched, 16-bit buffers: a sheared picture (fmt read back 0x51: the shadow's OR, then 3240 B rows vs the
  writer's 16 B padding), then black (the direct store kept 16-bit), then right with the shadow patched, VIHalWriteReg
  replaced and 3248 B rows: same picture as unpatched, mean 88 = 88.
- 3 packed buffers, camera 0: init failed ("buffer size(10078208)!=(6315008) check failed"): VsiCamDeviceGetBufferSize
  wrapped; an own pool of small blocks failed in the kernel (it takes buffer_size blocks). Then 15.0 fps, 225 frames.
- Both cameras, 3 packed buffers: 14.9 / 15.0 fps, both MP4s 225 frames, 67.5 MB media memory. One run lost one upload
  ("http: send failed: Out of memory": the trace's console flood then; trace off for the patch), the next both
  uploaded, the run on the product default (tokens removed) lost both after 15 frames: lwIP memory at ~3.4 Mbit/s.
- Obstacles: VIHalWriteReg's replacement returned void (callers check it): fixed to 0; the common-register mask is
  0x1111 (0x160c too), read wrong as 0x111 first; objcopy --globalize and --weaken in one call left the symbol
  strong (two calls); "dump dev(N)chn(1) failed" is cap_ambient's drain (timeout 0), not a fault: a bisect build
  without the patch showed the same; the console's USB dropped once after a reboot (xhci_reset).
