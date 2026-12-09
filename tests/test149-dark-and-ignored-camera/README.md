# test149: a camera that sees nothing reads dark; ignored or tuned from the status screen (whole product flow, product firmware)

Status: **planned (5.3.30), not run** (2026-11-17): `dark` and the ignore mask move to the server (DESIGN.md 5.3.18,
5.3.30). The board-side version (the K230's `dark` test, the mask in its flash, the `ignore` capture kind) passed
22/22 on 2026-11-13; that run is in HISTORY.md.

DESIGN.md 5.3.18 / 5.3.30 (user, 2026-11-13: "dark frame should also be triggering unreliable capture and give user
option either to ignore camera completely or tune its focus in focus screen"; 2026-11-17: everything that judges on
the server). The board sends every camera's picture with its settings in EXIF. The server reads a picture as `dark`
when its mean grey is below 16 of 255 with the exposure at its end (from the EXIF): not compared, the slot's "before"
kept, no leak; it tells the phones once and flags the camera; the status screen offers Tune focus and Ignore camera.
An ignored camera stays ignored **on the server only**: the board still takes and sends it, the server skips it.

## Setup

- Part A (no board): the server on this host or the PC, a fake board posting check uploads (`POST
  /v1/devices/<id>/check`) with a recorded dark JPEG and a recorded lit one (EXIF filled as the K230 writes it), the
  bench phone with the app (adb) as a throwaway phone (test135's fake-board way). Go: the server's own tests (test152).
- Part B (the board): product BL616 pair + product K230 image built for 5.3.30, on USB power, the server on the PC,
  the bench phone. The dark camera is real: the lens cap / a cloth over the bottom camera (hand step,
  `phone.hand()` word `covered`), so the run does not depend on the room's light.

## Needs (build features and dependencies)

Server: the check route (usable: `dark` from mean grey + EXIF exposure), alert.go (focusAlerts `dark`), main.go
setIgnore (the mask kept on the server only, no capture of kind `ignore`). App: MainActivity (the flag row, Ignore
camera, Use camera again). K230: job.c EXIF (ExposureTime, gain, LEDs). Removed from the board: job.c `dark` /
`ignored`, the `cam<N>=dark` token, job_ignore, media.c / capture.c kind `ignore`.

## Steps

1. **A: dark upload:** the fake board's check with both pictures dark -> the server flags both cameras `dark`, the
   answer's `next` is the next slot (no follow-up), the slot's "before" untouched, no leak.
2. **A: dark needs the exposure at its end:** the same dark picture with an EXIF exposure far from its limit -> not
   `dark` (a dim scene the exposure can still reach is judged as usual).
3. **A: the status screen:** "Bottom camera sees nothing", with Tune focus and Ignore camera.
4. **A: Ignore camera:** the tap asks first; confirmed: the server has camera 0 ignored within 10 s; nothing queued for
   the board (no `ignore` capture in the next check-in answer).
5. **A: not judged:** camera 0 ignored, a changed picture uploaded for it: no candidate, no follow-up asked for it, no
   leak; camera 1 judged as usual.
6. **A: used again:** "Use the bottom camera again" in the ⋮ menu: the next upload of camera 0 is judged again
   (against its slot's "before").
7. **B: the real board, covered:** cloth over the bottom camera, `leak check`: `DONE,sent,sent,n=<next>,c=<checkin>`
   (the board does not know it is dark), the server flags camera 0 `dark`, one quiet notification, no leak; the cloth
   off: the next check not flagged.
8. **B: ignored, still sent:** camera 0 ignored from the app: the board's next checks still upload both pictures, the
   server skips camera 0; no file `/sdcard/leakcam/ignore` on the K230.
9. **After it:** no TCP connection left on the BL616, its heap not smaller; the phone clean.

## Pass

A dark camera never raises a leak, `dark` only with the exposure at its end, the person can ignore a camera or use it
again from the app, the mask lives on the server alone and the board keeps sending every camera.

## Result

Not run under 5.3.30. Earlier (board-side `dark` / `ignored`, 22/22 on 2026-11-13): HISTORY.md.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | n/a: test021 | test021 | |
| This part's boot share | n/a | - | |
| Test run time | **MISSING** | - | |
| Speed / rate against the top | **MISSING**: dark upload -> flag at the server; Ignore tap -> the server | the answer within 5 s (DESIGN.md 5.3.30); a person waits <= 15 s | |
| Current idle / during | n/a: no meter | floor (test031) | |
| Voltage under load (min) | n/a: no meter | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: no meter | - | |
| Per day | n/a: no meter | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | n/a: test140 | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** (part B) | no leak | |
| Image (sizes) | n/a | minimal image (rule) | |
| Compile flags | n/a | smallest code (rule) | |
| Features over the minimal image | none on the board (dark / ignore removed from job.c) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the board is on (USB power).

## Battery energy

n/a: no meter; a dark camera costs the same upload as any check (test102).
