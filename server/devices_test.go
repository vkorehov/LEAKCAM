package main

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"slices"
	"strings"
	"testing"
	"time"
)

// TestEveryPhoneSeesEveryBoard: GET /v1/devices lists every board with a user, whoever set it up; DELETE
// /v1/devices/{id} takes it off for everyone (404 the second time) and its next check-in gets 410 (user 2026-12-04)
func TestEveryPhoneSeesEveryBoard(t *testing.T) {
	s := testServer(t)
	m := appRoutes()
	mu.Lock()
	phones[TestID], phones["02AB12CD34EF"], phones["02FFFFFFFFFF"] = []string{TestPhone}, []string{"fedcba9876543210"}, []string{}
	mu.Unlock()
	call := func(method, path string) (int, string) {
		w := httptest.NewRecorder()
		m.ServeHTTP(w, httptest.NewRequest(method, path, nil))
		return w.Code, w.Body.String()
	}
	code, body := call("GET", "/v1/devices")
	var list []Device
	if code != 200 || json.Unmarshal([]byte(body), &list) != nil {
		t.Fatalf("list: %d %s", code, body)
	}
	var ids []string
	for _, d := range list {
		ids = append(ids, d.ID)
	}
	if !slices.Equal(ids, []string{"02AB12CD34EF", TestID}) {
		t.Errorf("listed %v, want both boards with a user (another phone's too), none without", ids)
	}
	if code, _ := call("DELETE", "/v1/devices/"+TestID); code != 200 {
		t.Errorf("delete: %d", code)
	}
	if code, _ := call("DELETE", "/v1/devices/"+TestID); code != 404 {
		t.Errorf("deleted again: %d, want 404", code)
	}
	r, err := http.PostForm(s.URL+"/v1/poll?id="+TestID, url.Values{})
	if err != nil {
		t.Fatal(err)
	}
	r.Body.Close()
	if r.StatusCode != http.StatusGone {
		t.Errorf("a deleted board's check-in: %d, want 410", r.StatusCode)
	}
	if _, body := call("GET", "/v1/devices"); strings.Contains(body, TestID) {
		t.Errorf("still listed: %s", body)
	}
}

// TestAlertToEveryPhone: a phone that never set the board up gets its alert too
func TestAlertToEveryPhone(t *testing.T) {
	testServer(t)
	var got []string
	old := push
	push = func(token string, data map[string]string) error { got = append(got, token+" "+data["id"]); return nil }
	t.Cleanup(func() { push = old })
	mu.Lock()
	phones[TestID] = []string{TestPhone}
	tokens[TestPhone], tokens["fedcba9876543210"] = "tokSetup", "tokFamily"
	mu.Unlock()
	notify([]map[string]string{{"id": TestID, "type": "leak"}})
	if !slices.Equal(got, []string{"tokFamily " + TestID, "tokSetup " + TestID}) {
		t.Errorf("pushed %v", got)
	}
}

// TestK230OverOnePort: on the public name's one TLS port the K230's routes are on the boards' side: its board's device
// certificate passes (a media ID starts with the device ID), another board's is refused, none gets no handshake, and
// the app's name never reaches them
func TestK230OverOnePort(t *testing.T) {
	dir := t.TempDir()
	oldA := acmeDir
	acmeDir = dir
	t.Cleanup(func() { acmeDir = oldA; setPubCert(nil) })
	const domain = "home-leakcam.duckdns.org"
	selfSigned(t, dir, domain, 90)
	c, err := loadPubCert()
	if err != nil {
		t.Fatal(err)
	}
	setPubCert(c)
	ca := newCA(t, "leakcam test CA")
	srv := ca.issue(t, "leakcam-server", true, time.Now().AddDate(1, 0, 0))
	pool := x509.NewCertPool()
	pool.AddCert(ca.cert)
	dev := &tls.Config{Certificates: []tls.Certificate{srv}, ClientCAs: pool, ClientAuth: tls.RequireAndVerifyClientCert, MinVersion: TLSMin}
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	addr := l.Addr().String()
	l.Close()
	board := http.NewServeMux()
	ok := func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "k230") }
	board.HandleFunc("POST /v1/media/{id}", ownDevice(ok))
	board.HandleFunc("POST /v1/devices/{id}/check", ownDevice(ok))
	app := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) })
	go serveOne(addr, domain, dev, app, board)

	mine := ca.issue(t, TestID, false, time.Now().AddDate(1, 0, 0))
	other := ca.issue(t, "02AB12CD34EF", false, time.Now().AddDate(1, 0, 0))
	call := func(name, path string, key *tls.Certificate) int {
		cfg := &tls.Config{ServerName: name, RootCAs: pool, InsecureSkipVerify: name == domain}
		if key != nil {
			cfg.Certificates = []tls.Certificate{*key}
		}
		cl := &http.Client{Transport: &http.Transport{TLSClientConfig: cfg}, Timeout: 3 * time.Second}
		var r *http.Response
		for i := 0; i < 50; i++ {
			if r, err = cl.Post("https://"+addr+path, "image/jpeg", strings.NewReader("x")); err == nil || !strings.Contains(err.Error(), "refused") {
				break
			}
			time.Sleep(20 * time.Millisecond)
		}
		if err != nil {
			return 0
		}
		r.Body.Close()
		return r.StatusCode
	}
	media := "/v1/media/" + TestID + "-1764000000-p1"
	for name, c := range map[string]struct {
		sni, path string
		key       *tls.Certificate
		want      int
	}{
		"own media":       {"leakcam-server", media, &mine, 200},
		"own check":       {"leakcam-server", "/v1/devices/" + TestID + "/check", &mine, 200},
		"another's media": {"leakcam-server", media, &other, 403},
		"no certificate":  {"leakcam-server", media, nil, 0},
		"the app's name":  {domain, media, &mine, 404},
	} {
		if got := call(c.sni, c.path, c.key); got != c.want {
			t.Errorf("%s: %d, want %d", name, got, c.want)
		}
	}
}
