# test132: history

Earlier runs, superseded findings and obstacles, newest first. Current state: README.md.

## Superseded (2026-11-17, DESIGN.md 5.3.30): board-side design superseded

The board-side `DONE,<cam0>,<cam1>` with verdicts (cam0's simulated object -> `changed,same`) is gone (DESIGN.md
5.3.30, 2026-11-17): the K230 uploads and waits for the server's answer, `DONE` carries the upload results and the
answer's `next` / `checkin`. The runs below are of the board-side job. Replaced in README.md:

- Status: "**not run yet** (2026-11-07): needs the hands (USB-C 1 out and in, the probe wet and dry). The HBN sleep
  between the events is not built: the full firmware stays awake on battery, so the sleep current and the day's
  energy come with that step." (the HBN sleep is built since 2026-11-10, test141).
- Intro: "The K230's job answers `DONE,<cam0>,<cam1>`, the BL616 keeps it for the check-in, checks in at once on a
  change or a wet probe and cuts the K230's power. Cameras simulated (test137)."
- Step 0: "On USB: fresh histories, the scene cam0 = object (each battery check reports `changed,same`)."
- Step 2: "The RTC's check on battery: leak check interval 60 s (PUT): a K230 session `rtc`, `DONE changed,same`, the
  K230 off right after DONE (`k230: off (leak check done)`, its rails-on time), the server has `job=changed,same` at
  once, the check-in's `ks` >= 1, `klast` 1."
- Step 3: "Hand: the probe wet: `leak: probe wet`, a K230 session `leak`, DONE, the K230 off; the server's `probe`
  below 1100 mV at once."
- Pass: "On battery the K230 runs only for each check and goes off right after its DONE; a change and a wet probe
  reach the server at once."
- Metric "Battery leak check: rails on": 1305 ms rails on per check (power-on -> off after DONE), DONE 997 ms after
  the ask (run.py, board-side job, no upload).

## Runs

### Automated run 2026-11-12 (run.py, 974 s): **FAIL**

stopped: the probe never wet


### Automated run 2026-11-08 (run.py, 160 s): pass

11/11 checks pass.


### Automated run 2026-11-07 (run.py, 265 s): **FAIL**

9/11 checks pass. Failed: battery, the RTC's check: a K230 session rtc (none); wet probe: `leak: probe wet` and a K230 session leak ().


### Automated run 2026-11-07 (run.py, 542 s): **FAIL**

8/11 checks pass. Failed: unplugged: the server sees chg 0 at once, the battery read (0 s, bat None mV); wet probe: `leak: probe wet` and a K230 session leak (); wet probe: DONE, the K230 off after it (None, rails on None ms).


## Obstacles

- **2026-11-12 02:45, CHECK FAIL "ks 0, klast 1" (test side).** ks counts K230 sessions since the last good check-in
  and is 0 again in the next one; the check read a later check-in than the one that carried the job. Now: klast 1 and
  (ks >= 1 or kago <= 60 s), from the check-in that showed the job. The same run then waited 15 min for the hand step
  (wet the probe) at night: rerun with someone at the bench.
