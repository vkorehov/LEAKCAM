# test140 history


**Open, 2026-11-14 (essential suite, then twice alone): "the BL616's free heap kept" fails, (170248) -> (155512).**
Not a leak by the numbers: 155.4-155.5 KB is the level with a K230 session open (the same 155468-155512 B in test137
and test150), 170.2 KB the level with none, ~145 KB during a check-in. The first reading is taken with no session,
the last with the K230 up on USB after the humidity leak, and it stays there (waited 100 s). The check compares two
states. To do: read both at the same state (the K230's session state from the `k230` line next to each reading),
then judge a leak. The sampling waits up to 30 s for the first level now, which did not help.

## Runs

### Automated run 2026-11-20 (run.py, 228 s): **FAIL**

12/16 checks pass. Failed: 90 %RH: the alarm and a K230 leak check `humid` (seen); USB back: the K230 up, its start check done (not in 90 s); USB, 90 %RH: CHECK humid to the running K230 (seen); the BL616's free heap kept ((169960, 140300) -> (154892, 125256)).


### Automated run 2026-11-14 (run.py, 254 s): **FAIL**

15/16 checks pass. Failed: the BL616's free heap kept ((170248, 138480) -> (155512, 125904)).


### Automated run 2026-11-14 (run.py, 193 s): **FAIL**

15/16 checks pass. Failed: the BL616's free heap kept ((170244, 138488) -> (155468, 125840)).


### Automated run 2026-11-14 (run.py, 170 s): **FAIL**

15/16 checks pass. Failed: the BL616's free heap kept ((170252, 138484) -> (144680, 125888)).


### Automated run 2026-11-14 (run.py, 41 s): **FAIL**

not run: the relay box did not unplug USB-C 1


### Automated run 2026-11-12 (run.py, 112 s): pass

16/16 checks pass.


### Automated run 2026-11-12 (run.py, 123 s): **FAIL**

14/16 checks pass. Failed: 84 %RH: no alarm (climate now
bouffalolab />
bouffalolab />climate: now: 39.9 C 84.0 %RH, cool 3 s); 90 %RH: the server's leak `humidity high` at once (leak {'since': '2026-11-12T10:40:01.66322123+02:00', 'why': 'camera change'}).


### Automated run 2026-11-12 (run.py, 115 s): **FAIL**

15/16 checks pass. Failed: the BL616's free heap kept ((170308, 140680) -> (156016, 126416)).


### Automated run 2026-11-12 (run.py, 156 s): **FAIL**

14/16 checks pass. Failed: 84 %RH: no alarm (climate now
bouffalolab />
bouffalolab />climate: now: 42.2 C 84.0 %RH, cool 3 s); 90 %RH: the server's leak `humidity high` at once (leak {'since': '2026-11-12T05:14:30.186375634+02:00', 'why': 'camera change'}).


### Automated run 2026-11-12 (run.py, 202 s): **FAIL**

13/16 checks pass. Failed: 84 %RH: no alarm (climate now
bouffalolab />
bouffalolab />climate: now: 41.5 C 84.0 %RH, cool 3 s); 90 %RH: the server's leak `humidity high` at once (leak {'since': '2026-11-12T05:08:47.606784971+02:00', 'why': 'camera change'}); USB back: the K230 up, its start check done (not in 90 s).


### Automated run 2026-11-12 (run.py, 108 s): pass

16/16 checks pass.


### Automated run 2026-11-12 (run.py, 118 s): pass

16/16 checks pass.


### Automated run 2026-11-11 (run.py, 687 s): pass

16/16 checks pass.


### Automated run 2026-11-11 (run.py, 92 s): **FAIL**

15/16 checks pass. Failed: the BL616's free heap kept ((171028, 141444) -> (141636, 140896)).


### Automated run 2026-11-10 (run.py, 90 s): pass

16/16 checks pass.


### Automated run 2026-11-10 (run.py, 93 s): pass

16/16 checks pass.


### Automated run 2026-11-10 (run.py, 85 s): **FAIL**

14/16 checks pass. Failed: battery: the check-in carries troom/rhroom (that reading), roomago, quiet >= window (troom 288, rhroom 362, roomago 1, quiet 15 (reading (289, 362))); right after the K230 session: cool < window, no room reading (climate now
bouffalolab />
bouffalolab />climate: now: 28.6 C 36.2 %RH, cool 0 s).


### Automated run 2026-11-10 (run.py, 82 s): pass

16/16 checks pass.


### Automated run 2026-11-10 (run.py, 89 s): pass

16/16 checks pass.


### Automated run 2026-11-10 (run.py, 128 s): **FAIL**

15/16 checks pass. Failed: USB, 90 %RH: CHECK humid to the running K230 (climate now
bouffalolab />
bouffalolab />climate: now: 30.6 C 90.0 %RH, warm 0 s
climate: humidity 90.0 %RH >= 85: alarm).


### Automated run 2026-11-10 (run.py, 106 s): **FAIL**

12/13 checks pass. Failed: USB, 90 %RH: CHECK humid to the running K230 (climate now
bouffalolab />
bouffalolab />climate: now: 27.8 C 90.0 %RH, cool 0 s
climate: humidity 90.0 %RH >= 85: alarm).


None yet.

## Obstacles

- 2026-11-20 07:16 UTC: "90 %RH: the alarm and a K230 leak check `humid`" FAIL although the alarm, the check-in and the
  server's leak came -> run.py matched `leak: check humid: K230 session`; since CHECK carries its fields (DESIGN.md
  5.3.30) the line is `leak: check humid,<device>,<host>,<port>,<slot>: K230 session` -> a regex for both lines.
- 2026-11-20 07:18 UTC: "USB back: the K230 up, its start check done" not in 90 s -> since DESIGN.md 5.3.30 the K230
  checks only when asked, no check at its start: no "job: done" ever comes -> waits for `leakcam: WAKE usb` (60 s).
- 2026-11-20 07:19 UTC: "the BL616's free heap kept" 169960 -> 154892, then 169948 a second after the test -> the end
  sample ran with the K230 session open (on USB the K230 stays on; a session holds ~15 KB), the start's without -> the
  session ended (`k230 off`) before the end sample: the same state at both ends.
- **2026-11-11 06:06 UTC, "free heap kept" failed 171028 -> 141636 B (test side).** The BL616's free heap swings ~30 KB
  between two levels with the K230's and the Wi-Fi's state (test109 the same); the low-water mark moved only 548 B. A
  single sample at each end is not comparable: both ends now take the best of samples across a check-in.
- **2026-11-11 05:57 UTC, crash: `adb shell am broadcast` timed out (bench).** The phone had rejoined VK_5GHZ at its
  other address with a new Wireless debugging port; VK_5GHZ removed from the phone (user), and short adb calls now
  reconnect through the relay app and retry once (phone.adb()).

- **2026-11-10 01:33 UTC: the first flash with climate.c stopped the board before USB.** metrics_boot() runs before
  board_init() (main.c: the boot count and the reset cause first); the new AHT20 mutex was made there with
  xSemaphoreCreateMutex(), i.e. from the heap, which board_init() sets up: NULL -> vAssertCalled() -> abort(), before
  the USB console and before the watchdog: no console, no `isp`, no reset (the battery keeps the BL616 powered through
  the relay box's unplug). Fix: xSemaphoreCreateMutexStatic() (configSUPPORT_STATIC_ALLOCATION 1 in both firmwares).
  Recovery needs BOOT + EN by hand. Rule (skill leakcam-product-build): nothing allocates before board_init().

## 2026-11-10 09:19 UTC+2: one check too strict (fixed in the test)

"the check-in carries troom/rhroom (that reading)": troom 288 vs the console's reading 289. The check-in reads the room
itself first thing (the board cool past the window), a second after `climate now`: a newer reading, one sensor step
apart. The check now allows 0.3 C / 1 %RH between the two.
The same check-in reading also added one to the room count read before step 3 ("right after the K230 session: ... no
room reading" failed on the count, the reading itself said cool 0 s): the count is now taken right before the session.
