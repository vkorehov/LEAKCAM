# test117: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Superseded (2026-11-07, DESIGN.md 5.3.12)

The server's global `poll` interval set over ssh is gone: the runner sets the board's check-in interval per device
with `PUT /v1/devices/<id>/intervals` (product default 3600 s, the bench server 60 s). The old line (Setup):

    - The presence server on the Pi: the runner sets its poll interval to 10 s, stops and starts it, and puts back 60 s.

## Runs

### Automated run 2026-11-20 (run.py, 254 s): pass

19/19 checks pass.


### Automated run 2026-11-20 (run.py, 474 s): **FAIL**

17/19 checks pass. Failed: server back: the phone sets the network (27.6 s); server back: present at the server (31 s after the setup started).


### Automated run 2026-11-19 (run.py, 742 s): **FAIL**

10/17 checks pass. Failed: server back: the setup firmware stays (only a setup or its 6 h retry ends it); server back: the phone sets the network (18.6 s); server back: present at the server (30 s after the setup started); network gone: saved without checking (Pick your board in the list first.); network gone: the setup firmware (presence lost) (not found within 195 s); network gone: the phone sets the real network at once (18.4 s); network back: present at the server (30 s after the setup started).


### Automated run 2026-11-19 (run.py, 242 s): pass

19/19 checks pass.


### Automated run 2026-11-19 (run.py, 244 s): pass

19/19 checks pass.


### Automated run 2026-11-14 (run.py, 271 s): pass

20/20 checks pass.


### Automated run 2026-11-14 (run.py, 245 s): pass

19/19 checks pass.


### Automated run 2026-11-14 (run.py, 236 s): pass

19/19 checks pass.


### Automated run 2026-11-14 (run.py, 294 s): pass

20/20 checks pass.


### Automated run 2026-11-14 (run.py, 253 s): pass

19/19 checks pass.


### Automated run 2026-11-14 (run.py, 11 s): **FAIL**

not run: no Android phone on adb: neither /home/vkorehovs/.leakcam_phone nor the relay app's /adb answered.


### Automated run 2026-11-14 (run.py, 11 s): **FAIL**

not run: no Android phone on adb: neither /home/vkorehovs/.leakcam_phone nor the relay app's /adb answered.


### Automated run 2026-11-14 (run.py, 562 s): **FAIL**

15/18 checks pass. Failed: server down: the setup firmware (presence lost) (not within 195 s: full); server back: the setup firmware stays (only a setup or its 6 h retry ends it); stored: back in the full firmware (not within 60 s: setup).


### Automated run 2026-11-14 (run.py, 755 s): **FAIL**

12/19 checks pass. Failed: the board checks in every 5 s (check-in every 60 s after 75 s); USB-C 1 out (hand); server down: the setup firmware (presence lost) (not found within 195 s); server back: the setup firmware stays (only a setup or its 6 h retry ends it); server back: the phone sets the network (18.7 s); server back: present at the server (45 s after the setup started); USB-C 1 back in (hand).


### Automated run 2026-11-14 (run.py, 651 s): **FAIL**

13/17 checks pass. Failed: the board checks in every 5 s (check-in every 60 s after 75 s); server down: the setup firmware (presence lost) (not within 195 s: full); server back: the setup firmware stays (only a setup or its 6 h retry ends it); server back: the phone sets the network (18.6 s).


### Automated run 2026-11-12 (run.py, 262 s): pass

20/20 checks pass.


### Automated run 2026-11-12 (run.py, 676 s): **FAIL**

19/20 checks pass. Failed: stored: back in the full firmware (not within 60 s: None).


### Automated run 2026-11-12 (run.py, 336 s): pass

19/19 checks pass.


### Automated run 2026-11-12 (run.py, 252 s): pass

20/20 checks pass.


### Automated run 2026-11-12 (run.py, 215 s): pass

19/19 checks pass.


### Automated run 2026-11-12 (run.py, 246 s): pass

20/20 checks pass.


### Automated run 2026-11-12 (run.py, 222 s): pass

19/19 checks pass.


### Automated run 2026-11-11 (run.py, 285 s): pass

20/20 checks pass.


### Automated run 2026-11-11 (run.py, 214 s): pass

19/19 checks pass.


### Automated run 2026-11-10 (run.py, 290 s): pass

20/20 checks pass.


### Automated run 2026-11-10 (run.py, 250 s): **FAIL**

18/19 checks pass. Failed: network gone: saved without checking (no result from the phone).


### Automated run 2026-11-10 (run.py, 222 s): pass

19/19 checks pass.


### Automated run 2026-11-10 (run.py, 280 s): pass

20/20 checks pass.


### Automated run 2026-11-10 (run.py, 225 s): pass

19/19 checks pass.


### Automated run 2026-11-10 (run.py, 285 s): pass

20/20 checks pass.


### Automated run 2026-11-10 (run.py, 223 s): pass

19/19 checks pass.


### Automated run 2026-11-10 (run.py, 291 s): pass

20/20 checks pass.


### Automated run 2026-11-10 (run.py, 204 s): pass

19/19 checks pass.


### Automated run 2026-11-10 (run.py, 231 s): pass

19/19 checks pass.


### Automated run 2026-11-10 (run.py, 267 s): pass

20/20 checks pass.


### Automated run 2026-11-10 (run.py, 202 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 262 s): pass

20/20 checks pass.


### Automated run 2026-11-09 (run.py, 212 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 289 s): pass

20/20 checks pass.


### Automated run 2026-11-09 (run.py, 216 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 280 s): pass

20/20 checks pass.


### Automated run 2026-11-09 (run.py, 220 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 266 s): pass

20/20 checks pass.


### Automated run 2026-11-09 (run.py, 220 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 275 s): pass

20/20 checks pass.


### Automated run 2026-11-09 (run.py, 229 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 230 s): pass

19/19 checks pass.


### Automated run 2026-11-09 (run.py, 434 s): **FAIL**

18/19 checks pass. Failed: stored: back in the full firmware (not within 60 s: setup).


### Automated run 2026-11-08 (run.py, 259 s): pass

19/19 checks pass.


### Automated run 2026-11-08 (run.py, 280 s): pass

19/19 checks pass.


### Automated run 2026-11-07 (run.py, 293 s): pass

19/19 checks pass.


### Automated run 2026-11-07 (run.py, 230 s): pass

19/19 checks pass.


### Automated run 2026-11-06 (run.py, 357 s): pass

19/19 checks pass.


### Automated run 2026-11-04 (run.py, 239 s): pass

20/20 checks pass.


### Earlier results (README Result before 2026-11-03)

- 2026-11-02 17:55 UTC, the product pair (full + setup, 0.6+g1d2b375-dirty-202611021742; the full firmware without BLE),
  USB-C 1 in, no phone: the server stopped -> the full firmware's next check-in failed -> **the setup firmware 36.3 s
  later** (slot 1); on USB power it stayed (only the 6 h retry pending, firmware/bl616_setup/switch_to_full.c); the
  server back and a `slot switch` by hand (standing in for the retry) -> the full firmware checked in again (0x03).
  Open: the phone finding the board in the setup firmware and setting the Wi-Fi out of it (the runner still drives the
  old `provision battery` rule: to rework), the battery case (setup sleeping, the 6 h retry).

2026-11-01, 13/13 checks (poll 10 s, `provision battery on`): present -> the phone does not find the board; the server
stopped -> presence lost in 5 s, the phone finds the board (its serial) in 0.3 s; the server back -> silent again in
9 s; a missing network saved without checking -> lost in 4 s; the app sets the real network at once (Done 8.7 s) ->
silent again 2 s later, present at the server 14 s after that setup started.

### Automated run 2026-11-03 (run.py, 189 s): pass

19/19 checks pass.


### Automated run 2026-11-01 (run.py, 134 s): pass

13/13 checks pass.

- phone USB port was the power source: swapped to sink


### Automated run 2026-11-01 (run.py, 163 s): **FAIL**

10/13 checks pass. Failed: network gone: the phone sets the real network at once (0.0 s); network back: advertising off again (not within 30 s: on (presence lost)); network back: present at the server (60 s after the setup started).

- phone USB port was the power source: swapped to sink


## Obstacles

- 2026-11-20 06:38 UTC: `--battery`, server back: the app's setup failed after 27.6 s, three GATT connects to the sleeping
  setup firmware timed out in a row (status 133, 5 s each; the adverts seen at -33 dBm) -> phone logcat -> the phone's 5 s
  direct connect misses the 2 s battery adverts (1-2 misses before: test106, test116) -> the app tries 5 connects to a
  board on battery (MainActivity CONNECT_TRIES_BATTERY, DESIGN.md 5.3.4). Rerun pending.
- 2026-11-20 06:39-06:41 UTC: the runner logged "BL616 port missing" every 30 s and reset the VM's xhci controller while
  the board was in its setup firmware on battery, which has no USB console by design: a harmless false alarm, no fix yet.
- 2026-11-20 06:32 UTC: the battery "not found" of 2026-11-19 21:16-22:07 = bugs/bug-009, RESOLVED: the bench phone's Bluetooth stack (an off/on cleared it; test106 --battery passed after); phone.session_start() now restarts it once per session. The entries below that call it OPEN or a wedge are superseded.
- 2026-11-19 21:16-21:52 UTC, OPEN: on battery the setup firmware is not seen by the phone at all (3 x 20 s scans find nothing; on USB the same image is found in 5 s) -> test106 --battery, test117 --battery failed ("not found within 60 s / 195 s") -> bisected on the bench (`switch_to_setup lost` with USB-C 1 out, phone scans): the setup firmware built from today's sources, with the old 512-byte crash form, and from the 2026-11-14 commit's bl616_common (28466a3, the last --battery pass) all fail the same -> not tonight's change; the cause lies in what else changed since 2026-11-14 (SDK, board, phone) and in the sleeping setup firmware's advertising path; to debug (skill bl616-ble-low-power). NOT a wedge (corrected 2026-11-19 22:20 UTC): the runner's 00:07 "wedged" was a false alarm (blecore read 0 for 2 s right after the replug; at 00:18 the core ticks: 05a6a30d -> 05a6ca21 -> 05a6efdb); the setup firmware's own detector logged no WEDGE, its evlog shows "adv on, 2000 ms" and "sleep ends, 42 advertising wakes": the board advertises by its own account, the phone receives nothing on battery. Collected: battery-not-seen-2026-11-20.txt (test106). OPEN.
- no Android phone on adb: neither /home/vkorehovs/.leakcam_phone nor the relay app's /adb answered (phone off Wi-Fi?) (2026-11-14, automated run)

- no Android phone on adb: neither /home/vkorehovs/.leakcam_phone nor the relay app's /adb answered (phone off Wi-Fi?) (2026-11-14, automated run)

- **2026-11-10 23:33 UTC, Wi-Fi adb gone for ~20 s (bench, --battery in the essential suite).** The "network gone" setup
  op got no result after 19 s, the wakefulness poll no answer, and ~60 scans after it failed at once; adb answered
  again by itself at the same port within a minute. The phone's log had rotated past it (cause unknown). Fix in the
  harness: phone.op() retries once after adb_up() when adb is down after a "no result". Rerun alone: pass.

- 2026-11-01 14:38, first run: "server down: advertising (presence lost)" not within 40 s; the board's check-in that
  failed came at 14:38:20, 1 s after the wait: it was still on the old 60 s interval. The check-in right after the save
  (presence_now) had come while the phone was still connected and was skipped until the next whole interval. Fixed in
  presence.c (a skipped check-in tries again in 2 s); the runner waits until the board took the run's interval
  (`presence`: poll). The battery rule itself switched ("on (presence lost)" right after that check-in). The runner was
  stopped by its PID: its finally did not run, the poll interval and `prov battery` were put back by hand.

- 2026-11-01 14:42, second run: the server-down case passed (lost in 4 s, found in 0.2 s, off again in 7 s); the
  setup right after the missing network failed at once (BleOp: NullPointerException): the reopened app offered the
  board **Wake** (online at the server, not yet found by the first scan) and BleOp tapped the first enabled setup
  button. Fixed in the app (Wake only after a status scan missed the board) and in BleOp (never taps Wake).
