package main

import (
	"fmt"
	"net/http"
	"strconv"
	"time"
)

// Commands at once: the held check-in (DESIGN.md 5.3.11 "Commands at once on USB power"; user 2026-12-20: "on USB
// power ... always using streaming commands from HTTP from server", "it doesnt make sense to poll 1 minute").
// A board on USB power keeps its connection and checks in with ?wait=<s>: an answer with nothing new for the board
// is held until there is something (a capture asked for, a Wi-Fi change, new intervals or thresholds, a new
// firmware, no user left) or `wait` seconds passed; the board then checks in again at once on the same connection.
// The held answer itself carries only the settings: what waits is delivered by the next check-in, through the one
// path that delivers (checkInAlerts), so nothing is delivered twice and a lost answer only delays (state, not
// events). The answer's "hold" tells the board the longest wait it may ask for (0: no held check-ins).
const (
	HoldS = 50 // the longest hold, s: under the 60 s after which routers and the board's TCP drop an idle link
)

var (
	streamTick = 200 * time.Millisecond // how often a held check-in looks for something to tell (tests shorten it)
	toldSet    = map[string]string{}    // per device: the settings its last answer held; mu held
	offered    = map[string]string{}    // per device: the full firmware version last offered; mu held
)

// settingsLocked: a device's settings and pace (the wake mode, a camera to tune) as one string: a change of it is
// something to tell
func settingsLocked(id string) string {
	return fmt.Sprint(deviceIntervalsLocked(id), deviceThresholdsLocked(id).ProbeMV, deviceThresholdsLocked(id).Humid,
		wakeModeS(id), focusModeS(id))
}

// waitingLocked: something for this board that its last answer did not hold; newest: the full firmware image's
// version when the board runs another one ("": nothing to offer). image() takes mu itself, so the caller reads it
// before the lock: read under it, the first held check-in of a board on the full firmware locked the whole server
// (2026-12-20, 19:53 UTC on the bench: every request waited from then on)
func waitingLocked(id, newest string) bool {
	if p, ok := phones[id]; ok && len(p) == 0 {
		return true // no user left: the next check-in's 410
	}
	if len(captures[id]) > 0 || notLeak[id] == "camera change" || len(consoles[id]) > 0 {
		return true
	}
	if c := wifiChanges[id]; c != nil && c.Delivered.IsZero() {
		return true
	}
	if settingsLocked(id) != toldSet[id] {
		return true
	}
	return newest != "" && newest != offered[id]
}

// quietAnswer: the answer holds nothing but the settings
func quietAnswer(ans map[string]any) bool {
	for k := range ans {
		switch k {
		case "stream", "hold", "checkin", "leakcheck", "probe_mv", "humid", "mode":
		default:
			return false
		}
	}
	return true
}

// waitOf: the request's ?wait= in seconds, 0 (none, or not a number) to HoldS
func waitOf(r *http.Request) time.Duration {
	n, err := strconv.Atoi(r.URL.Query().Get("wait"))
	if err != nil || n < 0 {
		return 0
	}
	if n > HoldS {
		n = HoldS
	}
	return time.Duration(n) * time.Second
}

// hold: a check-in's answer held until something waits for the board, the wait is over or the board is gone
// (false: gone, no answer)
func hold(r *http.Request, id, version string, wait time.Duration) bool {
	end := time.NewTimer(wait)
	defer end.Stop()
	tick := time.NewTicker(streamTick)
	defer tick.Stop()
	for {
		newest := ""
		if version != "" {
			if im, ok := image("bl616_full", "full"); ok && im.Version != version {
				newest = im.Version
			}
		}
		mu.Lock()
		w := waitingLocked(id, newest)
		mu.Unlock()
		if w {
			return true
		}
		select {
		case <-r.Context().Done():
			return false
		case <-end.C:
			return true
		case <-tick.C:
		}
	}
}
