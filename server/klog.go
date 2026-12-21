package main

import (
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"time"
)

// Console text from a board (DESIGN.md 5.3.11 "The K230's console over the check-in link"; user 2026-12-20: "forward
// console over long polling link"): the BL616 keeps what the K230 prints and sends it in pieces after a check-in's
// answer, POST /v1/devices/{id}/klog?o=<the piece's offset in the board's whole text>, plain text, over mTLS; its own
// console's text the same way to .../blog, only while a console order's window is open (console.go). Kept per
// device in <the crash file's folder>/klog-<id>.log (blog-<id>.log), each piece under a line with its time and
// offset; an offset that is not where the last piece ended is marked (text lost in the board's ring, or the BL616
// started again). A piece already held (the board's answer was lost and it sent it again) is not written twice.
// GET /v1/devices/{id}/klog (or blog), the bench's side: ?tail=<bytes> the end of the file, 16 KB by default;
// ?from=<n> the text itself, without the pieces' lines, from the server's own count n of this log's bytes (X-End in
// every answer: the count now; it starts at 0 with the server and never falls), for reading on from where a
// test last read.
const (
	KlogPieceMax = 4096    // a piece is 2048 B (the firmware's KLOG_PIECE)
	KlogFileMax  = 4 << 20 // the file starts again above this
	KlogTailMax  = 1 << 20 // the text kept in memory per log for ?from=
)

// devLog: one log of one device; mu held
type devLog struct {
	end   int64  // the board's offset after the last piece taken
	known bool   // a piece came since the server started
	tail  []byte // the newest text
	total int64  // the server's count of this log's bytes, at the tail's end
}

var (
	devLogs = map[string]*devLog{} // by "<klog|blog>-<id>"
	klogDir string                 // "": the crash file's folder (the tests set their own)
)

func klogFile(name, id string) string {
	dir := klogDir
	if dir == "" {
		dir = filepath.Dir(crashFile)
	}
	return filepath.Join(dir, name+"-"+id+".log")
}

// logLocked: a device's log, made at its first use
func logLocked(name, id string) *devLog {
	l := devLogs[name+"-"+id]
	if l == nil {
		l = &devLog{}
		devLogs[name+"-"+id] = l
	}
	return l
}

func putKlog(w http.ResponseWriter, r *http.Request) { putLog(w, r, "klog") }
func putBlog(w http.ResponseWriter, r *http.Request) { putLog(w, r, "blog") }
func getKlog(w http.ResponseWriter, r *http.Request) { getLog(w, r, "klog") }
func getBlog(w http.ResponseWriter, r *http.Request) { getLog(w, r, "blog") }

func putLog(w http.ResponseWriter, r *http.Request, which string) {
	id := r.PathValue("id")
	off, err := strconv.ParseInt(r.URL.Query().Get("o"), 10, 64)
	if !idRe.MatchString(id) || err != nil || off < 0 {
		http.Error(w, "id, o", http.StatusBadRequest)
		return
	}
	b, err := io.ReadAll(http.MaxBytesReader(w, r.Body, KlogPieceMax))
	if err != nil {
		http.Error(w, "body: "+err.Error(), http.StatusBadRequest)
		return
	}
	mu.Lock()
	defer mu.Unlock()
	l := logLocked(which, id)
	end, known := l.end, l.known
	if known && off+int64(len(b)) == end {
		w.WriteHeader(http.StatusOK) // held already: its answer was lost
		return
	}
	note := ""
	switch {
	case known && off > end:
		note = fmt.Sprintf(" (%d B lost before it)", off-end)
	case known && off < end:
		note = " (the BL616 started again)"
	}
	name := klogFile(which, id)
	flags := os.O_APPEND | os.O_CREATE | os.O_WRONLY
	if st, err := os.Stat(name); err == nil && st.Size() > KlogFileMax {
		flags = os.O_TRUNC | os.O_CREATE | os.O_WRONLY
	}
	f, err := os.OpenFile(name, flags, 0o600)
	if err != nil {
		log.Printf("klog %s: %v", name, err)
		http.Error(w, "not kept", http.StatusInternalServerError)
		return
	}
	_, err = fmt.Fprintf(f, "\n--- %s offset %d, %d B%s ---\n%s", time.Now().UTC().Format(time.RFC3339), off, len(b), note, b)
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		log.Printf("klog %s: %v", name, err)
		http.Error(w, "not kept", http.StatusInternalServerError)
		return
	}
	l.end, l.known = off+int64(len(b)), true
	l.tail = append(l.tail, b...)
	l.total += int64(len(b))
	if len(l.tail) > KlogTailMax {
		l.tail = append([]byte(nil), l.tail[len(l.tail)-KlogTailMax/2:]...)
	}
	w.WriteHeader(http.StatusOK)
}

func getLog(w http.ResponseWriter, r *http.Request, which string) {
	id := r.PathValue("id")
	if !idRe.MatchString(id) {
		http.Error(w, "id: 12 upper-case hex digits", http.StatusBadRequest)
		return
	}
	mu.Lock()
	l := logLocked(which, id)
	total, kept := l.total, l.tail
	mu.Unlock()
	w.Header().Set("X-End", strconv.FormatInt(total, 10))
	if from, err := strconv.ParseInt(r.URL.Query().Get("from"), 10, 64); err == nil && r.URL.Query().Has("from") {
		// kept is never written in place (putLog appends or copies), so this slice is safe outside the lock
		first := total - int64(len(kept))
		if from < first {
			from = first
		}
		if from > total {
			from = total
		}
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		if _, err := w.Write(kept[from-first:]); err != nil {
			log.Printf("%s %s: %v", which, id, err)
		}
		return
	}
	tail, err := strconv.ParseInt(r.URL.Query().Get("tail"), 10, 64)
	if err != nil || tail < 1 {
		tail = 16 << 10
	}
	b, err := os.ReadFile(klogFile(which, id))
	if err != nil {
		http.Error(w, "no console text from this board", http.StatusNotFound)
		return
	}
	if int64(len(b)) > tail {
		b = b[int64(len(b))-tail:]
	}
	w.Header().Set("Content-Type", "text/plain; charset=utf-8")
	if _, err := w.Write(b); err != nil {
		log.Printf("%s %s: %v", which, id, err)
	}
}
