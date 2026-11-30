"""The sun and the room's light by the clock, for MADE data only: the made rooms (lib/rooms) and the timed pairs
(scene()) put a sun patch, clouds and lamps where a real room's would be at that UTC moment, so the change net learns
light changes from the pictures. The nets get no time or sun inputs (user, 2026-11-20: "lets abandon sun input by
time. always better judge by picture"; ML.txt 4.13: the inputs, cond() then, lost to the pair alone on the use
cases). A made room's place is a real time zone's zone1970.tab point; the sun's height and direction come from the
low-precision almanac formula (about 0.01 degrees).

The made scene by the clock (scene()): a room with a daylight share w (0: a basement, lamps only), clouds, a lamp
switched by the local hour, sometimes direct sun through a window whose patch edges move at the sun's own angular
speed. -> how strong the light change between the two pictures is (0 .. 1, change_net.light's strength), whether a
lamp switched, and how far a sun patch's edge moved (pixels of the 1280x960 frame). The numbers are ours (2026-11-19),
not measured: real pictures over days replace them (ml-change-nets 6).
"""
import math
import os

T0 = 1767225600                 # 2026-01-01 00:00 UTC: the made pictures' times fall in one year from here


def zones(path="/usr/share/zoneinfo/zone1970.tab"):
    """[(zone, lat, lon)] of every zone's reference point: the system's zone1970.tab, else the tzdata package's (the
    change service on the Windows bench PC has no /usr/share/zoneinfo; zoneinfo itself uses that package there)"""
    if not os.path.exists(path):
        import importlib.resources
        path = str(importlib.resources.files("tzdata").joinpath("zoneinfo", "zone1970.tab"))
    out = []

    def deg(s, n):                              # +DDMM[SS] / +DDDMM[SS]
        v = int(s[1:1 + n]) + int(s[1 + n:3 + n]) / 60 + (int(s[3 + n:5 + n]) / 3600 if len(s) > 3 + n else 0)
        return v if s[0] == "+" else -v
    for line in open(path, encoding="utf-8"):   # the Windows default (cp1251) cannot read it
        if line.startswith("#"):
            continue
        cc, co, tz = line.split("\t")[:3]
        k = max(i for i, ch in enumerate(co) if ch in "+-")
        out.append((tz.strip(), deg(co[:k], 2), deg(co[k:], 3)))
    return out


def sun(lat, lon, utc):
    """-> (height, azimuth from north) in degrees"""
    d = utc / 86400 - 10957.5                   # days from J2000.0
    g = math.radians(357.529 + 0.98560028 * d)
    q = 280.459 + 0.98564736 * d
    ecl = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    e = math.radians(23.439 - 0.00000036 * d)
    ra = math.atan2(math.cos(e) * math.sin(ecl), math.cos(ecl))
    dec = math.asin(math.sin(e) * math.sin(ecl))
    gmst = (18.697374558 + 24.06570982441908 * d) % 24
    ha = math.radians(gmst * 15 + lon) - ra
    la = math.radians(lat)
    h = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(la) - math.sin(la) * math.cos(ha))
    return math.degrees(h), math.degrees(az) % 360


def clock_hour(tz, utc):
    """the legal clock's hour in the zone at utc, summer time included (people switch lamps by the clock; a pair over
    the switch night sees the lamps an hour off against the sun)"""
    import datetime
    import zoneinfo
    d = datetime.datetime.fromtimestamp(utc, zoneinfo.ZoneInfo(tz))
    return d.hour + d.minute / 60 + d.second / 3600


def daylight(h):
    """the share of full daylight at sun height h (degrees): none below civil twilight (-6), full from about 30"""
    return min(1.0, max(0.0, (math.sin(math.radians(h)) + 0.105) / 0.6))


def scene(rng, gap, t1=None):
    """one made pair of moments -> dict(tz, lat, lon, t1, t2, strength, lamp (switched), move (px of the 1280 frame
    the sun patch's edge moved; 0: no direct sun)); the place a real time zone's (its zone1970.tab point)"""
    tz, lat, lon = rng.choice(ZONES)
    t1 = T0 + rng.uniform(0, 365 * 86400) if t1 is None else t1
    lo, hi = (15, 300) if gap == "short" else (3600, 86400)
    t2 = t1 + math.exp(rng.uniform(math.log(lo), math.log(hi)))
    w = 0.0 if rng.random() < 0.3 else rng.uniform(0.2, 1.0)        # the room's daylight share
    h1, a1 = sun(lat, lon, t1)
    h2, a2 = sun(lat, lon, t2)
    c1 = rng.uniform(0.3, 1.0)
    if gap == "short":
        c2 = c1 * rng.uniform(0.4, 1.0) if rng.random() < 0.15 else c1     # a cloud passing
    else:
        c2 = rng.uniform(0.3, 1.0)

    def lamp_on(t, d):
        hr = clock_hour(tz, t)
        return rng.random() < (0.7 if (hr >= 6 and d < 0.3) or w == 0 else 0.15)
    d1, d2 = w * daylight(h1) * c1, w * daylight(h2) * c2
    l1 = lamp_on(t1, d1)
    l2 = (not l1 if rng.random() < 0.1 * (t2 - t1) / 300 else l1) if gap == "short" else lamp_on(t2, d2)
    v1, v2 = d1 + 0.5 * l1, d2 + 0.5 * l2
    strength = min(1.0, abs(v2 - v1) / max(v1, v2, 0.05) + 0.6 * (l1 != l2))
    move = 0.0
    if w > 0 and min(h1, h2) > 3 and min(c1, c2) > 0.7 and rng.random() < 0.5:   # direct sun on the surface
        ang = math.hypot(h2 - h1, (a2 - a1 + 180) % 360 - 180)          # degrees the sun went
        move = rng.uniform(0.1, 3.0) * math.radians(ang) * rng.uniform(1, 3) / 0.0035   # px of 3.5 mm
    return dict(tz=tz, lat=lat, lon=lon, t1=t1, t2=t2, strength=strength, lamp=l1 != l2, move=move)


def tag(tz, t1, t2):
    """the name's part for a pair's time zone and UTC moments (user, 2026-11-19: "always use realistic time for some
    specific timezone when generating test data, encode time and tz into filename of picture"; ml-naming: the name is
    the label): -tz<zone, / as .>-t<the second picture's unix s>-g<gap s>, e.g. -tzEurope.Riga-t1794463552-g3600"""
    return f"tz{tz.replace('/', '.')}-t{int(t2)}-g{int(t2 - t1)}"


ZONES = zones()
