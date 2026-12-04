package main

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// TestAppRelease: nothing published -> 404 on all three; published -> the version, the page, the APK
func TestAppRelease(t *testing.T) {
	dir := t.TempDir()
	old := appDir
	appDir = dir
	defer func() { appDir = old }()
	s := httptest.NewServer(appRoutes())
	defer s.Close()
	get := func(path string) (int, string, http.Header) {
		r, err := http.Get(s.URL + path)
		if err != nil {
			t.Fatal(err)
		}
		defer r.Body.Close()
		b, _ := io.ReadAll(r.Body)
		return r.StatusCode, string(b), r.Header
	}
	for _, p := range []string{"/app", "/app/leakcam.apk", "/v1/app"} {
		if st, _, _ := get(p); st != 404 {
			t.Fatalf("%s with nothing published: %d", p, st)
		}
	}
	os.WriteFile(filepath.Join(dir, "leakcam.apk"), []byte("PK-apk"), 0o644)
	os.WriteFile(filepath.Join(dir, "app.json"), []byte(`{"version_code":3,"version_name":"1.0.2","sha256":"ab12"}`), 0o644)
	st, body, _ := get("/v1/app")
	var a AppRelease
	if st != 200 || json.Unmarshal([]byte(body), &a) != nil || a.VersionCode != 3 || a.VersionName != "1.0.2" || a.URL != "/app/leakcam.apk" {
		t.Fatalf("/v1/app: %d %s", st, body)
	}
	if st, body, _ := get("/app"); st != 200 || !strings.Contains(body, "1.0.2") || !strings.Contains(body, `href="/app/leakcam.apk"`) {
		t.Fatalf("/app: %d %s", st, body)
	}
	st, body, h := get("/app/leakcam.apk")
	if st != 200 || body != "PK-apk" || h.Get("Content-Type") != "application/vnd.android.package-archive" {
		t.Fatalf("apk: %d %q %v", st, body, h.Get("Content-Type"))
	}
}
