package main

// The phone app shared from this server (user 2026-12-04, from the feeder: Google's free limited-distribution account,
// the APK from our own server instead of Google Play). LEAKCAM_APP holds leakcam.apk and app.json {"version_code","version_name",
// "sha256"}, both written by android/publish.sh (the release build, signed with .secrets/android-release.jks).
//   GET /app            a small page for a phone's browser: the version and the download button, how to install
//   GET /app/leakcam.apk the APK
//   GET /v1/app         app.json + "url": the app asks it and offers the update when the version is higher (Update.kt)
// All on the app's side (the public name with LEAKCAM_DOMAIN). None published: 404.

import (
	"encoding/json"
	"fmt"
	"html"
	"net/http"
	"os"
	"path/filepath"
)

const AppDir = "/home/pi/leakcam-server/app" // LEAKCAM_APP

var appDir = AppDir

type AppRelease struct {
	VersionCode int    `json:"version_code"`
	VersionName string `json:"version_name"`
	Sha256      string `json:"sha256"`
	URL         string `json:"url"`
}

// appRelease: the published app, read at each request (publish.sh replaces the files, no restart); false when none
func appRelease() (AppRelease, bool) {
	var a AppRelease
	b, err := os.ReadFile(filepath.Join(appDir, "app.json"))
	if err != nil || json.Unmarshal(b, &a) != nil || a.VersionCode <= 0 {
		return a, false
	}
	if _, err := os.Stat(filepath.Join(appDir, "leakcam.apk")); err != nil {
		return a, false
	}
	a.URL = "/app/leakcam.apk"
	return a, true
}

func appVersion(w http.ResponseWriter, r *http.Request) {
	a, ok := appRelease()
	if !ok {
		http.Error(w, "no app published", http.StatusNotFound)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-cache")
	json.NewEncoder(w).Encode(a)
}

func appAPK(w http.ResponseWriter, r *http.Request) {
	a, ok := appRelease()
	if !ok {
		http.Error(w, "no app published", http.StatusNotFound)
		return
	}
	w.Header().Set("Content-Type", "application/vnd.android.package-archive")
	w.Header().Set("Content-Disposition", fmt.Sprintf(`attachment; filename="leakcam-%s.apk"`, a.VersionName))
	http.ServeFile(w, r, filepath.Join(appDir, "leakcam.apk"))
}

func appPage(w http.ResponseWriter, r *http.Request) {
	a, ok := appRelease()
	if !ok {
		http.Error(w, "no app published yet", http.StatusNotFound)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache")
	fmt.Fprintf(w, `<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LEAKCAM app</title>
<style>body{font-family:sans-serif;max-width:32em;margin:2em auto;padding:0 1em;line-height:1.5}
a.b{display:block;text-align:center;background:#1565c0;color:#fff;padding:1em;border-radius:8px;text-decoration:none;font-size:1.2em}
small{color:#666;word-break:break-all}</style></head><body>
<h1>LEAKCAM</h1>
<p>The app for the LEAKCAM water leak camera, version %s.</p>
<p><a class="b" href="%s">Download the app</a></p>
<ol><li>Tap <b>Download the app</b>, then open the downloaded file.</li>
<li>If the phone asks, allow this browser to install apps, then go back.</li>
<li>Tap <b>Install</b>. Updates are offered by the app itself.</li></ol>
<p><small>SHA-256 %s</small></p>
</body></html>
`, html.EscapeString(a.VersionName), a.URL, html.EscapeString(a.Sha256))
}
