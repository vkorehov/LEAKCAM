# test166 history

## Runs

### 2026-12-21 20:31-20:40 UTC: the whole test through the public name (no LAN path used): 14 of 15

Every order, console text and picture went through the public name with this VM's key (server/auth.go; the
pictures by the new GET /v1/devices/<id>/checks and /v1/checks/<name>). A check 6-9 s (the K230 on, the answer fixed
by the test). The net set the shot as asked in all 4 checks with netctl 3 and 7 (metering, LEDs, kinds); in the dark
room it chose as the rules did, so the pictures are the same (brightness 109-112, noise 0.41-0.47, edge 10.2-11.1,
LEDs on, 528 ms). FAIL: "netctl=0: ... it still answers": the first check's console text held no net lines; they
reach the server after the pictures, and run.py stopped reading 1.5 s after them -> it reads on until `job: done`.

### Automated run 2026-12-21 (run.py, 577 s): **FAIL**

11/12 checks pass; netctl=3: cam0 blocks 000 (rules 000), room 6 (rules 6), LEDs on (rules on), kinds mmmmdmmdmmmd; cam1 blocks 000 (rules 000), room 7 (rules 7), LEDs on (rules on), kinds mmmdmmmdmmmd; netctl=7: cam0 blocks 000 (rules 000), room 6 (rules 6), LEDs on (rules on), kinds mmmmdmmdmmmd; cam1 blocks 000 (rules 000), room 7 (rules 7), LEDs on (rules on), kinds mmmdmmmdmmmd. netctl=0 cam0: LEDs in 2/2, exposure 528 ms x gain, brightness 111, clipped 0.00 %, noise 0.42, edge 11.1, contrast 111, R/G 1.03, B/G 1.01 | netctl=0 cam1: LEDs in 2/2, exposure 528 ms x gain, brightness 109, clipped 0.00 %, noise 0.47, edge 10.2, contrast 122, R/G 0.96, B/G 1.12 | netctl=3 cam0: LEDs in 2/2, exposure 528 ms x gain, brightness 112, clipped 0.00 %, noise 0.42, edge 11.0, contrast 111, R/G 1.03, B/G 1.00 | netctl=3 cam1: LEDs in 2/2, exposure 528 ms x gain, brightness 110, clipped 0.00 %, noise 0.46, edge 10.2, contrast 121, R/G 0.97, B/G 1.10 | netctl=7 cam0: LEDs in 2/2, exposure 528 ms x gain, brightness 111, clipped 0.00 %, noise 0.41, edge 11.0, contrast 110, R/G 1.03, B/G 1.01 | netctl=7 cam1: LEDs in 2/2, exposure 528 ms x gain, brightness 109, clipped 0.00 %, noise 0.47, edge 10.2, contrast 121, R/G 0.96, B/G 1.12. Failed: netctl=0: the net sets nothing (no "net sets" line), it still answers ().


### 2026-12-21 20:01-20:18 UTC: the dark room (evening, lights off): 5 of 6 checks, the run cut by its own bound

The board's console shows the net setting the shot: `net sets cam0's metering: without blocks 000, room 6 (the
rules: 000, 6)`, `net sets the LEDs: on (the rules: on)`, every check with netctl 3 and 7. In the dark both choose
the same: no lamp block, LEDs on, so the pictures are the same within their spread (each camera's mean):

| netctl | cam | exposure | LEDs | brightness | clipped | noise | edge | R/G, B/G |
|---|---|---|---|---|---|---|---|---|
| 0 (rules) | 0 | 66 ms x 8 | 298 ms | 111 | 0.00 % | 0.45 | 11.06 | 0.95, 1.11 |
| 3 | 0 | 66 ms x 8 | 296 ms | 111 | 0.00 % | 0.44 | 11.16 | 0.95, 1.10 |
| 7 | 0 | 66 ms x 8 | 296 ms | 111 | 0.00 % | 0.44 | 11.09 | 0.94, 1.10 |
| 0 (rules) | 1 | 66 ms x 8 | 298 ms | 109 | 0.00 % | 0.48 | 10.25 | 0.81, 1.21 |
| 3 | 1 | 66 ms x 8 | 296 ms | 109 | 0.00 % | 0.48 | 10.18 | 0.81, 1.20 |
| 7 | 1 | 66 ms x 8 | 296 ms | 109 | 0.00 % | 0.47 | 10.19 | 0.81, 1.20 |

Nothing decided: a dark room cannot show where the net would choose otherwise (daylight, a lamp into a camera).
Daylight runs scheduled 2026-12-22 08:30, 10:30, 12:30 UTC (systemd user timers t166-daylight-*).

### Automated run 2026-12-21 (run.py, 61 s): **FAIL**

not run: the board does not run the full firmware


## Obstacles

- 2026-12-21, the token: first written as letters (`netctl=ml`); msh's `echo` appends tokens without a gap
  (`lit=autotarget=105...`, pictures.py), so letters would run into the next token's name -> a number (a sum of
  shot.h NET_*), as every other token's value.
- 2026-12-21 20:00 UTC, open: the first run stopped at "not run: the board does not run the full firmware": five
  `slot` asks over the Wi-Fi console in 42 s got no `leakcam-build` line, while the board was online on the full
  firmware; asked by hand a minute later it answered each time in 3.7-5.3 s. The run before it had ended at once (no
  README), so nothing of the test's own was queued. Not explained.
- 2026-12-21 20:18 UTC: the run killed by my own `timeout 900` before its last check: over Wi-Fi each check took
  ~80 s (the `leak: DONE` line comes only at the console window's end, so every check waited its whole 75 s), and
  the cleanup (`netctl=0`, the check answer cleared) never ran; done by hand after -> pictures.py shoot() over Wi-Fi
  ends on the pictures' arrival at the server; the daylight runs get 1800 s.
- 2026-12-21 20:26 UTC: `firmware()` said None again, through both the LAN and the public name: "console order not
  taken (429 ...)". Orders that waited their turn behind others at the server were read only secs + 8 s, given up and
  asked again behind themselves, until the queue (8) was full -> board.py waits for an order's own start line up to
  ORDER_WAIT 60 s and for room in a full queue; 3 + 3 asks after it: "full" in 3.8-5.3 s each. Most likely also the
  20:00 failure above.
- 2026-12-21, run.py first ended at once: harness.Run reads the test's README.md, written after run.py.
