"""Made rooms over days (user, 2026-11-19: "The sun's real value would show on real pictures taken over days, imitate
this"; ML.txt 4.13, the use cases 3b). Made light per picture (change_net.light) has no time: the clock can only say
how strong a change to expect, which the pictures show anyway (ML.txt 4.12: the sun inputs gave nothing). A real room
is different: its window stays where it is, so the sun's patch falls on the same place whenever the sun stands in the
same place. The net learns that from the pictures alone (no sun inputs, no history picture: user 2026-11-20, "always
better judge by picture", ML.txt 4.13); the room's time zone only places its sun.

A room (Room): a real time zone (its zone1970.tab point), a window facing win_az with its sun patch on the surface
the camera sees (where and how big from the sun's direction: x by the sun's bearing against the window's, y and length
by its height; sheared, the window's bars as darker strips), a diffuse window-side gradient that grows with the
daylight, a lamp at a fixed spot switched by the legal clock, clouds per day and hour (the patch only in sun), the
camera's exposure (the mean brightness kept), the light's colour (daylight cold, lamp warm), the sensor's noise (more
in the dark). The use cases (data_make_test.USE_CASES, ML.txt 3b) as the room's traits: a basement (no window), the board's own
LEDs as the only light (night-leds), car headlights sweeping the ceiling at night, a reflection from water or glass
(a small bright spot moving with the sun), the camera's profile switching (exposure, white balance), overcast days;
since 2026-11-20 the board's photographer (DESIGN.md 5.3.21) too: a cold lamp, a dark room lit by the LEDs at high
gain (grainy), the board switching between the room's light and its LEDs, its white balance corrected per block (a
smooth colour map), a lamp facing the camera (clipped, a halo), several frames averaged (less grain).
Nothing random per picture except the noise: the same room at the same moment is the same picture.

render(x, room, t, ox, oy): the picture x (a tile cut at ox, oy from a frame of FW x FH) in the room at UTC t.
All sizes in pixels of the 1280x960 frame times K (lib/tiles.K). Our numbers (2026-11-19), not measured.
"""
import math
import random

import numpy as np

from . import daylight as dl

# the traits' shares in training (a test cohort forces its own: data_make_test.USE_CASES)
P_BASEMENT, P_LEDS, P_HEADLIGHTS, P_REFLECTION, P_PROFILE, P_OVERCAST = 0.2, 0.1, 0.15, 0.15, 0.15, 0.15
# the photographer's traits (2026-11-20): a cold lamp, a dark LED room (of the LED rooms), LEDs or the room's light per
# check, the white balance per block, a lamp in view, averaged frames
P_COLD, P_DARK, P_LEDCROSS, P_BLOCKWB, P_LAMPVIEW, P_STACK = 0.15, 0.3, 0.1, 0.15, 0.1, 0.15


class Room:
    def __init__(self, rng, fw, fh, k, zones=None):
        self.tz, self.lat, self.lon = rng.choice(zones or dl.ZONES)   # a real time zone's point (its name in names)
        self.seed = rng.getrandbits(32)
        self.k, self.fw, self.fh = k, fw, fh
        self.basement = rng.random() < P_BASEMENT               # no window: lamps only
        self.leds = rng.random() < P_LEDS                       # the board's own LEDs light the room (dark rooms)
        self.headlights = rng.random() < P_HEADLIGHTS           # a street outside: cars' light across the ceiling
        self.reflection = rng.random() < P_REFLECTION           # water or glass outside throws a small bright spot
        self.profile = rng.random() < P_PROFILE                 # the camera's exposure / white balance jump per check
        self.overcast = rng.random() < P_OVERCAST               # a grey season: no direct sun
        self.win_az = rng.uniform(0, 360)                       # the window faces this bearing (degrees)
        self.share = rng.uniform(0.3, 1.0)                      # the daylight's weight against the lamp
        self.gang = rng.uniform(0, 2 * math.pi)                 # the gradient's direction (from the window side)
        self.gk = rng.uniform(0.2, 0.8)
        self.px, self.py = rng.uniform(0.15, 0.85) * fw, rng.uniform(-0.2, 0.6) * fh   # the patch at the window's axis
        self.pw = rng.uniform(80, 320) * k                      # the patch's width; its length by the sun's height
        self.pl = rng.uniform(60, 200) * k
        self.spread = rng.uniform(250, 700) * k                 # px the patch moves per unit of tan(bearing)
        self.bars = rng.choice((0, 1, 2, 3))                    # the window's bars: dark strips across the patch
        self.pgain = rng.uniform(0.5, 1.5)                      # how much brighter the patch is
        self.soft = rng.uniform(1, 6) * k                       # the patch's edge (penumbra)
        self.rx, self.ry = rng.uniform(-0.3, 0.3) * fw, rng.uniform(-0.3, 0.3) * fh   # the reflection off the patch
        self.rr = rng.uniform(8, 30) * k                        # the reflection's radius: as small as a leak's glint
        self.lx, self.ly = rng.uniform(0, fw), rng.uniform(0, fh)   # the lamp's bright spot
        self.lr, self.lk = rng.uniform(150, 600) * k, rng.uniform(0.2, 0.9)
        self.lamp_from, self.lamp_to = rng.uniform(15, 19), rng.uniform(22, 24.5)   # the clock's hours the lamp is on
        self.lamp_morning = rng.random() < 0.4
        self.ledx, self.ledy = rng.uniform(0.3, 0.7) * fw, rng.uniform(0.3, 0.7) * fh   # the LEDs' centre on the surface
        self.hang = rng.uniform(0, math.pi)                     # the headlights' band runs this way
        self.cold = rng.random() < P_COLD                       # the lamp is cold (an LED tube, a fluorescent one)
        self.dark = self.leds and rng.random() < P_DARK         # the LEDs light a dark room at high gain: grainy
        self.ledcross = rng.random() < P_LEDCROSS               # per check the room's light or the board's LEDs
        self.blockwb = rng.random() < P_BLOCKWB                 # the white balance corrected per block
        self.lampview = rng.random() < P_LAMPVIEW               # the lamp itself in view: clipped, with a halo
        self.stack = rng.random() < P_STACK                     # some checks average frames: less grain
        self.vx, self.vy = rng.uniform(0.1, 0.9) * fw, rng.uniform(0.05, 0.6) * fh   # the lamp in view
        self.vr = rng.uniform(15, 45) * k

    def _r(self, *key):
        """the room's own randomness for a key (a day, an hour): the same in every process (a str seed is hashed by
        SHA-512, not by Python's per-process hash)"""
        return random.Random(f"{self.seed}-" + "-".join(map(str, key)))

    def cloud(self, t):
        """1: clear sun, 0.2: overcast; the day's weather and the hour's"""
        day, hour = int(t // 86400), int(t // 3600)
        c = self._r("d", day).uniform(0.2, 1.0) * (0.5 if self.overcast else 1.0)
        return min(1.0, c * self._r("h", hour).uniform(0.75, 1.15))

    def led_on(self, t):
        """the board's LEDs light this check: an LED room always, a switching room by the hour"""
        return self.leds or (self.ledcross and self._r("x", int(t // 3600)).random() < 0.5)

    def stacked(self, t):
        """this check averaged several frames (a stacking room, by the hour)"""
        return self.stack and self._r("s", int(t // 3600)).random() < 0.5

    def lamp(self, t):
        if self.leds:
            return 0.0
        hr = dl.clock_hour(self.tz, t)
        on = self.lamp_from <= hr < self.lamp_to or (self.lamp_morning and 6 <= hr < 8)
        if self.basement:
            on = 7 <= hr < 23
        return 1.0 if on and self._r("l", int(t // 1800)).random() < 0.9 else 0.0

    def patch(self, t):
        """the sun patch: (centre x, y, half width, length, shear) in frame px, strength; None without direct sun"""
        if self.basement or self.leds:
            return None
        h, az = dl.sun(self.lat, self.lon, t)
        b = (az - self.win_az + 180) % 360 - 180                # the sun's bearing against the window's
        c = self.cloud(t)
        if h < 2 or abs(b) > 70 or c < 0.6:
            return None
        tb, th = math.tan(math.radians(b)), 1 / math.tan(math.radians(max(h, 5)))
        x = self.px + self.spread * tb
        y = self.py + self.spread * 0.5 * min(th, 4)
        if not (-self.pw < x < self.fw + self.pw and -self.pl * 3 < y < self.fh + self.pl * 3):
            return None
        s = self.pgain * min(1.0, math.sin(math.radians(h)) * 3) * (c - 0.5) * 2
        return x, y, self.pw / 2 * math.cos(math.radians(b)), self.pl * min(th, 4) / 2 + 10 * self.k, tb, s

    def car(self, t):
        """a car's headlights across the ceiling at t (night, one in three 10-min slots): (offset px, strength)"""
        if not self.headlights or self.basement or dl.sun(self.lat, self.lon, t)[0] > -4:
            return None
        r = self._r("c", int(t // 600))
        return (r.uniform(-0.5, 0.5) * self.fw, r.uniform(0.3, 1.0)) if r.random() < 0.33 else None

    def camera(self, t):
        """the camera's own state at t: (exposure factor, red gain, blue gain); a profile switch room jumps per check"""
        if not self.profile:
            return 1.0, 1.0, 1.0
        r = self._r("p", int(t // 3600))
        return r.uniform(0.75, 1.3), r.uniform(0.88, 1.12), r.uniform(0.88, 1.12)

    def level(self, t):
        """(daylight, lamp) in the room at t"""
        if self.leds:
            return 0.0, 0.0
        h = dl.sun(self.lat, self.lon, t)[0]
        d = 0.0 if self.basement else self.share * dl.daylight(h) * self.cloud(t)
        return d, self.lamp(t) * (1 - 0.5 * self.share)


def render(x, room, t, ox=0, oy=0, noise_seed=None):
    """x (uint8 RGB, a tile at ox, oy of the frame) as the room shows it at t"""
    hh, ww = x.shape[:2]
    yy, xx = np.mgrid[oy:oy + hh, ox:ox + ww].astype(np.float32)
    k = room.k
    if room.led_on(t):                                          # the board's LEDs: the same light at every check
        f = 0.15 + 0.85 * np.exp(-((xx - room.ledx) ** 2 + (yy - room.ledy) ** 2) / (2 * (room.fw * 0.45) ** 2))
        lvl, warm = 0.6, 0.3
    else:
        d, lp = room.level(t)
        g = ((xx / room.fw - 0.5) * math.cos(room.gang) + (yy / room.fh - 0.5) * math.sin(room.gang)) * 2
        f = 0.08 + d * (1 + room.gk * g)
        if lp:
            f = f + lp * (0.3 + room.lk * np.exp(-((xx - room.lx) ** 2 + (yy - room.ly) ** 2) / (2 * room.lr ** 2)))
        p = room.patch(t)
        if p is not None:
            cx, cy, hw, hl, sh, s = p
            u, v = (xx - cx) - sh * 0.4 * (yy - cy), yy - cy    # sheared: the patch leans with the bearing
            m = np.clip((hw - np.abs(u)) / room.soft + 0.5, 0, 1) * np.clip((hl - np.abs(v)) / room.soft + 0.5, 0, 1)
            for i in range(room.bars):                          # the window's bars across the patch
                bv = -hl + 2 * hl * (i + 1) / (room.bars + 1)
                m = m * (1 - 0.8 * np.clip(1.5 - np.abs(v - bv) / (4 * k), 0, 1))
            f = f + s * d * m * 3
            if room.reflection:                                 # a glint off water / glass, moving with the sun, rippling
                w = room._r("w", int(t // 60))
                rx, ry = cx + room.rx + w.uniform(-3, 3) * k, cy + room.ry + w.uniform(-3, 3) * k
                f = f + s * d * 4 * w.uniform(0.6, 1.0) * np.exp(-((xx - rx) ** 2 + (yy - ry) ** 2) / (2 * room.rr ** 2))
        warm = 0.0 if room.cold else lp / max(lp + d, 1e-3)     # the light's colour: lamp warm (or cold), daylight cold
        lvl = 0.08 + d + lp * (0.3 + room.lk * 0.3)             # the room's mean level: the exposure keeps it
        c = room.car(t)
        if c is not None:                                       # headlights: a soft band at most ~2x the room's light
            off, s = c                                          # (as the room's level, else a dark room blows it out)
            u = (xx - room.fw / 2) * math.cos(room.hang) + (yy - room.fh / 2) * math.sin(room.hang) - off
            f = f + s * 1.2 * lvl * np.exp(-u ** 2 / (2 * (60 * k) ** 2))
        if room.lampview and (lp or room.basement):             # the lamp facing the camera: clipped, its halo by the
            rr = (xx - room.vx) ** 2 + (yy - room.vy) ** 2      # exposure (the board meters on the room)
            f = f + lvl * (8 * (rr < room.vr ** 2) + 1.5 * np.exp(-rr / (2 * (room.vr * 4) ** 2)))
    ex, rg, bg = room.camera(t)
    col = np.array([(1 + 0.18 * warm - 0.06 * (1 - warm)) * rg, 1.0, (1 - 0.18 * warm + 0.08 * (1 - warm)) * bg],
                   np.float32)
    out = x.astype(np.float32) * (f / lvl * ex)[..., None] * col
    if room.blockwb:                                            # the board's per-block white balance: a smooth colour
        w = room._r("b", int(t // 3600))                        # map, other per check (+-6 % red / blue)
        ph = [w.uniform(0, 2 * math.pi) for _ in range(4)]
        u, v = xx / room.fw * 2 * math.pi, yy / room.fh * 2 * math.pi
        out[..., 0] *= 1 + 0.06 * np.cos(u * 0.75 + ph[0]) * np.cos(v * 0.6 + ph[1])
        out[..., 2] *= 1 + 0.06 * np.cos(u * 0.75 + ph[2]) * np.cos(v * 0.6 + ph[3])
    sd = 1.0 + 4.0 * (1 - min(1.0, lvl / 0.6))                  # gain up in the dark: more noise
    if room.led_on(t) and room.dark:
        sd = 7.0                                                # the dark room's high gain
    if room.stacked(t):
        sd *= 0.5                                               # 4 frames averaged: half the grain
    out += np.random.default_rng(noise_seed).normal(0, sd, out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def moments(room, rng, want=None, gap=(3600, 86400), tries=400):
    """(t1, t2) for a check pair, realistic UTC moments in the room's zone; want(room, t1, t2) -> bool: the use case's condition (tried up to `tries` times, else the last draw)"""
    for _ in range(tries):
        t1 = dl.T0 + rng.uniform(0, 365 * 86400)
        t2 = t1 + math.exp(rng.uniform(math.log(gap[0]), math.log(gap[1])))
        if want is None or want(room, t1, t2):
            break
    return t1, t2


def patch_shows(room, t1, t2):
    """the sun patch's centre is inside the picture at one of the two moments"""
    for t in (t1, t2):
        p = room.patch(t)
        if p is not None and 0 <= p[0] < room.fw and 0 <= p[1] < room.fh:
            return True
    return False
