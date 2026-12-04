#!/bin/bash
# Publish the app on our own server (user 2026-12-04, as the feeder's: Google's free limited-distribution account, no
# Play Store): build the release APK (signed with .secrets/android-release.jks, app/build.gradle.kts), check its
# signature and that its versionCode is above the one published, then put leakcam.apk + app.json into the server's
# LEAKCAM_APP folder on the Windows PC (C:\hw\leakcam-server\app, server/windows/start.bat; server/app.go). Phones get
# it at https://<name>.duckdns.org:8443/app; the installed app offers it by itself (Update.kt). Raise versionCode /
# versionName in app/build.gradle.kts first.
#   android/publish.sh
set -euo pipefail
PC=home                                       # ~/.ssh/config (server/windows/install_ssh.ps1)
DIR='C:\hw\leakcam-server\app'
cd "$(dirname "$0")"
[ -s ../.secrets/android-release.properties ] || { echo "no ../.secrets/android-release.properties (release key)"; exit 1; }
[ -s ../.secrets/leakcam_domain ] || { echo "no ../.secrets/leakcam_domain (<name>.duckdns.org): the release build needs it"; exit 1; }
./gradlew -q assembleRelease -Pandroid.aapt2FromMavenOverride="$HOME/.local/opt/aapt2-x86/aapt2"
APK=app/build/outputs/apk/release/app-release.apk
apksigner verify "$APK"
# the version as built (the same aapt2 the build uses on this aarch64 host)
BADGE=$("$HOME/.local/opt/aapt2-x86/aapt2" dump badging "$APK" | awk "NR == 1")
CODE=$(sed -n "s/.*versionCode='\([0-9]*\)'.*/\1/p" <<< "$BADGE")
NAME=$(sed -n "s/.*versionName='\([^']*\)'.*/\1/p" <<< "$BADGE")
[ -n "$CODE" ] && [ -n "$NAME" ] || { echo "no version in the APK: $BADGE"; exit 1; }
SUM=$(sha256sum "$APK" | cut -d' ' -f1)
pc() { ssh -o BatchMode=yes "$PC" "powershell -NoProfile -Command \"$1\""; }
HAVE=$(pc "if (Test-Path $DIR\\app.json) { Get-Content $DIR\\app.json }" | sed -n 's/.*"version_code": *\([0-9]*\).*/\1/p')
if [ -n "$HAVE" ] && [ "$CODE" -le "$HAVE" ]; then
    echo "versionCode $CODE is not above the published $HAVE: raise it in app/build.gradle.kts"
    exit 1
fi
pc "New-Item -ItemType Directory -Force $DIR | Out-Null"
TMP=$(mktemp)
printf '{"version_code":%s,"version_name":"%s","sha256":"%s"}\n' "$CODE" "$NAME" "$SUM" > "$TMP"
scp -q "$APK" "$PC:C:/hw/leakcam-server/app/leakcam.apk.new"
scp -q "$TMP" "$PC:C:/hw/leakcam-server/app/app.json.new"
rm -f "$TMP"
# the APK first, then its version: a phone never sees a version whose APK is not there yet
pc "Move-Item -Force $DIR\\leakcam.apk.new $DIR\\leakcam.apk; Move-Item -Force $DIR\\app.json.new $DIR\\app.json"
echo "published $NAME ($CODE), sha256 ${SUM:0:16}: https://$(cat ../.secrets/leakcam_domain):8443/app"
