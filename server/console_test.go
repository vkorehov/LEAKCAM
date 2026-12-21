package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

// a console order ends a held check-in, goes out in its answer and in no answer after it; bad lines are refused
func TestConsoleOrderGivenOnce(t *testing.T) {
	s := testServer(t)
	streamTick = 10 * time.Millisecond
	mu.Lock()
	consoles, consoleN = map[string][]consoleOrder{}, map[string]int{}
	devLogs, klogDir = map[string]*devLog{}, t.TempDir()
	mu.Unlock()
	order := func(body string) int {
		r, err := http.Post(s.URL+"/v1/devices/"+TestID+"/console", "application/json", strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		r.Body.Close()
		return r.StatusCode
	}
	for _, bad := range []string{`{"cmd":"a\"b"}`, `{"cmd":"a}b"}`, `{"cmd":"x","k230":"y"}`, `{"cmd":"x","ms":300001}`, `{"cmd":"x","ms":50}`, `not json`} {
		if c := order(bad); c != http.StatusBadRequest {
			t.Fatalf("order %s: status %d, want 400", bad, c)
		}
	}
	checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	got := held(t, s, "30")
	time.Sleep(50 * time.Millisecond)
	if c := order(`{"cmd":"presence now","ms":700}`); c != http.StatusOK {
		t.Fatalf("order: status %d", c)
	}
	var next map[string]any
	select {
	case next = <-got: // the order ends the hold and rides in its answer
	case <-time.After(3 * time.Second):
		t.Fatal("the hold did not end on a console order")
	}
	c, ok := next["console"].(map[string]any)
	if !ok || c["cmd"] != "presence now" || c["n"] != float64(1) || c["ms"] != float64(700) {
		t.Fatalf("the held answer: %v, want the order", next)
	}
	again, _ := checkIn(t, s, url.Values{"full": {"0.6+g1234567"}})
	if _, ok := again["console"]; ok {
		t.Fatalf("the order came a second time: %v", again)
	}
	// the setup firmware gets none: the order waits for the full one
	order(`{"k230":"free"}`)
	setup, _ := checkIn(t, s, url.Values{"setup": {"0.6+g1234567"}})
	if _, ok := setup["console"]; ok {
		t.Fatalf("an order to the setup firmware: %v", setup)
	}
}

// the BL616's own log beside the K230's, read on from a count
func TestBlogReadFrom(t *testing.T) {
	testServer(t)
	mu.Lock()
	devLogs, klogDir = map[string]*devLog{}, t.TempDir()
	mu.Unlock()
	post := func(off, text string) {
		w := httptest.NewRecorder()
		r := httptest.NewRequest("POST", "/v1/devices/"+TestID+"/blog?o="+off, strings.NewReader(text))
		r.SetPathValue("id", TestID)
		putBlog(w, r)
		if w.Code != http.StatusOK {
			t.Fatalf("piece at %s: status %d", off, w.Code)
		}
	}
	get := func(q string) (string, string) {
		w := httptest.NewRecorder()
		g := httptest.NewRequest("GET", "/v1/devices/"+TestID+"/blog"+q, nil)
		g.SetPathValue("id", TestID)
		getBlog(w, g)
		b, _ := io.ReadAll(w.Body)
		return string(b), w.Header().Get("X-End")
	}
	post("0", "console 1: mem\n")
	post("15", "heap 1234\n")
	if text, end := get("?from=0"); text != "console 1: mem\nheap 1234\n" || end != "25" {
		t.Fatalf("from 0: %q, end %s", text, end)
	}
	if text, end := get("?from=15"); text != "heap 1234\n" || end != "25" {
		t.Fatalf("from 15: %q, end %s", text, end)
	}
	post("0", "after a reset\n") // the board's offsets start again; the server's count goes on
	if text, end := get("?from=25"); text != "after a reset\n" || end != "39" {
		t.Fatalf("from 25: %q, end %s", text, end)
	}
	if text, _ := get("?from=1000"); text != "" {
		t.Fatalf("from past the end: %q", text)
	}
	// the K230's log is another one
	w := httptest.NewRecorder()
	g := httptest.NewRequest("GET", "/v1/devices/"+TestID+"/klog?from=0", nil)
	g.SetPathValue("id", TestID)
	getKlog(w, g)
	if b, _ := io.ReadAll(w.Body); len(b) != 0 {
		t.Fatalf("klog holds the BL616's text: %q", b)
	}
}
