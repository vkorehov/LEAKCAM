package main

import (
	"encoding/json"
	"os"
	"net/http"
	"net/http/httptest"
	"net/url"
	"testing"
	"time"
)

// held: a check-in with ?wait= in the background -> its answer (nil: none yet) and when it came
func held(t *testing.T, s *httptest.Server, wait string) chan map[string]any {
	t.Helper()
	out := make(chan map[string]any, 1)
	go func() {
		r, err := http.PostForm(s.URL+"/v1/poll?id="+TestID+"&wait="+wait, url.Values{"full": {"0.6+g1234567"}})
		if err != nil {
			out <- nil
			return
		}
		defer r.Body.Close()
		var ans map[string]any
		_ = json.NewDecoder(r.Body).Decode(&ans)
		out <- ans
	}()
	return out
}

// the first check-in tells the settings at once and how long a board may wait; the next one, with nothing new, is
// held until the wait is over
func TestHeldCheckinWaitsOut(t *testing.T) {
	s := testServer(t)
	streamTick = 10 * time.Millisecond
	first, _ := checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	if first["hold"] != float64(HoldS) {
		t.Fatalf("answer %v: want hold %d", first, HoldS)
	}
	t0 := time.Now()
	ans := <-held(t, s, "1")
	if d := time.Since(t0); ans == nil || d < 900*time.Millisecond || d > 3*time.Second {
		t.Fatalf("held answer %v after %v: want the settings after ~1 s", ans, d)
	}
	if ans["checkin"] != float64(CheckinS) {
		t.Fatalf("held answer %v: want checkin %d", ans, CheckinS)
	}
}

// a check-in without ?wait= is never held, and one that is the board's first (settings not told yet) neither
func TestCheckinNotHeld(t *testing.T) {
	s := testServer(t)
	t0 := time.Now()
	if ans := <-held(t, s, "30"); ans == nil || time.Since(t0) > 2*time.Second {
		t.Fatalf("the first check-in was held: %v after %v", ans, time.Since(t0))
	}
	t0 = time.Now()
	checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	if time.Since(t0) > 2*time.Second {
		t.Fatalf("a check-in without wait was held %v", time.Since(t0))
	}
}

// new intervals end the hold at once and are in the held answer
func TestHeldCheckinToldNewIntervals(t *testing.T) {
	s := testServer(t)
	streamTick = 10 * time.Millisecond
	checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	got := held(t, s, "30")
	time.Sleep(100 * time.Millisecond)
	select {
	case ans := <-got:
		t.Fatalf("answered before anything changed: %v", ans)
	default:
	}
	t0 := time.Now()
	if code := put(t, s, `{"checkin":120,"leakcheck":7200}`); code != http.StatusOK {
		t.Fatalf("PUT intervals: %d", code)
	}
	select {
	case ans := <-got:
		if ans["checkin"] != float64(120) || ans["leakcheck"] != float64(7200) {
			t.Fatalf("held answer %v: want the new intervals", ans)
		}
		if d := time.Since(t0); d > time.Second {
			t.Fatalf("told after %v: want at once", d)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("the hold did not end on new intervals")
	}
}

// a capture asked for ends the hold at once; the check-in after it delivers the capture, once
func TestHeldCheckinThenCapture(t *testing.T) {
	s := testServer(t)
	streamTick = 10 * time.Millisecond
	checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	got := held(t, s, "30")
	time.Sleep(50 * time.Millisecond)
	mu.Lock()
	queueCapture(TestID, "photo")
	mu.Unlock()
	select {
	case ans := <-got:
		if _, ok := ans["capture"]; ok {
			t.Fatalf("held answer %v: the capture is the next check-in's", ans)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("the hold did not end on a capture")
	}
	next := <-held(t, s, "30")
	if _, ok := next["capture"]; !ok {
		t.Fatalf("the check-in after the hold: %v, want the capture", next)
	}
	mu.Lock()
	left := len(captures[TestID])
	mu.Unlock()
	if left != 0 {
		t.Fatalf("%d captures still queued: want delivered once", left)
	}
}

// with a full firmware image on the server (the board's own version: nothing to offer) a held check-in must not stop
// the other requests: reading the image under the lock locked the whole server (the bench, 2026-12-20)
func TestHeldCheckinWithImageLeavesServerFree(t *testing.T) {
	s := testServer(t)
	streamTick = 10 * time.Millisecond
	if err := os.WriteFile(imageDir+"/bl616_full.bin", []byte("leakcam-build full 0.6+g1234567\x00"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(imageDir+"/bl616_full.xz", []byte("xz"), 0o644); err != nil {
		t.Fatal(err)
	}
	checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	h := held(t, s, "1")
	time.Sleep(200 * time.Millisecond)
	c := http.Client{Timeout: 500 * time.Millisecond}
	r, err := c.Get(s.URL + "/v1/devices")
	if err != nil {
		t.Fatalf("the device list during a held check-in: %v", err)
	}
	r.Body.Close()
	if ans := <-h; ans == nil {
		t.Fatal("the held check-in got no answer")
	}
}
