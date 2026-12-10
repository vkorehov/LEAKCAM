---
name: android-bench-phone
description: Use the user's Android bench phone over adb (LEAKCAM test040's BLE driver, Samsung SM-G715FN, Russian UI) without a cable or a hand on it - adb over Wi-Fi (Wireless debugging, reconnect from ~/.leakcam_phone), unlocked, no Play Protect popups, no hanging pairing dialogs. Use before and during any work with the phone on adb.
---

# Android bench phone

## 000. `adb devices` empty is never a reason to stop or to ask (user, 2026-11-26)

Empty `adb devices` (a fresh session, the phone taken off USB, a USB disconnect in the middle of a run): call
`phone.adb_up()` (tools/test-runner/phone.py, in LEAKCAM and in cat-feeder) at once. It tries the recorded
Wireless debugging port, else finds the relay app on the /24 and asks its `GET /adb`. Never write "phone not on adb" or
"plug the phone in" to the user before that was tried ("damn, phone is on wifi, use relay app to get adb, remember
already this"). Only if 192.168.1.1 itself does not answer from this VM is there a blocker, and it is the network
(the Mac's VPN / vmnet), said as such.

## 00. Connect to the phone at the start of EVERY session (user rule, 2026-11-11)

First thing in any session that touches the phone, before any other adb call:

```
cd ~/k230d-hw/LEAKCAM/tools/test-runner && python3 -c "import phone; phone.session_start()"
```

-> `session start: phone on Wi-Fi <ip>:<port>, adb up`. It does all of it: USB if a phone is on the PC's USB, else the
recorded ~/.leakcam_phone, else the relay app's `GET /adb` (Wireless debugging switched on, the live port, recorded),
stale entries dropped, ANDROID_SERIAL pinned. Built into the harness: `harness.Run()` calls it once per process (a test
started alone), run_tests.py before every batch (env LEAKCAM_PHONE_SESSION = done, inherited by the tests).
Never ask the user for the port; never `adb tcpip 5555`. adb DOWN means the phone is off Wi-Fi or the relay app's
service is not running: check `curl -H "X-Token: $(cat ~/.leakcam_relay_token)" http://<ip>:8765/adb` (never print
the token).

The relay app (com.relay) runs by itself: a foreground service (START_STICKY, deviceidle whitelist,
RUN_ANY_IN_BACKGROUND allow) started at boot (BOOT_COMPLETED) and after every update (MY_PACKAGE_REPLACED; checked
2026-11-11: back 3 s after `adb install -r`); while it runs it switches Wireless debugging on again on every Wi-Fi
connect and every switch-off. Android delivers no "Wi-Fi connected" broadcast to a stopped app, so the boot start +
sticky service is what covers Wi-Fi. It only fails if someone force-stops it in Settings (then a boot does not start
it either until it is opened once: `adb shell am start-foreground-service -n com.relay/.RelayService`).

## 0a. The Wireless debugging port from the relay app (user, 2026-11-11: "stop changing port", then "no need to use 5555 anymore")

Wireless debugging picks a new random port at every toggle or phone restart. Nobody reads it off the phone any more:
`phone.adb_up()` (from `session_start()`, before every batch) uses the port in ~/.leakcam_phone while it answers, else
asks the relay app's `GET /adb` (port 8765, header X-Token from ~/.leakcam_relay_token): the app switches Wireless
debugging on (Settings.Global adb_wifi_enabled; `pm grant com.relay android.permission.WRITE_SECURE_SETTINGS` once)
and reports the current port from the phone's own mDNS announcement (_adb-tls-connect._tcp); this PC is paired, so a
connect is enough; the new port is recorded. `_only()` drops stale entries and pins ANDROID_SERIAL ("more than one
device" otherwise). The relay app starts at boot (BootReceiver), deviceidle whitelist + RUN_ANY_IN_BACKGROUND allow.
Tested 2026-11-11 (port dropped with `adb usb`): found and recorded in ~1 s. A real phone restart not tried yet (the
phone is also the SMS gateway: ask first). No fixed `adb tcpip 5555` any more.
The relay app also KEEPS Wireless debugging on (user, 2026-11-11: "relay app can also re-enable debugger"): at its
start, on every change of adb_wifi_enabled (ContentObserver) and every Wi-Fi reconnect. `/adb` hands out a port only
after a TCP connect to it works (Android's mDNS cache returned a stale port after a re-enable: "connection refused"),
and with none in 8 s switches Wireless debugging off/on once. Tested 2026-11-11: switched off over adb -> back on, new
port found and recorded by session_start() with no hand.

## 0. USB adb first, always (user, 2026-11-10)

"always connect to phone using usb adb, and enable wifi debug and record port and IP". **The bench has no USB path from
the PC to the phone** (user, 2026-11-10: the relay box only moves the board's USB-C 1 between the PC and the phone), so
in practice the phone is on Wi-Fi adb; the USB path below runs whenever a phone IS on the PC's USB (a cable by hand).
The relays need no adb: the relay app's HTTP port (skill leakcam-bench-relays). `phone.session_start()` (run_tests.py,
before every batch, harness.Run() for a test alone): USB if present, else Wi-Fi from ~/.leakcam_phone, else the relay app's /adb (section 00).

- `phone.connect()` (tools/test-runner/phone.py; `ready()` calls it first): a USB device on `adb devices` -> that
  serial for the run (`ANDROID_SERIAL`, inherited by the tests), `svc wifi enable`, wait for wlan0's IPv4,
  `settings put global adb_wifi_enabled 1` (Wireless debugging on), read `getprop service.adb.tls.port`, write
  `<ip>:<port>` to `~/.leakcam_phone` and `adb connect` it too - so the cable can go at any time and the Wi-Fi
  connection is current (no more asking the user for the port).
- No USB device: the Wi-Fi path below. With both connections up, plain `adb` needs `-s`/`ANDROID_SERIAL` (two
  entries for one phone).
- By hand: `cd ~/k230d-hw/LEAKCAM/tools/test-runner && python3 -c "import phone; print(phone.connect())"`.
- On USB the phone may charge from the Mac: check `dumpsys battery` (status 2 = charging).


The phone is on no cable: Wireless debugging (Developer options), the phone at 192.168.1.141 on Wi-Fi "VK" only (VK_5GHZ removed 2026-11-11: unstable, the address moved; one address) (it is also the
watermeter SMS gateway; the tests only touch the LEAKCAM app and Bluetooth). It runs on its own battery: the user
charges it from a wall charger; check `dumpsys battery` level before a long run.

- Paired once (2026-11-02, `adb pair <ip>:<pair port> <code>`); pairing survives restarts.
- `~/.leakcam_phone` holds `<ip>:<connect port>`; `phone.ready()` runs `adb connect` with it when no phone is on adb.
- The connect port changes whenever Wireless debugging is switched off/on or the phone restarts: with the phone on USB
  `phone.connect()` records the new one (section 0); only without USB ask the user for the port, write it to
  `~/.leakcam_phone`. mDNS discovery does not cross the VM's NAT.
- To pair a new phone: the user opens "Pair device with pairing code" and sends code + pairing port in ONE message
  (the code expires while the dialog is closed); pairing and connect ports differ.
- The USB power-sink tooling (phone_sink.sh, the phone-sink user service) is gone with the cable.

- **On adb over Wi-Fi the phone has no cable: nothing here charges it.** Check `dumpsys battery` level before a long
  run; under ~30 % ask the user to put it on a charger (2026-11-10: 14 % at the start of the night, 2 % by 05:09, the
  essential suite failed on an empty screen and the board was left with no network; only the phone can store one).

## 2. Before a test run

- Unlock it yourself, never ask the user (2026-11-07): phone.py `awake()` types the PIN from ~/.leakcam_phone_pin, waits and
  retries until `mIsShowing=false` (Samsung; read a few seconds after the PIN); every runner calls it through `ready()`.
- Unlocked: `adb shell dumpsys window | grep isKeyguardShowing` must be false (UI Automator cannot press the pairing
  dialog over the lock screen). `phone.ready()` sets `svc power stayon true` (no cable, so stay-on-while-plugged does not apply).
- Install an APK only when it changed (compare `sha256sum` of `pm path`): every install brings up Play
  Protect's "verify this app"; test040 run.py taps "install without checking" from a `uiautomator dump`.
  Over Wi-Fi adb the dialog ("Проверить безопасность приложения?") comes AFTER the install returns: phone.install()
  watches 10 s more and taps "Не проверять"; ready() locks portrait first (in landscape the buttons are off screen,
  not in the dump, and Back does not close it).
  Two wordings seen: "без проверки" and, for the test APK, "Не проверять" (2026-10-30). By hand:
  `adb exec-out uiautomator dump /dev/tty`, then `input tap` the button's bounds centre; never ask the user.
- `uiautomator dump` fails (killed) while an instrumentation (BleOp) runs: one UiAutomation user at a time.

- **Screen at minimum brightness while testing** (user 2026-11-08, "try to save power"): `phone.awake()` sets
  `screen_brightness_mode 0` and `screen_brightness 1` once per run; never raise it for a test.

## 3. While a run drives the phone

- One runner at a time (test040 run.py locks itself). Start runners alone so `$!` is the runner
  (`nohup python3 run.py ... &`), never at the end of an `a && b &` chain (memory background-runner-pid).
- Never print the runner's child command lines: `am instrument -e writes ssid:...,psk:...` carries credentials.
- Pairing dialogs: BleOp presses android:id/button1/button2 by resource id until bonded (Samsung asks twice).
  The board keeps no bonds: after a board reset, `unpair` then pair again; do not probe the old bond.

## 4. Driving the setup app and timing it (tests/test106, 2026-10-30)

- `tools/test-runner/phone.py` holds the phone helpers for every BLE test (adb, `op()`, `install()` with the Play
  Protect tap, `ready()`, `creds()` / `want()`). `op()` passes BleOp's arguments in a JSON file pushed to
  /data/local/tmp and removed after the call: **never on the `am instrument` command line** - adbd logs it into
  logcat, the Wi-Fi passphrase (hex) included. Hex of the key is the key: grep it out before printing any log.
- `op app` drives the LEAKCAM Setup app itself (Find, the network, Pair check and save, the pairing prompt, `anyway=1`
  for Save without checking). UI Automator lessons: views below a long message are not in the tree until scrolled
  to (scroll both ways, `waitForIdle` before tapping); a stale object is retried, never fatal (a crash mid-setup left
  the board's BLE link half open and the next Find saw nothing); a tap the app does not answer within 2 s is
  repeated; `pressBack()` closes the app when no keyboard is up.
- The app logs every screen change (tag `LeakcamSetup`, never the passphrase): `tests/test106-.../timeline.py` lines
  them up with the board's console on one clock (`--repeat N` for a table of stage times). Op polling lags ~0.5 s;
  the app's own log times are exact.
- Hands off the phone during a run, as off the board: with the app not in front, Find saw nothing.

## 4. Fast app timing only in tests (user rule, 2026-11-07)

The app's polling stays battery-friendly for people (presence every 10 s, a scan every 30 s, a board unseen 45 s
leaves the list): never shorten those constants to make a test faster. The tests get 3x faster periods through a
switch that only a debug build reads: `adb shell settings put global leakcam_fast_timing 1` (phone.ready() sets it;
MainActivity `timeScale`, TICK_MS / RESCAN_MS / UNSEEN_MS). Android drops scans started more than 5 in 30 s: fast
scans stay at one per 9-10 s. A new periodic thing in the app gets the same treatment: a battery-friendly constant
and the bench's scaled one.

## 5. Leak alerts on the bench phone (user rules, 2026-11-07)

- **A test alert rings at most 0.5 s** ("acknowledge yourself faster, it is annoying", "1 sec next time", "even 0.5
  sec"): trigger, acknowledge 0.5 s later, and check AFTER it from the logs (the app's `alert ... shown` / `alert
  screen`, the audio service's player events with USAGE_ALARM, their times), never by polling while it rings; then
  `phone.ack_alerts()` (the debug build's TEST_ACK broadcast: cancels the alerts, closes the alert screen). Never
  leave the emergency tone ringing while thinking; a run that crashes acknowledges in its `finally`. Last resort:
  `adb shell am force-stop com.leakcam.setup` (ends all its notifications; the next broadcast then needs the app
  started once).
- **The alert sound is the bundled emergency attention signal** (res/raw/leak_alert.wav, 853 + 960 Hz, WEA cadence;
  the user: "perfect"). A channel keeps the sound URI it was created with: name it `android.resource://<pkg>/raw/<name>`,
  never `/${R.raw.x}` (the number moves on a rebuild and the phone falls back to another sound). A new sound = a new
  channel ID, the old one deleted (LeakAlert OLD_CHANNELS).

## 6. Building the APKs (this aarch64 VM)

`./gradlew -q assembleDebug assembleDebugAndroidTest -Pandroid.aapt2FromMavenOverride=$HOME/.local/opt/aapt2-x86/aapt2`
in `~/k230d-hw/LEAKCAM/android`: without the override Gradle's own aapt2 (x86-64) fails with "Could not open
'/lib64/ld-linux-x86-64.so.2'" (2026-11-09). phone.ready() installs a changed APK by its hash.
