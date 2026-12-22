package main

// tests/test152-server-check-pipeline (DESIGN.md 5.3.30): the board's check upload judged and answered, with the
// change service and the water judge as stand-ins whose answers each test sets

import (
	"bytes"
	"encoding/json"
	imaging "image"
	"image/jpeg"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

// jpegOf: a small uniform picture of grey level v (each test picture tells the stand-ins apart by its level)
func jpegOf(t *testing.T, v uint8) []byte {
	t.Helper()
	im := imaging.NewGray(imaging.Rect(0, 0, 64, 48))
	for i := range im.Pix {
		im.Pix[i] = v
	}
	var b bytes.Buffer
	if err := jpeg.Encode(&b, im, &jpeg.Options{Quality: 95}); err != nil {
		t.Fatal(err)
	}
	return b.Bytes()
}

// stand-ins: the change service and the water judge answer what the test sets, and count their calls
type standIns struct {
	score, unrel, severity float64
	changes, judges        int
}

func withStandIns(t *testing.T) *standIns {
	t.Helper()
	st := &standIns{}
	ch := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Warm") != "" { // a new before's features computed ahead (check.go warm): not a judgement,
			w.Write([]byte("{}")) // nothing of st read (it runs beside the test)
			return
		}
		st.changes++
		json.NewEncoder(w).Encode(ChangeAnswer{Score: st.score, Unrel: st.unrel})
	}))
	jd := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		st.judges++
		json.NewEncoder(w).Encode(Verdict{Severity: st.severity})
	}))
	t.Cleanup(ch.Close)
	t.Cleanup(jd.Close)
	changeURL, judgeURL = ch.URL, jd.URL
	return st
}

type checkAnswer struct {
	Next    int      `json:"next"`
	Checkin int      `json:"checkin"`
	Cams    []string `json:"cams"`
}

// TestShot: camera 0's shot line as the K230 sends it (job.c X-Cam<N>-Shot); camera 1 sends none in the tests
const TestShot = "profile=dark time=66.0 gain=8.00 led=270 white=100 ir=0 frames=4 mean=115 room=3 roomexp=66.0 light=45 wbr=1745 wbb=1650 seen=113/117/116"

func upload(t *testing.T, s *httptest.Server, slot string, cam0, cam1 []byte) checkAnswer {
	t.Helper()
	return uploadAt(t, s, slot, cam0, cam1, time.Now())
}

// uploadAt: a check whose pictures the board took at `taken` (X-Taken)
func uploadAt(t *testing.T, s *httptest.Server, slot string, cam0, cam1 []byte, taken time.Time) checkAnswer {
	t.Helper()
	return uploadShotAt(t, s, slot, cam0, cam1, taken, TestShot)
}

// uploadShot: a check with this shot line for camera 0
func uploadShot(t *testing.T, s *httptest.Server, slot string, cam0, cam1 []byte, shot string) checkAnswer {
	t.Helper()
	return uploadShotAt(t, s, slot, cam0, cam1, time.Now(), shot)
}

func uploadShotAt(t *testing.T, s *httptest.Server, slot string, cam0, cam1 []byte, taken time.Time, shot string) checkAnswer {
	t.Helper()
	req, _ := http.NewRequest(http.MethodPost, s.URL+"/v1/devices/"+TestID+"/check", bytes.NewReader(append(append([]byte{}, cam0...), cam1...)))
	req.Header.Set("X-Cam0-Length", strconv.Itoa(len(cam0)))
	req.Header.Set("X-Taken", strconv.FormatInt(taken.UnixMilli(), 10))
	req.Header.Set("X-Cam0-Shot", shot)
	if slot != "" {
		req.Header.Set("X-Slot", slot)
	}
	r, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Body.Close()
	if r.StatusCode != http.StatusOK {
		t.Fatalf("check: %s", r.Status)
	}
	var a checkAnswer
	if err := json.NewDecoder(r.Body).Decode(&a); err != nil {
		t.Fatal(err)
	}
	return a
}

func before(t *testing.T, cam int, slot string) []byte {
	t.Helper()
	light := "" // camera 1 sends no shot line, camera 0's TestShot has the LEDs on
	if cam == 0 {
		light = LightLed
	}
	b, _ := os.ReadFile(slotBase(TestID, cam, slot, light))
	return b
}

// TestRoomShot: the same view in the room's light, the LEDs off
const TestRoomShot = "profile=daylight time=20.0 gain=1.00 led=0 white=0 ir=0 frames=4 mean=105 room=60"

// a picture with the LEDs is compared only with one with them, one without only with one without (DESIGN.md 5.3.35)
func TestCheckComparesTheSameLight(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), nil)
	st.score = 0.99 // any comparison would be a candidate: the LEDs' shadows
	a := uploadShot(t, s, "0600", jpegOf(t, 120), nil, TestRoomShot)
	if a.Cams[0] != "new" || st.changes != 0 || a.Next != NoFollowUp {
		t.Fatalf("the room's light against the LEDs': %+v, change service asked %d times", a, st.changes)
	}
	led, _ := os.ReadFile(slotBase(TestID, 0, "0600", LightLed))
	room, _ := os.ReadFile(slotBase(TestID, 0, "0600", LightRoom))
	if !bytes.Equal(led, jpegOf(t, 100)) || !bytes.Equal(room, jpegOf(t, 120)) {
		t.Fatal("not one before for each light")
	}
	if a = upload(t, s, "0600", jpegOf(t, 100), nil); a.Cams[0] != "changed" || st.changes != 1 {
		t.Fatalf("with the LEDs again: %+v, asked %d times", a, st.changes)
	}
}

// a lit picture in a slot without a lit "before" is judged against the nearest slot's lit one, and becomes its slot's
func TestCheckLitPictureUsesAnotherSlot(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), nil)
	st.score = 0.1
	if a := upload(t, s, "1800", jpegOf(t, 110), nil); a.Cams[0] != "same" || st.changes != 1 {
		t.Fatalf("answer %+v, asked %d times", a, st.changes)
	}
	if !bytes.Equal(before(t, 0, "0600"), jpegOf(t, 100)) || !bytes.Equal(before(t, 0, "1800"), jpegOf(t, 110)) {
		t.Fatal("each slot's before is not its own picture")
	}
	uploadShot(t, s, "0600", jpegOf(t, 120), nil, TestRoomShot)
	if a := uploadShot(t, s, "1800", jpegOf(t, 120), nil, TestRoomShot); a.Cams[0] != "new" || st.changes != 1 {
		t.Fatalf("the room's light of another hour was compared: %+v", a)
	}
}

// the light changes while a candidate is followed: the candidate stays, nothing is judged across the two lights
func TestCheckLightChangesInAFollowUp(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), nil)
	st.score, st.severity = 0.99, 0.4
	upload(t, s, "0600", jpegOf(t, 150), nil)
	a := uploadShot(t, s, "", jpegOf(t, 150), nil, TestRoomShot)
	if a.Cams[0] != "new" || series[TestID] == nil || a.Next < 5 || st.judges != 0 {
		t.Fatalf("the follow-up in the other light: %+v, series %v, judge asked %d", a, series[TestID], st.judges)
	}
	upload(t, s, "", jpegOf(t, 150), nil)
	if _, open := leaks[TestID]; !open {
		t.Fatal("the next follow-up in the candidate's light found water, no leak")
	}
}

func TestCheckFirstPictureIsTheBefore(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	a := upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 110))
	if a.Next != NoFollowUp || a.Cams[0] != "new" || a.Cams[1] != "new" || a.Checkin != CheckinS {
		t.Fatalf("answer %+v", a)
	}
	if !bytes.Equal(before(t, 0, "0600"), jpegOf(t, 100)) || !bytes.Equal(before(t, 1, "0600"), jpegOf(t, 110)) {
		t.Fatal("the first pictures are not the slot's before")
	}
	if st.changes != 0 {
		t.Fatal("nothing to compare with, yet the change service was asked")
	}
}

func TestCheckLightOnlyRenewsTheSlot(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	st.score = 0.3
	a := upload(t, s, "0600", jpegOf(t, 120), jpegOf(t, 120))
	if a.Next != NoFollowUp || a.Cams[0] != "same" || a.Cams[1] != "same" {
		t.Fatalf("answer %+v", a)
	}
	if !bytes.Equal(before(t, 0, "0600"), jpegOf(t, 120)) {
		t.Fatal("the slot's before not renewed")
	}
	if before(t, 0, "1200") != nil {
		t.Fatal("another slot touched")
	}
}

func TestCheckOffSlotRenewsNothing(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	st.score = 0.2
	a := upload(t, s, "", jpegOf(t, 130), jpegOf(t, 130)) // the probe, humidity or asked: against the nearest slot
	if a.Cams[0] != "same" || st.changes != 2 {
		t.Fatalf("answer %+v, change service asked %d times", a, st.changes)
	}
	if !bytes.Equal(before(t, 0, "0600"), jpegOf(t, 100)) {
		t.Fatal("an off-slot check renewed the slot's before")
	}
}

func TestCheckCandidateFollowUpsThenObject(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	st.score = 0.99
	a := upload(t, s, "0600", jpegOf(t, 150), jpegOf(t, 100))
	if a.Next != FollowS[0] || a.Cams[0] != "changed" {
		t.Fatalf("a candidate: answer %+v", a)
	}
	if !bytes.Equal(before(t, 0, "0600"), jpegOf(t, 100)) {
		t.Fatal("a candidate renewed the before")
	}
	for k := 1; k <= len(FollowS); k++ { // each follow-up still changed, no water
		a = upload(t, s, "", jpegOf(t, 150), jpegOf(t, 100))
		if k < len(FollowS) && (a.Next < 5 || a.Next > FollowS[k]) {
			t.Fatalf("follow-up %d: next %d, want about %d", k, a.Next, FollowS[k])
		}
	}
	if a.Next != NoFollowUp || st.judges != Cameras*len(FollowS) { // the stand-in scores both cameras alike
		t.Fatalf("after the last follow-up: next %d, water judge asked %d times", a.Next, st.judges)
	}
	if !bytes.Equal(before(t, 0, "0600"), jpegOf(t, 150)) || !bytes.Equal(before(t, 1, "0600"), jpegOf(t, 100)) {
		t.Fatal("the change that stayed (no water) is not camera 0's new before")
	}
	if _, open := leaks[TestID]; open {
		t.Fatal("a leak opened without water")
	}
}

func TestCheckWaterOpensTheLeak(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	st.score = 0.99
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 150))
	st.severity = 0.4
	a := upload(t, s, "", jpegOf(t, 100), jpegOf(t, 150))
	if _, open := leaks[TestID]; !open {
		t.Fatal("water on the follow-up, no leak")
	}
	if a.Checkin != LeakModeS || a.Next != NoFollowUp {
		t.Fatalf("the leak's answer: %+v (want check-ins every %d s)", a, LeakModeS)
	}
	if q := captures[TestID]; len(q) == 0 || q[0].Kind != "leak" {
		t.Fatalf("the leak's record not waiting for the next check-in: %v", q)
	}
	if a.Cams[1] != "changed" {
		t.Fatalf("cams %v", a.Cams)
	}
}

func TestCheckChangeGoneEndsTheSeries(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	st.score = 0.99
	upload(t, s, "0600", jpegOf(t, 150), jpegOf(t, 100)) // a person passing
	st.score = 0.1
	a := upload(t, s, "", jpegOf(t, 100), jpegOf(t, 100))
	if a.Next != NoFollowUp || series[TestID] != nil || st.judges != 0 {
		t.Fatalf("answer %+v, series %v, judge asked %d", a, series[TestID], st.judges)
	}
}

func TestCheckUnusablePictures(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	if a := upload(t, s, "0600", nil, jpegOf(t, 5)); a.Cams[0] != "failed" || a.Cams[1] != "dark" || a.Next != NoFollowUp {
		t.Fatalf("no picture, a dark picture: %+v", a)
	}
	st.unrel = 0.9
	if a := upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100)); a.Cams[0] != "unreliable" {
		t.Fatalf("unreliable: %+v", a)
	}
	st.unrel = 0
	thresholds[TestID] = Thresholds{Ignore: [Cameras]bool{false, true}}
	st.score = 0.99
	if a := upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 150)); a.Cams[1] != "ignored" || a.Next != FollowS[0] {
		t.Fatalf("an ignored camera: %+v", a)
	}
}

func TestCheckWithoutChangeService(t *testing.T) {
	s := testServer(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	if a := upload(t, s, "0600", jpegOf(t, 150), jpegOf(t, 150)); a.Cams[0] != "unjudged" || a.Next != NoFollowUp {
		t.Fatalf("answer %+v", a)
	}
}

func TestCheckMockAnswer(t *testing.T) {
	s := testServer(t)
	st := withStandIns(t)
	req, _ := http.NewRequest(http.MethodPut, s.URL+"/v1/devices/"+TestID+"/check-answer", strings.NewReader(`{"next":120,"checkin":20}`))
	if r, err := http.DefaultClient.Do(req); err != nil || r.StatusCode != http.StatusOK {
		t.Fatalf("mock not set: %v %v", err, r)
	}
	if a := upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100)); a.Next != 120 || a.Checkin != 20 || st.changes != 0 {
		t.Fatalf("mocked answer %+v, change service asked %d times", a, st.changes)
	}
	req, _ = http.NewRequest(http.MethodDelete, s.URL+"/v1/devices/"+TestID+"/check-answer", nil)
	http.DefaultClient.Do(req)
	if a := upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100)); a.Cams[0] != "new" {
		t.Fatalf("judged again after DELETE: %+v", a)
	}
	req, _ = http.NewRequest(http.MethodPut, s.URL+"/v1/devices/"+TestID+"/check-answer", strings.NewReader(`{"next":0,"checkin":20}`))
	if r, _ := http.DefaultClient.Do(req); r.StatusCode != http.StatusBadRequest {
		t.Fatalf("next 0 accepted: %s", r.Status)
	}
	// checkin 0: the real answer's interval (the tests' default mock, harness.py)
	req, _ = http.NewRequest(http.MethodPut, s.URL+"/v1/devices/"+TestID+"/check-answer", strings.NewReader(`{"next":-1,"checkin":0}`))
	if r, err := http.DefaultClient.Do(req); err != nil || r.StatusCode != http.StatusOK {
		t.Fatalf("checkin 0 not taken: %v %v", err, r)
	}
	mu.Lock()
	want := deviceIntervalsLocked(TestID).Checkin
	mu.Unlock()
	if a := upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100)); a.Next != NoFollowUp || a.Checkin != want {
		t.Fatalf("mock with checkin 0: %+v, want checkin %d", a, want)
	}
}

// TestCheckShotKept: each picture's shot line (how the board took it) is kept beside it, a camera without one gets none
func TestCheckShotKept(t *testing.T) {
	s := testServer(t)
	withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 100))
	shots, _ := filepath.Glob(filepath.Join(mediaDir, "check", TestID+"-*-cam*.shot"))
	if len(shots) != 1 || !strings.HasSuffix(shots[0], "-cam0.shot") {
		t.Fatalf("shot files %v, want camera 0's only", shots)
	}
	if b, _ := os.ReadFile(shots[0]); strings.TrimSpace(string(b)) != TestShot {
		t.Fatalf("shot kept %q", b)
	}
}

func TestCheckPicturesListedAndServed(t *testing.T) {
	s := testServer(t)
	withStandIns(t)
	upload(t, s, "0600", jpegOf(t, 100), jpegOf(t, 110))
	r, err := http.Get(s.URL + "/v1/devices/" + TestID + "/checks?n=5")
	if err != nil {
		t.Fatal(err)
	}
	var list []CheckPicture
	err = json.NewDecoder(r.Body).Decode(&list)
	r.Body.Close()
	if err != nil || len(list) != 2 || list[0].Cam != 0 || list[1].Cam != 1 || list[0].Taken == 0 {
		t.Fatalf("list %+v %v", list, err)
	}
	r, err = http.Get(s.URL + "/v1/checks/" + list[1].Name)
	if err != nil {
		t.Fatal(err)
	}
	b, _ := io.ReadAll(r.Body)
	r.Body.Close()
	if r.StatusCode != http.StatusOK || !bytes.Equal(b, jpegOf(t, 110)) {
		t.Fatalf("camera 1's picture: %s, %d B", r.Status, len(b))
	}
	for _, bad := range []string{"/v1/checks/..%2Fx.jpg", "/v1/devices/" + TestID + "/checks?n=0", "/v1/checks/" + TestID + "-1-cam0.png"} {
		if r, err := http.Get(s.URL + bad); err != nil || r.StatusCode != http.StatusBadRequest {
			t.Fatalf("%s: %v %v", bad, r.Status, err)
		}
	}
}
