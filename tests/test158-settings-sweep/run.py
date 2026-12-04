#!/usr/bin/env python3
"""test158: the settings sweep, one lighting situation (DESIGN.md 5.3.21 "The KPU is the photographer", step 2).

User 2026-11-19: "KPU decision is to adjust picture taking settings", "always have a sweep of settings in each
sittuation and collect best results matching in sharpness and noise level to our references. and if no reference make
some long found reference the best so far, show to me please so i can approve".

The scene is whatever the bench shows now; its profile the board judges itself from a first picture at the automatic
setting (the shot line's profile=: dark, dim, daylight, warm, cold; user 2026-11-20: "you should judge yourself from
first picture"; "no daylight!! adjust tests": nothing about the scene is given by hand). A lamp facing a camera
(the shot line's lamp= mask) makes it its own variant: reference/<profile>[-lamp]-cam<N>.jpg. Every capture setting is a K230 test token (job.c): lit=room / lit=led, target= (the metering's brightness),
ledpct= (the white LEDs' power: fill light), tmax= (the longest exposure). For each setting one leak check, the
server's answer mocked; both pictures fetched and measured on the room's blocks (the shot line's lamp= blocks left out,
pictures.py measure(path, skip)); each scored against the situation's reference (reference/<scene>-cam<N>.jpg here, the
dark room's in test154) or, without one, against the sweep's own best. The winner's pictures and shot lines go to
reference/ as the profile's reference when it has none, or when they are sharper at no more noise (user 2026-11-20:
"store reference best swiped pictures for each profile please"); references only get better. Contrast asserted per
profile (user 2026-11-20: "add assertions to test so constrasts are good for each profile, so test fails if contrast
is not met"): the best picture at least 90 % of its profile reference's contrast, and never under CONTRAST_MIN.
    tests/test158-settings-sweep/run.py [--quick]
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "test-runner"))
from harness import Run   # noqa: E402
from board import K230_PORT, log, openp   # noqa: E402
from phone import board_id, check_answer, firmware   # noqa: E402
from pictures import lamp_bits, measure, shoot, sim_tokens   # noqa: E402

CHECK_S = 75
REFS = {"dark": os.path.join(HERE, "..", "test154-dark-room-led-picture", "reference", "dark-led-cam{}.jpg")}
# contrast (pictures.py: the 98th minus the 2nd percentile of brightness) never under this: haze, fog, a film or a
# covered lens. The references measured 44.7-60.7 (dim cam0/cam1 44.7/60.7, dark 57.7/50.3, 2026-11-20); the
# contrast depends on what each camera sees, so per profile the bar is its own reference's (CONTRAST_SHARE)
CONTRAST_MIN = 35.0
CONTRAST_SHARE = 0.90
# the settings: the room's light at three targets and two time limits; our LEDs at three powers and three targets
# (the time limit the reference's, 66 ms), and at full power with a longer limit
GRID = [dict(lit="room", target=t, tmax=x, ledpct=100, stack=1) for x in (66, 264) for t in (85, 105, 125)] + \
       [dict(lit="led", target=t, tmax=66, ledpct=p, stack=1) for p in (30, 60, 100) for t in (85, 105, 125)] + \
       [dict(lit="led", target=t, tmax=264, ledpct=100, stack=1) for t in (85, 105, 125)] + \
       [dict(lit="room", target=105, tmax=x, ledpct=100, stack=k) for x, k in ((66, 4), (66, 8), (264, 4))] + \
       [dict(lit="led", target=105, tmax=66, ledpct=100, stack=4)]
# the last four: several short frames averaged (DESIGN.md 5.3.21 "Several short frames", tests/test159): the room's
# light at 66 ms needed gain 8 in the window sweep (noise 0.45-0.51); 4 frames should halve that
if "--quick" in sys.argv:
    GRID = [g for g in GRID if g["target"] == 105]
NEUTRAL = dict(lit="auto", target=105, tmax=66, ledpct=100, stack=1)     # the defaults again at the end (job.c)
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    log("CHECK", "pass" if ok else "FAIL", name, detail)


def score(m, ref):
    """lower is better: short of the reference's sharpness (edge) or over its noise, off grey, out of the brightness
    band, the lamp's clipped area. Without a reference: against the sweep's sharpest (ref = {"edge": best, "noise":
    0.25}). Provisional weights (2026-11-19): sharpness first (user: "matching in sharpness and noise level")"""
    s = 3 * max(0.0, 1 - m["edge"] / max(ref["edge"], 0.01))
    s += max(0.0, m["noise"] - ref["noise"]) / 0.1
    s += max(0.0, abs(m["rg"] - 1) - 0.05) / 0.05 + max(0.0, abs(m["bg"] - 1) - 0.05) / 0.05
    s += max(0.0, 90 - m["mean"], m["mean"] - 120) / 10
    s += 50 * m["halo"]                         # 2 % of the frame clipped: 1 point
    return s


r = Run(__file__)
dev = board_id()
if firmware() != "full":
    r.finish("not run: the board does not run the full firmware", False, switch_off=False)
    sys.exit(1)
r.fd = openp(K230_PORT)
check_answer(dev, -1, 60)
tmp = tempfile.mkdtemp(prefix="test158-")
rows = []
try:
    # the board's own judgement first: one picture at the automatic setting, its shot line's profile
    sim_tokens(r.fd, NEUTRAL)
    kept, shots, took = shoot(dev, tmp, "auto", CHECK_S)
    profiles = [sh.get("profile") for sh in shots]
    PROFILE = profiles[0] if profiles and profiles[0] else "unknown"
    check("the board judged the light (the automatic picture's profile)", bool(profiles) and all(profiles),
          f"{profiles} in {took:.1f} s")
    lamp = any(lamp_bits(p) for p in kept)       # a lamp in view: its own reference, the board's own mask
    SCENE = PROFILE + ("-lamp" if lamp else "")
    log("profile", PROFILE, "scene", SCENE)
    for i, s in enumerate(GRID):
        sim_tokens(r.fd, s)
        kept, shots, took = shoot(dev, tmp, f"s{i:02d}", CHECK_S)
        if not kept:
            log(f"setting {i + 1}", s, "no pictures")
            rows.append((s, [], [], [], took))
            continue
        ms = [measure(p, lamp_bits(p)) for p in kept]
        rows.append((s, kept, shots, ms, took))
        log(f"setting {i + 1}/{len(GRID)}", s, [{k: round(v, 3) for k, v in m.items()} for m in ms],
            [{k: sh.get(k) for k in ("profile", "time", "gain", "led", "lamp", "stack")} for sh in shots], f"{took:.1f} s")
finally:
    sim_tokens(r.fd, NEUTRAL)
    check_answer(dev)
good = [x for x in rows if len(x[3]) == 2]
check("every setting gave both pictures", len(good) == len(GRID), f"{len(good)} of {len(GRID)}")
# a setting the board did not apply is no candidate (2026-11-19 12:16 UTC: "stack=8" won while the shot lines said
# stack=1, the board having no memory to average frames: it was the plain setting under a changed light)
noop = [x for x in good if any(sh.get("stack") != x[0]["stack"] for sh in x[2])]
for x in noop:
    log("not applied by the board, left out of the scoring:", x[0], [sh.get("stack") for sh in x[2]])
good = [x for x in good if x not in noop]
if not good:
    shutil.rmtree(tmp, ignore_errors=True)
    r.finish("no pictures", False, switch_off=False)
    sys.exit(1)
ref_path = REFS.get(SCENE, os.path.join(HERE, "reference", SCENE + "-cam{}.jpg"))
refs = []
for c in (0, 1):
    p = ref_path.format(c)
    refs.append(measure(p) if os.path.exists(p) else None)
ref_contrast = [m["contrast"] if m else None for m in refs]
for c in (0, 1):
    if refs[c] is None:                         # no reference: the sweep's sharpest, the noise of the reference's 0.25
        refs[c] = {"edge": max(x[3][c]["edge"] for x in good), "noise": 0.25}
scored = sorted(good, key=lambda x: sum(score(x[3][c], refs[c]) for c in (0, 1)))
best = scored[0]
for x in scored:
    log("score", round(sum(score(x[3][c], refs[c]) for c in (0, 1)), 2), x[0],
        " ".join(f"cam{c} edge {x[3][c]['edge']:.2f} noise {x[3][c]['noise']:.2f} rg {x[3][c]['rg']:.2f} "
                 f"bg {x[3][c]['bg']:.2f} mean {x[3][c]['mean']:.0f} halo {100 * x[3][c]['halo']:.1f} %" for c in (0, 1)))
has_ref = [os.path.exists(ref_path.format(c)) for c in (0, 1)]
for c in (0, 1):
    m = best[3][c]
    if has_ref[c]:
        check(f"cam{c}: the best setting as sharp as the reference (edge at least 85 %) and no grainier (+0.05)",
              m["edge"] >= 0.85 * refs[c]["edge"] and m["noise"] <= refs[c]["noise"] + 0.05,
              f"edge {m['edge']:.2f} vs {refs[c]['edge']:.2f}, noise {m['noise']:.2f} vs {refs[c]['noise']:.2f}")
# the contrast per profile: the best picture's against its profile reference's, and the floor
for c in (0, 1):
    m = best[3][c]
    bar = max(CONTRAST_MIN, CONTRAST_SHARE * ref_contrast[c]) if ref_contrast[c] else CONTRAST_MIN
    check(f"cam{c}: contrast for the {SCENE} profile (>= {CONTRAST_SHARE:.0%} of its reference, >= {CONTRAST_MIN:.0f})",
          m["contrast"] >= bar, f"contrast {m['contrast']:.1f}, bar {bar:.1f}"
          + (f" (reference {ref_contrast[c]:.1f})" if ref_contrast[c] else " (no reference yet)"))
# the best pictures stored as the profile's reference: when it has none, or when they are sharper at no more noise
# (both cameras; references only get better) and pass the contrast floor
ref_dir = os.path.join(HERE, "reference")
os.makedirs(ref_dir, exist_ok=True)
better = all(best[3][c]["contrast"] >= CONTRAST_MIN for c in (0, 1)) and (
    not all(has_ref) or all(best[3][c]["edge"] > refs[c]["edge"] and best[3][c]["noise"] <= refs[c]["noise"] + 0.02
                            for c in (0, 1)))
stored = SCENE not in REFS and better
if stored:
    for c, p in enumerate(best[1]):
        shutil.copy(p, os.path.join(ref_dir, f"{SCENE}-cam{c}.jpg"))
        if os.path.exists(p[:-4] + ".shot"):
            shutil.copy(p[:-4] + ".shot", os.path.join(ref_dir, f"{SCENE}-cam{c}.shot"))
log("reference", f"reference/{SCENE}-cam*.jpg", "stored (new or better)" if stored else "kept")
setting = " ".join(f"{k}={v}" for k, v in best[0].items())
r.set("Best setting per scene", f"{SCENE}: {setting}; " + "; ".join(
    f"cam{c} edge {best[3][c]['edge']:.2f} noise {best[3][c]['noise']:.2f} rg/bg {best[3][c]['rg']:.2f}/"
    f"{best[3][c]['bg']:.2f} mean {best[3][c]['mean']:.0f} halo {100 * best[3][c]['halo']:.1f} %" for c in (0, 1)))
r.set("Test run time", f"{time.time() - r.t0:.0f} s automated, {len(GRID)} settings")
shutil.rmtree(tmp, ignore_errors=True)          # nothing left behind (user 2026-11-19: "always cleanup")
failed = [c for c in checks if not c[1]]
summary = (f"{SCENE}: best {setting} (reference/{SCENE}-cam*.jpg {'stored' if stored else 'kept'}); "
           f"{len(checks) - len(failed)}/{len(checks)} checks pass.")
if failed:
    summary += " Failed: " + "; ".join(f"{n} ({d})" for n, _, d in failed) + "."
r.finish(summary, not failed, switch_off=False)
sys.exit(1 if failed else 0)
