# test147: Take video -> two native H.265 videos at the server, live while they are made (product pair)

Status: **pass without a cable (2026-12-21 15:58 UTC, run.py alone): 11 of 11 checks; under run_tests.py 2 runs of 2
failed with a slow link, open.** Both cameras native at 15 fps in the K230's video image, 225 frames each at
10 Mbit/s, every frame decodes, the live playlist answers while the board records. The two streams' 20 Mbit/s are at
the Wi-Fi bridge's own level (16-30 Mbit/s): a slow spell of the link drops frames up to the next IDR.

The app's Take video and a leak's videos (DESIGN.md 5.3.14; user 2026-11-12: "h265 with native resolution 15
frames", "streaming server to be golang, same server", "just add lib"): per camera 15 s at 2592x1936, 15 fps, H.265 on
the K230's VPU, sent to the LEAKCAM server as it is encoded; the server serves it live (HLS) and writes the MP4.

## How it works

- The check-in answer's `capture` kind `video` (IDs `<device>-<unix s>-v1`, `-v2`, `secs` 15) -> the K230 on again in
  its video image (asked for before the `SHOOT` is handed over, capture.c) -> `SHOOT` -> the video program
  (k230_app/video/video.c): the Wi-Fi bridge up, per camera an H.265 channel (h265.c: VENC 1 + cam, Main, CBR
  10 Mbit/s, an IDR every second) and a chunked `POST /v1/media/<id>` (Content-Type `video/x-leakcam-h265`: per frame [u32 BE length][access
  unit, Annex-B], headers X-Fps, X-Taken), one uploader thread each.
- The frames: the job's shot (the room's light or the LEDs, job.c), then 224 more per camera from the running native
  streams (vicap_cap.c cap_stream, no copy, no stream restart), each sent to the encoder and queued for the upload.
- The server (server/video.go, gohlslib + mediacommon): live fMP4 HLS at `/v1/live/<id>/index.m3u8` while the upload
  runs (from its 2nd whole segment, ~2 s), then the MP4 (hvc1, creation time X-Taken) at `/v1/media/<id>`. Every PPS
  the encoder sends is kept, all parameter sets in front of each IDR. A video being recorded is in the device's
  `media` list with `"live": true`: a client learns its ID there.

## Setup

Board on the bench on USB power, full firmware, the bench server on the PC, ffprobe/ffmpeg on this host. With or
without a cable (`LEAKCAM_LINK=wifi`: the consoles through the server; run.py then reads the server's state while
the board records, a console order would wait for a check-in). Server side alone: `cd server && go test -run
TestVideo` (a real libx265 clip, testdata/clip.h265).

## Needs

capture.c, k230_session.c, presence.c (BL616); video.c, leakcam_video.c, h265.c, shot.c, link.c (K230); video.go,
alert.go (server).

## Steps

1. Ask the server for a video, `presence now`; poll the live playlist of camera 1 while the board records.
2. Wait for the BL616's `capture: SENT` (within 90 s); the K230's `media: v<n>` lines (frames, IDRs, bytes, kbit/s).
3. Fetch both MP4s: ffprobe HEVC 2592x1936, 15/1, 225 frames, every frame decodes, creation time = X-Taken.
4. Three check-ins after: all reach the server (the bridge must not outlive the capture).

## Pass

Every check of run.py.

## Result

- 2026-12-21 15:58 UTC, no cable: 11 of 11. Both videos 225 frames (15 IDR), 0 dropped, 375 / 374 sound packets,
  18.9 / 19.3 MB = 10.0 / 10.1 Mbit/s, stored at 14.9 / 14.7 fps, every frame decodes; both from the same start.
- Times: SENT 32.6 s after the ask; in the video image the recording starts 5.1-5.5 s after its start and both
  uploads are answered at 16.7-17.2 s, done at 21.4-21.7 s; the live playlist first answers 14.6 s after the ask.
- The K230's part of 15.5 s: encode 6.8-7.0 s, waiting for camera frames 8.0-8.2 s, sending 6.6-14.9 s; the upload
  backlog at most 0.6-2.8 MB of the 2.5 MB queue (9 plain orders, all complete).
- Three check-ins after the videos: 0x03 each.
- Open: under run_tests.py the link was slow in 2 runs of 2 (frames dropped; HISTORY.md), cause not found; the
  metric rows below; 3 passing rounds in a row.
- Obstacles on the way: HISTORY.md.

## Metrics (**MISSING** on every run: skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | **MISSING** | test022 | |
| This part's boot share | n/a: the video is not at boot | - | |
| Test run time | 34 s automated (run.py, 2026-11-12), no setup | - | |
| Speed / rate against the top | **MISSING**: fps reached per camera, kbit/s | 15 fps (the sensor mode) | |
| Current idle / during | **MISSING** | floor (test031) | |
| Voltage under load (min) | **MISSING** | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | **MISSING**: energy per 15 s video | - | |
| Per day | n/a: on request or a leak | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | **MISSING** | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** | no leak | |
| Image (sizes) | BL616 test firmware 1426720 B (2026-11-12, on the board at the run) | minimal image (rule) | |
| Compile flags | K230 kernel -O1 -g, -ffunction/-fdata-sections, --gc-sections; programs -Os -march=rv64imafdcv, sections + --gc-sections, strip, no LTO; BL616 test firmware -Os -g (SDK Kconfig default), no LTO (2026-11-12) | smallest code (rule) | |
| Features over the minimal image | h265.c (VENC H.265), chunked HTTP | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |
