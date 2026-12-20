package main

import (
	"encoding/json"
	"net/http"
	"testing"
	"time"
)

func TestShotDirt(t *testing.T) {
	for shot, want := range map[string]int{TestShot: -1, TestShot + " afs=0/512:78 dirt=37": 37, "dirt=0": 0,
		"dirt=101": -1, "dirt=x": -1, "nodirt=5": -1} {
		got, ok := shotDirt(shot)
		if !ok {
			got = -1
		}
		if got != want {
			t.Errorf("shotDirt(%q) = %d, want %d", shot, got, want)
		}
	}
}

// TestLensAlertOnceWhileDirty: one dirty check tells nothing, the second in a row tells once, more dirty checks tell
// nothing, a clean check arms it again; an ignored camera tells nothing
func TestLensAlertOnceWhileDirty(t *testing.T) {
	testServer(t)
	mu.Lock()
	defer mu.Unlock()
	at := time.Unix(1797800000, 0)
	told := []int{}
	for _, pct := range []int{40, 40, 60, 0, LensDirtyPct, LensDirtyPct - 1, 30, 30} {
		msgs := lensAlerts(TestID, 1, pct, at, "home")
		told = append(told, len(msgs))
		if len(msgs) == 1 && (msgs[0]["type"] != "lens" || msgs[0]["cam"] != "1" || msgs[0]["ssid"] != "home") {
			t.Errorf("message %v", msgs[0])
		}
	}
	if want := []int{0, 1, 0, 0, 0, 0, 0, 1}; !equalInts(told, want) {
		t.Errorf("told %v, want %v", told, want)
	}
	if l := deviceLens(TestID); l[0].Pct != -1 || l[1].Pct != 30 || !l[1].Told || l[1].At != at.Unix() {
		t.Errorf("state %+v", l)
	}
	th := thresholds[TestID]
	th.Ignore[0] = true
	thresholds[TestID] = th
	for range 3 {
		if msgs := lensAlerts(TestID, 0, 90, at, "home"); len(msgs) != 0 {
			t.Errorf("an ignored camera told %v", msgs)
		}
	}
	if l := deviceLens(TestID); l[0].Pct != 90 {
		t.Errorf("an ignored camera's value not kept: %+v", l[0])
	}
}

func equalInts(a, b []int) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

// TestCheckKeepsTheLens: a check's shot line with dirt= lands in the device's state and, twice in a row, in a push
func TestCheckKeepsTheLens(t *testing.T) {
	s := testServer(t)
	withStandIns(t)
	var got []map[string]string
	done := make(chan struct{}, 4)
	old := push
	push = func(token string, data map[string]string) error {
		got = append(got, data)
		done <- struct{}{}
		return nil
	}
	t.Cleanup(func() { push = old })
	mu.Lock()
	phones[TestID] = []string{TestPhone}
	tokens[TestPhone] = "tok"
	mu.Unlock()
	for range 2 {
		uploadShot(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100), TestShot+" dirt=45")
	}
	select {
	case <-done:
	case <-time.After(3 * time.Second):
		t.Fatal("no push after two dirty checks")
	}
	if got[0]["type"] != "lens" || got[0]["cam"] != "0" || got[0]["pct"] != "45" {
		t.Errorf("pushed %v", got[0])
	}
	r, err := http.Get(s.URL + "/v1/devices/" + TestID)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Body.Close()
	var d Device
	if err := json.NewDecoder(r.Body).Decode(&d); err != nil {
		t.Fatal(err)
	}
	if d.Lens[0].Pct != 45 || !d.Lens[0].Told || d.Lens[1].Pct != -1 {
		t.Errorf("device lens %+v", d.Lens)
	}
}
