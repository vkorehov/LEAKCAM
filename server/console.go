package main

import (
	"encoding/json"
	"net/http"
	"regexp"
)

// The console without a cable (DESIGN.md 5.3.11 "The console over the check-in link"; user 2026-12-21: the high
// level tests "to be able to run over wifi"). POST /v1/devices/{id}/console {"cmd": a line for the BL616's shell, or
// "k230": a line for the K230's console, or neither (only listen); "ms": how long the BL616 keeps its own console's
// text for the server, 100-300000, default 5000}. The order goes out in the board's next check-in answer (a held one ends
// for it): "console":{"cmd":..,"k230":..,"n":..,"ms":..}. The answer to the POST says its number and where both
// logs end now (klog.go's ?from=), so the caller reads what the order printed: the BL616's lines between
// "console <n>: ..." and "console <n>: end" in blog, the K230's in klog.
//
// An order is given to one answer only, never again: one that resets the board (reboot, isp) must not come back
// after the reset. A lost answer loses the order; the caller sees no "console <n>" line and asks again.
type consoleOrder struct {
	Cmd  string `json:"cmd,omitempty"`
	K230 string `json:"k230,omitempty"`
	N    int    `json:"n"`
	Ms   int    `json:"ms"`
}

const (
	ConsoleMsMax   = 300000 // the firmware's MS_MAX (rcon.c)
	ConsoleWaiting = 8      // orders waiting for one board at most
)

// a line as the firmware can take it out of the answer and its shell can hold it (rcon.c LINE_MAX): printable
// ASCII without quote, backslash or braces
var consoleLineRe = regexp.MustCompile(`^[ !#-\[\]-z|~]{0,110}$`)

var (
	consoles = map[string][]consoleOrder{} // per device: orders not yet given to a check-in; mu held
	consoleN = map[string]int{}            // per device: the last order's number; mu held
)

func console(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var o consoleOrder
	if !idRe.MatchString(id) || json.NewDecoder(http.MaxBytesReader(w, r.Body, 1024)).Decode(&o) != nil {
		http.Error(w, "id, {cmd | k230, ms}", http.StatusBadRequest)
		return
	}
	if !consoleLineRe.MatchString(o.Cmd) || !consoleLineRe.MatchString(o.K230) || (o.Cmd != "" && o.K230 != "") ||
		o.Ms < 0 || o.Ms > ConsoleMsMax || (o.Ms > 0 && o.Ms < 100) {
		http.Error(w, "cmd or k230: up to 110 printable characters without quote, backslash, braces; ms 100-300000", http.StatusBadRequest)
		return
	}
	if o.Ms == 0 {
		o.Ms = 5000
	}
	mu.Lock()
	if len(consoles[id]) >= ConsoleWaiting {
		mu.Unlock()
		http.Error(w, "orders already wait for this board's check-in", http.StatusTooManyRequests)
		return
	}
	consoleN[id]++
	o.N = consoleN[id]
	consoles[id] = append(consoles[id], o)
	ans := map[string]any{"n": o.N, "ms": o.Ms, "blog": logLocked("blog", id).total, "klog": logLocked("klog", id).total}
	mu.Unlock()
	reply(w, ans)
}

// consoleLocked: the next order for this check-in's answer, taken off the list
func consoleLocked(id string, ans map[string]any) {
	if q := consoles[id]; len(q) > 0 {
		ans["console"] = q[0]
		consoles[id] = q[1:]
	}
}
