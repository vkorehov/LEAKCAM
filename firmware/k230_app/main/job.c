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
 * one, corrected when the frame is off), right in 2-3 frames (at most SHOT_SETTLE, shot.h; the ISP's AE took 14-40); only the light
 * probe reads the ISP's 320x240 channel. A camera that gives no frame reads "failed" (dark, out of focus and the
 * rest are judged on the server).
 *
 * The test tokens in /sdcard/leakcam/sim (the K230 console's `echo` appends, `rm` ends it; the last token counts):
 *   curve   (any camera) every grab takes all SHOT_SETTLE + 1 frames and logs each one's brightness: the exposure curve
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
 *   ledpct=<n>  (any camera) the white LEDs' power for a lit shot, 0-100 % (else 100, shot.c led_percent): fill light in the
 *           settings sweep (tests/test158, DESIGN.md 5.3.21 "The KPU is the photographer")
 *   roomwb=0  (any camera) a lit picture's dim blocks keep the one dim preset, the colour not worked out from the
 *           room's share of the light (else it is; lightmap.c light_mix, the shot line's rsh=; tests/test166)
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
 *   netctl=<n>  (any camera) what the photographer net sets in the shot instead of the rules, a sum (shot.h NET_*):
 *           1 the blocks left out of the metering (a light into the camera), 2 the LEDs on or off, 4 the light kind
 *           in the room's light, 8 the longest exposure time (66, 132 or 264 ms); 0: nothing, the rules set the shot (else NETCTL_DEFAULT). A number, not letters: msh's
 *           echo appends tokens without a gap, letters would run into the next token's name. "job: net sets ..."
 *           says each choice beside the rules'; the shot line's netctl= (tests/test166)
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

#include "af.h"
#include "bridge.h"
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
#define DIR      SHOT_DIR

#define QUALITY        90               /* the check's JPEGs (the server's nets read them: finer than the photos' 85) */
#define ANSWER_WAIT_S  45               /* the server's answer after the upload's end at most (DESIGN.md 5.3.30: 20 s;
                                         * 45 s while the server runs on the bench PC's CPU, user 2026-11-18) */
#define CONNECT_S      20               /* the bridge's DHCP may still run */
#define KEEP_ON_S      60               /* a follow-up this soon: taken here, the K230 on (as the BL616's KEEP_ON_S) */

#define AF_STACK_MAX 3
static unsigned afs_n[JOB_CAMS], afs_code[JOB_CAMS][AF_STACK_MAX], afs_taken[JOB_CAMS][AF_STACK_MAX];
                                                /* the shot's merged lens positions (afmerge.h): how many (0: no
                                                 * merge asked), their codes, the blocks each later one gave */
static int shot_af[JOB_CAMS] = { -1, -1 };      /* its lens code (vcm.h), -1: the lens was not moved (no motor, no token) */

static void sim_curve(void);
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
/* the photographer net's judgement of each camera's last probe (photonet.h; user 2026-12-20: "do damn light
 * judging", "and white balance and exposure"): logged, sent with the picture, and what `netctl=` names of it sets
 * the shot (user 2026-12-21: "need to have camera control by photographer net") */
_Static_assert(CAP_RGB_W == PN_W && CAP_RGB_H == PN_H, "the probe's RGB frame is the net's input");
static uint8_t net_rgb[JOB_CAMS][3 * PN_W * PN_H];
static struct photonet_out net_seen[JOB_CAMS];
static int net_rc[JOB_CAMS] = { -1, -1 };       /* 0: net_seen holds this probe's answer */
#define NETCTL_DEFAULT 0u                       /* what the net sets with no `netctl=` token (shot.h NET_*) */
static unsigned sim_netctl = NETCTL_DEFAULT;    /* `netctl=<n>` */
static unsigned net_set;                        /* what the net set in the last shot (the shot line's netctl=) */
_Static_assert(sizeof(PN_WB_LETTERS) == sizeof(LK_LETTERS), "the net's white-balance kinds are lightmap.h's");

/* the net's 3 x 3 answer on the rules' FLK_GW x FLK_GH blocks (each takes the net block its centre lies in): the
 * blocks with a light into the camera (facing full, or the exposure profile "lamp": leakcam-ml lib/photo_light.py
 * exposure_of, "left out of metering") and each block's light kind */
static void net_blocks(const struct photonet_out *o, uint16_t *lamp, uint8_t kinds[FLK_GH][FLK_GW])
{
    *lamp = 0;
    for (int r = 0; r < FLK_GH; r++)
        for (int k = 0; k < FLK_GW; k++) {
            int b = ((2 * r + 1) * PN_GRID / (2 * FLK_GH)) * PN_GRID + (2 * k + 1) * PN_GRID / (2 * FLK_GW);
            if (o->facing[b] == 2 || o->exposure[b] == 0)
                *lamp |= (uint16_t)(1u << (r * FLK_GW + k));
            kinds[r][k] = o->wb[b];
        }
}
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
    int rc = cap_grab_all(cams, n, 0, SHOT_SETTLE + wait, CAP_FRAME_TIMEOUT_MS);
    return rc ? rc : cap_release_all(cams, n, af_frame, at);
}

/* one lit shot of every camera in shot.h's steps, the picture's own between them: the lenses (`af=`, the sweep
 * `afstep=`, the merge `afmerge=`), the photographer net on the probe frame, stacking */
static int grab_lit(struct cap_cam *cams, int n, cap_frame_fn fn, void *ctx)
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
    for (int i = 0; i < n; i++)
        cams[i].probe_rgb = net_rgb[cams[i].slot];
    struct shot_run run;
    shot_probe(cams, n, &run);
    /* the photographer net on each probe frame: the light's own colour (the gains divided out) at one exposure */
    int net_up = run.probed ? photonet_load() : -1;
    mem_note("job: net loaded");
    for (int i = 0; i < n; i++) {
        unsigned s = cams[i].slot;
        net_rc[s] = -1;
        if (net_up != 0)
            continue;
        photonet_input(net_rgb[s], shot.probe_gains[0], shot.probe_gains[1], cams[i].ambient_exp);
        net_rc[s] = photonet_run(net_rgb[s], &net_seen[s]);
        if (net_rc[s] != 0) {
            logmsg("job: net cam%u: FAILED", s);
            continue;
        }
        char wb[PN_BLOCKS + 1], ex[PN_BLOCKS + 1], fc[PN_BLOCKS + 1];
        net_text(&net_seen[s], wb, ex, fc);
        logmsg("job: net cam%u: white balance %s, exposure %s, facing %s, LEDs %u %%, time %u ms (%u us)", s, wb, ex, fc,
               net_seen[s].led, net_seen[s].time_ms, net_seen[s].us);
    }
    if (run.probed && net_up != 0)
        logmsg("job: net: not loaded");
    photonet_unload();          /* its MMZ back before the pictures (photonet.h) */
    /* the net sets the shot (`netctl=`): only with its answer for every camera, else the rules as before */
    bool answered = net_up == 0;
    for (int i = 0; i < n; i++)
        answered = answered && net_rc[cams[i].slot] == 0;
    net_set = answered ? sim_netctl : 0;
    if (sim_netctl && !answered)
        logmsg("job: net: no answer for every camera: the rules set this shot");
    run.net = net_set;
    run.net_leds = false;
    unsigned net_ms = 0;
    for (int i = 0; i < n && net_set; i++) {
        unsigned s = cams[i].slot;
        net_blocks(&net_seen[s], &run.net_lamp[s], run.net_kinds[s]);
        net_ms = net_seen[s].time_ms > net_ms ? net_seen[s].time_ms : net_ms;   /* one limit for both: the darker view's */
        run.net_leds = run.net_leds || net_seen[s].led > 0;   /* either view too dark: the one white chain lights both */
    }
    if (net_set & NET_TIME) {               /* until the next job reads the tokens again (shot_sim) */
        logmsg("job: net sets the longest exposure: %u ms (the rules: %.0f ms)", net_ms, cap_t_max * 1000);
        cap_t_max = net_ms / 1000.0f;
    }
    mem_note("job: net unloaded");
    int rc = shot_lights(cams, n, &run);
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
    cap_light_frames = run.leds ? SHOT_LIT_FRAMES : 0;
    if (sim_afstep && af_wait > cap_light_frames)
        cap_light_frames = af_wait;
    if (rc == 0)
        rc = cap_grab_all(cams, n, 0, SHOT_SETTLE + cap_light_frames, CAP_FRAME_TIMEOUT_MS);
    /* more frames of the same exposure, the LEDs still on; a failure keeps the shot: the held frame is
     * the mean of the frames stacked so far (a failed grab closes and reopens the cameras, and that reopen crashed the
     * kernel, 2026-11-19 test159) */
    if (rc == 0 && sim_stack > 1 && cap_stack_all(cams, n, sim_stack, CAP_FRAME_TIMEOUT_MS) != 0)
        logmsg("job: stacking stopped: cam0 %u, cam1 %u of %u frames", cams[0].stacked, n > 1 ? cams[1].stacked : 0,
               sim_stack);
    /* the focus merge (`afmerge=`), a camera at a time: its rest frame copied out of the video buffers, its lens to
     * each further position, that frame laid onto the copy where it is sharper, the copy back into a frame; the LEDs
     * as they are. A failed step keeps what was merged so far (at least the rest shot) */
    for (int i = 0; rc == 0 && i < n; i++) {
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
    return shot_kept(cams, n, &run, rc, false, fn, ctx);
}

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static unsigned pending;                /* CHECKs asked and not yet taken */
static char result[48];
static bool result_ready;
static struct ask { char why[12], dev[16], host[40], port[8], slot[8]; } asked;   /* the last CHECK's (mu) */
static uint8_t *jpg[CAMS];              /* this check's pictures (check_frame), NULL: none */
static size_t jlen[CAMS];

/* the test tokens (the list at the top): the light's by shot.c, the picture's own here */
static void sim_curve(void)
{
    char buf[256];
    shot_sim(buf, sizeof(buf));
    sim_grabfail = strstr(buf, "grabfail") != NULL;
    sim_nomem = strstr(buf, "nomem") != NULL;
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
    const char *nc = NULL;
    for (const char *q = buf; (q = strstr(q, "netctl=")) != NULL; q++)
        nc = q + 7;
    sim_netctl = nc ? (unsigned)strtoul(nc, NULL, 10) & (NET_METER | NET_LEDS | NET_KIND | NET_TIME) : NETCTL_DEFAULT;
}

int job_cams(void)
{
    return shot_open();
}

/* one lit frame of every open camera, both streaming at once; the number of cameras, 0: none opened (tried again next
 * time); a failed grab ends the program (shot.c, at cams[]). The cameras' lock held */
static int grab_open(cap_frame_fn fn, void *ctx, struct cap_cam **cams)
{
    int n = shot_cams(cams);
    if (n <= 0)
        return 0;
    int rc = grab_lit(*cams, n, fn, ctx);
    if (rc != 0)
        fatal("job: camera grab failed (%d)", rc);   /* the BL616 asks the check again on a fresh K230 */
    return n;
}

static void check_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride,
                        const void *frame, void *ctx);

/* one frame of each open camera, each to a JPEG (jpg[], NULL: none) */
static void capture(void)
{
    shot_lock();
    sim_curve();
    if (sim_nomem && access(DIR "/nomem.done", F_OK) != 0) {    /* the test token: the next big allocation fails */
        close(open(DIR "/nomem.done", O_WRONLY | O_CREAT, 0644));
        alloc_fail_next = true;
    }
    struct cap_cam *cams;
    if (sim_grabfail && shot_cams(&cams) > 0 && access(DIR "/grabfail.done", F_OK) != 0) {   /* the test token: once */
        close(open(DIR "/grabfail.done", O_WRONLY | O_CREAT, 0644));
        fatal("job: camera grab failed (test token grabfail)");
    }
    grab_open(check_frame, NULL, &cams);
    shot_unlock();
}

void job_shot_time(struct timespec *t)
{
    *t = shot.at;
}

int job_shoot(cap_frame_fn fn, void *ctx, struct timespec *taken)
{
    int mask = 0;
    struct cap_cam *cams;
    shot_lock();
    int n = grab_open(fn, ctx, &cams);
    *taken = shot.at;
    for (int i = 0; i < n; i++)
        mask |= 1 << cams[i].slot;
    if (n)
        logmsg("job: colour %s, room %u / %u, frames %u / %u, exposures %u / %u, %.1f / %.1f ms, LEDs %u ms",
               shot.lit[0] || shot.lit[1] ? "LEDs" : "room light", shot.ambient[0], shot.ambient[1], shot.frames[0],
               shot.frames[1], shot.tries[0], shot.tries[1], shot.exp[0] * 1000, shot.exp[1] * 1000, shot.led_ms);
    shot_unlock();
    return mask;
}

/* the leak check's cap_frame_fn: a camera's native frame, mapped, to a JPEG (the cameras' lock held, after the shot) */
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
    time_t when = shot.at.tv_sec > 1767225600 ? shot.at.tv_sec : 0;   /* 2026-01-01: no clock, no time in EXIF */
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

/* one check for `a`: the pictures taken, uploaded, the answer waited for; the DONE line into r. -> the answer's next
 * (s from now; -1 none) */
static long check(const struct ask *a, char *r, size_t n)
{
    char what[224], path[64], extra[1792], answer[512] = "";
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    step("job: check");
    for (int i = 0; i < CAMS; i++)
        jpg[i] = NULL, jlen[i] = 0;
    capture();
    long shot_ms = shot_since_ms(&t0);
    snprintf(what, sizeof(what), "job: captured, %s, frames %u / %u, %.1f / %.1f ms, LEDs %u ms, JPEG %zu / %zu B, "
             "%ld ms", shot.lit[0] || shot.lit[1] ? "LEDs" : "room light", shot.frames[0], shot.frames[1],
             shot.exp[0] * 1000, shot.exp[1] * 1000, shot.led_ms, jlen[0], jlen[1], shot_ms);
    step(what);
    int status = -1;
    size_t len = jlen[0] + jlen[1];
    uint8_t *body = len ? malloc(len) : NULL;
    if (body && bridge_up()) {
        memcpy(body, jpg[0], jlen[0]);
        memcpy(body + jlen[0], jpg[1], jlen[1]);
        long long ms = shot.at.tv_sec > 1767225600 ? (long long)shot.at.tv_sec * 1000 + shot.at.tv_nsec / 1000000 : 0;
        int k = snprintf(extra, sizeof(extra), "X-Cam0-Length: %zu\r\nX-Taken: %lld", jlen[0], ms);
        if (strcmp(a->slot, "-"))
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, "\r\nX-Slot: %s", a->slot);
        /* how each picture was taken, for the server's judging (the lens, the light, the profile: DESIGN.md 5.3.21
         * "What the board tells the server"; user 2026-11-18: "we need to pass this metainformation to backend") */
        for (int i = 0; i < CAMS && k < (int)sizeof(extra); i++) {
            unsigned wr, wbl;
            wb_gains(shot.main, &wr, &wbl);
            float t = shot.exp[i] < CAP_T_MAX ? shot.exp[i] : CAP_T_MAX;   /* split as vicap_cap.c set_exposure() does */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k,
                          "\r\nX-Cam%d-Shot: profile=%s time=%.1f gain=%.2f led=%u white=%u ir=%u frames=%u mean=%u "
                          "room=%u roomexp=%.1f light=%.0f wbr=%u wbb=%u seen=%u/%u/%u", i, light_kind_name(shot.main),
                          t * 1000, t > 0 ? shot.exp[i] / t : 0, shot.lit[i] ? shot.led_ms : 0, shot.led[LED_WHITE],
                          shot.led[LED_IR], shot.frames[i], shot.mean[i], shot.ambient[i], shot.ambient_exp[i] * 1000,
                          shot.ambient_exp[i] > 0 ? shot.ambient[i] / shot.ambient_exp[i] : 0, wr, wbl, shot.seen[i][0],
                          shot.seen[i][1], shot.seen[i][2]);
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
                k += snprintf(extra + k, sizeof(extra) - (size_t)k,
                              " netwb=%s netexp=%s netface=%s netled=%u netms=%u netus=%u netctl=%u", wb, ex, fc,
                              net_seen[i].led, net_seen[i].time_ms, net_seen[i].us, net_set);
            } else
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, " netwb=none");
            /* the room's light per block (DESIGN.md 5.3.21): flicker (whole frame, then each block's %), level, colour */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " flk=%s fhz=%.0f fstr=%.1f blk=",
                          shot.light[i].flk_rc ? "dark" : shot.light[i].flk.hz > 0 ? "flicker" : "steady",
                          shot.light[i].flk.hz, shot.light[i].flk.strength);
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%.0f", b ? "," : "",
                              shot.light[i].flk.block[b / FLK_GW][b % FLK_GW]);
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " lvl=");
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%u", b ? "," : "",
                              shot.light[i].y[b / FLK_GW][b % FLK_GW]);
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " kinds=");   /* each block's kind (LK_LETTERS) */
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%c",
                              LK_LETTERS[shot.kinds[i][b / FLK_GW][b % FLK_GW] % LK_KINDS]);
            /* the blocks with a light source in view (bit r * 4 + c): the server leaves them out of its judgement */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " lamp=%03x stack=%u", shot.lamp[i], shot.stacked[i]);
            /* the room's share of each block's light, %, in a lit picture (the rest is the LEDs'): what a dim block's
             * colour was corrected by (lightmap.c light_mix) */
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " rsh=");
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%.0f", b ? "," : "",
                              100 * shot.share[i][b / FLK_GW][b % FLK_GW]);
            k += snprintf(extra + k, sizeof(extra) - (size_t)k, " uv=");
            for (int b = 0; b < FLK_GH * FLK_GW && k < (int)sizeof(extra); b++)
                k += snprintf(extra + k, sizeof(extra) - (size_t)k, "%s%d/%d", b ? "," : "",
                              shot.light[i].u[b / FLK_GW][b % FLK_GW], shot.light[i].v[b / FLK_GW][b % FLK_GW]);
        }
        snprintf(path, sizeof(path), "/v1/devices/%s/check", a->dev);
        clock_gettime(CLOCK_MONOTONIC, &t1);
        status = http_post_answer(a->host, a->port, path, "application/octet-stream", extra, body, len, CONNECT_S,
                                  answer, sizeof(answer), ANSWER_WAIT_S);
    }
    long up = body ? shot_since_ms(&t1) : 0, next = -1, every = -1;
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
             r, a->why, a->slot, status, up, shot_since_ms(&t0), answer);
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
        bool net = !strstr(r, "noserver");
        bool fresh = net && ota_update(a.host, a.port) == 1;
        if (net)                           /* the video image's slot kept current the same way (no restart for it) */
            (void)ota_video_update(a.host, a.port);   /* its failure is in the log; the next check asks again */
        if (net)                           /* the SPL, when the server holds one (a bench board without a cable) */
            (void)ota_spl_update(a.host, a.port);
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
    struct cap_cam *cams;
    shot_lock();
    int ncams = shot_cams(&cams);
    if (ncams <= 0) {
        shot_unlock();
        return -1;
    }
    /* the LEDs as for a lit check, the exposures settled on the first frames; then both cameras' follow the light
     * (cap_stream; the score is normalised by the brightness) */
    sim_curve();
    shot_session_begin(cams, ncams);
    int rc = cap_grab_all(cams, ncams, 0, SHOT_SETTLE, CAP_FRAME_TIMEOUT_MS);
    if (rc == 0)
        rc = cap_release_all(cams, ncams, NULL, NULL);
    unsigned frames = 0;
    while (rc == 0 && go(ctx)) {
        unsigned map = 0;               /* the shown camera's luma mapped (focus.c scores a few tiles of every frame) */
        int want = mapped(ctx);
        for (int i = 0; i < ncams; i++)
            if ((int)cams[i].slot == want)
                map |= 1u << i;
        rc = cap_stream(cams, ncams, 1, 1000, map, fn, ctx, CAP_FRAME_TIMEOUT_MS);
        frames++;
    }
    shot_session_end(cams, ncams);
    if (rc != 0)
        fatal("focus: camera failed after %u frame pairs (%d)", frames, rc);   /* shot.c, at cams[] */
    shot_unlock();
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
