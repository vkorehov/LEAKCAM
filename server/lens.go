package main

import (
	"log"
	"strconv"
	"strings"
	"time"
)

// The lens's state, as the board's photographer net judged it (DESIGN.md 5.3.31; user 2026-12-20: "i need net to output
// how dirty lens is in percentages", "all this to be uploaded in metadata to server", "to rise alert about cleaning
// lens"): every check's X-Cam<N>-Shot carries `dirt=<percent>` (the share of the picture's 7 x 10 blocks the net
// calls dirty). The server keeps the last value per camera (a client reads it with the device: state, not an event)
// and tells the phones once when a camera stays dirty.
const (
	// PROVISIONAL (2026-12-20): set from the real dirty-lens pictures when they are recorded
	LensDirtyPct = 10 // a camera is dirty from this percentage
	LensDirtyN   = 2  // in this many checks in a row (one picture can be wrong: a hand, a spider, flare)
)

// Lens: one camera's lens as its last check said
type Lens struct {
	Pct  int   `json:"pct"`  // the dirty percentage, -1: no check said it yet
	At   int64 `json:"at"`   // that check's time (unix s), 0: none
	Told bool  `json:"told"` // the phones were told to clean it; false again after a clean check
	run  int   // dirty checks in a row
}

// per device its cameras' lenses
var lens = map[string][Cameras]Lens{}

// shotDirt: the `dirt=<0-100>` of a shot line; false: none (an older board, a camera the net did not judge)
func shotDirt(shot string) (int, bool) {
	for _, kv := range strings.Fields(shot) {
		if v, ok := strings.CutPrefix(kv, "dirt="); ok {
			n, err := strconv.Atoi(v)
			return n, err == nil && n >= 0 && n <= 100
		}
	}
	return 0, false
}

// deviceLens: a device's lenses for a client; mu held
func deviceLens(id string) [Cameras]Lens {
	l, ok := lens[id]
	if !ok {
		for cam := range l {
			l[cam].Pct = -1
		}
	}
	return l
}

// lensAlerts: camera `cam`'s check said `pct`: kept; LensDirtyN checks in a row at LensDirtyPct or more -> one "lens"
// message (a normal notification as "focus", not the alarm), again only after a clean check in between; an ignored
// camera's value is kept and nothing told; mu held
func lensAlerts(id string, cam, pct int, at time.Time, ssid string) (msgs []map[string]string) {
	all := deviceLens(id)
	l := all[cam]
	l.Pct, l.At = pct, at.Unix()
	if pct >= LensDirtyPct {
		l.run++
	} else {
		l.run, l.Told = 0, false
	}
	if l.run >= LensDirtyN && !l.Told && !thresholds[id].Ignore[cam] {
		l.Told = true
		log.Printf("%s: camera %d: the lens is %d %% dirty in %d checks: clean it", id, cam+1, pct, l.run)
		msgs = append(msgs, map[string]string{"type": "lens", "id": id, "cam": strconv.Itoa(cam),
			"pct": strconv.Itoa(pct), "ssid": ssid})
	}
	all[cam] = l
	lens[id] = all
	return msgs
}
