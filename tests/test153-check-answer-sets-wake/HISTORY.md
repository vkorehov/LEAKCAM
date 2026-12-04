# test153: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Runs

### Automated run 2026-11-18 (run.py, 130 s): pass

USB part: 12/12 checks pass.


### Automated run 2026-11-18 (run.py, 299 s): pass

USB part: 9/9 checks pass.


### Automated run 2026-11-18 (run.py, 204 s): **FAIL**

USB part: 6/9 checks pass. Failed: a check answered: DONE sent,sent,n=<the server's>,c=20 (noserver,noserver,n=-1,c=-1 in 20841 ms); the K230 waited for the server's answer (status 200) before its DONE (('noserver,noserver,n=-1,c=-1', 'rtc', '2000', '-2', '14182', '19644')); 8 checks: all answered (8, last noserver,noserver,n=-1,c=-1).


### Automated run 2026-11-18 (run.py, 144 s): **FAIL**

USB part: 8/9 checks pass. Failed: 8 checks: all answered (8, last noserver,noserver,n=-1,c=-1).


### Automated run 2026-11-18 (run.py, 119 s): **FAIL**

USB part: 7/9 checks pass. Failed: 8 checks: all answered (8, last noserver,noserver,n=-1,c=-1); 8 checks: the BL616's free heap does not shrink ((144968, 132748) -> (126464, 126080)).


- 2026-11-18: built (K230 job.c upload + wait + `DONE,..,n=,c=`; BL616 leak_check.c `n=`/`c=`; server check.go) and
  the USB part written (run.py); first runs below.
- 2026-11-17: written for DESIGN.md 5.3.30 (change detection on the server); not run.

## Obstacles

- 2026-11-18, product bug: the BL616's own check-in (every c= 20 s in the run) took the radio for its Wi-Fi check in
  the middle of a leak check and cut the K230's upload connection 7-14 s into its wait (server log: "context
  canceled" at ~15 s; K230 `status -2`, DONE noserver) -> presence.c waits for `leak_check_busy()` as it does for
  `capture_busy()` (comment there; skill leakcam-product-build rule).
- 2026-11-18, checks piled up: a K230 that gave up (20 s) left the server judging for nobody, and the next check
  queued behind it on the one-at-a-time change service (38 s answers) -> the server passes the board's request
  context to the change service (check.go askChange), the K230 waits 45 s on the PC (user), the service runs 4
  streams (13.6 s a picture instead of 17.9).
- 2026-11-18, the test's server stop/start restarts the change service too: it needs ~6 s to load its model, the
  checks right after read `unjudged` (fast answers, not a fault).
- 2026-11-18, open: the first BL616 `make flash` of the evening failed (exit 2, the chip left in its ROM, 349b:6160);
  the retry flashed and verified at once. The cause was not kept (output filtered); now the log is kept per try.
- 2026-11-18, own mistake: the server built from the working tree carried the time-zone code (zones.json,
  `LEAKCAM_ZONES`) whose start.bat line was never written; deployed with my check route it fell back to the Pi's
  path `/home/pi/leakcam-server/zones.json` -> every `GET /v1/devices/<id>/pin` 500, run_tests.py stopped at its
  board registration before any test ran -> `set LEAKCAM_ZONES=%D%\zones.json` in server/windows/start.bat.
- 2026-11-18, serving speed (not a board fault): DINOv2-small on the bench PC's i7-7700K takes 15.5 s per picture
  (OpenVINO; 24.2 s onnxruntime), ~31-35 s per check of two new pictures, over the K230's 20 s wait: on this PC a
  check of new pictures reads `unjudged` at the server and the K230 times out (`noserver`). DESIGN.md 5.3.30, open.
- 2026-11-18, ML export: the .pt from the GPU machine (transformers 5.20: `q_proj`/`k_proj`/`v_proj`) did not load
  into the bench's transformers 5.14 (`query`/`key`/`value`): model_export_onnx.py refuses a .pt that does not fit
  (strict key check) -> transformers 5.20.2 on the bench too. Then the ONNX tracer refused the trained blocks'
  requires_grad weights -> turned off before the export (model_export_onnx.py).
- 2026-11-18, ML serving: OpenVINO on the arm64 bench defaulted to f16 and moved the score (0.9639 for 0.9590) ->
  `INFERENCE_PRECISION_HINT` f32 pinned in server/change/change.py (the 0.957 threshold is f32's).
