package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// A camera's "changed" is no leak by itself (user 2026-11-14: "change detected doesn't mean leak ... server should
// decide"; the bench's cameras see people, lamps and the phone move, and every such change rang the alarm). The board
// only reports it. The server then asks for one picture per camera, quietly (no leak, no wake mode, nothing sent to
// the phones), and hands each with the camera's picture from before to the leak judge (judge/judge.py, the water
// model). Only water opens the leak. DESIGN.md 5.3.22
const (
	JudgeLeak = 0.15 // the judge's severity from which it is a leak (the model's alarm level: ~0.1 is drops)
	JudgeInop = 0.7  // its P(inoperational) from which the camera was moved, covered or blurred: no leak
	JudgeS    = 10   // the judge's answer within this (it needs ~0.1 s)
)

var (
	judgeURL = "" // LEAKCAM_JUDGE: the judge's address (http://127.0.0.1:8091); none: a camera change is never a leak
	// per device when its last camera change was taken up: the job result rides on every check-in for 60 s and is
	// asked about once
	judgedAt = map[string]time.Time{}
	// "<device>-<unix s>" of the pictures asked for after a camera change: judged at their upload, not shown as new
	checkRecords = map[string]bool{}
	// per device and camera the picture last judged as water: the one to compare with after "Not a leak"
	judgedWet = map[string][Cameras]string{}
)

type Verdict struct {
	Severity float64 `json:"severity"`
	Inop     float64 `json:"inop"`
}

// basePath: the camera's picture to compare with: the last one judged without water
func basePath(dev string, cam int) string {
	return filepath.Join(mediaDir, "base", fmt.Sprintf("%s-cam%d.jpg", dev, cam))
}

func keepBase(dev string, cam int, jpeg []byte) {
	p := basePath(dev, cam)
	err := os.MkdirAll(filepath.Dir(p), 0o755)
	if err == nil {
		err = os.WriteFile(p+".new", jpeg, 0o644)
	}
	if err == nil {
		err = os.Rename(p+".new", p)
	}
	if err != nil {
		log.Printf("%s: camera %d: the picture to compare with not kept: %v", dev, cam, err)
	}
}

func askJudge(base, now []byte) (v Verdict, err error) {
	if judgeURL == "" {
		return v, errors.New("no judge (LEAKCAM_JUDGE)")
	}
	req, _ := http.NewRequest(http.MethodPost, judgeURL+"/v1/judge", bytes.NewReader(append(append([]byte{}, base...), now...)))
	req.Header.Set("X-Base-Length", strconv.Itoa(len(base)))
	c := http.Client{Timeout: JudgeS * time.Second}
	res, err := c.Do(req)
	if err != nil {
		return v, err
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return v, fmt.Errorf("the judge answered %s", res.Status)
	}
	return v, json.NewDecoder(res.Body).Decode(&v)
}

// judgePicture: a picture asked for after a camera change (its ID "<device>-<unix s>-p<n>", camera (n-1) % Cameras),
// stored at path: against the camera's picture from before. Water: the leak, with these pictures in its alert. A
// camera moved or covered, or no water: no leak, and this picture is the one to compare with from now on. No judge,
// or no answer: no leak (logged); the first picture of a camera is only kept
func judgePicture(media, path string) {
	dev := media[:12]
	n, _ := strconv.Atoi(media[strings.LastIndex(media, "-p")+2:])
	cam := (n - 1) % Cameras
	now, err := os.ReadFile(path)
	if err != nil {
		log.Printf("%s: camera %d: not judged: %v", dev, cam, err)
		return
	}
	base, err := os.ReadFile(basePath(dev, cam))
	if errors.Is(err, fs.ErrNotExist) {
		log.Printf("%s: camera %d changed: its first picture, kept to compare with: no leak", dev, cam)
		keepBase(dev, cam, now)
		return
	}
	var v Verdict
	if err == nil {
		v, err = askJudge(base, now)
	}
	if err != nil {
		log.Printf("%s: camera %d changed: not judged, no leak: %v", dev, cam, err)
		return
	}
	switch {
	case v.Inop >= JudgeInop:
		log.Printf("%s: camera %d changed: moved, covered or blurred (inoperational %.2f, severity %.2f): no leak", dev, cam, v.Inop, v.Severity)
		keepBase(dev, cam, now)
	case v.Severity >= JudgeLeak:
		log.Printf("%s: camera %d changed: water (severity %.2f, inoperational %.2f)", dev, cam, v.Severity, v.Inop)
		mu.Lock()
		w := judgedWet[dev]
		w[cam] = path
		judgedWet[dev] = w
		in := seen[dev]
		msgs := openLeak(dev, "camera change", in, media[:strings.LastIndex(media, "-p")]+"-p1,"+media[:strings.LastIndex(media, "-p")]+"-p2")
		mu.Unlock()
		notify(msgs)
	default:
		log.Printf("%s: camera %d changed: no water (severity %.2f, inoperational %.2f): no leak", dev, cam, v.Severity, v.Inop)
		keepBase(dev, cam, now)
	}
}

// notWater: the person's "Not a leak" on a camera's leak: the pictures judged as water are what the cameras compare
// with from now on; mu held
func notWater(dev string) {
	for cam, p := range judgedWet[dev] {
		if p == "" {
			continue
		}
		if jpeg, err := os.ReadFile(p); err == nil {
			keepBase(dev, cam, jpeg)
		}
	}
	delete(judgedWet, dev)
}
