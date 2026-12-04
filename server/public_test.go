package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// TestDuck: the update's parameters as DuckDNS wants them, OK taken, KO an error that never carries the token
func TestDuck(t *testing.T) {
	var got url.Values
	answer := "OK\n1.2.3.4\n\nUPDATED"
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		got = r.URL.Query()
		io.WriteString(w, answer)
	}))
	defer s.Close()
	old := duckURL
	duckURL = s.URL
	defer func() { duckURL = old }()

	ans, err := duck("myleakcam", "SECRET-TOKEN", url.Values{"ip": {""}})
	if err != nil || !strings.HasPrefix(ans, "OK") {
		t.Fatalf("OK not taken: %q %v", ans, err)
	}
	if got.Get("domains") != "myleakcam" || got.Get("token") != "SECRET-TOKEN" || !got.Has("ip") || got.Get("ip") != "" ||
		got.Get("verbose") != "true" {
		t.Fatalf("update parameters %v", got)
	}
	if _, err := duck("myleakcam", "SECRET-TOKEN", url.Values{"txt": {"abc"}}); err != nil || got.Get("txt") != "abc" {
		t.Fatalf("TXT set: %v %v", got, err)
	}
	if _, err := duck("myleakcam", "SECRET-TOKEN", url.Values{"txt": {"removed"}, "clear": {"true"}}); err != nil || got.Get("clear") != "true" {
		t.Fatalf("TXT clear: %v %v", got, err)
	}
	answer = "KO"
	if _, err := duck("myleakcam", "SECRET-TOKEN", nil); err == nil || strings.Contains(err.Error(), "SECRET") {
		t.Fatalf("KO: %v", err)
	}
	s.Close() // no server: the transport error must not carry the URL (with the token) either
	if _, err := duck("myleakcam", "SECRET-TOKEN", nil); err == nil || strings.Contains(err.Error(), "SECRET") {
		t.Fatalf("no server: %v", err)
	}
}

func TestNeedRenew(t *testing.T) {
	now := time.Date(2026, 12, 4, 12, 0, 0, 0, time.UTC)
	c := func(left time.Duration) *tls.Certificate {
		return &tls.Certificate{Leaf: &x509.Certificate{NotAfter: now.Add(left)}}
	}
	if !needRenew(nil, now) || !needRenew(c(29*24*time.Hour), now) || needRenew(c(31*24*time.Hour), now) {
		t.Fatal("renew: none or under 30 days left -> renew; over 30 -> keep")
	}
}

// selfSigned: a stand-in for Let's Encrypt's certificate, written as obtain() writes one
func selfSigned(t *testing.T, dir, name string, days int) {
	k, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	tpl := &x509.Certificate{SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: name}, DNSNames: []string{name},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(time.Duration(days) * 24 * time.Hour)}
	der, err := x509.CreateCertificate(rand.Reader, tpl, tpl, &k.PublicKey, k)
	if err != nil {
		t.Fatal(err)
	}
	kd, _ := x509.MarshalECPrivateKey(k)
	if writeFile600(filepath.Join(dir, "cert.pem"), pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})) != nil ||
		writeFile600(filepath.Join(dir, "key.pem"), pem.EncodeToMemory(&pem.Block{Type: "EC PRIVATE KEY", Bytes: kd})) != nil {
		t.Fatal("write")
	}
}

// TestServeOne: one TLS port; the hello's name picks the side: a board ("leakcam-server", its certificate required) gets
// the boards' routes; the public name gets the app's routes, no handshake before its certificate is there, no client
// certificate needed; the stored files 600; the ACME account key made once and kept
func TestServeOne(t *testing.T) {
	dir := t.TempDir()
	old := acmeDir
	acmeDir = dir
	defer func() { acmeDir = old; setPubCert(nil) }()
	setPubCert(nil)
	ca := newCA(t, "leakcam test CA")
	srv := ca.issue(t, "leakcam-server", true, time.Now().AddDate(1, 0, 0))
	board := ca.issue(t, "02AB12CD34EF", false, time.Now().AddDate(1, 0, 0))
	pool := x509.NewCertPool()
	pool.AddCert(ca.cert)
	dev := &tls.Config{Certificates: []tls.Certificate{srv}, ClientCAs: pool, ClientAuth: tls.RequireAndVerifyClientCert, MinVersion: TLSMin}
	say := func(w string) http.Handler {
		return http.HandlerFunc(func(rw http.ResponseWriter, r *http.Request) { io.WriteString(rw, w) })
	}
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	addr := l.Addr().String()
	l.Close()
	const domain = "home-leakcam.duckdns.org"
	go serveOne(addr, domain, dev, say("app"), say("board"))
	get := func(name string, cert *tls.Certificate) (string, error) {
		cfg := &tls.Config{ServerName: name, InsecureSkipVerify: true}
		if cert != nil {
			cfg.Certificates = []tls.Certificate{*cert}
		}
		c := &http.Client{Transport: &http.Transport{TLSClientConfig: cfg}, Timeout: 3 * time.Second}
		var r *http.Response
		var err error
		for i := 0; i < 50; i++ {
			if r, err = c.Get("https://" + addr + "/v1/poll"); err == nil || !strings.Contains(err.Error(), "refused") {
				break
			}
			time.Sleep(20 * time.Millisecond)
		}
		if err != nil {
			return "", err
		}
		defer r.Body.Close()
		b, _ := io.ReadAll(r.Body)
		return string(b), nil
	}
	if got, err := get("leakcam-server", &board); got != "board" {
		t.Fatalf("a board: %q %v", got, err)
	}
	if _, err := get("leakcam-server", nil); err == nil {
		t.Fatal("the board side without a board certificate answered")
	}
	if _, err := get(domain, nil); err == nil {
		t.Fatal("the app's name answered before a certificate was there")
	}
	selfSigned(t, dir, domain, 90)
	c, err := loadPubCert()
	if err != nil || needRenew(c, time.Now()) {
		t.Fatalf("stored certificate: %v", err)
	}
	setPubCert(c)
	if got, err := get(domain, nil); got != "app" {
		t.Fatalf("the app: %q %v", got, err)
	}
	if got, _ := get(strings.ToUpper(domain), &board); got != "app" { // the name decides, a board certificate does not
		t.Fatalf("the app's name with a board certificate reached %q", got)
	}
	for _, f := range []string{"cert.pem", "key.pem"} {
		if st, err := os.Stat(filepath.Join(dir, f)); err != nil || st.Mode().Perm() != 0o600 {
			t.Fatalf("%s: %v", f, err)
		}
	}
	k1, err := accountKey()
	if err != nil {
		t.Fatalf("account key made: %v", err)
	}
	k2, err := accountKey()
	if err != nil || !k2.Public().(*ecdsa.PublicKey).Equal(k1.Public()) {
		t.Fatalf("account key kept: %v", err)
	}
}
