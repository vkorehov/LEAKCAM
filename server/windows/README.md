# The LEAKCAM server on the Windows PC

The bench's server runs on the Windows PC (192.168.1.131, wired; `home` in the bench machine's `~/.ssh/config`) since
2026-11-12, in `C:\hw\leakcam-server`, as the scheduled task "LEAKCAM server" (SYSTEM, at boot).

| File | What |
|---|---|
| `install.ps1` | once, as an administrator: the scheduled tasks (the server, the hourly NTP sync) |
| `install_ssh.ps1 -Key "<public key>"` | once, as an administrator: the OpenSSH server, keys only, from the local subnet (2026-11-14) |
| `start.bat` | what the task runs: the environment, the leak judge (`judge\judge.py` on 127.0.0.1:8091, `LEAKCAM_JUDGE`), the server |
| `restart.ps1 [-New <exe>] [-Down]` | stop the task, the server and the judge; swap in a new exe; start again and wait for port 8090. `-Down`: only stop (the tests' "server down") |
| `ntp_sync.ps1` | the PC's clock (the boards take their time from the server) |

## A new build onto the PC

```
cd server && GOOS=windows GOARCH=amd64 go build -o /tmp/leakcam-server.exe .
scp /tmp/leakcam-server.exe home:C:/hw/leakcam-server/new-leakcam-server.exe
ssh home "powershell -NoProfile -ExecutionPolicy Bypass -File C:\hw\leakcam-server\restart.ps1 -New C:\hw\leakcam-server\new-leakcam-server.exe"
```

The last line of its output is `OK: answers 200 after 1 s, pid ..., exe <first 16 hex of its SHA-256>` (compare with
`sha256sum` of the build). `start.bat`, `restart.ps1` and `judge\*` are copied with scp when they change: `start.bat`
only with the server stopped (`restart.ps1 -Down` first), see Obstacles.

## The leak judge

`C:\hw\leakcam-server\judge`: `judge.py`, `leak.onnx` (server/judge in the repository) and `venv` (Python 3.14 with
numpy, opencv-python-headless, onnxruntime: `py -3.14 -m venv venv`, then `venv\Scripts\python -m pip install ...`).
Check: `venv\Scripts\python judge.py --check sample-dry.jpg sample-wet.jpg` answers severity 0.5451. Its log:
`judge.log`; the server's: `server.log`; restarts: `restart.log`.

## The tests

`tools/test-runner/phone.py` `server_stop()` / `server_start()` run `restart.ps1 -Down` / `restart.ps1` over
`ssh home` (test108, test117, test128, test142, test040). The server keeps per-device intervals in memory: a test
sets them again after a start.

## Obstacles

- 2026-12-16: `start.bat` overwritten while the task's cmd still ran it: cmd reads a batch file as it goes, picked up
  the new file mid-way and started a second server and judge, so `restart.ps1` saw "the server still runs" and kept
  the old exe. Fix: a second `restart.ps1` run stopped the orphans and swapped the exe; copy `start.bat` only after
  `restart.ps1 -Down`. The PC's copy also had a dead `LEAKCAM_ZONES` line (in no server code): gone with the repo's.
- 2026-11-13: the server runs as SYSTEM, an ordinary `taskkill` is refused silently: everything through
  `restart.ps1` with administrator rights.
- 2026-11-13: `restart.ps1` died at `Stop-Process` (the process already ended by stopping the task) and left the
  server down: errors are logged (`trap`) and that stop no longer fails.
- 2026-11-14: until the SSH server, files went through a web server on the Pi and commands through the SolidWorks MCP
  server (one call at a time, shared with other work); five tests still stopped the server on the Pi, which the board
  had not used since 2026-11-12, and two of them passed their "server down" steps without the server being down.
- 2026-11-14: with several keys in the bench machine's SSH agent the PC answered "Too many authentication failures":
  `IdentityFile` + `IdentitiesOnly yes` for `Host home`, and the entry before any `Host *` (a `User` there won).
