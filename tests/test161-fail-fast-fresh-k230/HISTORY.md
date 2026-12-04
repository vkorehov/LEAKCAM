# test161 history

Runs and obstacles, newest first.

## Runs

### Automated run 2026-11-20 (run.py, 118 s): **FAIL**

5/6 checks pass. Failed: grabfail: the program's FATAL in the BL616's crash record (none).


### Automated run 2026-11-20 (run.py, 154 s): **FAIL**

3/6 checks pass. Failed: grabfail: the program's FATAL in the BL616's crash record (none); nomem: the check asked again on a fresh K230, its DONE with both pictures sent (None 63.8 s after the ask); nomem: one check counted (the retry is the same check) (checks 1 -> None).


### Automated run 2026-11-20 (run.py, 156 s): **FAIL**

2/6 checks pass. Failed: grabfail: the program's FATAL in the BL616's crash record (none); grabfail: the check asked again on a fresh K230, its DONE with both pictures sent (noserver,noserver,n=-1,c=-1 63.5 s after the ask); nomem: the check asked again on a fresh K230, its DONE with both pictures sent (None 63.8 s after the ask); nomem: one check counted (the retry is the same check) (checks 1 -> None).


### Automated run 2026-11-19 (run.py, 216 s): **FAIL**

1/6 checks pass. Failed: grabfail: the program's FATAL in the BL616's crash record (none); grabfail: the check asked again on a fresh K230, its DONE with both pictures sent (None 123.9 s after the ask); grabfail: one check counted (the retry is the same check) (checks 0 -> None); nomem: the check asked again on a fresh K230, its DONE with both pictures sent (None 65.2 s after the ask); nomem: one check counted (the retry is the same check) (checks 1 -> None).


- 2026-11-19: written (run.py) with the change it tests: job.c's failed grab and alloc.c's failed allocation end the
  program with a FATAL line, leak_check.c asks the check again once on a fresh K230. Not run yet.

## Obstacles

- 2026-11-20 07:11 UTC: grabfail FAIL again on the fixed BL616 (its retry now sent,sent): no FATAL, a plain check ->
  the token was never written: the runner resets the BL616 before every test, the K230 boots again and the commands
  sent before its msh answers are lost -> run.py token(): reset, append, read back, retried up to 30 s.
- 2026-11-20 07:12 UTC: nomem "no DONE" although its retry reached the server (09:12:04 local, sent,sent, checks 2) ->
  run.py waited for the last result to differ from the one before; both cases ended "sent,sent,n=-1,c=60" -> it
  waits for the check count to rise with none running.
- 2026-11-20 06:52-06:54 UTC: both cases FAIL, every retry's DONE noserver (no upload reached the server; the grabfail
  FATAL looked missing too: the runner's first K230 command was eaten, `leakrm: command not found`, by a leftover
  "leak" in msh's line) -> reproduced by hand with both consoles timestamped -> the retry session's bridge started
  without a join ("No Connect", the K230 heard "link 0 -> 2" at once) and its DHCP went nowhere until the next
  check-in rejoined 20-35 s later: the session end's station leave was filtered as "our own disconnect", the state
  stayed UP and `rejoin` unset -> fix firmware/bl616_full/wifi_link.c wifi_link_stop(): `rejoin` + state DOWN (rule in
  skill leakcam-product-build). Rerun pending.
- 2026-11-19 20:38 UTC, first start: "the check answer not mocked: HTTP Error 400" -> the PC still ran the old server
  (the mock's checkin 0 is new, server/check.go) -> the run stopped by PID, the server built and deployed
  (exe 1a7f5c99d28cd834), run again.
- 2026-11-19 20:39 UTC, second start: "batch not started: CRASH RECORD before the batch" (k230 fatal) -> the stopped
  first run's `grabfail` had fired: the path works, its record left behind (the runner cleared it). The record kept
  only 40 characters of the K230's words: "out of memory: <call>(<size>) from <caller>" would lose the size and caller
  -> crash_rec.c msg 72 characters (the 8 return addresses never uploaded dropped for room: HBN RAM 1016 of 1024 B),
  magic CRA3, both BL616 firmwares rebuilt; the K230's FATAL texts kept under 72.
