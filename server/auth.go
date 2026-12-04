package main

// Who may use the app's API on the public name (user 2026-12-04, from the feeder: reads and writes alike, the allowed
// list kept on the server, the authentication built into the app - no Google sign-in). Each phone's app makes its own key pair in the
// phone's Android Keystore (the private key never leaves it) and shows its TLS client certificate on the app's side of
// the one TLS port (public.go: asked for, not required, so a browser still gets the download page). The phone's code =
// the first 8 bytes of SHA-256 over the certificate's public key (SubjectPublicKeyInfo), 16 hex digits shown as
// 7F3A-91C2-0B4D-E615 in the app (64 bits: not findable by making keys until one matches). The server lets a request
// through only when that code is in LEAKCAM_ALLOWED (one code per line, dashes and case free, # comments; edited on
// the Pi by hand, read again when the file changes: no restart). No certificate: 401; a phone not listed: 403, its code
// logged so it can be copied into the list. Open without a certificate: GET /, the app's download page, its APK, its
// version (app.go). The boards' side is mTLS with LEAKCAM's CA and never passes here; the bench's plain HTTP port
// (no LEAKCAM_DOMAIN) has none of this.

import (
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"fmt"
	"log"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"
)

const Allowed = "/home/pi/leakcam-server/allowed_phones.txt" // LEAKCAM_ALLOWED

var (
	allowedFile = Allowed

	allowMu   sync.Mutex
	allowed   map[string]bool
	allowTime time.Time // the file's mtime at the last read
)

// phoneCode: the phone's code of a client certificate (16 upper-case hex digits, no dashes)
func phoneCode(c *x509.Certificate) string {
	sum := sha256.Sum256(c.RawSubjectPublicKeyInfo)
	return strings.ToUpper(hex.EncodeToString(sum[:8]))
}

// showCode: 7F3A91C20B4DE615 -> 7F3A-91C2-0B4D-E615, as the app shows it
func showCode(code string) string {
	var b strings.Builder
	for i := 0; i < len(code); i += 4 {
		if i > 0 {
			b.WriteByte('-')
		}
		b.WriteString(code[i:min(i+4, len(code))])
	}
	return b.String()
}

// isAllowed: the code in LEAKCAM_ALLOWED (read again when the file changed); no file: nobody
func isAllowed(code string) bool {
	allowMu.Lock()
	defer allowMu.Unlock()
	st, err := os.Stat(allowedFile)
	if err != nil {
		if allowed != nil {
			log.Printf("auth: %s gone: no phone allowed", allowedFile)
		}
		allowed, allowTime = nil, time.Time{}
		return false
	}
	if !st.ModTime().Equal(allowTime) {
		b, err := os.ReadFile(allowedFile)
		if err != nil {
			return false
		}
		m := map[string]bool{}
		for _, l := range strings.Split(string(b), "\n") {
			l = strings.SplitN(l, "#", 2)[0]
			l = strings.ToUpper(strings.NewReplacer("-", "", " ", "", "\t", "", "\r", "").Replace(l))
			if l != "" {
				m[l] = true
			}
		}
		allowed, allowTime = m, st.ModTime()
		log.Printf("auth: %d phones allowed", len(m))
	}
	return allowed[code]
}

// openPath: what needs no phone key (the app is downloaded before it has one)
func openPath(r *http.Request) bool {
	return r.Method == http.MethodGet && (r.URL.Path == "/" || r.URL.Path == "/app" || r.URL.Path == "/app/leakcam.apk" ||
		r.URL.Path == "/v1/app")
}

// phoneKeyed: the app's routes only for listed phones
func phoneKeyed(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if openPath(r) {
			h.ServeHTTP(w, r)
			return
		}
		if r.TLS == nil || len(r.TLS.PeerCertificates) == 0 {
			http.Error(w, "this phone's app key is missing: use the LEAKCAM app", http.StatusUnauthorized)
			return
		}
		code := phoneCode(r.TLS.PeerCertificates[0])
		if !isAllowed(code) {
			log.Printf("auth: phone %s not allowed (%s %s): add it to %s", showCode(code), r.Method, r.URL.Path, allowedFile)
			http.Error(w, fmt.Sprintf("phone %s is not allowed on this LEAKCAM server", showCode(code)), http.StatusForbidden)
			return
		}
		h.ServeHTTP(w, r)
	})
}
