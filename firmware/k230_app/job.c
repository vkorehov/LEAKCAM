/*
 * The leak check (DESIGN.md 5.3.30, decided 2026-11-17): both cameras taken at the native frame, each encoded to a JPEG
 * (the video encoder, the moment in EXIF) and both uploaded to the server in one request
 * (POST /v1/devices/<id>/check: camera 0's JPEG then camera 1's, X-Cam0-Length, X-Slot for an RTC check, X-Taken,
 * X-Cam<N>-Shot: how each was taken).
 * Nothing is compared or kept on the board: the server judges both pictures before it answers, and the answer says
 * when the next pictures are due ("next", s; -1 none) and the check-in interval ("checkin"). The K230 waits for it (at
 * most ANSWER_WAIT_S after the upload's end) and hands both to the BL616 at once:
 *   DONE,<cam0>,<cam1>,n=<next s>,c=<checkin s>    each camera sent / failed (no picture) / noserver
 * A follow-up within KEEP_ON_S is taken here, the K230 kept on (a boot costs more); its DONE follows it. No server:
 * DONE,noserver,noserver,n=-1,c=-1 (the BL616 keeps its own intervals). Where to upload comes with the BL616's CHECK
 * (<why>,<device>,<host>,<port>,<slot>): the K230 checks only when asked, never at its start.
 *
 * Capture: both cameras at once (offline VICAP, the native 2592x1944; the streams run while the cameras are open,
 * vicap_cap.c), the room's light when it is enough, else the LEDs; the exposure ours (cap.h: each camera's last good
 * one, corrected when the frame is off), right in 2-3 frames (at most SETTLE; the ISP's AE took 14-40); only the light
 * probe reads the ISP's 320x240 channel. A camera that gives no frame reads "failed" (dark, out of focus and the
 * rest are judged on the server).
 *
 * The test tokens in /sdcard/leakcam/sim (the K230 console's `echo` appends, `rm` ends it; the last token counts):
 *   curve   (any camera) every grab takes all SETTLE + 1 frames and logs each one's brightness: the exposure curve
 *   mix=white / mix=ir / mix=both / mix=none   (any camera) which LED chains a lit shot uses (tests/test145: what
 *           the IR chain adds through the lenses' IR-cut filters)
 *   lit=led / lit=room   (any camera) the lighting forced: the LEDs, or the room's light alone at up to the longest
 *           exposure (tests/test144: one scene both ways)
 *   kick=<n>  (any camera) at frame n of a stream (a video, a focus / live session) each camera's exposure is set
 *           to a quarter: as if the light fell to a quarter in mid-stream, in any room; the exposure must follow back
 *           (tests/test150)
 *   tmax=<ms>  (any camera) the longest exposure time, 66-1000 (else CAP_T_LONG): the dark profile's time against
 *           gain on one view (tests/test155)
 *   target=<n>  (any camera) the metering's brightness target, 60-160 (else CAP_TARGET_DEFAULT): the settings sweep
 *   ledpct=<n>  (any camera) the white LEDs' power for a lit shot, 0-100 % (else led_percent): fill light in the
 *           settings sweep (tests/test158, DESIGN.md 5.3.21 "The KPU is the photographer")
 *   stack=<n>  (any camera) a shot's frame as the mean of n frames of the same exposure, 1-8 (else 1): less grain at
 *           a lower gain, no long-exposure shake (tests/test159, DESIGN.md 5.3.21 "Several short frames")
 *   af=<code>  (any camera) both lenses held at this focus code for the shot, 0-1023 (vcm.h; else untouched)
 *   afstep=<n>  (any camera) autofocus before the shot: the lenses step through their whole range, n codes a step
 *           (8-512; 0 or absent: none), then in quarter steps round each camera's best (n >= 32), one native frame
 *           per step, every tile's sharpness logged ("job: af cam<N> code <c> ..."); the shot at each camera's pick
 *           ("job: af cam<N> focus <c>: ...", af.h) unless `af=` holds it (DESIGN.md 5.3.31, tests/test162)
 *   afmerge=<n>  (any camera, with afstep=) the shot merged from up to n lens positions (1-3; 1 or absent: one):
 *           the lens at rest, then the positions the sweep says serve the most other detail ("job: af cam<N> stack
 *           ...", af.h af_stack), each laid onto the held frame where it is sharper ("job: af cam<N> merge ...",
 *           afmerge.h); the shot line's afs=<rest>/<code>:<blocks>... (tests/test163)
 *   grabfail  (any camera) the next check's grab fails once (the marker DIR/grabfail.done, made then; `rm` it to
 *           fail again): the program ends as after a real failed grab, the BL616 retries the check on a fresh K230
 *           (tests/test161)
 *   nomem  (any camera) the next allocation of 64 KB or more fails once (alloc.c; the marker DIR/nomem.done): the
 *           program ends on it (fail fast), the check again on a fresh K230 (tests/test161)
 */
#include "job.h"

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <math.h>
#include <time.h>
#include <unistd.h>

#include "audio.h"
#include "af.h"
#include "cap.h"
#include "focus.h"
#include "stack.h"
#include "vcm.h"
#include "wb.h"
#include "http_post.h"
#include "jpeg_hw.h"
#include "leakcam.h"
#include "led.h"
#include "media.h"
#include "ota.h"
#include "photonet.h"

#define CAMS     JOB_CAMS
#define DIR      "/sdcard/leakcam"
#define SIM_FILE DIR "/sim"

#define QUALITY        90               /* the check's JPEGs (the server's nets read them: finer than the photos' 85) */
#define ANSWER_WAIT_S  45               /* the server's answer after the upload's end at most (DESIGN.md 5.3.30: 20 s;
                                         * 45 s while the server runs on the bench PC's CPU, user 2026-11-18) */
#define CONNECT_S      20               /* the bridge's DHCP may still run */
#define KEEP_ON_S      60               /* a follow-up this soon: taken here, the K230 on (as the BL616's KEEP_ON_S) */
#define CAP_W    JOB_W                  /* the OV5647 binned mode (vicap_cap.c) */
#define CAP_H    JOB_H
#define LIT_FRAMES 2                    /* frames to pass after the LEDs went on before one is kept: a camera on a long
                                         * exposure kept its 2nd frame, exposed mostly before the light (2026-11-14:
                                         * J4's wall yellow with the LED white balance, right with the room's) */
#define WB_FIRST_FRAMES 14              /* a lit shot's frames before the kept one while a camera has no kept LED white
                                         * balance yet (wb.c learns after 12) */
#define SETTLE   20                     /* the most frames before the kept one (1.3 s at 15 fps): our exposure is
                                         * right in 3 (cap.h), each correction 3 more; the ISP's own AE took 14-40 */

/* the LEDs for a lit shot: white at full, IR off. Measured 2026-11-12 (the same scene and exposure, mean of 255):
 * room light 67 / 23 (cam0 / cam1), IR alone 68 / 25, white + IR 96 / 79: the lenses' IR-cut filters block the IR
 * chain's light, its ~1.8 W was waste (user: "do we need IR light at all?"). Back on with IR-passing lenses */
static unsigned led_percent[2] = { [LED_WHITE] = 100, [LED_IR] = 0 };
static unsigned led_ms, frames_used[JOB_CAMS];   /* the last grab: LEDs on for, frames per camera */
static unsigned tries_used[JOB_CAMS], ambient_seen[JOB_CAMS], stack_used[JOB_CAMS];
#define AF_STACK_MAX 3
static unsigned afs_n[JOB_CAMS], afs_code[JOB_CAMS][AF_STACK_MAX], afs_taken[JOB_CAMS][AF_STACK_MAX];
                                                /* the shot's merged lens positions (afmerge.h): how many (0: no
                                                 * merge asked), their codes, the blocks each later one gave */
static bool shot_lit[JOB_CAMS];                 /* the last shot: with the LEDs, or in the room's light */
static float shot_exp[JOB_CAMS];
static unsigned shot_mean[JOB_CAMS];          /* the kept frame's brightness (the grab's sparse sample, 0-255) */
static int shot_af[JOB_CAMS] = { -1, -1 };      /* its lens code (vcm.h), -1: the lens was not moved (no motor, no token) */
static float ambient_exp_seen[JOB_CAMS];       /* ... the probe's exposure (time x gain, s): its mean / this = the room's light */
static struct {                                 /* the room's light per block at the last probe (LEDs off) */
    struct flicker flk;
    int flk_rc;                                 /* 0 measured, -1 too dark, -2 no probe */
    uint8_t y[FLK_GH][FLK_GW];
    int8_t u[FLK_GH][FLK_GW], v[FLK_GH][FLK_GW];
} light_seen[JOB_CAMS];
/* the light kinds (lightmap.c, DESIGN.md 5.3.21 "Light profiles per block"): each block's at the last shot, the kind
 * whose preset the ISP got for it, the room's own (the LEDs off) and the last lit shot's (focus sessions) */
static uint8_t shot_kinds[JOB_CAMS][FLK_GH][FLK_GW];
static int shot_main = LK_DAYLIGHT, room_main = LK_DAYLIGHT, led_main = LK_DARK;
#define WB_CAL_ROUNDS 8                 /* a new LED preset: small lit frames measured until grey, at most this many: a
                                         * colour answering the gains 1:1 (the slow end of 1-1.6x, wb.c) takes 7 from
                                         * R/G 0.78 (tests/test150 host) */
static long flk_ms;                             /* the flicker probe's time */
static unsigned shot_led[2];                    /* the LED power of the last shot (% of full: white, IR; 0s: room light) */
static unsigned shot_seen[JOB_CAMS][3];       /* a lit shot's colour as wb_measure saw it (R, G, B; 0s: room light) */
static struct timespec shot_at;                 /* the last shot's moment (CLOCK_REALTIME) */
/* each camera's last good exposure (time x gain, s; cap.h): the next shot starts from it, so it is usually right at
 * once (2-3 frames with the LEDs on); and the exposure each sensor was left at (the last shot's, LEDs or room light):
 * the cameras open at it, so the light probe after a boot reads the room as the running program would (user
 * 2026-11-12, "add persistence": a cold probe at the 10 ms default read 14 where a warm one read 75). In EXP_FILE for
 * the next boot (on battery every session is a cold start), written when one moved by more than 10 % */
#define EXP_FILE "/sdcard/leakcam/exposure"
#define SENSOR(c) (JOB_CAMS + (c))              /* exposure[]: [cam] the LED shots', [SENSOR(cam)] the sensor's last */
static float exposure[2 * JOB_CAMS], exposure_saved[2 * JOB_CAMS];

static void exposure_load(void)
{
    FILE *f = fopen(EXP_FILE, "r");
    if (f) {
        if (fscanf(f, "%f %f %f %f", &exposure[0], &exposure[1], &exposure[2], &exposure[3]) < 2)
            memset(exposure, 0, sizeof(exposure));
        fclose(f);
    }
    memcpy(exposure_saved, exposure, sizeof(exposure));
}

static void exposure_keep(void)
{
    bool moved = false;
    for (int i = 0; i < 2 * JOB_CAMS; i++)
        if (exposure[i] > 0 && (exposure_saved[i] <= 0 || fabsf(exposure[i] / exposure_saved[i] - 1.0f) > 0.10f))
            moved = true;
    if (!moved)
        return;
    FILE *f = fopen(EXP_FILE, "w");
    if (!f)
        return;
    fprintf(f, "%f %f %f %f\n", exposure[0], exposure[1], exposure[2], exposure[3]);
    fclose(f);
    memcpy(exposure_saved, exposure, sizeof(exposure));
}

static void sim_curve(void);
static long since_ms(const struct timespec *t0);
static int sim_lit;                             /* `lit=led` 1, `lit=room` -1, else 0: the lighting forced */
static int sim_af = -1;                         /* `af=<code>`: both lenses held there for the shot; -1: untouched */
static unsigned sim_afmerge = 1;                /* `afmerge=<n>`: lens positions merged into the shot (afmerge.h), 1-3; 1: one */
static unsigned sim_afstep;                     /* `afstep=<n>`: the focus sweep before the shot, n codes a step; 0: none */
#define AF_SETTLE     2                         /* frames after a lens step before one is scored: the coil settles in
                                                 * ~15 ms, the frame in flight was exposed during the move */
#define AF_REST       4                         /* more frames after a move by the rest (vcm.h): the frames queued while
                                                 * the lens fell and rose were scored as the new position (after the
                                                 * jump from the last coarse position down to the first fine one:
                                                 * every tile 0.1, or the last position's score again, tests/test162
                                                 * 2026-12-20) */
#define AF_REST_MS    300                       /* the same wait where no frames are counted (`af=`) */
static unsigned sim_stack = 1;                  /* `stack=<n>`: frames averaged per shot (stack.h) */
static bool sim_grabfail;                       /* `grabfail`: the next check's grab fails once */
static bool sim_nomem;                          /* `nomem`: the next big allocation fails once (alloc.c) */
static unsigned sim_pct[2];                     /* `mix=white|ir|none`: the chains for this shot (else led_percent) */

/* a stream starts: its frames counted from here, the test's exposure kick armed (`kick=<n>`, sim_curve) */
static void stream_begin(struct cap_cam *c, int n)
{
    for (int i = 0; i < n; i++)
        c[i].follow_n = c[i].follows = 0;
}

/* ... and ends: where the exposures went (the next shot starts from them), what the following did */
static void stream_end(struct cap_cam *c, int n, bool leds);
static bool sim_mix;

/* every kept frame of a shot: a lit one measured for the LEDs' white balance first (wb.c wb_measure), then the
 * caller's */
struct lit_tap {
    cap_frame_fn fn;
    void *ctx;
};

/* the picture's brightness per block of the light map (a sparse sample): the colour shifts' scale */
static void frame_blocks(const uint8_t *y, unsigned w, unsigned h, unsigned stride, uint8_t out[FLK_GH][FLK_GW])
{
    unsigned step = w >= 1280 ? 16 : 4;
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            unsigned sum = 0, n = 0;
            for (unsigned yy = r * h / FLK_GH; yy < (r + 1) * h / FLK_GH; yy += step)
                for (unsigned x = c * w / FLK_GW; x < (c + 1) * w / FLK_GW; x += step, n++)
                    sum += y[yy * stride + x];
            out[r][c] = (uint8_t)(n ? sum / n : 0);
        }
}

static void lit_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                      void *ctx)
{
    const struct lit_tap *t = ctx;
    memset(shot_seen[c->slot], 0, sizeof(shot_seen[c->slot]));
    if (shot_lit[c->slot])
        wb_measure(y, uv, c->fw, c->fh, stride, shot_seen[c->slot]);
    /* the blocks in another kind of light than the ISP's preset: their colour moved to their own kind's preset on the
     * UV plane before the JPEG (lightmap.c; mapped uncached: the encoder reads these bytes) */
    uint16_t g[LK_KINDS][2];
    bool have[LK_KINDS];
    uint8_t by[FLK_GH][FLK_GW];
    float du[FLK_GH][FLK_GW], dv[FLK_GH][FLK_GW];
    wb_table(g, have);
    frame_blocks(y, c->fw, c->fh, stride, by);
    light_shifts(shot_kinds[c->slot], (enum light_kind)shot_main, g, have, by, du, dv);
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    if (light_apply((uint8_t *)uv, c->fw, c->fh, stride, du, dv))
        logmsg("job: cam%u colour per block (main %s) in %ld ms", c->slot, light_kind_name(shot_main), since_ms(&ts));
    if (t->fn)
        t->fn(c, y, uv, stride, frame, t->ctx);
}

/* a calibration frame: only measured (wb.c pulls the LED preset towards grey) */
static void wb_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                     void *ctx)
{
    (void)frame;
    (void)ctx;
    wb_measure(y, uv, c->fw, c->fh, stride, shot_seen[c->slot]);
}

/* each camera's blocks' kinds from the last probe; the kind lighting most of both pictures: the most blocks, ties to
 * the brighter. In the room's light (leds false) a dark block takes the main kind (no LEDs: no LED preset for it) */
static uint16_t shot_lamp[JOB_CAMS];            /* each camera's lamps in view at the last probe (the shot line's lamp=) */
/* the photographer net's judgement of each camera's last probe (photonet.h; user 2026-12-20: "do damn light
 * judging", "and white balance and exposure"): logged and sent with the picture, the rules still set the shot */
_Static_assert(CAP_RGB_W == PN_W && CAP_RGB_H == PN_H, "the probe's RGB frame is the net's input");
static uint8_t net_rgb[JOB_CAMS][3 * PN_W * PN_H];
static struct photonet_out net_seen[JOB_CAMS];
static int net_rc[JOB_CAMS] = { -1, -1 };       /* 0: net_seen holds this probe's answer */
/* the net's answer as the shot line's letters, 9 blocks row by row each: white-balance kind (PN_WB_LETTERS),
 * exposure profile (PN_EXP_LETTERS), facing (0 none, 1 partial, 2 full) */
static void net_text(const struct photonet_out *o, char *wb, char *ex, char *fc)
{
    for (int b = 0; b < PN_BLOCKS; b++) {
        wb[b] = PN_WB_LETTERS[o->wb[b]];
        ex[b] = PN_EXP_LETTERS[o->exposure[b]];
        fc[b] = (char)('0' + o->facing[b]);
    }
    wb[PN_BLOCKS] = ex[PN_BLOCKS] = fc[PN_BLOCKS] = 0;
}

static unsigned probe_gains[2];                 /* the white balance's red, blue gains during the last probe (wb_now) */

static int kinds_main(const struct cap_cam *cams, int n, bool leds, uint8_t kinds[JOB_CAMS][FLK_GH][FLK_GW])
{
    unsigned cnt[LK_KINDS] = { 0 }, sum[LK_KINDS] = { 0 };
    for (int i = 0; i < n; i++) {
        unsigned s = cams[i].slot;
        struct light_probe p;
        memcpy(p.y, light_seen[s].y, sizeof(p.y));
        memcpy(p.u, light_seen[s].u, sizeof(p.u));
        memcpy(p.v, light_seen[s].v, sizeof(p.v));
        p.exp = light_seen[s].flk_rc == -2 ? 0 : ambient_exp_seen[s];  /* no probe: every block dark */
        p.gain_r = (uint16_t)probe_gains[0];    /* the gains the probe ran under: the last shot's kind's */
        p.gain_b = (uint16_t)probe_gains[1];
        p.flk = light_seen[s].flk;
        p.flk_rc = light_seen[s].flk_rc;
        light_kinds(&p, leds, kinds[s]);
        for (int r = 0; r < FLK_GH; r++)
            for (int c = 0; c < FLK_GW; c++)
                if ((leds || kinds[s][r][c] != LK_DARK) && !((cams[i].lamp_mask >> (r * FLK_GW + c)) & 1u)) {
                    /* a lamp in view (vicap_cap.c lamp_mask) is not the room's light colour: not counted */
                    cnt[kinds[s][r][c]]++;
                    sum[kinds[s][r][c]] += p.y[r][c];
                }
    }
    int best = -1;
    for (int k = 0; k < LK_KINDS; k++)
        if (cnt[k] && (best < 0 || cnt[k] > cnt[best] || (cnt[k] == cnt[best] && sum[k] > sum[best])))
            best = k;
    if (best < 0)
        best = leds ? LK_DARK : LK_DAYLIGHT;
    for (int i = 0; i < n && !leds; i++)
        for (int r = 0; r < FLK_GH; r++)
            for (int c = 0; c < FLK_GW; c++)
                if (kinds[cams[i].slot][r][c] == LK_DARK)
                    kinds[cams[i].slot][r][c] = (uint8_t)best;
    return best;
}

/* the focus sweep's frame (the test token `afstep=`): every tile's sharpness (focus.h, x 100) at this camera's lens
 * code (ctx: the codes by slot), kept for the pick (af.h) and logged to one decimal (a dim view's scores are 0-10: whole
 * numbers hid the curve, tests/test162 2026-12-20), one line per camera and step */
static void af_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                     void *ctx)
{
    (void)uv;
    (void)frame;
    char line[600];
    size_t k = 0;
    unsigned tiles = focus_ntiles(c->fw, c->fh), scored = 0, code = ((const unsigned *)ctx)[c->slot];
    double sum = 0;
    for (unsigned i = 0; i < tiles && k < sizeof(line) - 8; i++) {
        unsigned one = 0;
        double v = focus_tiles(y, stride, c->fw, c->fh, i, 1, 1, &one) * 100;
        sum += v;
        scored += one;
        if (one)
            af_add(c->slot, code, i, (float)v);
        k += (size_t)snprintf(line + k, sizeof(line) - k, one ? "%.1f " : "- ", v);
    }
    logmsg("job: af cam%u code %u score %.1f: %s", c->slot, code, scored ? sum / scored : 0, line);
}

/* one step of the focus sweep: each camera's lens to its code (at[slot]), the coil settled, one frame scored. A
 * camera without a motor shows the same scores at every code */
static int af_step(struct cap_cam *cams, int n, unsigned *at)
{
    unsigned wait = AF_SETTLE;
    for (int i = 0; i < n; i++)
        if (vcm_set(cams[i].slot, at[cams[i].slot]) == 1)  /* -1, no motor: said once by vcm.c, its scores stay flat */
            wait = AF_SETTLE + AF_REST;
    cap_light_frames = wait;
    int rc = cap_grab_all(cams, n, 0, SETTLE + wait, CAP_FRAME_TIMEOUT_MS);
    return rc ? rc : cap_release_all(cams, n, af_frame, at);
}

/* Light first, LEDs only when it is too dark (user 2026-11-12: "currently you are flashing even if light already
 * present"): one frame with the LEDs off says what the room's light gives at the exposure in use; when the target
 * needs at most CAP_AMBIENT_MAX the shot is taken in it, the LEDs stay off, else with the LEDs at the last good LED
 * exposure. Any camera too dark: the LEDs for both (they light both). shot_lit[] says which, the history follows it */
static int grab_lit(struct cap_cam *cams, int n, cap_frame_fn fn, void *ctx, unsigned more, unsigned more_ms)
{
    sim_curve();
    for (int i = 0; i < n; i++) {
        shot_af[cams[i].slot] = -1;
        if (sim_af < 0)
            continue;
        int v = vcm_set(cams[i].slot, (unsigned)sim_af);
        if (v < 0)
            logmsg("job: af=%d: cam%u has no focus motor", sim_af, cams[i].slot);
        else
            shot_af[cams[i].slot] = sim_af;
        if (v == 1)
            usleep(AF_REST_MS * 1000);          /* the lens fell and rose: landed before the first frame counts */
    }
    struct timespec t0, t1;
    for (int i = 0; i < n; i++)
        cams[i].probe_rgb = net_rgb[cams[i].slot];
    wb_now(&probe_gains[0], &probe_gains[1]);  /* the probe frame comes out under these (lightmap.c divides them out) */
    bool probed = cap_ambient(cams, n, CAP_FRAME_TIMEOUT_MS) == 0;
    /* the room's flicker with the LEDs still off (DESIGN.md 5.3.21 "Flicker"): 2 frames at 2 ms x 8 */
    struct timespec tf;
    clock_gettime(CLOCK_MONOTONIC, &tf);
    /* skipped when the light probe already says it is too dark: the flicker frames' brightness is the probe's scaled
     * by the exposures (2026-11-18, the dark room: 332-628 ms for "dark", a long frame still in flight first) */
    bool lit_room = false;
    for (int i = 0; i < n; i++)
        if (cams[i].ambient_exp > 0 &&
            cams[i].ambient * (CAP_FLK_T * CAP_FLK_G) / cams[i].ambient_exp >= (float)FLK_DARK)
            lit_room = true;
    for (int i = 0; i < n; i++) {
        memset(&cams[i].flk, 0, sizeof(cams[i].flk));
        cams[i].flk_rc = -1;
    }
    if (probed && lit_room && cap_flicker(cams, n, CAP_FRAME_TIMEOUT_MS) != 0)
        logmsg("job: flicker: no frames");
    flk_ms = since_ms(&tf);
    for (int i = 0; i < n; i++) {
        unsigned s = cams[i].slot;
        light_seen[s].flk = cams[i].flk;
        light_seen[s].flk_rc = probed ? cams[i].flk_rc : -2;
        shot_lamp[s] = probed ? cams[i].lamp_mask : 0;
        memcpy(light_seen[s].y, cams[i].blk_y, sizeof(light_seen[s].y));
        memcpy(light_seen[s].u, cams[i].blk_u, sizeof(light_seen[s].u));
        memcpy(light_seen[s].v, cams[i].blk_v, sizeof(light_seen[s].v));
        logmsg("job: flicker: cam%u %s %.0f Hz %.1f %% (mean %u%s) in %ld ms", s,
               light_seen[s].flk_rc ? "dark" : cams[i].flk.hz > 0 ? "flicker" : "steady", cams[i].flk.hz,
               cams[i].flk.strength, cams[i].flk.mean, lit_room ? "" : ", skipped: the probe was dark", flk_ms);
    }
    /* the photographer net on each probe frame: the light's own colour (the gains divided out) at one exposure */
    /* not for a video (more > 0): its two stream pools leave the media memory no room for the model (2.7 MB; FATAL
     * out of memory at the model's load when the leak record's video started, 2026-12-20 tests/test164 HISTORY) */
    int net_up = probed && !more ? photonet_load() : -1;
    mem_note("job: net loaded");
    for (int i = 0; i < n; i++) {
        unsigned s = cams[i].slot;
        net_rc[s] = -1;
        if (net_up != 0)
            continue;
        photonet_input(net_rgb[s], probe_gains[0], probe_gains[1], cams[i].ambient_exp);
        net_rc[s] = photonet_run(net_rgb[s], &net_seen[s]);
        if (net_rc[s] != 0) {
            logmsg("job: net cam%u: FAILED", s);
            continue;
        }
        char wb[PN_BLOCKS + 1], ex[PN_BLOCKS + 1], fc[PN_BLOCKS + 1];
        net_text(&net_seen[s], wb, ex, fc);
        logmsg("job: net cam%u: white balance %s, exposure %s, facing %s, LEDs %u %% (%u us)", s, wb, ex, fc,
               net_seen[s].led, net_seen[s].us);
    }
    if (probed && !more && net_up != 0)
        logmsg("job: net: not loaded");
    photonet_unload();          /* its MMZ back before the pictures and a leak's video (photonet.h) */
    mem_note("job: net unloaded");
    bool leds = sim_lit ? sim_lit > 0 : cap_curve || !probed;   /* no probe frame: the safe way, lit */
    for (int i = 0; i < n && !leds; i++) {
        unsigned m = cams[i].ambient;
        float need = m < CAP_BLACK ? 1e9f : cams[i].ambient_exp * powf((float)CAP_TARGET / (float)m, 2.0f);
        if (need > CAP_AMBIENT_MAX && sim_lit >= 0)
            leds = true;
        else                                    /* the room's light: this exposure, corrected by the grab */
            cams[i].exp = need < CAP_T_MAX * CAP_G_MAX ? need : CAP_T_MAX * CAP_G_MAX;
    }
    for (int i = 0; i < n; i++) {
        ambient_seen[cams[i].slot] = cams[i].ambient;
        ambient_exp_seen[cams[i].slot] = cams[i].ambient_exp;
        if (leds)
            cams[i].exp = exposure[cams[i].slot];
    }
    clock_gettime(CLOCK_MONOTONIC, &t0);
    const unsigned *pct = sim_mix ? sim_pct : led_percent;
    shot_led[LED_WHITE] = leds ? pct[LED_WHITE] : 0;
    shot_led[LED_IR] = leds ? pct[LED_IR] : 0;
    if (leds && led_set(true, pct, 0) < 0)
        logmsg("job: LEDs not on: the shot without full illumination");
    /* the white balance: the preset of the kind lighting most of the picture (lightmap.c), on both cameras from the
     * first frame (wb.c); the other blocks moved to their own kind's in lit_frame */
    uint8_t room_kinds[JOB_CAMS][FLK_GH][FLK_GW];
    room_main = kinds_main(cams, n, false, room_kinds);
    if (leds)
        shot_main = led_main = kinds_main(cams, n, true, shot_kinds);
    else
        shot_main = room_main, memcpy(shot_kinds, room_kinds, sizeof(shot_kinds));
    /* what the kinds came from, every grab (videos have no shot line: test150 2026-11-19, a video in the 100 % dark
     * room took "dim" where its check took "dark", and nothing said why) */
    for (int i = 0; i < n; i++) {
        unsigned s = cams[i].slot, ymax = 0;
        char map[FLK_GH * FLK_GW + 1];
        for (int b = 0; b < FLK_GH * FLK_GW; b++) {
            unsigned y = light_seen[s].y[b / FLK_GW][b % FLK_GW];
            ymax = y > ymax ? y : ymax;
            map[b] = LK_LETTERS[shot_kinds[s][b / FLK_GW][b % FLK_GW] % LK_KINDS];
        }
        map[FLK_GH * FLK_GW] = 0;
        logmsg("job: light cam%u: probe %.1f ms (flicker rc %d), brightest block %u, kinds %s, lamps %03x, main %s", s,
               ambient_exp_seen[s] * 1000, light_seen[s].flk_rc, ymax, map, cams[i].lamp_mask,
               light_kind_name(shot_main));
    }
    wb_kind(shot_main);
    int rc = 0, rounds = 0;
    if (leds && !wb_known()) {                  /* no preset for this kind yet: frames for the automatic to settle and
                                                 * be learnt this once (small frames: cheap) */
        cap_light_frames = WB_FIRST_FRAMES;
        rc = cap_grab_all(cams, n, 1, SETTLE + WB_FIRST_FRAMES, CAP_FRAME_TIMEOUT_MS);
        if (rc == 0)
            rc = cap_release_all(cams, n, NULL, NULL);
        if (rc == 0 && !wb_known())
            wb_take();                          /* not settled in time: the calibration starts from its last gains */
    }
    /* a new LED preset calibrated to grey before the picture (wb.c wb_measure; user 2026-11-19: "produce another white
     * balance calibration for dark profile"): small lit frames, each LIT_FRAMES after the last one measured, so the
     * moved gains are in it */
    wb_moved();
    while (leds && rc == 0 && wb_calibrating() && rounds < WB_CAL_ROUNDS) {
        cap_light_frames = LIT_FRAMES;
        rc = cap_grab_all(cams, n, 1, SETTLE, CAP_FRAME_TIMEOUT_MS);
        if (rc == 0)
            rc = cap_release_all(cams, n, wb_frame, NULL);
        rounds++;
        if (!wb_moved())
            break;
    }
    if (leds)
        logmsg("job: white balance %s: %d calibration rounds%s", light_kind_name(shot_main), rounds,
               wb_calibrating() ? ", not grey yet" : "");
    /* the focus sweep (`afstep=`): every position of the whole range scored, then (steps of 32 or more) the quarter
     * steps round each camera's own best one; the shot at each camera's pick (af.h), or at `af=` when given */
    unsigned at[JOB_CAMS] = { 0, 0 };
    if (sim_afstep)
        af_reset();
    for (unsigned code = 0; sim_afstep && rc == 0 && code <= VCM_CODE_MAX; code += sim_afstep) {
        at[0] = at[1] = code;
        rc = af_step(cams, n, at);
    }
    unsigned top[JOB_CAMS] = { 0, 0 }, sharp, detail;
    for (int i = 0; i < n && sim_afstep; i++)
        if (af_pick(cams[i].slot, &top[cams[i].slot], &sharp, &detail) != 0)
            top[cams[i].slot] = 0;
    for (int q = -3; sim_afstep >= 32 && rc == 0 && q <= 3; q++) {
        if (!q)
            continue;
        for (unsigned s = 0; s < JOB_CAMS; s++) {
            int c = (int)top[s] + q * (int)sim_afstep / 4;
            at[s] = c < 0 ? 0 : c > VCM_CODE_MAX ? VCM_CODE_MAX : (unsigned)c;
        }
        rc = af_step(cams, n, at);
    }
    unsigned af_wait = AF_SETTLE;
    for (unsigned s = 0; s < JOB_CAMS; s++)
        afs_n[s] = 0;
    for (int i = 0; i < n && sim_afstep; i++) {
        unsigned s = cams[i].slot, code = 0;
        if (sim_af >= 0)
            code = (unsigned)sim_af;
        else if (sim_afmerge > 1 && (afs_n[s] = af_stack(s, afs_code[s], sim_afmerge)) > 0) {
            /* surfaces first (DESIGN.md 5.3.31): the shot with the lens at rest, the nearer positions merged in below */
            code = afs_code[s][0];
            char list[40];
            int k = 0;
            for (unsigned j = 0; j < afs_n[s]; j++)
                k += snprintf(list + k, sizeof(list) - (size_t)k, "%s%u", j ? " " : "", afs_code[s][j]);
            logmsg("job: af cam%u stack %s", s, list);
        } else if (af_pick(s, &code, &sharp, &detail) == 0)
            logmsg("job: af cam%u focus %u: %u of %u tiles with detail sharp", s, code, sharp, detail);
        else
            logmsg("job: af cam%u focus 0: no tile with detail, the lens at rest", s);
        int v = vcm_set(s, code);
        if (v >= 0)
            shot_af[s] = (int)code;
        if (v == 1)
            af_wait = AF_SETTLE + AF_REST;
    }
    cap_light_frames = leds ? LIT_FRAMES : 0;
    if (sim_afstep && af_wait > cap_light_frames)
        cap_light_frames = af_wait;
    if (rc == 0)
        rc = cap_grab_all(cams, n, 0, SETTLE + cap_light_frames, CAP_FRAME_TIMEOUT_MS);
    /* the frames after it, the LEDs still on (a video: its own frames); a failure keeps the shot: the held frame is
     * the mean of the frames stacked so far (a failed grab closes and reopens the cameras, and that reopen crashed the
     * kernel, 2026-11-19 test159) */
    if (rc == 0 && sim_stack > 1 && !more && cap_stack_all(cams, n, sim_stack, CAP_FRAME_TIMEOUT_MS) != 0)
        logmsg("job: stacking stopped: cam0 %u, cam1 %u of %u frames", cams[0].stacked, n > 1 ? cams[1].stacked : 0,
               sim_stack);
    /* the focus merge (`afmerge=`), a camera at a time: its rest frame copied out of the video buffers, its lens to
     * each further position, that frame laid onto the copy where it is sharper, the copy back into a frame; the LEDs
     * as they are. A failed step keeps what was merged so far (at least the rest shot) */
    for (int i = 0; rc == 0 && !more && i < n; i++) {
        unsigned s = cams[i].slot;
        if (afs_n[s] < 2)
            continue;
        if (cap_focus_begin(cams, i) != 0) {
            logmsg("job: af cam%u merge: not started, the rest shot alone", s);
            continue;
        }
        for (unsigned j = 1; j < afs_n[s]; j++) {
            float fit[3] = { 0 };
            unsigned taken = 0;
            struct timespec m0, m1;
            clock_gettime(CLOCK_MONOTONIC, &m0);
            int v = vcm_set(s, afs_code[s][j]), mr = -1;
            /* the picture grows with the lens code: +0.7 % at 256, +3.7 % at 384, +7.1 % at 512 (2026-12-20, both
             * modules); afmerge searches 6 % round this */
            if (v >= 0)
                mr = cap_focus_add(cams, i, j, v == 1 ? AF_SETTLE + AF_REST : AF_SETTLE,
                                   afs_code[s][j] > 230 ? 1 + 0.00025f * (float)(afs_code[s][j] - 230) : 1, &taken, fit,
                                   CAP_FRAME_TIMEOUT_MS);
            clock_gettime(CLOCK_MONOTONIC, &m1);
            afs_taken[s][j] = taken;
            logmsg("job: af cam%u merge %u: code %u, %u blocks taken, scale %.4f shift %.1f %.1f%s (%ld ms)", s, j,
                   afs_code[s][j], taken, (double)fit[0], (double)fit[1], (double)fit[2], mr ? ", FAILED" : "",
                   (long)((m1.tv_sec - m0.tv_sec) * 1000 + (m1.tv_nsec - m0.tv_nsec) / 1000000));
        }
        if (cap_focus_end(cams, i, CAP_FRAME_TIMEOUT_MS) != 0)
            logmsg("job: af cam%u merge: no frame for the merged picture: no picture of this camera", s);
    }
    cap_light_frames = 0;
    if (leds && !more) {
        led_set(false, pct, 0);                 /* before the frames are worked on (a native JPEG: ~1 s) */
        wb_kind(room_main);
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    clock_gettime(CLOCK_REALTIME, &shot_at);    /* the moment, for the pictures' X-Taken and EXIF */
    led_ms = leds ? (unsigned)((t1.tv_sec - t0.tv_sec) * 1000 + (t1.tv_nsec - t0.tv_nsec) / 1000000) : 0;
    for (int i = 0; i < n; i++) {
        frames_used[cams[i].slot] = cams[i].frames;
        tries_used[cams[i].slot] = cams[i].tries;
        stack_used[cams[i].slot] = cams[i].stacked;
        shot_lit[cams[i].slot] = leds;
        shot_exp[cams[i].slot] = cams[i].exp;
        shot_mean[cams[i].slot] = cams[i].mean;
        if (rc == 0 && leds)
            exposure[cams[i].slot] = cams[i].exp;   /* the LED exposure: the next lit shot starts from it */
        if (rc == 0)
            exposure[SENSOR(cams[i].slot)] = cams[i].exp;   /* where the sensor stays: the next probe's */
        if (cap_curve) {                        /* the test's curve: every frame's brightness */
            char t[3 * 64 + 1];
            size_t k = 0;
            for (unsigned f = 0; f < cams[i].frames && f < sizeof(cams[i].trace); f++)
                k += (size_t)snprintf(t + k, sizeof(t) - k, "%u ", cams[i].trace[f]);
            logmsg("job: curve cam%u: %s", cams[i].slot, t);
        }
    }
    if (rc == 0) {
        exposure_keep();
        wb_keep();
    }
    struct lit_tap tap = {fn, ctx};
    if (cap_release_all(cams, n, rc == 0 ? lit_frame : NULL, &tap) != 0)
        rc = -1;
    if (rc == 0 && leds)
        wb_keep();                              /* the LEDs' gains the frames moved (wb_measure) */
    if (more && rc == 0) {                      /* a video: the frames after the first, lit the same way */
        stream_begin(cams, n);
        rc = cap_stream(cams, n, more, more_ms, 0, fn, ctx, CAP_FRAME_TIMEOUT_MS);
        stream_end(cams, n, leds);
    }
    if (leds && more) {
        led_set(false, pct, 0);
        wb_kind(room_main);
    }
    if (more)
        wb_keep();                              /* a video's frames taught a missing white balance preset, moved the room's */
    return rc;
}

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static unsigned pending;                /* CHECKs asked and not yet taken */
static char result[48];
static bool result_ready;
static struct ask { char why[12], dev[16], host[40], port[8], slot[8]; } asked;   /* the last CHECK's (mu) */
static uint8_t *jpg[CAMS];              /* this check's pictures (check_frame), NULL: none */
static size_t jlen[CAMS];

/* the test token `curve` in the scene file: every grab takes all SETTLE + 1 frames and logs each frame's brightness
 * (the brightness after the LEDs went on, at the stored exposure: for tuning cap.h's CAP_*); off without it */
static void sim_curve(void)
{
    char buf[256] = { 0 };
    int fd = open(SIM_FILE, O_RDONLY);
    if (fd >= 0) {
        off_t end = lseek(fd, 0, SEEK_END);     /* the newest tokens: the console's echo appends */
        lseek(fd, end > (off_t)sizeof(buf) - 1 ? end - (off_t)sizeof(buf) + 1 : 0, SEEK_SET);
        ssize_t n = read(fd, buf, sizeof(buf) - 1);
        close(fd);
        /* the image's file (revision.txt) holds a NUL near its start: strstr() stopped there and a token after it in a
         * short file was never seen (2026-11-20, tests/test161: grabfail written, read back, never fired) */
        for (ssize_t i = 0; i < n; i++)
            if (!buf[i])
                buf[i] = ' ';
    }
    cap_curve = strstr(buf, "curve") != NULL;
    sim_grabfail = strstr(buf, "grabfail") != NULL;
    sim_nomem = strstr(buf, "nomem") != NULL;
    const char *l = NULL;
    for (const char *q = buf; (q = strstr(q, "lit=")) != NULL; q++)
        l = q;                                  /* the last one counts */
    sim_lit = !l ? 0 : !strncmp(l + 4, "led", 3) ? 1 : !strncmp(l + 4, "room", 4) ? -1 : 0;
    const char *x = NULL;
    for (const char *q = buf; (q = strstr(q, "mix=")) != NULL; q++)
        x = q;
    sim_mix = x != NULL;
    sim_pct[LED_WHITE] = x && (!strncmp(x + 4, "white", 5) || !strncmp(x + 4, "both", 4)) ? 100 : 0;
    sim_pct[LED_IR] = x && (!strncmp(x + 4, "ir", 2) || !strncmp(x + 4, "both", 4)) ? 100 : 0;
    const char *d = NULL;
    for (const char *q = buf; (q = strstr(q, "kick=")) != NULL; q++)
        d = q;
    cap_kick_frame = d ? (unsigned)strtoul(d + 5, NULL, 10) : 0;
    const char *e = NULL;
    for (const char *q = buf; (q = strstr(q, "tmax=")) != NULL; q++)
        e = q;
    float t = e ? strtof(e + 5, NULL) / 1000.0f : CAP_T_LONG;
    cap_t_max = t < CAP_T_FRAME ? CAP_T_FRAME : t > CAP_T_TOP ? CAP_T_TOP : t;
    const char *g = NULL;
    for (const char *q = buf; (q = strstr(q, "target=")) != NULL; q++)
        g = q;
    unsigned tg = g ? (unsigned)strtoul(g + 7, NULL, 10) : CAP_TARGET_DEFAULT;
    cap_target = tg < 60 ? 60 : tg > 160 ? 160 : tg;
    const char *p = NULL;
    for (const char *q = buf; (q = strstr(q, "ledpct=")) != NULL; q++)
        p = q;
    if (p) {                                    /* the white chain at that power, the IR chain as mix= says */
        unsigned v = (unsigned)strtoul(p + 7, NULL, 10);
        sim_pct[LED_WHITE] = v > 100 ? 100 : v;
        if (!sim_mix)
            sim_pct[LED_IR] = led_percent[LED_IR];
        sim_mix = true;
    }
    const char *k = NULL;
    for (const char *q = buf; (q = strstr(q, "stack=")) != NULL; q++)
        k = q;
    unsigned st = k ? (unsigned)strtoul(k + 6, NULL, 10) : 1;
    sim_stack = st < 1 ? 1 : st > STACK_MAX ? STACK_MAX : st;
    const char *w = NULL;
    for (const char *q = buf; (q = strstr(q, "afstep=")) != NULL; q++)
        w = q;
    unsigned ws = w ? (unsigned)strtoul(w + 7, NULL, 10) : 0;
    sim_afstep = !ws ? 0 : ws < 8 ? 8 : ws > 512 ? 512 : ws;
    const char *fs = NULL;
    for (const char *q = buf; (q = strstr(q, "afmerge=")) != NULL; q++)
        fs = q;
    unsigned fn = fs ? (unsigned)strtoul(fs + 8, NULL, 10) : 1;
    sim_afmerge = fn < 1 ? 1 : fn > AF_STACK_MAX ? AF_STACK_MAX : fn;
    const char *a = NULL;
    for (const char *q = buf; (q = strstr(q, "af=")) != NULL; q++)
        a = q;
    long af = a ? strtol(a + 3, NULL, 10) : -1;
    sim_af = af < 0 ? -1 : af > VCM_CODE_MAX ? VCM_CODE_MAX : (int)af;
}

/* The cameras stay open for the program's life: VICAP init/deinit per check left threads and kernel heap behind
 * (2026-11-12: 36 threads and 1.87 of ~7.3 MB kernel heap left after ~20 checks, then the job hung; cam_shot never
 * showed it, its process ends after one picture). A check only starts and stops the stream. A failed grab ends the
 * program (fatal): closing and opening them again lost ~4.3 KB of the kernel heap a time inside RT-Smart's objects
 * for Canaan's locks (futexes, mutexes: freed only at the program's exit) and broke it up, after 7-12 reopens no
 * JPEG memory and no threads (tests/test160); the BL616 retries the check on a fresh K230 (user 2026-11-19, decided:
 * "lets just exit program", DESIGN.md 5.3.30). */
static struct cap_cam cams[CAMS];
static int ncams = -1;                  /* open: 0..CAMS (the cameras that answered); -1: to open */

static void mic_first(void)
{
    audio_open();
}

static int open_cams(void)
{
    static bool loaded;
    if (!loaded) {
        exposure_load();
        wb_load();
        loaded = true;
    }
    memset(cams, 0, sizeof(cams));
    for (int i = 0; i < CAMS; i++) {
        cams[i].node = (unsigned)i;
        cams[i].exp = exposure[SENSOR(i)];
    }
    /* the microphone right after the VB init, before the camera pipelines (cap.h cap_vb_up: its kernel threads need
     * two 320 KB blocks of the kernel heap); the codec's ~2 s power-up still runs beside the cameras' start and the
     * check, so a video's sound starts with its pictures (test148) */
    cap_vb_up = mic_first;
    int rc = cap_open_all(cams, CAMS, CAP_W, CAP_H);
    cap_vb_up = NULL;
    if (rc == 0)
        return CAMS;
    audio_close();                      /* before the VB exit */
    cap_close_all(cams, CAMS);
    wb_cams_closed();
    /* one camera missing or broken stops the shared open: find the ones that answer, then open those together */
    unsigned ok[CAMS];
    int n = 0;
    for (int i = 0; i < CAMS; i++) {
        struct cap_cam one;
        memset(&one, 0, sizeof(one));
        one.node = (unsigned)i;
        if (cap_open_all(&one, 1, CAP_W, CAP_H) == 0)
            ok[n++] = (unsigned)i;
        cap_close_all(&one, 1);
        wb_cams_closed();
    }
    memset(cams, 0, sizeof(cams));
    for (int i = 0; i < n; i++) {
        cams[i].node = ok[i];
        cams[i].exp = exposure[SENSOR(ok[i])];
    }
    cap_vb_up = mic_first;
    rc = n ? cap_open_all(cams, n, CAP_W, CAP_H) : 0;
    cap_vb_up = NULL;
    if (rc != 0) {
        audio_close();
        cap_close_all(cams, n);
        wb_cams_closed();
        return 0;
    }
    logmsg("job: %d of %d cameras answer", n, CAMS);
    return n;
}

/* the cameras are the leak check's and the pictures' (media.c, its own thread): one user at a time */
static pthread_mutex_t cam_mu = PTHREAD_MUTEX_INITIALIZER;

int job_cams(void)
{
    pthread_mutex_lock(&cam_mu);
    if (ncams < 0)
        ncams = open_cams();
    int n = ncams;
    pthread_mutex_unlock(&cam_mu);
    return n;
}

/* one lit frame of every open camera, both streaming at once; false: no camera opened (tried again next time); a
 * failed grab ends the program (the comment at cams[]). cam_mu held */
static bool grab_open(cap_frame_fn fn, void *ctx, unsigned more, unsigned more_ms)
{
    if (ncams <= 0)                     /* 0: none answered last time: tried again (it stuck at 0 for good, 2026-11-19) */
        ncams = open_cams();
    if (ncams <= 0)
        return false;
    int rc = grab_lit(cams, ncams, fn, ctx, more, more_ms);
    if (rc != 0)
        fatal("job: camera grab failed (%d)", rc);   /* the BL616 asks the check again on a fresh K230 */
    return true;
}

static void check_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride,
                        const void *frame, void *ctx);

/* one frame of each open camera, each to a JPEG (jpg[], NULL: none) */
static void capture(void)
{
    pthread_mutex_lock(&cam_mu);
    sim_curve();
    if (sim_nomem && access(DIR "/nomem.done", F_OK) != 0) {    /* the test token: the next big allocation fails */
        close(open(DIR "/nomem.done", O_WRONLY | O_CREAT, 0644));
        alloc_fail_next = true;
    }
    if (sim_grabfail && ncams > 0 && access(DIR "/grabfail.done", F_OK) != 0) {   /* the test token: once */
        close(open(DIR "/grabfail.done", O_WRONLY | O_CREAT, 0644));
        fatal("job: camera grab failed (test token grabfail)");
    }
    grab_open(check_frame, NULL, 0, 0);
    pthread_mutex_unlock(&cam_mu);
}

void job_shot_time(struct timespec *t)
{
    *t = shot_at;
}

int job_shoot(cap_frame_fn fn, void *ctx, struct timespec *taken)
{
    return job_video(0, 0, fn, ctx, taken);
}

static void stream_end(struct cap_cam *c, int n, bool leds)
{
    for (int i = 0; i < n; i++) {
        if (leds)
            exposure[c[i].slot] = c[i].exp;
        exposure[SENSOR(c[i].slot)] = c[i].exp;
        logmsg("job: stream cam%u: %u frames, %u exposure steps, mean %u at the last one measured, exposure %.1f ms",
               c[i].slot, c[i].follow_n, c[i].follows, c[i].mean, c[i].exp * 1000);
    }
    exposure_keep();
}

int job_video(unsigned more, unsigned more_ms, cap_frame_fn fn, void *ctx, struct timespec *taken)
{
    int mask = 0;
    pthread_mutex_lock(&cam_mu);
    if (ncams < 0)
        ncams = open_cams();
    bool ok = ncams > 0 && grab_open(fn, ctx, more, more_ms);
    *taken = shot_at;
    for (int i = 0; ok && i < ncams; i++)
        mask |= 1 << cams[i].slot;
    if (ok)
        logmsg("job: colour %s, room %u / %u, frames %u / %u, exposures %u / %u, %.1f / %.1f ms, LEDs %u ms",
               shot_lit[0] || shot_lit[1] ? "LEDs" : "room light", ambient_seen[0], ambient_seen[1], frames_used[0],
               frames_used[1], tries_used[0], tries_used[1], shot_exp[0] * 1000, shot_exp[1] * 1000, led_ms);
    pthread_mutex_unlock(&cam_mu);
    return mask;
}
/* the leak check's cap_frame_fn: a camera's native frame, mapped, to a JPEG (cam_mu held, after the shot) */
static void check_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride,
                        const void *frame, void *ctx)
{
    (void)y;
    (void)uv;
    (void)stride;
    (void)ctx;
    int cam = (int)c->slot;
    if (c->fw != JOB_W || c->fh != JOB_H || cam >= CAMS)
        return;                                 /* not the native frame: "failed" */
    time_t when = shot_at.tv_sec > 1767225600 ? shot_at.tv_sec : 0;   /* 2026-01-01: no clock, no time in EXIF */
    jlen[cam] = jpeg_hw(frame, c->width, c->height, QUALITY, when, &jpg[cam]);   /* the video encoder, no CPU */
    if (!jlen[cam]) {
        free(jpg[cam]);
        jpg[cam] = NULL;
    }
}

static long answer_value(const char *body, const char *key)
{
    char k[24];
    snprintf(k, sizeof(k), "\"%s\":", key);
    const char *p = strstr(body, k);
    return p ? strtol(p + strlen(k), NULL, 10) : -1;
}

static long since_ms(const struct timespec *t0)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (t.tv_sec - t0->tv_sec) * 1000L + (t.tv_nsec - t0->tv_nsec) / 1000000;
}

/* one check for `a`: the pictures taken, uploaded, the answer waited for; the DONE line into r. -> the answer's next
 * (s from now; -1 none) */
static long check(const struct ask *a, char *r, size_t n)
{
    char what[224], path[64], extra[1536], answer[512] = "";
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    step("job: check");
    for (int i = 0; i < CAMS; i++)
        jpg[i] = NULL, jlen[i] = 0;
    capture();
    long shot = since_ms(&t0);
    snprintf(what, sizeof(what), "job: captured, %s, frames %u / %u, %.1f / %.1f ms, LEDs %u ms, JPEG %zu / %zu B, "
             "%ld ms", shot_lit[0] || shot_lit[1] ? "LEDs" : "room light", frames_used[0], frames_used[1],
             shot_exp[0] * 1000, shot_exp[1] * 1000, led_ms, jlen[0], jlen[1], shot);
    step(what);
    int status = -1;
    size_t len = jlen[0] + jlen[1];
    uint8_t *body = len ? malloc(len) : NULL;
    if (body && media_bridge_up()) {
        memcpy(body, jpg[0], jlen[0]);
        memcpy(body + jlen[0], jpg[1], jlen[1]);
        long long ms = shot_at.tv_sec > 1767225600 ? (long long)shot_at.tv_sec * 1000 + shot_at.tv_nsec / 1000000 : 0;
        int k = snprintf(extra, sizeof(extra), "X-Cam0-Length: %zu\r\nX-Taken: %lld", jlen[0], ms);
        if (strcmp(a->slot, "-"))
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, "\r\nX-Slot: %s", a->slot);
        /* how each picture was taken, for the server's judging (the lens, the light, the profile: DESIGN.md 5.3.21
         * "What the board tells the server"; user 2026-11-18: "we need to pass this metainformation to backend") */
        for (int i = 0; i < CAMS && k < (int)sizeof(extra); i++) {
            unsigned wr, wbl;
            wb_gains(shot_main, &wr, &wbl);
            float t = shot_exp[i] < CAP_T_MAX ? shot_exp[i] : CAP_T_MAX;   /* split as vicap_cap.c set_exposure() does */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k,
                          "\r\nX-Cam%d-Shot: profile=%s time=%.1f gain=%.2f led=%u white=%u ir=%u frames=%u mean=%u "
                          "room=%u roomexp=%.1f light=%.0f wbr=%u wbb=%u seen=%u/%u/%u", i, light_kind_name(shot_main),
                          t * 1000, t > 0 ? shot_exp[i] / t : 0, shot_lit[i] ? led_ms : 0, shot_led[LED_WHITE],
                          shot_led[LED_IR], frames_used[i], shot_mean[i], ambient_seen[i], ambient_exp_seen[i] * 1000,
                          ambient_exp_seen[i] > 0 ? ambient_seen[i] / ambient_exp_seen[i] : 0, wr, wbl, shot_seen[i][0],
                          shot_seen[i][1], shot_seen[i][2]);
            if (shot_af[i] >= 0)                /* the lens code the picture was taken at (DESIGN.md 5.3.31) */
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, " af=%d", shot_af[i]);
            if (afs_n[i] > 1) {                 /* merged lens positions and the blocks each gave (DESIGN.md 5.3.31) */
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, " afs=%u", afs_code[i][0]);
                for (unsigned j = 1; j < afs_n[i]; j++)
                    k += snprintf(extra + k, sizeof(extra) - (size_t)k, "/%u:%u", afs_code[i][j], afs_taken[i][j]);
            }
            /* the photographer net's judgement of the probe (DESIGN.md 5.3.21 "The photographer net"): per block of
             * its 3 x 3 grid the white-balance kind, the exposure profile, the facing; the LED power; its time */
            if (net_rc[i] == 0) {
                char wb[PN_BLOCKS + 1], ex[PN_BLOCKS + 1], fc[PN_BLOCKS + 1];
                net_text(&net_seen[i], wb, ex, fc);
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, " netwb=%s netexp=%s netface=%s netled=%u netus=%u",
                              wb, ex, fc, net_seen[i].led, net_seen[i].us);
            } else
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, " netwb=none");
            /* the room's light per block (DESIGN.md 5.3.21): flicker (whole frame, then each block's %), level, colour */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " flk=%s fhz=%.0f fstr=%.1f blk=",
                          light_seen[i].flk_rc ? "dark" : light_seen[i].flk.hz > 0 ? "flicker" : "steady",
                          light_seen[i].flk.hz, light_seen[i].flk.strength);
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%.0f", b ? "," : "",
                              light_seen[i].flk.block[b / FLK_GW][b % FLK_GW]);
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " lvl=");
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%u", b ? "," : "",
                              light_seen[i].y[b / FLK_GW][b % FLK_GW]);
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " kinds=");   /* each block's kind (LK_LETTERS) */
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%c",
                              LK_LETTERS[shot_kinds[i][b / FLK_GW][b % FLK_GW] % LK_KINDS]);
            /* the blocks with a light source in view (bit r * 4 + c): the server leaves them out of its judgement */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " lamp=%03x stack=%u", shot_lamp[i], stack_used[i]);
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " uv=");
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%d/%d", b ? "," : "",
                              light_seen[i].u[b / FLK_GW][b % FLK_GW], light_seen[i].v[b / FLK_GW][b % FLK_GW]);
        }
        snprintf(path, sizeof(path), "/v1/devices/%s/check", a->dev);
        clock_gettime(CLOCK_MONOTONIC, &t1);
        status = http_post_answer(a->host, a->port, path, "application/octet-stream", extra, body, len, CONNECT_S,
                                  answer, sizeof(answer), ANSWER_WAIT_S);
    }
    long up = body ? since_ms(&t1) : 0, next = -1, every = -1;
    free(body);
    if (status == 200)
        next = answer_value(answer, "next"), every = answer_value(answer, "checkin");
    const char *v[CAMS];
    for (int i = 0; i < CAMS; i++) {
        v[i] = !jpg[i] ? "failed" : status == 200 ? "sent" : "noserver";
        free(jpg[i]);
        jpg[i] = NULL;
    }
    snprintf(r, n, "%s,%s,n=%ld,c=%ld", v[0], v[1], next, every);
    snprintf(what, sizeof(what), "job: %s (%s, slot %s): status %d, upload + answer %ld ms, total %ld ms: %.120s",
             r, a->why, a->slot, status, up, since_ms(&t0), answer);
    step(what);
    return next;
}

static void publish(const char *r)
{
    pthread_mutex_lock(&mu);
    snprintf(result, sizeof(result), "%s", r);
    result_ready = true;
    pthread_mutex_unlock(&mu);
}

static bool restart;                    /* a new image is in the other slot: a power cycle boots it */

bool job_restart(void)
{
    pthread_mutex_lock(&mu);
    bool r = restart && !result_ready;  /* after the DONE has gone */
    if (r)
        restart = false;
    pthread_mutex_unlock(&mu);
    return r;
}

static void *job_thread(void *arg)
{
    (void)arg;
    mkdir(DIR, 0755);                      /* EEXIST after the first boot */
    for (;;) {
        pthread_mutex_lock(&mu);
        while (!pending)
            pthread_cond_wait(&cv, &mu);
        pending = 0;                       /* requests during a check: one more check after it */
        struct ask a = asked;
        pthread_mutex_unlock(&mu);
        char r[48];
        long next = check(&a, r, sizeof(r));
        /* a follow-up within a minute: the K230 stays on (the BL616 kept it on for this DONE) and takes it, counted
         * from the answer's arrival; it is judged against the candidate's "before", no slot of its own */
        while (next > 0 && next <= KEEP_ON_S) {
            publish(r);
            sleep((unsigned)next);
            snprintf(a.slot, sizeof(a.slot), "-");
            snprintf(a.why, sizeof(a.why), "follow");
            next = check(&a, r, sizeof(r));
        }
        /* the image's update before the last DONE: the BL616 ends the Wi-Fi bridge with it (DESIGN.md 5.3.7) */
        bool fresh = !strstr(r, "noserver") && ota_update(a.host, a.port) == 1;
        publish(r);
        pthread_mutex_lock(&mu);
        restart = fresh;                   /* after the DONE's result: job_restart() waits until that is taken */
        pthread_mutex_unlock(&mu);
        step("job: done");
    }
    return NULL;
}

void job_start(void)
{
    pthread_t t;
    if (pthread_create(&t, NULL, job_thread, NULL) != 0)
        logmsg("job: thread not started");
}

void job_request(const char *arg)
{
    struct ask a;
    memset(&a, 0, sizeof(a));
    /* <why>,<device>,<host>,<port>,<slot> */
    if (sscanf(arg, "%11[^,],%15[^,],%39[^,],%7[^,],%7s", a.why, a.dev, a.host, a.port, a.slot) != 5) {
        logmsg("job: CHECK %s: not <why>,<device>,<host>,<port>,<slot>: no check", arg);
        return;
    }
    logmsg("job: CHECK %s", arg);
    pthread_mutex_lock(&mu);
    asked = a;
    pending++;
    pthread_cond_signal(&cv);
    pthread_mutex_unlock(&mu);
}

bool job_result(char *buf, size_t len)
{
    pthread_mutex_lock(&mu);
    bool got = result_ready;
    if (got)
        snprintf(buf, len, "%s", result);
    result_ready = false;
    pthread_mutex_unlock(&mu);
    return got;
}

int job_focus(cap_frame_fn fn, void *ctx, bool (*go)(void *ctx), int (*mapped)(void *ctx))
{
    pthread_mutex_lock(&cam_mu);
    if (ncams < 0)
        ncams = open_cams();
    if (ncams <= 0) {
        pthread_mutex_unlock(&cam_mu);
        return -1;
    }
    /* the LEDs as for a lit check, the exposures settled on the first frames; then both cameras' follow the light
     * (cap_stream; the score is normalised by the brightness) */
    sim_curve();
    wb_kind(led_main);                      /* the last lit shot's kind (no probe here) */
    if (led_set(true, led_percent, 0) < 0)
        logmsg("focus: LEDs not on");
    for (int i = 0; i < ncams; i++)
        cams[i].exp = exposure[cams[i].slot];
    int rc = cap_grab_all(cams, ncams, 0, SETTLE, CAP_FRAME_TIMEOUT_MS);
    if (rc == 0) {
        for (int i = 0; i < ncams; i++)
            exposure[cams[i].slot] = cams[i].exp;
        rc = cap_release_all(cams, ncams, NULL, NULL);
    }
    unsigned frames = 0;
    stream_begin(cams, ncams);
    while (rc == 0 && go(ctx)) {
        unsigned map = 0;               /* the shown camera's luma mapped (focus.c scores a few tiles of every frame) */
        int want = mapped(ctx);
        for (int i = 0; i < ncams; i++)
            if ((int)cams[i].slot == want)
                map |= 1u << i;
        rc = cap_stream(cams, ncams, 1, 1000, map, fn, ctx, CAP_FRAME_TIMEOUT_MS);
        frames++;
    }
    stream_end(cams, ncams, true);
    led_set(false, led_percent, 0);
    wb_kind(room_main);
    wb_keep();                              /* a session's frames taught a missing white balance preset */
    if (rc != 0)
        fatal("focus: camera failed after %u frame pairs (%d)", frames, rc);   /* the comment at cams[] */
    pthread_mutex_unlock(&cam_mu);
    logmsg("focus: %u frame pairs, ended", frames);
    return rc;
}

/* the cameras the person ignores (DESIGN.md 5.3.18): a mask kept in the K230's flash, read once */
#define IGNORE_PATH DIR "/ignore"
static int ignore_mask = -1;            /* -1: not read yet */

static unsigned ignored(void)
{
    if (ignore_mask < 0) {
        unsigned m = 0;
        FILE *f = fopen(IGNORE_PATH, "r");
        if (f) {
            if (fscanf(f, "%u", &m) != 1)
                m = 0;
            fclose(f);
        }
        ignore_mask = (int)(m & ((1u << CAMS) - 1));
    }
    return (unsigned)ignore_mask;
}

bool job_ignore(unsigned mask)
{
    mask &= (1u << CAMS) - 1;
    if (mask == ignored())
        return true;                    /* the flash written only when it changes */
    mkdir(DIR, 0755);
    FILE *f = fopen(IGNORE_PATH, "w");
    bool ok = f && fprintf(f, "%u\n", mask) > 0;
    if (f && fclose(f) != 0)
        ok = false;
    if (ok)
        ignore_mask = (int)mask;
    logmsg("job: ignored cameras 0x%x%s", mask, ok ? "" : ": NOT written");
    return ok;
}
