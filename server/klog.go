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

// The K230's console text (DESIGN.md 5.3.11 "The K230's console over the check-in link"; user 2026-12-20: "forward
// console over long polling link"): the BL616 keeps what the K230 prints and sends it in pieces after a check-in's
// answer, POST /v1/devices/{id}/klog?o=<the piece's offset in the board's whole text>, plain text, over mTLS. Kept
// per device in <the crash file's folder>/klog-<id>.log, each piece under a line with its time and offset; an
// offset that is not where the last piece ended is marked (text lost in the board's ring, or the BL616 started
// again). A piece already held (the board's answer was lost and it sent it again) is not written twice.
// GET /v1/devices/{id}/klog?tail=<bytes> (the bench's side): the end of the file, 16 KB by default.
const (
	KlogPieceMax = 4096    // a piece is 2048 B (the firmware's KLOG_PIECE)
	KlogFileMax  = 4 << 20 // the file starts again above this
)

var (
	klogEnd = map[string]int64{} // per device: the offset after the last piece taken; mu held
	klogDir string               // "": the crash file's folder (the tests set their own)
)

func klogFile(id string) string {
	dir := klogDir
	if dir == "" {
		dir = filepath.Dir(crashFile)
	}
	return filepath.Join(dir, "klog-"+id+".log")
}

func putKlog(w http.ResponseWriter, r *http.Request) {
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
	end, known := klogEnd[id]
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
	name := klogFile(id)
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
	klogEnd[id] = off + int64(len(b))
	w.WriteHeader(http.StatusOK)
}

func getKlog(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if !idRe.MatchString(id) {
		http.Error(w, "id: 12 upper-case hex digits", http.StatusBadRequest)
		return
	}
	tail, err := strconv.ParseInt(r.URL.Query().Get("tail"), 10, 64)
	if err != nil || tail < 1 {
		tail = 16 << 10
	}
	b, err := os.ReadFile(klogFile(id))
	if err != nil {
		http.Error(w, "no console text from this board", http.StatusNotFound)
		return
	}
	if int64(len(b)) > tail {
		b = b[int64(len(b))-tail:]
	}
	w.Header().Set("Content-Type", "text/plain; charset=utf-8")
	if _, err := w.Write(b); err != nil {
		log.Printf("klog %s: %v", id, err)
	}
}
