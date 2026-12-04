# test135-app-screens: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Superseded (2026-11-17, DESIGN.md 5.3.30): board-side design superseded

DESIGN.md 5.3.30 (2026-11-17): the board no longer reports camera verdicts. The passes below drove the camera case
with a fake board's check-in `job=changed` (`jago=0`) and the server asking for its pictures for the judge
(DESIGN.md 5.3.22); under 5.3.30 the fake board posts check uploads and the server judges every one. The step as it
stood: "6. Leak alert: a wet probe -> the alert with "probe", no signal; the first picture's upload -> embedded; the
camera inference -> "Possible leak" and "inference"." (run.py's camera case: `checkin(FAKE, probe="3000",
job="changed", jago="0")`, the judge's samples server/judge/sample-*.jpg.)

## Runs

### Automated run 2026-11-20 (run.py, 145 s): pass

36/36 checks pass.


### Automated run 2026-11-14 (run.py, 141 s): pass

36/36 checks pass.


### Automated run 2026-11-14 (run.py, 144 s): pass

36/36 checks pass.


### Automated run 2026-11-14 (run.py, 138 s): pass

36/36 checks pass.


### Automated run 2026-11-14 (run.py, 160 s): pass

35/35 checks pass.


### Automated run 2026-11-14 (run.py, 144 s): pass

35/35 checks pass.


### Automated run 2026-11-14 (run.py, 142 s): pass

35/35 checks pass.


### Automated run 2026-11-14 (run.py, 159 s): **FAIL**

34/35 checks pass. Failed: 6: the camera inference -> Possible leak, inference.


### Automated run 2026-11-12 (run.py, 165 s): pass

35/35 checks pass.


### Automated run 2026-11-12 (run.py, 143 s): pass

35/35 checks pass.


### Automated run 2026-11-12 (run.py, 148 s): pass

35/35 checks pass.


### Automated run 2026-11-11 (run.py, 362 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 153 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 153 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 135 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 138 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 151 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 145 s): pass

35/35 checks pass.


### Automated run 2026-11-10 (run.py, 145 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 149 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 143 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 147 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 150 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 134 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 138 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 145 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 160 s): pass

35/35 checks pass.


### Automated run 2026-11-09 (run.py, 149 s): pass

35/35 checks pass.


### Automated run 2026-11-08 (run.py, 143 s): pass

35/35 checks pass.


### Automated run 2026-11-08 (run.py, 158 s): pass

35/35 checks pass.


### Automated run 2026-11-08 (run.py, 149 s): pass

35/35 checks pass.


### Automated run 2026-11-08 (run.py, 168 s): pass

35/35 checks pass.


### Automated run 2026-11-08 (run.py, 20 s): **FAIL**

not run: no Android phone on adb: Wireless debugging on, its <ip>:<port> in /home/vkorehovs/.leakcam_phone.


### Automated run 2026-11-07 (run.py, 141 s): pass

35/35 checks pass.


### Automated run 2026-11-07 (run.py, 190 s): **FAIL**

29/35 checks pass. Failed: 2: the status text says the next check-in; 4: the note names the next check-in; 5: the pending list in order: Wi-Fi, photo, video; 7: Not a leak clears it at the server (25.8 s); 7: the note says it watches again from its next check-in; 6: the camera inference -> Possible leak, inference.


## Obstacles

- 2026-11-19: a run killed before its `finally` left the bench board registered to its random throwaway phone (52fb643a148873dd) -> test111 failed twice (the board never "no user") -> PHONE is a fixed test ID (7e57135000000135) and every run removes its own leftover registration of the bench board first.
- 2026-11-19 20:17 UTC: the fake board's first check-in -> `SSLV3_ALERT_CERTIFICATE_EXPIRED` from the server -> the certificate (tools/pki/leakcam_pki.py) was issued and used in the same second, and the bench PC's clock (CMOS only, no time sync) ~1 s behind: not yet valid there (Go sends the same alert) -> device certificates now start an hour before they are issued (leakcam_pki.py backdate()).
- 2026-11-19 18:39 EET, step 2 "the menu holds LEAKCAMs and Setup" failed without saying what the menu held -> the check now prints the items (run.py); rerun to see whether it is the tap missing during a redraw or the app.
- 2026-11-19 18:40-21:14 EET (16:40-19:14 UTC), essential suite: the bench stopped for long stretches (the log jumps 18:40->18:55 and 18:56->21:14; the Linux VM paused, likely the Mac asleep); the phone then left Wi-Fi (no adb, the relay app silent on the LAN) and the BL616's USB port was gone (only the K230's 1209:abd1 left). test135's step 4 ("the same network without its password refused") failed in it: not an app finding. -> suite stopped, the user asked to wake the phone and check USB-C 1; to rerun.
- no Android phone on adb: Wireless debugging on, its <ip>:<port> in /home/vkorehovs/.leakcam_phone (the port changes when it is switched off and on) (2026-11-08, automated run)

## 2026-11-07 22:26 UTC+2: pass 35/35

First run 22:22: 29/35. The screen dump writes a text holding double quotes in single quotes (`text='… Wi-Fi
"TESTNET" …'`): the parser read only double-quoted values, so the status text and the pending list read empty, and
the Not a leak tap (after a failed step) cascaded. Fixed in run.py (both quote styles, entities decoded); the app was
right. Obstacle: the phone was in the person's hands (WhatsApp) between runs: the test takes the screen for ~2.5 min.
