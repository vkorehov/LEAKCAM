#!/bin/bash
# One test166 run in the room's current light, unattended (user 2026-12-22: "take more pictures every hour",
# "add schedule so can work unattended"). Started every hour by the systemd user timer leakcam-daylight.timer
# (leakcam-daylight.timer + .service beside this file, linked into ~/.config/systemd/user). Its log goes to daylight/<UTC>.log, its pictures to daylight/<UTC>-pictures,
# and daylight/summary.md is rebuilt from all logs after every run.
# Through the public name with this VM's client key (~/.leakcam_server, ~/.leakcam_client), so it works at home and
# away. A lock keeps two scheduled runs from sharing the board (a hand run of run.py does not take it).
set -u
D=/home/vkorehovs/k230d-hw/LEAKCAM/tests/test166-photonet-shot-control
PY=/home/vkorehovs/watermeter/.venv/bin/python
mkdir -p $D/daylight
exec 9>/tmp/leakcam-test166.lock
flock -n 9 || { echo "$(date -u +%FT%TZ) another test166 run holds the board: skipped" >> $D/daylight/skipped.txt; exit 0; }
T=$(date -u +%Y%m%dT%H%MZ)
cd /home/vkorehovs/k230d-hw/LEAKCAM
export LEAKCAM_SERVER=$(cat /home/vkorehovs/.leakcam_server) LEAKCAM_LINK=wifi
# the server and the board first: with the PC off (2026-12-22 08:13-, the 11:00 run failed on it) or the board not
# online a run only adds a FAIL to HISTORY.md: skipped and noted instead
up=$(cd tools/power-bringup && timeout 20 $PY -c "import json, board
st, text, _ = board._http('GET', '/v1/devices/' + board.BENCH_BOARD)
print('yes' if st == 200 and json.loads(text).get('online') else f'no (server {st or \"down\"})')" 2>&1 | tail -1)
if [ "$up" != yes ]; then echo "$(date -u +%FT%TZ) the board is not online through the server: $up: skipped" >> $D/daylight/skipped.txt; exit 0; fi
# run.py replaces last-run only at its end: emptied first, so a run that stops early keeps no older pictures
rm -rf $D/last-run
timeout 3000 $PY $D/run.py --modes 0,2,3,10 > $D/daylight/$T.log 2>&1
echo "exit $?" >> $D/daylight/$T.log
cp -r $D/last-run $D/daylight/$T-pictures 2>/dev/null
$PY $D/daylight_summary.py > $D/daylight/summary.md 2>> $D/daylight/$T.log
