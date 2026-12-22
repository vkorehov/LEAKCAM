package main

import (
	"bytes"
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	imaging "image"
	"image/jpeg"
	"io"
	"log"
	"math"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

// The leak check on the server (DESIGN.md 5.3.30, decided 2026-11-17): the board takes both cameras and uploads them
// here; nothing is compared on the board any more. Each picture is judged before the answer: usable (not dark, the
// change net's "unreliable"), then the change net against the camera's "before" of that slot
// (media/base/<device>-cam<N>-<HHMM>[-led|-room].jpg, change/change.py), taken in the same light: with the board's LEDs
// against with them, without against without (their shadows would read as a change, 5.3.35). A change that is not light is a candidate: the answer
// asks for follow-up pictures (`next`); each follow-up that still shows it goes to the water judge (judge.go), and
// water opens the leak (its record asked at the next check-in). The answer always carries the
// check-in interval (`checkin`: 15 s while a leak is open), which the K230 hands to the BL616 at once in its DONE.
const (
	ChangeThr = 0.957 // the change net's score above every light-only test frame (ML.txt 4.11, DINOv2-small tune4 seed 1, strict)
	UnrelThr  = 0.5   // its "unreliable" from which the camera cannot be judged (out of focus, fogged, covered)
	DarkMean  = 16    // a picture's mean grey below this sees nothing (the K230's JOB_DARK_MEAN, 5.3.18)
	CheckS    = 42    // the whole check's judging within this, under the K230's 45 s wait (DINOv2 on the bench PC's CPU:
	// ~15.5 s per new picture, user 2026-11-18: "let the board wait about 45 s while we're on the PC")
	CheckMax   = 2 * 8 << 20
	NoFollowUp = -1 // `next`: no follow-up, the next slot
)

// FollowS: the follow-up pictures of a candidate, seconds after it (5.3.26: 15 s, 1 min, 5 min, then 25 min and 2 h)
var FollowS = []int{15, 60, 300, 1500, 7200}

var (
	changeURL = "" // LEAKCAM_CHANGE: the change service (http://127.0.0.1:8092); none: every picture "unjudged"
	slotRe    = regexp.MustCompile(`^([01][0-9]|2[0-3])[0-5][0-9]$`)
	// per device the candidate being followed: when it was seen, its slots, which cameras, the follow-ups taken
	series = map[string]*Series{}
	// per device a fixed answer to its checks, set by a test (PUT /v1/devices/{id}/check-answer): no judging, the
	// board's flow tested without the nets' time (user 2026-11-18: "use mock answers for server asap")
	mockAnswers = map[string]MockAnswer{}
)

// MockAnswer: what a device's checks are answered while set; DelayMs: the judging's time stood in for
type MockAnswer struct {
	Next    int `json:"next"`
	Checkin int `json:"checkin"`
	DelayMs int `json:"delay_ms"`
}

type Series struct {
	Start time.Time
	Slots [Cameras]string // the slot whose "before" each camera is judged against
	Cams  [Cameras]bool
	Taken int
}

type ChangeAnswer struct {
	Score float64 `json:"score"`
	Row   int     `json:"row"`
	Col   int     `json:"col"`
	Unrel float64 `json:"unrel"`
	Ms    int     `json:"ms"`
}

// The light a picture was taken in, as its "before"'s file name says it: with the board's own LEDs or in the room's
// light; "" when the shot line does not say (an older board)
const (
	LightLed  = "-led"
	LightRoom = "-room"
)

// shotLight: the light from a shot line's led=<ms the LEDs were on>
func shotLight(shot string) string {
	for _, kv := range strings.Fields(shot) {
		if v, ok := strings.CutPrefix(kv, "led="); ok {
			if ms, err := strconv.Atoi(v); err != nil {
				return ""
			} else if ms > 0 {
				return LightLed
			}
			return LightRoom
		}
	}
	return ""
}

// slotBase: the camera's "before" of the slot in that light
func slotBase(dev string, cam int, slot, light string) string {
	return filepath.Join(mediaDir, "base", fmt.Sprintf("%s-cam%d-%s%s.jpg", dev, cam, slot, light))
}

// judgeSlot: the slot whose "before" in this light a picture is judged against: its own; without one there the nearest
// slot's for an off-slot check and for a lit picture (the LEDs' light is the same at any hour, the room's is not);
// "" when there is none
func judgeSlot(dev string, cam int, slot, light string, at time.Time) string {
	if slot != "" {
		if _, err := os.Stat(slotBase(dev, cam, slot, light)); err == nil {
			return slot
		}
		if light != LightLed {
			return ""
		}
	}
	return nearestSlot(dev, cam, light, at)
}

// nearestSlot: of the slots the camera has a "before" for in this light, the one nearest the time of day (5.3.23); ""
// when it has none
func nearestSlot(dev string, cam int, light string, at time.Time) string {
	prefix := fmt.Sprintf("%s-cam%d-", dev, cam)
	files, _ := filepath.Glob(filepath.Join(mediaDir, "base", prefix+"*"+light+".jpg"))
	now := at.UTC().Hour()*60 + at.UTC().Minute()
	best, bestD := "", 24*60
	for _, f := range files {
		s := strings.TrimSuffix(strings.TrimPrefix(filepath.Base(f), prefix), light+".jpg")
		if !slotRe.MatchString(s) {
			continue
		}
		h, _ := strconv.Atoi(s[:2])
		m, _ := strconv.Atoi(s[2:])
		d := (now - (h*60 + m) + 24*60) % (24 * 60)
		d = min(d, 24*60-d)
		if d < bestD || (d == bestD && s < best) {
			best, bestD = s, d
		}
	}
	return best
}

func writeAtomic(p string, b []byte) error {
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		return err
	}
	if err := os.WriteFile(p+".new", b, 0o644); err != nil {
		return err
	}
	return os.Rename(p+".new", p)
}

// meanGrey: the picture's mean luma (the JPEG's Y plane, every 4th pixel)
func meanGrey(b []byte) (float64, error) {
	im, err := jpeg.Decode(bytes.NewReader(b))
	if err != nil {
		return 0, err
	}
	var sum, n float64
	switch p := im.(type) {
	case *imaging.YCbCr:
		r := p.Rect
		for y := r.Min.Y; y < r.Max.Y; y += 4 {
			row := p.Y[(y-r.Min.Y)*p.YStride:]
			for x := 0; x < r.Dx(); x += 4 {
				sum += float64(row[x])
				n++
			}
		}
	case *imaging.Gray:
		for _, v := range p.Pix {
			sum += float64(v)
			n++
		}
	default:
		return 0, errors.New("not a YCbCr or grey JPEG")
	}
	return sum / math.Max(n, 1), nil
}

// askChange: before = the base's name as a slot's "before" (the service keeps its features on disk under it), "" for
// none; warm: only the features kept, no board waits on it
func askChange(ctx context.Context, base, now []byte, left time.Duration, before string, warm bool) (a ChangeAnswer, err error) {
	if changeURL == "" {
		return a, errors.New("no change service (LEAKCAM_CHANGE)")
	}
	// ctx: the board's request; a board that hung up (its wait over) stops this one too: no judging for nobody while
	// the next check waits behind it (2026-11-18, tests/test153: checks piled up to 38 s each)
	req, _ := http.NewRequestWithContext(ctx, http.MethodPost, changeURL+"/v1/change", bytes.NewReader(append(append([]byte{}, base...), now...)))
	req.Header.Set("X-Base-Length", strconv.Itoa(len(base)))
	if before != "" {
		req.Header.Set("X-Before", before)
	}
	if warm {
		req.Header.Set("X-Warm", "1") // the tests' stand-in does not count it
	}
	if left <= 0 {
		return a, errors.New("no time left for the check")
	}
	c := http.Client{Timeout: left}
	res, err := c.Do(req)
	if err != nil {
		return a, err
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return a, fmt.Errorf("the change service answered %s", res.Status)
	}
	return a, json.NewDecoder(res.Body).Decode(&a)
}

// warming: the warm-ups still running (the tests wait for them before they reset the globals)
var warming sync.WaitGroup

// warmUp: a slot's new "before" to the change service at once, in the background, while no board waits: it keeps
// the features on disk under the before's name (a renewed one is still in its memory: only written). Else the slot's
// next check paid them: two pictures' features for that camera (~27 s on the bench PC), the other camera past CheckS
// and "unjudged" (2026-11-19 06:45 and 06:59 UTC)
func warmUp(dev string, cam int, slot, light string, pic []byte) {
	u, name := changeURL, beforeName(dev, cam, slot, light)
	if u == "" {
		return
	}
	warming.Add(1)
	go func() {
		defer warming.Done()
		if _, err := askChange(context.Background(), pic, pic, CheckS*time.Second, name, true); err != nil {
			log.Printf("%s: camera %d: the before's features not kept ahead: %v", dev, cam, err)
		}
	}()
}

// beforeName: the slot's "before" as the change service names its features (the file's name without .jpg)
func beforeName(dev string, cam int, slot, light string) string {
	return strings.TrimSuffix(filepath.Base(slotBase(dev, cam, slot, light)), ".jpg")
}

// judgeCamera: one camera's picture of a check -> its verdict: failed (no picture), ignored, dark, new (no "before"
// yet: kept as it), unjudged (no change service), unreliable, same (no change but light; the slot's "before" renewed),
// changed (a candidate), and the change answer. light: the picture's; base: the slot whose "before" in that light to
// judge against, "" none; renew: the slot whose "before" it becomes, "" none (an off-slot check, a follow-up); at: when the board took the picture (X-Taken), kept as the
// "before" file's time: the pair's two moments for the sun inputs (DESIGN.md 5.3.30)
func judgeCamera(ctx context.Context, dev string, cam int, pic []byte, light, base, renew string, deadline, at time.Time) (string, ChangeAnswer) {
	var a ChangeAnswer
	if len(pic) == 0 {
		return "failed", a
	}
	mu.Lock()
	ignored := thresholds[dev].Ignore[cam]
	mu.Unlock()
	if ignored {
		return "ignored", a
	}
	if g, err := meanGrey(pic); err != nil {
		log.Printf("%s: camera %d: not a picture: %v", dev, cam, err)
		return "failed", a
	} else if g < DarkMean {
		return "dark", a
	}
	before, err := os.ReadFile(slotBase(dev, cam, base, light))
	if base == "" || errors.Is(err, os.ErrNotExist) {
		if renew != "" {
			keepBefore(dev, cam, renew, light, pic, at, "kept")
		}
		return "new", a
	}
	if err == nil {
		a, err = askChange(ctx, before, pic, time.Until(deadline), beforeName(dev, cam, base, light), false)
	}
	if err != nil {
		log.Printf("%s: camera %d: not judged: %v", dev, cam, err)
		return "unjudged", a
	}
	switch {
	case a.Unrel >= UnrelThr:
		return "unreliable", a
	case a.Score >= ChangeThr:
		return "changed", a
	}
	if renew != "" {
		keepBefore(dev, cam, renew, light, pic, at, "renewed")
	}
	return "same", a
}

// keepBefore: pic becomes the slot's "before", its file time the capture time at (the pair's first moment for the
// sun inputs), and its features warmed up
func keepBefore(dev string, cam int, slot, light string, pic []byte, at time.Time, what string) {
	p := slotBase(dev, cam, slot, light)
	if err := writeAtomic(p, pic); err != nil {
		log.Printf("%s: camera %d: the slot's before not %s: %v", dev, cam, what, err)
		return
	}
	if err := os.Chtimes(p, at, at); err != nil {
		log.Printf("%s: camera %d: the before's time not set: %v", dev, cam, err)
	}
	warmUp(dev, cam, slot, light, pic)
}

// check: POST /v1/devices/{id}/check, the body camera 0's JPEG then camera 1's (X-Cam0-Length: the first's bytes; a
// failed capture is 0 bytes), X-Slot: the slot's HHMM (UTC) for a slot check, absent off-slot, X-Taken: unix ms.
// -> {"next": <s> | -1, "checkin": <s>, "cams": [<verdict>, <verdict>]}. A leak opened here: its record waits for the
// board's next check-in like every capture (the answer's checkin 15 s brings it within 15 s; the K230 taking it before
// its DONE, DESIGN.md 5.3.30, is not built yet)
func check(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if !idRe.MatchString(id) {
		http.Error(w, "id: 12 upper-case hex digits", http.StatusBadRequest)
		return
	}
	slot := r.Header.Get("X-Slot")
	if slot != "" && !slotRe.MatchString(slot) {
		http.Error(w, "X-Slot: HHMM", http.StatusBadRequest)
		return
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, CheckMax))
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	n0, err := strconv.Atoi(r.Header.Get("X-Cam0-Length"))
	if err != nil || n0 < 0 || n0 > len(body) {
		http.Error(w, "X-Cam0-Length: camera 0's bytes of the body", http.StatusBadRequest)
		return
	}
	at := time.Now()
	if ms, err := strconv.ParseInt(r.Header.Get("X-Taken"), 10, 64); err == nil && ms > 0 {
		at = time.UnixMilli(ms)
	}
	pics := [Cameras][]byte{body[:n0], body[n0:]}
	t0 := time.Now()
	mu.Lock()
	s := series[id]
	mock, mocked := mockAnswers[id]
	mu.Unlock()
	var verdicts [Cameras]string
	var answers [Cameras]ChangeAnswer
	var msgs []map[string]string
	for cam, pic := range pics { // every check's pictures kept: real training data (5.3.30), mocked ones too
		if len(pic) > 0 {
			p := filepath.Join(mediaDir, "check", fmt.Sprintf("%s-%d-cam%d.jpg", id, at.Unix(), cam))
			if err := writeAtomic(p, pic); err != nil {
				log.Printf("%s: camera %d: the check's picture not kept: %v", id, cam, err)
			}
			// how the board took it (X-Cam<N>-Shot: profile, exposure time and gain, LED time, white balance gains
			// and the colour it measured; DESIGN.md 5.3.21 "What the board tells the server"), kept beside it
			if shot := r.Header.Get(fmt.Sprintf("X-Cam%d-Shot", cam)); shot != "" {
				log.Printf("%s: camera %d: shot %s", id, cam, shot)
				if err := writeAtomic(strings.TrimSuffix(p, ".jpg")+".shot", []byte(shot+"\n")); err != nil {
					log.Printf("%s: camera %d: the shot's details not kept: %v", id, cam, err)
				}
				if pct, ok := shotDirt(shot); ok { // the lens as the board's net judged it (lens.go)
					mu.Lock()
					msgs = append(msgs, lensAlerts(id, cam, pct, at, seen[id].SSID)...)
					mu.Unlock()
				}
			}
		}
	}
	if mocked {
		time.Sleep(time.Duration(mock.DelayMs) * time.Millisecond)
		checkin := mock.Checkin
		if checkin == 0 { // as a real answer: the device's interval, its wake mode's while one runs
			mu.Lock()
			checkin = deviceIntervalsLocked(id).Checkin
			if s := wakeModeS(id); s > 0 {
				checkin = s
			}
			mu.Unlock()
		}
		log.Printf("%s: check %s answered by the test's mock: next %d, checkin %d", id, slot, mock.Next, checkin)
		go notify(msgs)
		reply(w, map[string]any{"next": mock.Next, "checkin": checkin, "cams": [Cameras]string{"mock", "mock"}})
		return
	}
	var lights, bases [Cameras]string
	for cam, pic := range pics {
		want, renew := slot, slot
		if s != nil {
			want, renew = s.Slots[cam], "" // a follow-up: against the candidate's "before", renews nothing
		}
		lights[cam] = shotLight(r.Header.Get(fmt.Sprintf("X-Cam%d-Shot", cam)))
		bases[cam] = judgeSlot(id, cam, want, lights[cam], at)
		verdicts[cam], answers[cam] = judgeCamera(r.Context(), id, cam, pic, lights[cam], bases[cam], renew, t0.Add(CheckS*time.Second), at)
	}
	next := NoFollowUp
	mu.Lock()
	switch {
	case s == nil && (verdicts[0] == "changed" || verdicts[1] == "changed"):
		s = &Series{Start: at, Slots: bases}
		for cam := range verdicts {
			s.Cams[cam] = verdicts[cam] == "changed"
		}
		series[id] = s
		next = FollowS[0]
		log.Printf("%s: a change (scores %.3f, %.3f): follow-ups", id, answers[0].Score, answers[1].Score)
	case s != nil:
		s.Taken++
		still := false
		for cam := range verdicts {
			// "new": the light changed since the candidate and there is no "before" in this one: not judged, not gone
			still = still || (s.Cams[cam] && (verdicts[cam] == "changed" || verdicts[cam] == "new"))
		}
		if !still {
			log.Printf("%s: the change is gone at follow-up %d: no leak", id, s.Taken)
			delete(series, id)
			break
		}
		mu.Unlock()
		wet, wetCam := false, 0
		for cam := range verdicts {
			if !s.Cams[cam] || verdicts[cam] != "changed" {
				continue
			}
			before, err := os.ReadFile(slotBase(id, cam, bases[cam], lights[cam]))
			var v Verdict
			if err == nil {
				v, err = askJudge(before, pics[cam])
			}
			if err != nil {
				log.Printf("%s: camera %d: the water judge: %v", id, cam, err)
				continue
			}
			log.Printf("%s: camera %d follow-up %d: severity %.2f, inoperational %.2f", id, cam, s.Taken, v.Severity, v.Inop)
			if v.Severity >= JudgeLeak && v.Inop < JudgeInop {
				wet, wetCam = true, cam
			}
		}
		mu.Lock()
		switch {
		case wet:
			delete(series, id)
			msgs = openLeak(id, "camera change", seen[id], strings.Join(mediaIDs(id, "leak", time.Now()), ","))
			log.Printf("%s: water on camera %d: leak", id, wetCam)
		case s.Taken >= len(FollowS):
			// a change that stays as it is and is no water (an object): the slot's "before" from now on
			delete(series, id)
			for cam := range pics {
				if s.Cams[cam] && verdicts[cam] == "changed" {
					writeAtomic(slotBase(id, cam, bases[cam], lights[cam]), pics[cam])
				}
			}
			log.Printf("%s: the change stayed, no water: the new before", id)
		default:
			next = FollowS[s.Taken] - int(time.Since(s.Start).Seconds())
			next = max(next, 5)
		}
	}
	iv := deviceIntervalsLocked(id)
	ans := map[string]any{"next": next, "checkin": iv.Checkin, "cams": verdicts}
	if s := wakeModeS(id); s > 0 {
		ans["checkin"] = s
	}
	mu.Unlock()
	go notify(msgs)
	log.Printf("%s: check %s %v (%.3f, %.3f) next %v, answered in %d ms", id, slot, verdicts, answers[0].Score,
		answers[1].Score, next, time.Since(t0).Milliseconds())
	reply(w, ans)
}

// setCheckAnswer: PUT /v1/devices/{id}/check-answer {"next":<s>,"checkin":<s>,"delay_ms":<ms>}: the device's checks
// answered so until DELETE (tests/test153); checkin 5-3600 s as the firmware takes, or 0: the real answer's (the
// device's interval or its wake mode's: every test mocks so by default, tools/test-runner/harness.py), next -1 or
// 1-86400 s
func setCheckAnswer(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if !idRe.MatchString(id) {
		http.Error(w, "id: 12 upper-case hex digits", http.StatusBadRequest)
		return
	}
	mu.Lock()
	defer mu.Unlock()
	if r.Method == http.MethodDelete {
		delete(mockAnswers, id)
		log.Printf("%s: check answers judged again", id)
		reply(w, map[string]bool{"mock": false})
		return
	}
	var m MockAnswer
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 256)).Decode(&m); err != nil {
		http.Error(w, "body: "+err.Error(), http.StatusBadRequest)
		return
	}
	if m.Checkin != 0 && (m.Checkin < 5 || m.Checkin > 3600) || m.Next != NoFollowUp && (m.Next < 1 || m.Next > 86400) || m.DelayMs < 0 || m.DelayMs > 60000 {
		http.Error(w, "checkin 0 or 5-3600 s, next -1 or 1-86400 s, delay_ms 0-60000", http.StatusBadRequest)
		return
	}
	mockAnswers[id] = m
	log.Printf("%s: check answers mocked: next %d, checkin %d, delay %d ms", id, m.Next, m.Checkin, m.DelayMs)
	reply(w, m)
}

// checkRe: a kept check picture's or shot line's file name (check below: <device>-<unix s>-cam<N>.jpg / .shot)
var checkRe = regexp.MustCompile(`^([0-9A-F]{12})-(\d+)-cam(\d)\.(jpg|shot)$`)

// CheckList: at most this many in one GET /v1/devices/{id}/checks
const CheckList = 60

// CheckPicture: one camera's picture of a check as GET /v1/devices/{id}/checks lists it
type CheckPicture struct {
	Name  string `json:"name"`  // <device>-<unix s>-cam<N>.jpg: GET /v1/checks/{name}
	Taken int64  `json:"taken"` // the check's moment (unix s, X-Taken)
	Cam   int    `json:"cam"`
	Shot  string `json:"shot,omitempty"` // how the board took it (the X-Cam<N>-Shot line kept beside it)
}

// checkPictures: GET /v1/devices/{id}/checks?n=<count>: the device's newest kept check pictures (default 2: the last
// check's two cameras), newest first, with their shot lines. The bench's tests fetch the pictures they took with
// it and GET /v1/checks/{name}: from anywhere through the public name with a listed key (auth.go), not only over
// ssh to the server's disk (user 2026-12-21: "even if you leave wifi, you can run tests?")
func checkPictures(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if !idRe.MatchString(id) {
		http.Error(w, "id: 12 hex digits", http.StatusBadRequest)
		return
	}
	n := 2
	if v := r.URL.Query().Get("n"); v != "" {
		k, err := strconv.Atoi(v)
		if err != nil || k < 1 || k > CheckList {
			http.Error(w, fmt.Sprintf("n: 1-%d", CheckList), http.StatusBadRequest)
			return
		}
		n = k
	}
	ents, err := os.ReadDir(filepath.Join(mediaDir, "check"))
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	list := []CheckPicture{}
	for _, e := range ents {
		m := checkRe.FindStringSubmatch(e.Name())
		if m == nil || m[1] != id || m[4] != "jpg" {
			continue
		}
		at, _ := strconv.ParseInt(m[2], 10, 64)
		cam, _ := strconv.Atoi(m[3])
		list = append(list, CheckPicture{Name: e.Name(), Taken: at, Cam: cam})
	}
	// newest first, camera 0 before camera 1 within a check
	slices.SortFunc(list, func(a, b CheckPicture) int {
		if a.Taken != b.Taken {
			return cmp.Compare(b.Taken, a.Taken)
		}
		return cmp.Compare(a.Cam, b.Cam)
	})
	list = list[:min(len(list), n)]
	for i := range list {
		if b, err := os.ReadFile(filepath.Join(mediaDir, "check", strings.TrimSuffix(list[i].Name, ".jpg")+".shot")); err == nil {
			list[i].Shot = strings.TrimSpace(string(b))
		}
	}
	reply(w, list)
}

// checkPicture: GET /v1/checks/{name}: one kept check picture (.jpg) or its shot line (.shot)
func checkPicture(w http.ResponseWriter, r *http.Request) {
	name := r.PathValue("name")
	if !checkRe.MatchString(name) {
		http.Error(w, "name: <device>-<unix s>-cam<N>.jpg or .shot", http.StatusBadRequest)
		return
	}
	path := filepath.Join(mediaDir, "check", name)
	if _, err := os.Stat(path); err != nil {
		http.NotFound(w, r)
		return
	}
	http.ServeFile(w, r, path)
}
