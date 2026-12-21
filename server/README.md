# LEAKCAM server (presence)

Use case 2 (tests/test111): each LEAKCAM checks in with its device ID (the BL616's factory MAC, 12 hex digits); the
setup app asks which of its LEAKCAMs are online. Presence, intervals, leaks, Wi-Fi changes and asked captures are in
memory (after a restart the devices check in again); the users (LEAKCAM_PHONES), crash records (LEAKCAM_CRASHES),
thresholds (LEAKCAM_THRESHOLDS), FCM tokens (LEAKCAM_TOKENS) and every check-in's metrics (LEAKCAM_METRICS) are on disk.

Two ports on the LAN (no LEAKCAM_DOMAIN): the boards' requests (check-in, crash record, OTA image) only over mTLS on
8443 (mtls.go, tools/pki/leakcam_pki.py; a device certificate speaks only for its own ID); everything else (the app,
the K230's leak check and uploads) plain HTTP on 8090.

Public name (LEAKCAM_DOMAIN=<name>.duckdns.org with LEAKCAM_DUCKDNS_TOKEN, user 2026-12-04 as the feeder's; public.go):
the server keeps the name on the home line's IP (DuckDNS, every 5 min) and holds a Let's Encrypt certificate for it
(DNS-01 through DuckDNS's TXT record, renewed with 30 days left; LEAKCAM_ACME_DIR, LEAKCAM_ACME_URL for the staging
CA). Then ONE TLS port, 8443, told apart by the name in the TLS hello: the public name -> the app's routes, only for
phones on LEAKCAM_ALLOWED (each phone's own key as its client certificate, code 16 hex digits, auth.go; 401 no key,
403 not listed, its code logged; the bench's test client is listed the same way, its own key in ~/.leakcam_client
on the bench VM, so the tests run from anywhere with LEAKCAM_SERVER=https://<name>:8443: tools/power-bringup/board.py)
- open without a key: `GET /`, `/app`, `/app/leakcam.apk`, `/v1/app` (app.go,
LEAKCAM_APP); any other name ("leakcam-server") -> mTLS with LEAKCAM's CA: the BL616's routes and the K230's
(`POST .../check`, `POST /v1/media/<id>`, `POST /v1/focus/<id>/stream`, `GET /v1/focus/<id>/cmd`, `GET .../model`,
`GET /v1/images/k230_rtt`), each only for its own device certificate. Plain HTTP 8090 stays on the LAN beside it (user 2026-12-16: the K230 has
no TLS yet, its uploads go there; the bench's debug app and the tests): the router forwards only 8443. Every allowed phone sees every
board and gets every alert (one server and name per home).

Every answer carries the server's time as the header `X-Time: <unix s>`: the boards set their wall clock from whatever
exchange came last, no NTP (DESIGN.md 5.3.12).

| Request | Answer |
|---|---|
| `GET /` | `"ok"` |
| `POST /v1/poll?id=<id>` (mTLS, 8443), form `ssid=<ssid>&full=<version>` (or `setup=`) `&bat=..&chg=..` + the metrics (the board, every check-in; DESIGN.md 5.3.10) | `{"checkin":<s>,"leakcheck":<s>,"probe_mv":<mV>,"humid":<%RH>,"stream":0,"mode":0/1}`, plus `"rearm":1` after a Not a leak on a camera change, `"wifi":{"ssid","psk"}` (a Wi-Fi change, once) or `"capture":{...}` (one photo / video / leak record / focus / ignore per check-in), and for a full firmware an upgrade `"full","full_sha","full_size","xz_sha","xz_size"` when LEAKCAM_IMAGES holds another bl616_full.bin + .xz; `mode` 1: the wake mode (BLE sleep, during a leak or after a failed Wi-Fi change, DESIGN.md 5.3.13); 410 when the board's last phone left. The metrics kept for `GET /v1/devices/<id>` (`metrics`) and appended to LEAKCAM_METRICS |
| `POST /v1/poll?id=<id>&wait=<s>` (stream.go; the board on USB power, on a kept connection) | the same check-in, held: with nothing new for the board the answer waits until there is something (a capture asked for, a Wi-Fi change, new intervals or thresholds, the wake mode, a new firmware, no user left) or `wait` seconds passed (at most 50). The held answer carries only the settings; what waits is delivered by the board's next check-in, which it sends at once. Every answer's `"hold":<s>` is the longest wait a board may ask for (0: none). The first check-in after a server start is never held |
| `POST /v1/devices/<id>/crash` (mTLS) | `{"kept":true}` once stored; `GET /v1/devices/<id>/crashes` lists them |
| `POST /v1/devices/<id>/klog?o=<offset>` (mTLS; klog.go) | the K230's console text, sent by the BL616 in pieces of 2048 B at most after a check-in's answer (DESIGN.md "The K230's console over the check-in link"); `o` is the piece's place in the BL616's count since its start. Appended to `klog-<id>.log` beside the crash file: a piece sent twice is kept once, a gap and a BL616 restart get a marker line, the file starts again above 4 MB. `GET /v1/devices/<id>/klog?tail=<bytes>` (plain, 8090; default 16 KB) reads its end |
| `POST /v1/devices/<id>/console` (plain; console.go) | a console line for the board without a cable (DESIGN.md "The console over the check-in link"): `{"cmd": for the BL616's shell \| "k230": for the K230's console, "ms": 100-300000, default 5000}`; printable ASCII without quote, backslash or braces, 110 characters at most. Answer: `{"n", "ms", "blog", "klog"}` (the order's number, where both logs end now). The order ends a held check-in and goes out in one answer only; 8 waiting at most (429). `POST /v1/devices/<id>/blog?o=` (mTLS): the BL616's own console text kept for an order, as klog. `GET .../klog?from=<n>` and `.../blog?from=<n>` (plain): the text itself from the server's own count `n` of that log's bytes, `X-End` = the count now |
| `GET /v1/images/bl616_full` (mTLS, any device certificate) | the upgrade's .xz, sent in TLS records of 2048 B at most (`SmallWrites`: the boards' receive buffer is 4096 B). To publish: `xz -k --check=crc32 --lzma2=dict=32KiB bl616_full.bin` (the board's unpacker has a 32 KiB dictionary), then `bl616_full.xz` and `bl616_full.bin` into the image folder under temporary names, renamed when whole; `GET /v1/images/k230_rtt` (plain) the K230 image, ETag = its header SHA-256; `GET /v1/images/k230_video` the video image for its own slot (`images/leakcam_video/opensbi_rtt_system.bin` as `k230_video.bin`, written by the normal image after a leak check) and `GET /v1/images/k230_spl` the SPL (`images/uboot/fn_u-boot-spl.bin` as `k230_spl.bin`; only while a board must get one without a cable, never left there) the same way. To publish: the SDK build's `images/opensbi/opensbi_rtt_system.bin` into the image folder under a temporary name, renamed to `k230_rtt.bin` when whole; the K230 asks at the end of every leak check and the new slot boots at its next power-up; `GET /v1/devices/<id>/model` the device's kmodel (or default.kmodel) |
| `PUT /v1/devices/<id>/intervals` `{"checkin":<s>,"leakcheck":<s>}` (0 = the default: LEAKCAM_CHECKIN_S 3600, LEAKCAM_LEAKCHECK_S 86400) | the device's intervals now; its next check-in's answer carries them (DESIGN.md 5.3.12); kept in memory |
| `POST /v1/devices/<id>/check` (the K230's leak check: camera 0's JPEG then camera 1's; `X-Cam0-Length`, `X-Slot: <HHMM>` for a slot check, `X-Taken: <unix ms>`, `X-Cam<N>-Shot: profile=.. time=.. gain=.. led=.. white=.. ir=.. frames=.. mean=.. room=.. roomexp=.. light=.. wbr=.. wbb=.. seen=R/G/B` per camera, DESIGN.md 5.3.21) | `{"next":<s>\|-1,"checkin":<s>,"cams":[<verdict>,<verdict>]}` after judging both (check.go, DESIGN.md 5.3.30): `failed`, `ignored`, `dark`, `new`, `unjudged`, `unreliable`, `same`, `changed`; the change service `LEAKCAM_CHANGE` (change/change.py), a candidate's follow-ups, the water judge; pictures kept in media/check/, each with its shot line beside it (`.shot`); a shot line's `dirt=<percent>` kept as the camera's lens state, a `lens` push to every phone after 2 checks in a row at 10 % or more (provisional), again only after a clean one (lens.go; `go test -run 'TestCheck|Lens'`) |
| `PUT /v1/devices/<id>/check-answer` `{"next":<s>,"checkin":<s>,"delay_ms":<ms>}`, `DELETE` the same path | a test's fixed answer to that device's checks: no judging, answered so (after delay_ms) until DELETE; kept in memory (board tests without the real net, user 2026-11-18; tests/test153) |
| `PUT /v1/devices/<id>/thresholds` `{"probe_mv":<mV>,"humid":<%RH>}` (probe 500-1600 mV in steps of 50, humidity 50-99 %RH; 0 = the default: 1100 mV, 85 %RH) | the device's leak thresholds now, kept in LEAKCAM_THRESHOLDS (thresholds.json); every check-in answer carries them, the board stores a changed one in flash and reports the ones it uses as `thmv` / `thrh`; the server judges a leak with them (DESIGN.md 5.3.16) |
| `GET /v1/devices/<id>` (the app) | `{"id","online","last_seen_s","next_checkin","ssid","phones","battery_mv","charging","metrics","intervals","thresholds","leak","wifi_change","pending","media","lens"}`; `lens`: per camera `{"pct","at","told"}`, the dirty percentage its last check's shot line gave (`dirt=`), -1 none yet (lens.go, DESIGN.md 5.3.31); offline after three missed check-ins (by the interval its last answer gave it) A video still being recorded is in `media` too, with `"live":true` (its `/v1/live/<id>/index.m3u8` plays, `/v1/media/<id>` comes once stored). |
| `GET /v1/devices/<id>/pin?phone=<phone id>` (the app, right before pairing) | `{"pin":"<6 digits>"}`: HMAC of the ID under the key in `LEAKCAM_PIN_KEY`; the phone becomes a user of the board. No time zone is kept (user 2026-11-20) |
| `DELETE /v1/devices/<id>`, `GET /v1/devices`, `PUT /v1/phones/<phone>/token` | the board off every phone's list (410 at its next check-in, back to setup; 404 when not listed); every board with a user, each as `GET /v1/devices/<id>` (every allowed phone sees them all, user 2026-12-04); the phone's FCM token - every phone with one gets every alert |
| `PUT /v1/devices/<id>/wifi` `{"ssid","psk"}`, `POST /v1/devices/<id>/clear[?not_leak=1]`, `POST /v1/devices/<id>/capture` `{"kind":"photo"\|"video"}`, `PUT /v1/devices/<id>/cameras/<0\|1>` `{"ignore":..}` | handed over at the next check-in (alert.go, DESIGN.md 5.3.13, 5.3.14, 5.3.18) |
| `POST /v1/media/<id>`, `GET /v1/media/<id>`, `GET /v1/live/<id>/<file>` | the boards' pictures and videos; the HLS of a video upload running now (video.go) |
| `GET /v1/devices/<id>/checks?n=`, `GET /v1/checks/<name>` (the app's side; check.go) | the kept leak-check pictures for the tests: the newest n (1-60, default 2: the last check's two cameras) as `[{"name","taken","cam","shot"}]`, newest first, camera 0 first; then one picture (`<device>-<unix s>-cam<N>.jpg`) or its shot line (`.shot`). The tests' pictures over HTTP, also through the public name (tools/test-runner/pictures.py; ssh to the PC's disk until 2026-12-21) |
| `POST /v1/devices/<id>/focus`, `/v1/focus/<id>/stream`, `/live`, `/cmd` | the focus session (focus.go, DESIGN.md 5.3.17) |

The BLE wake (`POST /v1/devices/<id>/wake`, `"ble":1`) was removed 2026-11-07 (4c904fb): Wi-Fi changes go through the
server.

Runs on the Windows PC (192.168.1.131, ports 8090 / 8443) since 2026-11-12 as the scheduled task "LEAKCAM server",
beside its leak judge (127.0.0.1:8091) and change service (127.0.0.1:8092): windows/README.md. Before that on the Pi
(vhome, 192.168.1.159) as the systemd unit `leakcam-server` (`server/deploy.sh [check-in seconds]`, not used since).
