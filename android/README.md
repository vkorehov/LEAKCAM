# LEAKCAM Setup (Android)

The user experience, screen by screen and message by message: [APP.txt](APP.txt).

Sets the Wi-Fi network a LEAKCAM uses. One screen: scan, pick the board, type the SSID and
password, save. Android 8.0 (API 26) and later, no libraries beyond the Android framework.

## Using it

The screen lists four steps and highlights the current one; the box under them says what to do
now and, when something fails, why and what to try.

1. **Plug the LEAKCAM into USB power.** Only then does it advertise its setup service and accept
   pairing: being able to plug it in is the proof of physical access.
2. **Find it.** *Find LEAKCAM* lists every board in range by its serial (`7C3E8262B149`, 12 hex digits, no prefix) with its signal
   strength; the nearest usually has the strongest.
3. **Enter your Wi-Fi network**: a 2.4 GHz one (the board has no 5 GHz radio); empty password
   for an open network.
4. **Pair, check and save.** The first time, the phone asks to pair with the board (its serial): tap Pair
   (or Allow). There is no PIN, the board has no screen. If no dialog appears, the request is in
   the notification shade. The app then sends the settings and the LEAKCAM checks them itself:
   it joins the network, gets an address and reaches `connectivitycheck.gstatic.com`, which takes
   up to a minute. The app shows each step.

"Done" means the check passed and the board stored the network. When it fails, nothing is
stored and the app says why: network not seen (name, 5 GHz, out of reach), wrong password,
router refused, no address, no DNS, no internet, or a network with a login page. Where the
failure may only be about where the board is now, **Save without checking** stores the network
anyway.

The board keeps no pairings, so every setup pairs anew: the app removes the phone's old bond
itself first. Only a phone that refuses to remove it gets the request to Forget the board in its
Bluetooth settings.

## What it sends

The BL616's provisioning service (`firmware/bl616_setup/ble_pairing.h`), over an encrypted link:

| Characteristic | UUID | Value |
|---|---|---|
| service | `4c43a000-4c45-4b43-414d-000000000001` | |
| SSID | `...0002` | UTF-8, 1-32 bytes |
| passphrase | `...0003` | 8-63 bytes, or empty |
| commit | `...0004` | `0x01`: check, then store; `0x02`: store without checking |
| status | `...0005` | read/notify: state, detail (LE16), `firmware/bl616_common/wifi_check_calc.h` |
| server | `...0006` | `host[:port]` ASCII: the server the board checks in at (`BuildConfig.BOARD_SERVER`, `-PleakcamBoardServer=`; DESIGN.md 5.3.34); skipped on a board without it |

The app asks for an MTU of 247 first, so a 63-byte passphrase goes in one write (the board
rejects offset writes), then pairs, subscribes to status, then writes SSID, passphrase, server and commit in order and
follows status to the end.

## Building

Open this folder in Android Studio, or:

```bash
./gradlew assembleDebug                 # app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

The APK is signed with the debug key: fine for installing on your own phones, not for a store.

**On an aarch64 Linux host** Google publishes `aapt2` for x86-64 only. It runs under
qemu-user 11.1 (Debian's static build, a tool install in `~/.local/opt/qemu11`, not in the repo) with an
x86-64 libc taken from the `python:3.11-slim` image:

```bash
mkdir -p ~/.local/opt/qemu11 && cd ~/.local/opt/qemu11
curl -sSLO http://deb.debian.org/debian/pool/main/q/qemu/qemu-user_11.1.1+ds-1_arm64.deb
dpkg-deb --fsys-tarfile qemu-user_11.1.1+ds-1_arm64.deb | tar -x --wildcards '*/qemu-x86_64' && rm qemu-user_*.deb
mkdir -p ~/.local/opt/aapt2-x86 && cd ~/.local/opt/aapt2-x86
V=8.7.3-12006047                        # the aapt2 of AGP 8.7.3
curl -sSLO https://dl.google.com/android/maven2/com/android/tools/build/aapt2/$V/aapt2-$V-linux.jar
unzip -oq aapt2-$V-linux.jar aapt2 && mv aapt2 aapt2.bin
mkdir sysroot && cid=$(docker create --platform linux/amd64 python:3.11-slim)
docker export $cid | tar -x -C sysroot lib lib64 usr/lib/x86_64-linux-gnu usr/lib64; docker rm $cid
printf '#!/bin/sh\nexec %s -L %s %s "$@"\n' ~/.local/opt/qemu11/usr/bin/qemu-x86_64 \
  ~/.local/opt/aapt2-x86/sysroot ~/.local/opt/aapt2-x86/aapt2.bin > aapt2 && chmod +x aapt2

cd ~/k230d-hw/LEAKCAM/android
./gradlew assembleDebug -Pandroid.aapt2FromMavenOverride=$HOME/.local/opt/aapt2-x86/aapt2
```

The SDK needs `platforms;android-35` and `build-tools;35.0.0` (`sdkmanager`), and
`local.properties` with `sdk.dir=<sdk path>`.

## Release, sharing and phone key (user 2026-12-04, as the feeder's)

- **Release build** (`./gradlew assembleRelease`): signed with `../.secrets/android-release.jks` (password in
  `.secrets/android-release.pass`, read by app/build.gradle.kts, never on a command line; **keep a copy of `.secrets`:
  without that key no update installs over the app**), R8-shrunk, talks only TLS to `https://<name>.duckdns.org:8443`
  (the name from `.secrets/leakcam_domain`: the release build refuses to start without it;
  src/release/res/xml/network_security_config.xml: no plain HTTP). Debug builds keep the bench's LAN server.
- **Sharing:** not in Google Play: Google's free limited-distribution developer account (up to 20 devices) and the
  APK from our server. `android/publish.sh` (raise `versionCode` / `versionName` first) builds, verifies the
  signature, refuses a version not above the published one and puts `leakcam.apk` + `app.json` on the Windows PC
  (`C:\hw\leakcam-server\app`, server/app.go). A phone opens `https://<name>.duckdns.org:8443/app`, taps Download,
  allows the browser to install apps once, taps Install. The app asks `/v1/app` when it comes to the front (at most
  every 6 h) and offers a newer version once (Update.kt).
- **Phone key (no Google sign-in):** the server's app side lets in only phones on its list (server/auth.go,
  `C:\hw\leakcam-server\allowed_phones.txt` on the PC). The app makes its own key once in the Android Keystore (PhoneKey
  in Auth.kt; the private key never leaves it) and shows it as the TLS client certificate on every https request
  (Api.open: every server request of the app goes through it). Refused (401 / 403): "This phone is not allowed yet"
  with the phone's code (`7F3A-91C2-0B4D-E615`) and "Send the code" (the phone's share sheet) for the owner, who adds
  the line on the PC. A reinstall makes a new key, a new code.
- **Every phone sees every LEAKCAM:** the list is `GET /v1/devices` (all boards on this server), every phone with an
  FCM token gets every alert, Delete removes a board for everyone. Another home gets its own server and name.

## Board tests (test040, test106)

`app/src/androidTest/java/com/leakcam/setup/BleOp.kt` drives a board from the phone for the test runners, one BLE
operation per `am instrument` call (scan, unpair, a session with pairing, MTU, raw writes and the status
notifications); it is test code only, the app is unchanged. Build both APKs:

```bash
./gradlew assembleDebug assembleDebugAndroidTest -Pandroid.aapt2FromMavenOverride=$HOME/.local/opt/aapt2-x86/aapt2
```

`tests/test040-ble-wifi-credentials/run.py` installs them on the phone (adb over USB) and runs the steps.
