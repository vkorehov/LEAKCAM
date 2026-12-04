@echo off
rem The LEAKCAM server on the Windows PC (wired Ethernet, user 2026-11-12: the Pi on 2.4 GHz Wi-Fi limited the video
rem uploads to ~10 Mbit/s in all). Started at boot by the scheduled task "LEAKCAM server" (install.ps1), as SYSTEM.
rem env: LEAKCAM_CHECKIN_S and LEAKCAM_PIN_KEY, one KEY=value a line (as the Pi's ~/leakcam-server/env; never in git).
set D=C:\hw\leakcam-server
cd /d %D%
for /f "usebackq eol=# tokens=1,* delims==" %%a in ("%D%\env") do set "%%a=%%b"
set LEAKCAM_MEDIA=%D%\media
set LEAKCAM_IMAGES=%D%\images
set LEAKCAM_MODELS=%D%\models
set LEAKCAM_TLS=%D%\tls
set LEAKCAM_FCM=%D%\fcm.json
set LEAKCAM_TOKENS=%D%\tokens.json
set LEAKCAM_PHONES=%D%\phones.json
set LEAKCAM_THRESHOLDS=%D%\thresholds.json
set LEAKCAM_METRICS=%D%\metrics.jsonl
set LEAKCAM_CRASHES=%D%\crashes.jsonl
rem the public name (server/README.md "Public name"): LEAKCAM_DOMAIN and LEAKCAM_DUCKDNS_TOKEN come from env (absent: the
rem LAN ports 8090 + 8443 as before); its certificate, the shared app and the allowed phones' codes (kept here only)
set LEAKCAM_ACME_DIR=%D%\acme
set LEAKCAM_APP=%D%\app
set LEAKCAM_ALLOWED=%D%\allowed_phones.txt
rem the leak judge (judge\judge.py, the water model; DESIGN.md 5.3.22) beside the server, on 127.0.0.1:8091: the server
rem asks it about every camera change. Its Python: judge\venv (numpy, opencv-python-headless, onnxruntime)
set LEAKCAM_JUDGE=http://127.0.0.1:8091
start "" /b "%D%\judge\venv\Scripts\python.exe" "%D%\judge\judge.py" >> "%D%\judge.log" 2>&1
rem the change service (change\change.py, DINOv2-small in ONNX; DESIGN.md 5.3.30) on 127.0.0.1:8092: every leak check's
rem pictures against the slot's "before". Its Python: change\venv (numpy, opencv-python-headless, onnxruntime)
set LEAKCAM_CHANGE=http://127.0.0.1:8092
start "" /b "%D%\change\venv\Scripts\python.exe" "%D%\change\change.py" >> "%D%\change.log" 2>&1
"%D%\leakcam-server.exe" >> "%D%\server.log" 2>&1
