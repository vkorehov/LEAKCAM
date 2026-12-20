# test165 history

Runs and obstacles, newest first.

## Runs

## Obstacles

- 2026-12-20, 20:42 UTC: after a K230 FATAL in a capture the board made no check-in for 2 min (and the K230's
  console text for the server waited with them) -> the capture stayed "one running" until its SENT guard (120 s)
  and check-ins wait for a running capture -> fix: usb_full.c's watch tells capture.c the session's end
  (`capture_session_ended`): failed at once.
- 2026-12-20, 19:53 UTC: the first held check-in of the bench board locked the whole bench server: every request
  waited (the device list timed out, the root page answered), the board's check-ins stopped -> the hold looked for a
  newer firmware image with `image()`, which takes the server's lock, while holding that lock (stream.go
  waitingLocked); the server's tests had no image file, so `image()` returned before its lock and they passed ->
  the image is read before the lock; test `TestHeldCheckinWithImageLeavesServerFree` (stream_test.go).
- 2026-12-20: with the server locked the board waited 3 min in one held check-in and counted no missed check-in ->
  its wait had no end of its own -> no answer 10 s after the hold's end is a failed check-in (presence.c
  HOLD_LATE_S).
