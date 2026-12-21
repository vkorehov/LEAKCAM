package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestKlogKeepsPiecesOnceAndMarksGaps(t *testing.T) {
	testServer(t)
	mu.Lock()
	devLogs, klogDir = map[string]*devLog{}, t.TempDir()
	mu.Unlock()
	post := func(off, text string) int {
		w := httptest.NewRecorder()
		r := httptest.NewRequest("POST", "/v1/devices/"+TestID+"/klog?o="+off, strings.NewReader(text))
		r.SetPathValue("id", TestID)
		putKlog(w, r)
		return w.Code
	}
	for _, p := range [][2]string{{"0", "first\n"}, {"6", "second\n"}, {"6", "second\n"}, {"100", "after a gap\n"}, {"0", "again\n"}} {
		if c := post(p[0], p[1]); c != http.StatusOK {
			t.Fatalf("piece at %s: status %d", p[0], c)
		}
	}
	if c := post("x", "bad"); c != http.StatusBadRequest {
		t.Fatalf("a bad offset: status %d", c)
	}
	w := httptest.NewRecorder()
	g := httptest.NewRequest("GET", "/v1/devices/"+TestID+"/klog", nil)
	g.SetPathValue("id", TestID)
	getKlog(w, g)
	b, _ := io.ReadAll(w.Body)
	text := string(b)
	if strings.Count(text, "second") != 1 {
		t.Fatalf("a piece sent twice is kept %d times:\n%s", strings.Count(text, "second"), text)
	}
	for _, want := range []string{"first", "after a gap", "87 B lost before it", "the BL616 started again", "again"} {
		if !strings.Contains(text, want) {
			t.Fatalf("no %q in:\n%s", want, text)
		}
	}
}
