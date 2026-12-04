package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"io"
	"math/big"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// phoneKey: a phone's own key with a self-signed certificate, as the app makes it in the Android Keystore
func phoneKey(t *testing.T) (tls.Certificate, string) {
	k, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	tpl := &x509.Certificate{SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "LEAKCAM phone"},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().AddDate(30, 0, 0)}
	der, err := x509.CreateCertificate(rand.Reader, tpl, tpl, &k.PublicKey, k)
	if err != nil {
		t.Fatal(err)
	}
	c, _ := x509.ParseCertificate(der)
	return tls.Certificate{Certificate: [][]byte{der}, PrivateKey: k}, phoneCode(c)
}

// TestPhoneKeyed: through the real one TLS port: no key 401 (the open paths open), a phone not listed 403, a listed
// one in for reads and writes (its code written with dashes, any case), the list read again when edited, no list:
// nobody; the boards' side unchanged
func TestPhoneKeyed(t *testing.T) {
	dir := t.TempDir()
	oldA, oldF := acmeDir, allowedFile
	acmeDir, allowedFile = dir, filepath.Join(dir, "allowed_phones.txt")
	t.Cleanup(func() { acmeDir, allowedFile = oldA, oldF; setPubCert(nil) })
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
	app := phoneKeyed(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "app") }))
	go serveOne(addr, domain, dev, app, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "board") }))

	mum, mumCode := phoneKey(t)
	stranger, strangerCode := phoneKey(t)
	call := func(method, path string, key *tls.Certificate) (int, string) {
		cfg := &tls.Config{ServerName: domain, InsecureSkipVerify: true}
		if key != nil {
			cfg.Certificates = []tls.Certificate{*key}
		}
		cl := &http.Client{Transport: &http.Transport{TLSClientConfig: cfg}, Timeout: 3 * time.Second}
		req, _ := http.NewRequest(method, "https://"+addr+path, nil)
		var r *http.Response
		for i := 0; i < 50; i++ {
			if r, err = cl.Do(req); err == nil || !strings.Contains(err.Error(), "refused") {
				break
			}
			time.Sleep(20 * time.Millisecond)
		}
		if err != nil {
			t.Fatalf("%s %s: %v", method, path, err)
		}
		defer r.Body.Close()
		b, _ := io.ReadAll(r.Body)
		return r.StatusCode, string(b)
	}
	os.WriteFile(allowedFile, []byte("# family\n"+strings.ToLower(showCode(mumCode))+"  # mum's phone\n"), 0o600)
	for name, c := range map[string]struct {
		method, path string
		key          *tls.Certificate
		want         int
	}{
		"no key: read":           {"GET", "/v1/devices/02AB12CD34EF", nil, 401},
		"no key: write":          {"PUT", "/v1/devices/02AB12CD34EF/schedule", nil, 401},
		"not listed":             {"GET", "/v1/devices/02AB12CD34EF", &stranger, 403},
		"listed: read":           {"GET", "/v1/devices/02AB12CD34EF", &mum, 200},
		"listed: write":          {"POST", "/v1/devices/02AB12CD34EF/feed-again", &mum, 200},
		"download page, no key":  {"GET", "/app", nil, 200},
		"the APK, no key":        {"GET", "/app/leakcam.apk", nil, 200},
		"the version, no key":    {"GET", "/v1/app", nil, 200},
		"no write is open":       {"POST", "/v1/app", nil, 401},
		"not listed, open paths": {"GET", "/app", &stranger, 200},
	} {
		if got, _ := call(c.method, c.path, c.key); got != c.want {
			t.Errorf("%s: %d, want %d", name, got, c.want)
		}
	}
	if _, body := call("GET", "/x", &stranger); !strings.Contains(body, showCode(strangerCode)) {
		t.Errorf("403 does not name the phone's code: %q", body)
	}
	// the list edited: the stranger in without a restart, mum out
	os.WriteFile(allowedFile, []byte(strangerCode+"\n"), 0o600)
	os.Chtimes(allowedFile, time.Now(), time.Now().Add(time.Second))
	if a, _ := call("GET", "/x", &stranger); a != 200 {
		t.Errorf("added phone: %d", a)
	}
	if m, _ := call("GET", "/x", &mum); m != 403 {
		t.Errorf("removed phone: %d", m)
	}
	os.Remove(allowedFile)
	if got, _ := call("GET", "/x", &stranger); got != 403 {
		t.Errorf("no list: %d, want nobody", got)
	}
	if len(mumCode) != 16 || showCode(mumCode)[4] != '-' {
		t.Errorf("code %q / %q", mumCode, showCode(mumCode))
	}
}
