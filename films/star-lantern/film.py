#!/usr/bin/env python3
"""
"The Runaway Star": a HasthiPeel Christmas Short (9:16, 30 s), made with the make-the-film method.

Two sentences: On Christmas evening in a Konkan village, the wind snaps the
string of the paper star lantern hanging by the porch and blows it away.
HasthiPeel catches it on his trunk and hangs it back, and as night falls every
star lantern down the lane lights up.

The characters are the owner's approved drawings from the canonical sheet (the
3/4 sitting pose, with the fawn on his head and two ants on his trunk, and the
expression heads), cut out by films/ant-bridge/cutouts.py and moved with
films/ant-bridge/rig.py. Nothing about them is redrawn, and he never walks.
Code paints the village, the star lantern, the night, the lights and all the
on-screen text, and synthesises the sound on the picture's clock.

Shorts rules: it opens mid-action, faces and text stay out of the bottom 22%
and the right 14% of the frame, and it ends on a trunk wave.

  python3 ../ant-bridge/cutouts.py           # once: cut the puppets from the sheet
  python3 film.py still --t 1 4 9.7 15 24    # single frames -> out/star-lantern/stills/
  python3 film.py film --size 540x960        # workprint
  python3 film.py film --size 1080x1920      # master, only after review
"""
import argparse
import importlib.util
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
AB = os.path.join(ROOT, 'films', 'ant-bridge')
OUTDIR = os.path.join(ROOT, 'out', 'star-lantern')
sys.path.insert(0, AB)
import rig  # noqa: E402

_spec = importlib.util.spec_from_file_location('ab', os.path.join(AB, 'film.py'))
ab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ab)
Painter, Raster, fbm = ab.Painter, ab.Raster, ab.fbm
ellipse_pts, bezier, tube_pts = ab.ellipse_pts, ab.bezier, ab.tube_pts
clamp, smooth, lerp, ease_io, ease_out = ab.clamp, ab.smooth, ab.lerp, ab.ease_io, ab.ease_out
put, SPR, PUP, hexc = ab.put, ab.SPR, ab.PUP, ab.hexc

FPS = 24
DUR = 30.0
NF = int(round(FPS * DUR))
SR = 48000
WS = 1.6
FONT = os.path.join(HERE, 'assets', 'Fredoka.ttf')

C = dict(ab.C)
C.update(
    sky_top=hexc('#46507E'), sky_mid=hexc('#A98AAE'), sky_low=hexc('#F2B68C'), glow=hexc('#FBD9A6'),
    palm=hexc('#6F8D55'), palm2=hexc('#46603A'), far_wall=hexc('#D9B79A'), far_roof=hexc('#A9583E'),
    earth=hexc('#C46A45'), earth2=hexc('#9C4E33'), earth3=hexc('#D99068'),
    wall=hexc('#B8573C'), wall2=hexc('#8E3F2C'), mortar=hexc('#E4B79A'), tile=hexc('#C9653D'),
    tile2=hexc('#94452B'), wood=hexc('#6B4630'), wood2=hexc('#4A2F22'), window=hexc('#FFD98A'),
    grass=hexc('#8FA45A'), grass2=hexc('#5F7A3E'),
    star=hexc('#E0533B'), star2=hexc('#F59A48'), star_lt=hexc('#FFE3A0'), gold=hexc('#F2C14E'),
    cord=hexc('#5A3B2A'),
)
INK = (106, 70, 48)

# --------------------------------------------------------------------------- #
# layout (world fractions; world == frame at camera zoom 1)
# --------------------------------------------------------------------------- #
HOR = 0.37                  # the far lane's ground line
ELE = (0.34, 0.865)         # bottom-centre of the sitting pose
ELE_SCALE = 1.55            # frame px per drawing px, at 540 px wide
EAVE = 0.30                 # the porch eave
RIDGE = 0.13
HOUSE_GROUND = 0.535
WIN = (0.735, 0.415)        # the lit window
HOUSE_X = 0.60              # the house wall starts here
TRUNK_PIVOT, TRUNK_TIP = (188, 142), (266, 126)   # drawing px; the tip is where the ants stand
REACH = (-10.0, 24.0)       # trunk lift (deg) and stretch (drawing px) when he hangs the star
STRING = 0.030              # star string, world heights, from the hold point to the star's top
STAR_R = 0.070              # star radius, world widths
# far houses down the lane, each with its own star lantern: (u, v of the ground, scale)
FAR = [(0.06, 0.368, 1.15), (0.20, 0.362, 1.0), (0.33, 0.357, 0.88),
       (0.44, 0.353, 0.78), (0.53, 0.350, 0.70)]

# --------------------------------------------------------------------------- #
# timing (seconds)
# --------------------------------------------------------------------------- #
T_SNAP = 1.25       # open: close on the star swinging in the wind; the string snaps
S_TUMBLE = 2.0      # wide: it bounces across the yard and the wind carries it off
T_LAND = 2.4
T_HOP = 3.1
T_LIFT = 3.55
S_SURPRISE = 6.0    # close-up: surprised; it is gone
S_CATCH = 7.6       # wide: the wind brings it back; he catches it on his trunk
T_CATCH = 9.6
S_THINK = 11.0      # close-up: where does it go? (looks up at the empty cord)
S_HANG = 12.8       # wide: he reaches up and hangs it back on the cord
T_REACH = 13.4
T_HOOK = 14.8
T_LOWER = 15.2
T_GLOW = 16.3       # it lights up bright again
T_NIGHT = 16.6      # night falls...
T_LANE = 17.3       # ...and every star down the lane lights up, one by one
S_KIND = 19.6       # close-up: kind smile in the star's glow
S_NIGHT = 22.0      # wide: the village at night
S_WAVE = 26.0       # sign-off: trunk wave, "Merry Christmas!", "Follow for more"


def shot(t):
    for name, a in [('wave', S_WAVE), ('night', S_NIGHT), ('kind', S_KIND), ('hang', S_HANG),
                    ('think', S_THINK), ('catch', S_CATCH), ('surprise', S_SURPRISE), ('tumble', S_TUMBLE)]:
        if t >= a:
            return name
    return 'open'


def c01(x):
    return min(max(x, 0.0), 1.0)


def night(t):
    return ease_io(c01((t - T_NIGHT) / 2.9))


def lane_light(i, t):
    """0..1 for far star i, with a little flicker as it comes on"""
    u = t - (T_LANE + 0.34 * i)
    if u <= 0:
        return 0.0
    return min(1.0, u / 0.12) * (1 + 0.25 * math.exp(-u * 6) * math.sin(u * 40))


def wind(t):
    """gustiness 0..1"""
    g = 0.35 + 0.65 * math.exp(-((t - 1.0) / 1.3) ** 2) + 0.8 * math.exp(-((t - 4.2) / 1.0) ** 2) \
        + 0.6 * math.exp(-((t - 8.3) / 1.0) ** 2)
    return min(g, 1.2) * (1 - 0.8 * night(t))


# --------------------------------------------------------------------------- #
# painting the world once
# --------------------------------------------------------------------------- #
def _blades(R, rng, x, y, L, n, k, spread=0.35):
    out = []
    for j in range(n):
        a = (j - (n - 1) / 2) * spread + rng.normal(0, 0.1)
        out.append(tube_pts(bezier((x, y), (x + a * L * 0.3, y - L * 0.5), (x + a * L * 0.7, y - L * 0.85),
                                   (x + a * L, y - L), 6), 1.5 * k, 0.3 * k))
    return out


def paint_world(W, H, seed=12):
    k = W / 540
    pt = Painter(H, W, seed, k)
    pt.rgb[:] = C['paper']
    R = Raster(W, H, 0, 0, 1.0, ss=2)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn, xn = yy / H, xx / W
    rng = np.random.default_rng(seed)
    # --- dusk sky: indigo above, rose, then a warm band low down
    pt.glaze_d(0.55 * smooth(HOR, 0.30, yn), C['sky_low'])
    pt.glaze_d(0.45 * smooth(0.36, 0.12, yn) * (0.8 + 0.3 * pt.mottle), C['sky_mid'])
    pt.glaze_d(0.70 * smooth(0.22, 0.0, yn) * (0.8 + 0.3 * pt.mottle), C['sky_top'])
    cl = fbm(H, W, 70 * k, seed + 1, 4)
    pt.glaze_d(0.25 * smooth(0.58, 0.8, cl) * smooth(0.10, 0.20, yn) * smooth(0.42, 0.30, yn), C['sky_mid'])
    sky = (yn < HOR).astype(np.float32)
    # --- coconut palms behind the lane
    palms = []
    for x0, h, lean in [(0.09, 0.25, 0.05), (0.27, 0.29, -0.04), (0.47, 0.22, 0.05)]:
        bx, by = x0 * W, (HOR - 0.01) * H
        top = (bx + lean * W, by - h * H)
        stem = tube_pts(bezier((bx, by), (bx, by - h * H * 0.4), (top[0] - lean * W * 0.3, top[1] + h * H * 0.3),
                               top, 12), 3.2 * k, 2.0 * k)
        palms.append(stem)
        for a in np.linspace(-3.1, -0.05, 10) + rng.normal(0, 0.06, 10):
            L = rng.uniform(0.13, 0.17) * W
            tip = (top[0] + math.cos(a) * L, top[1] + math.sin(a) * L * 0.45 + L * 0.42)
            mid = np.asarray(bezier(top, (top[0] + math.cos(a) * L * 0.5, top[1] + math.sin(a) * L * 0.6 - L * 0.1),
                                    (tip[0], tip[1] - L * 0.2), tip, 16))
            # a frond: a midrib with a fringe of drooping leaflets, longest near the middle
            palms.append(tube_pts(mid, 1.6 * k, 0.5 * k))
            d = np.gradient(mid, axis=0)
            d = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
            for j in range(2, len(mid) - 1):
                u = j / (len(mid) - 1)
                ln = L * 0.17 * math.sin(u * math.pi) ** 0.6 + 2 * k
                for side in (-1, 1):
                    ang = math.atan2(d[j, 1], d[j, 0]) + side * 0.9
                    e = mid[j] + ln * np.array([math.cos(ang), math.sin(ang) + 0.6])
                    palms.append(tube_pts(np.array([mid[j], (mid[j] + e) / 2 + [0, 0.15 * ln], e]), 1.5 * k, 0.4 * k))
    pm = R.poly(*palms)
    pt.wash(pm, C['palm'], 0.75, edge=0.4, cover=False)
    pt.line(pm, C['palm2'], 0.4)
    pt.glaze(pm * smooth(0.5, 0.7, fbm(H, W, 8 * k, seed + 2, 2)), C['palm2'], 0.35)
    sky = sky * (1 - pm)
    # --- the far lane: small whitewashed houses with tiled roofs, getting smaller
    walls, roofs = [], []
    for u, v, s in FAR:
        cx, gy = u * W, v * H
        w, h = 0.11 * W * s, 0.075 * W * s
        walls.append(np.array([(cx - w / 2, gy), (cx + w / 2, gy), (cx + w / 2, gy - h), (cx - w / 2, gy - h)]))
        roofs.append(np.array([(cx - w * 0.62, gy - h), (cx + w * 0.62, gy - h), (cx + w * 0.30, gy - h - 0.75 * h),
                               (cx - w * 0.30, gy - h - 0.75 * h)]))
    wm, rm = R.poly(*walls), R.poly(*roofs)
    pt.wash(wm, C['far_wall'], 0.7, edge=0.4, cover=False)
    pt.wash(rm, C['far_roof'], 0.8, edge=0.5, cover=False)
    pt.line(np.maximum(wm, rm), C['ink'], 0.35)
    doors = []
    for u, v, s in FAR:
        cx, gy = u * W, v * H
        doors.append(np.array([(cx - 0.008 * W * s, gy), (cx + 0.008 * W * s, gy), (cx + 0.008 * W * s, gy - 0.04 * W * s),
                               (cx - 0.008 * W * s, gy - 0.04 * W * s)]))
    pt.wash(R.poly(*doors), C['wood'], 0.7, edge=0.3, wob=False, cover=False)
    sky = sky * (1 - np.maximum(wm, rm))
    # --- the yard: red laterite earth, darker toward us, with grass at the edges
    ground = (yn >= HOR - 0.004).astype(np.float32)
    pt.wash(ground, C['earth3'], 0.55, edge=0.2, cover=False)
    pt.glaze_d(ground * (0.30 + 0.40 * smooth(HOR, 1.0, yn)) * (0.85 + 0.25 * pt.mottle), C['earth'])
    pt.glaze_d(ground * 0.14 * smooth(0.6, 0.8, fbm(H, W, 7 * k, seed + 5, 3)), C['earth2'])
    tufts = []
    for _ in range(70):
        x = rng.uniform(0, 1) * W
        v = rng.uniform(HOR + 0.01, 1.0)
        if 0.0 < x / W < 0.70 and 0.45 < v < 0.9:
            continue                         # not under him
        L = rng.uniform(7, 16) * k * (0.5 + v)
        tufts += _blades(R, rng, x, v * H, L, 4, k)
    tf = R.poly(*tufts)
    pt.wash(tf, C['grass'], 0.65, edge=0.3, wob=False, cover=False)
    pt.glaze(tf, C['grass2'], 0.3)
    # --- the house: laterite wall, a warm window and a door, Mangalore-tile roof
    hx0, gy = HOUSE_X * W, HOUSE_GROUND * H
    wall = ((xx >= hx0) & (yy >= EAVE * H) & (yy <= gy)).astype(np.float32)
    pt.wash(wall, C['wall'], 0.85, edge=0.5)
    blocks = np.zeros((H, W), np.float32)
    bh = 0.022 * H
    row = np.floor((yy - EAVE * H) / bh)
    bx = (xx + (row % 2) * 0.04 * W) % (0.08 * W)
    blocks += (np.abs((yy - EAVE * H) % bh) < 1.0 * k) | (bx < 1.0 * k)
    pt.glaze(blocks * wall, C['mortar'], 0.35)
    pt.glaze(wall * smooth(0.5, 0.75, fbm(H, W, 10 * k, seed + 6, 3)), C['wall2'], 0.3)
    win = ((np.abs(xn - WIN[0]) < 0.045) & (np.abs(yn - WIN[1]) < 0.040)).astype(np.float32)
    pt.wash(win, C['window'], 0.8, edge=0.2, wob=False)
    bars = win * ((np.abs(xn - WIN[0]) < 0.003) | (np.abs(yn - WIN[1]) < 0.002))
    pt.wash(bars, C['wood2'], 0.9, edge=0.1, wob=False)
    pt.line(win, C['wood2'], 0.9, 1.5)
    door = ((np.abs(xn - 0.90) < 0.05) & (yy > (HOUSE_GROUND - 0.18) * H) & (yy < gy)).astype(np.float32)
    pt.wash(door, C['wood'], 0.9, edge=0.4, wob=False)
    pt.glaze(door * (np.abs(xn - 0.90) < 0.004), C['wood2'], 0.6)
    pt.line(wall, C['ink'], 0.4)
    # a step and a shadow line along the base
    step = ((xx >= hx0 - 0.01 * W) & (yy > gy - 0.004 * H) & (yy < gy + 0.012 * H)).astype(np.float32)
    pt.wash(step, C['earth2'], 0.6, edge=0.4, wob=False)
    roof = R.poly(np.array([(0.50 * W, EAVE * H), (1.02 * W, EAVE * H), (1.02 * W, RIDGE * H), (0.68 * W, RIDGE * H)]))
    pt.wash(roof, C['tile'], 0.85, edge=0.5)
    # rows of half-round tiles
    tr = roof * (((yy - RIDGE * H) % (0.018 * H)) < 1.6 * k)
    sc = roof * (np.abs(np.sin((xx / W) * math.pi * 46 + (yy / H) * 9)) > 0.93)
    pt.glaze(np.maximum(tr, sc * 0.6), C['tile2'], 0.55)
    pt.glaze(roof * smooth(0.4, 0.75, fbm(H, W, 18 * k, seed + 7, 3)), C['tile2'], 0.25)
    fascia = ((xx >= 0.50 * W) & (yy >= EAVE * H) & (yy < (EAVE + 0.012) * H)).astype(np.float32)
    pt.wash(fascia, C['wood'], 0.9, edge=0.3, wob=False)
    pt.line(np.maximum(roof, fascia), C['ink'], 0.45)
    sky = sky * (1 - roof)
    return pt.rgb.copy(), np.clip(sky, 0, 1)


def paint_star(n=240, seed=3):
    """A paper star lantern (RGBA), point up, centre in the middle."""
    pt = Painter(n, n, seed, n / 240)
    R = Raster(n, n, 0, 0, 1.0, ss=3)
    c = n / 2
    ro, ri = 0.44 * n, 0.21 * n

    def starpts(ro, ri):
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r = ro if i % 2 == 0 else ri
            pts.append((c + r * math.cos(a), c + r * math.sin(a)))
        return np.array(pts)
    m = R.poly(starpts(ro, ri))
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    d = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / ro
    pt.wash(m, C['star'], 0.85, edge=0.6)
    # the lamp inside shows through the paper: warm toward the middle
    inner = np.clip(1 - d * 1.5, 0, 1) * m
    pt.rgb = pt.rgb * (1 - inner[..., None]) + C['star_lt'] * inner[..., None]
    mid = np.clip(1 - np.abs(d - 0.55) * 3, 0, 1) * m
    pt.glaze(mid, C['star2'], 0.5)
    # a gold paper trim just inside the edge, and creases to each point
    trim = R.poly(starpts(ro, ri)) - R.poly(starpts(ro * 0.86, ri * 0.86))
    pt.wash(np.clip(trim, 0, 1), C['gold'], 0.85, edge=0.3, wob=False)
    creases = []
    for i in range(5):
        a = -math.pi / 2 + i * 2 * math.pi / 5
        creases.append(tube_pts(np.array([(c, c), (c + ro * 0.84 * math.cos(a), c + ro * 0.84 * math.sin(a))]),
                                0.9, 0.5))
    pt.glaze(R.poly(*creases) * m, C['star'], 0.5)
    hole = R.poly(ellipse_pts(c, c, 0.085 * n, 0.085 * n))
    pt.wash(hole, hexc('#FFF4CF'), 0.9, edge=0.1, wob=False)
    pt.line(m, C['ink'], 0.6)
    pt.line(hole, C['gold'], 0.6)
    rgba = np.dstack([clamp(pt.rgb), np.maximum(pt.alpha, hole)])
    return Image.fromarray((rgba * 255).astype(np.uint8), 'RGBA')


# --------------------------------------------------------------------------- #
# camera
# --------------------------------------------------------------------------- #
def clamp_cam(cam):
    cx, cy, z = cam
    h = 0.5 / z
    return (min(max(cx, h), 1 - h), min(max(cy, h), 1 - h), z)


def sample(img, cam, W, H):
    cx, cy, z = clamp_cam(cam)
    a = WS / z
    data = (a, 0, (cx - 0.5 / z) * W * WS, 0, a, (cy - 0.5 / z) * H * WS)
    return img.transform((W, H), Image.AFFINE, data, Image.BICUBIC)


def to_screen(cam, u, v, W, H):
    cx, cy, z = clamp_cam(cam)
    return ((u - cx) * z + 0.5) * W, ((v - cy) * z + 0.5) * H


def camera(t):
    sh = shot(t)
    hu, hv = hook()
    if sh == 'open':
        u = t / S_TUMBLE
        shake = 0.003 * math.sin(t * 23) * wind(t)
        return (hu - 0.02 + shake, hv + 0.03, 2.3 + 0.15 * u)
    if sh == 'tumble':
        u = ease_io(c01((t - S_TUMBLE) / 3.4))
        return (0.5, 0.5, 1.0 + 0.04 * u)
    if sh == 'catch':
        u = ease_io(c01((t - S_CATCH) / 3.4))
        return (lerp(0.50, 0.55, u), lerp(0.50, 0.58, u), lerp(1.04, 1.25, u))
    if sh == 'hang':
        a = ease_io(c01((t - S_HANG) / 2.0))
        b = ease_io(c01((t - (T_GLOW + 0.3)) / 2.4))
        return (lerp(lerp(0.55, 0.60, a), 0.5, b), lerp(lerp(0.58, 0.60, a), 0.5, b), lerp(lerp(1.25, 1.55, a), 1.0, b))
    if sh == 'night':
        u = ease_io(c01((t - S_NIGHT) / 4.0))
        return (0.5, lerp(0.5, 0.46, u), 1.0 + 0.08 * u)
    return (0.5, 0.5, 1.0)


# --------------------------------------------------------------------------- #
# the elephant: sitting by the porch
# --------------------------------------------------------------------------- #
def ele_rect(W, H):
    s = ELE_SCALE * W / 540
    im = SPR['ele_sit34']
    return ELE[0] * W - im.width * s / 2, ELE[1] * H - im.height * s, s


def ele_point(px, py):
    W, H = G['W'], G['H']
    x0, y0, s = ele_rect(W, H)
    return (x0 + px * s) / W, (y0 + py * s) / H


def rot_about(p, c, deg):
    a = math.radians(deg)
    dx, dy = p[0] - c[0], p[1] - c[1]
    return c[0] + math.cos(a) * dx - math.sin(a) * dy, c[1] + math.sin(a) * dx + math.cos(a) * dy


def reach(t):
    """0..1: how far he is stretching up to the cord"""
    return ease_io(c01((t - T_REACH) / 1.2)) * (1 - ease_io(c01((t - T_LOWER) / 0.7)))


def trunk_state(t):
    """(angle deg, stretch px) for the trunk; negative angle lifts it"""
    a = 2.0 * math.sin(t * 1.4)
    if T_CATCH - 0.6 < t:                     # reaches for the star, then holds it steady
        a += -7 * ease_io(c01((t - (T_CATCH - 0.6)) / 0.5)) + 5 * ease_io(c01((t - T_CATCH) / 0.6))
        if t > T_CATCH:
            v = t - T_CATCH
            a += 3.5 * math.exp(-v * 5) * math.sin(v * 26)      # the catch bounces his trunk
    r = reach(t)
    a = lerp(a, REACH[0], r)
    stretch = REACH[1] * r
    if t > T_GLOW:                            # happy trunk sway
        a += 3 * math.sin((t - T_GLOW) * 2.2) * c01((t - T_GLOW) / 0.6)
    return a, stretch


def head_angle(t):
    a = 0.0
    if S_TUMBLE < t < S_SURPRISE + 0.1:       # follows the star up and away
        a = -3.5 * ease_io(c01((t - T_LIFT) / 1.2))
    if S_CATCH <= t < S_THINK:
        a = -2.5 * (1 - ease_io(c01((t - (T_CATCH - 0.4)) / 0.6)))
    if t > T_CATCH:
        a += 2.0 * math.exp(-(t - T_CATCH) * 3) * math.sin((t - T_CATCH) * 9)
    if t > T_GLOW:
        a += 1.2 * math.sin((t - T_GLOW) * 2.2 + 1.0)
    return a


def ele_pose(t):
    a, st = trunk_state(t)
    happy = t > T_GLOW
    rate, amp = (0.8, 7.0) if happy else (0.45, 5.0)
    if S_TUMBLE < t < S_CATCH:
        rate, amp = 0.9, 4.0
    look = 0.0
    if S_TUMBLE < t < S_CATCH + 1.0:
        look = -8 * ease_io(c01((t - T_LIFT) / 1.0))
    if t > T_GLOW:
        look = 6 * math.sin((t - T_GLOW) * 2.0)
    pose = {'breath': (0, 0, -1.3 * math.sin(t * 2 * math.pi * 0.4)),
            'earl': (-rig.flap(t, rate, amp), 0, 0), 'earr': (rig.flap(t, rate, amp, 0.3), 0, 0),
            'trunk': (a, st, 0), 'head': (head_angle(t), 0, 0), 'deerhead': (look, 0, 0)}
    if happy:
        pose['deer'] = (0, 0, -abs(math.sin((t - T_GLOW) * 2 * math.pi * 0.9)) * 2.5)
    return pose


def trunk_tip(t):
    """the trunk tip in the drawing's pixels, after the rig moves it"""
    a, st = trunk_state(t)
    p = rot_about(TRUNK_TIP, TRUNK_PIVOT, a * 0.95)
    p = (p[0] + st * 0.95, p[1])
    p = rot_about(p, (140, 186), head_angle(t) * 0.95)
    return p[0], p[1] - 1.3 * math.sin(t * 2 * math.pi * 0.4) * 0.75


def hook():
    """the loop at the end of the cord: exactly where his trunk tip gets to when he reaches"""
    a, st = REACH
    p = rot_about(TRUNK_TIP, TRUNK_PIVOT, a * 0.95)
    return ele_point(p[0] + st * 0.95, p[1] - 2)


def put_pup(cv, name, pose, blink, x, y, scale, rot=0.0, anchor=(0.5, 1.0), fade=None):
    im = PUP[name].render(pose, blink)
    if fade is not None:                      # soften the bottom edge of a head close-up
        a = np.asarray(im).copy()
        h = a.shape[0]
        r = np.clip((np.arange(h) - (1 - fade) * h) / (fade * h), 0, 1)
        a[..., 3] = (a[..., 3] * (1 - r * r * (3 - 2 * r))[:, None]).astype(np.uint8)
        im = Image.fromarray(a, 'RGBA')
    w0, h0 = SPR[name].size
    P = rig.PAD
    a = ((P + anchor[0] * w0) / (w0 + 2 * P), (P + anchor[1] * h0) / (h0 + 2 * P))
    put(cv, im, x, y, scale, rot, a)


# --------------------------------------------------------------------------- #
# the star lantern
# --------------------------------------------------------------------------- #
def catmull(keys, t):
    """keys: [(time, u, v)] -> (u, v) on a Catmull-Rom curve"""
    ts = [k[0] for k in keys]
    if t <= ts[0]:
        return keys[0][1:]
    if t >= ts[-1]:
        return keys[-1][1:]
    i = max(j for j in range(len(ts) - 1) if ts[j] <= t)
    p0 = np.array(keys[max(i - 1, 0)][1:])
    p1, p2 = np.array(keys[i][1:]), np.array(keys[i + 1][1:])
    p3 = np.array(keys[min(i + 2, len(keys) - 1)][1:])
    u = (t - ts[i]) / (ts[i + 1] - ts[i])
    q = 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
               + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3)
    return float(q[0]), float(q[1])


def swing(t, t0, a0, w=3.4, damp=0.6):
    v = t - t0
    return a0 * math.exp(-v * damp) * math.cos(v * w)


def star_state(t):
    """dict(c=(u, v) centre, rot deg, hold=(u, v) or None, layer, glow, spin)"""
    hu, hv = hook()
    L = STRING + STAR_R * G['W'] / G['H']
    if t < T_SNAP:                                       # hanging, swinging hard in the gusts
        a = math.radians(28 * math.sin(t * 5.2) * (0.6 + 0.4 * wind(t)) + 10 * math.sin(t * 2.3))
        return dict(c=(hu + math.sin(a) * L * G['H'] / G['W'], hv + math.cos(a) * L), rot=-math.degrees(a),
                    hold=(hu, hv), layer='back', glow=1.0)
    if t < S_TUMBLE:                                     # snapped: falls and is blown out of shot
        a0 = math.radians(28 * math.sin(T_SNAP * 5.2) * (0.6 + 0.4 * wind(T_SNAP)) + 10 * math.sin(T_SNAP * 2.3))
        c0 = (hu + math.sin(a0) * L * G['H'] / G['W'], hv + math.cos(a0) * L)
        v = t - T_SNAP
        return dict(c=(c0[0] + 0.06 * v, c0[1] + 0.12 * v * v + 0.02 * v), rot=-math.degrees(a0) + 160 * v,
                    hold=None, layer='front', glow=1.0)
    if t < S_SURPRISE:                                   # bounces across the yard, then the wind takes it
        keys = [(S_TUMBLE, 0.80, 0.58), (T_LAND, 0.82, 0.80), (2.75, 0.85, 0.71), (T_HOP, 0.87, 0.80),
                (3.32, 0.875, 0.765), (T_LIFT, 0.86, 0.80),
                (4.05, 0.72, 0.55), (4.6, 0.45, 0.30), (5.2, 0.20, 0.20), (5.7, 0.00, 0.14), (6.1, -0.15, 0.10)]
        c = catmull(keys, t)
        spin = 90 * (t - S_TUMBLE) + (220 * (t - T_LIFT) if t > T_LIFT else 0)
        return dict(c=c, rot=spin, hold=None, layer='front', glow=1.0)
    if t < T_CATCH:                                      # back on the wind, swooping down to his trunk
        tip = ele_point(*trunk_tip(T_CATCH))
        land = (tip[0] + 0.004, tip[1] + L)
        keys = [(S_SURPRISE, -0.15, 0.12), (8.0, 0.05, 0.16), (8.5, 0.30, 0.22), (8.9, 0.52, 0.30),
                (9.25, 0.62, 0.48), (T_CATCH, land[0], land[1])]
        c = catmull(keys, t)
        rot = 200 * (t - S_SURPRISE) * (1 - c01((t - 8.9) / 0.7)) + 0
        rot = rot % 360
        if t > 8.9:
            rot = lerp(rot, 0.0, ease_io(c01((t - 8.9) / 0.7)))
        return dict(c=c, rot=rot, hold=None, layer='front', glow=1.0)
    # caught: it dangles from his trunk tip, then from the cord once he hangs it back
    held = t < T_HOOK
    if held:
        hold = ele_point(*trunk_tip(t))
        a = math.radians(swing(t, T_CATCH, 26, 3.8, 0.9) + (6 * math.sin((t - T_REACH) * 3) * reach(t)))
    else:
        hold = (hu, hv)
        a = math.radians(swing(t, T_HOOK, 14, 3.4, 0.8) + 3.5 * math.sin(t * 1.7) * c01((t - T_HOOK) / 2))
    glow = 1.0 + 0.8 * ease_out(c01((t - T_GLOW) / 0.25)) * (0.75 + 0.25 * math.exp(-(t - T_GLOW) * 2)) \
        if t > T_GLOW else 1.0
    return dict(c=(hold[0] + math.sin(a) * L * G['H'] / G['W'], hold[1] + math.cos(a) * L), rot=-math.degrees(a),
                hold=hold, layer='back', glow=glow)


def draw_star(cv, cam, st, t, W, H, scale=1.0):
    z = clamp_cam(cam)[2]
    X, Y = to_screen(cam, *st['c'], W, H)
    R = STAR_R * W * z * scale
    d = ImageDraw.Draw(cv)
    if st['hold'] is not None:
        hx, hy = to_screen(cam, *st['hold'], W, H)
        a = math.radians(st['rot'])
        top = (X + math.sin(a) * R * 0.9, Y - math.cos(a) * R * 0.9)
        d.line([(hx, hy), top], fill=tuple(int(c * 255) for c in C['cord']) + (255,), width=max(1, int(1.6 * z * W / 540)))
    # two paper streamers from the lower points: they hang down and trail the swing
    a = math.radians(st['rot'])
    for side, th in ((-1, 126), (1, 54)):
        ang0 = math.radians(th) + a
        p = np.array([X + 0.80 * R * math.cos(ang0), Y + 0.80 * R * math.sin(ang0)])
        pts = [p.copy()]
        for j in range(10):
            u = (j + 1) / 10
            phi = -0.55 * a * u + 0.35 * math.sin(t * 5.5 + side * 1.3 + u * 3.0) * u + side * 0.10
            p = p + (R * 1.5 / 10) * np.array([math.sin(phi), math.cos(phi)])
            pts.append(p.copy())
        pts = np.array(pts)
        dd = np.gradient(pts, axis=0)
        nr = np.stack([dd[:, 1], -dd[:, 0]], 1) / np.maximum(np.linalg.norm(dd, axis=1, keepdims=True), 1e-6)
        wd = R * 0.10 * (1 - 0.35 * np.linspace(0, 1, len(pts)))[:, None]
        poly = [tuple(q) for q in np.concatenate([pts + nr * wd, (pts - nr * wd)[::-1]])]
        col = C['gold'] if side < 0 else C['star2']
        d.polygon(poly, fill=tuple(int(c * 255) for c in col) + (255,), outline=INK + (200,))
    im = G['star']
    put(cv, im, X, Y, 2 * R / (0.88 * im.width), st['rot'], (0.5, 0.5))
    return X, Y, R


# --------------------------------------------------------------------------- #
# light: glows are added after the grade, so they shine in the dark
# --------------------------------------------------------------------------- #
def add_glows(rgb, glows):
    H, W = rgb.shape[:2]
    g = np.zeros_like(rgb)
    for X, Y, r, col, inten in glows:
        if inten <= 0.002:
            continue
        x0, x1 = int(max(0, X - 3 * r)), int(min(W, X + 3 * r))
        y0, y1 = int(max(0, Y - 3 * r)), int(min(H, Y + 3 * r))
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        f = np.exp(-((xx - X) ** 2 + (yy - Y) ** 2) / (r * r)) * inten
        g[y0:y1, x0:x1] += f[..., None] * np.asarray(col, np.float32)
    return 1 - (1 - rgb) * (1 - np.clip(g, 0, 1))


def grade(rgb, t, nk=1.0):
    n = night(t) * nk
    lum = rgb @ np.array([0.3, 0.59, 0.11], np.float32)
    dusk = rgb * np.array([1.02, 0.97, 0.98], np.float32)
    if n > 0.001:
        blue = (rgb * 0.35 + lum[..., None] * 0.65) * np.array([0.58, 0.72, 1.12], np.float32) * 0.74
        dusk = dusk * (1 - n) + blue * n
    return dusk


def text(cv, s, cx, cy, size, fill, pop=1.0, alpha=1.0, weight=b'Bold'):
    if alpha <= 0.01 or pop <= 0.01:
        return
    f = ImageFont.truetype(FONT, max(4, int(size * pop)))
    f.set_variation_by_name(weight)
    W, H = cv.size
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    sw = max(2, int(size * pop * 0.09))
    d.text((cx + sw * 0.5, cy + sw * 0.9), s, font=f, anchor='mm', fill=(60, 36, 24, 120), stroke_width=sw,
           stroke_fill=(60, 36, 24, 120))
    d.text((cx, cy), s, font=f, anchor='mm', fill=fill + (255,), stroke_width=sw, stroke_fill=INK + (255,))
    if alpha < 1:
        a = np.asarray(lay).copy()
        a[..., 3] = (a[..., 3] * alpha).astype(np.uint8)
        lay = Image.fromarray(a, 'RGBA')
    cv.alpha_composite(lay)


def pop_in(t, t0, d=0.35):
    u = t - t0
    if u <= 0:
        return 0.0
    return 1 + 0.18 * math.exp(-u * 7) * math.sin(u * 18) - math.exp(-u * 18)


# --------------------------------------------------------------------------- #
# per frame
# --------------------------------------------------------------------------- #
G = {}


def setup(W, H):
    ab.load_sprites()
    G['W'], G['H'] = W, H
    WW, WH = int(W * WS), int(H * WS)
    world, sky = paint_world(WW, WH)
    G['world'] = Image.fromarray((clamp(world) * 255 + 0.5).astype(np.uint8)).convert('RGBA')
    G['sky'] = sky
    G['star'] = paint_star()
    G['paper'] = (0.95 + 0.05 * fbm(H, W, 2.2 * W / 540, 90, 2))[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    G['vign'] = (1 - 0.12 * (((xx / W - 0.5) * 1.6) ** 2 + ((yy / H - 0.5) * 1.3) ** 2))[..., None]
    rng = np.random.default_rng(77)
    stars = []
    while len(stars) < 70:
        u, v = rng.uniform(0, 1), rng.uniform(0.02, 0.40)
        iy, ix = int(v * WH), int(u * WW)
        if sky[iy, ix] > 0.9:
            stars.append((u, v, rng.uniform(0.6, 1.6), rng.uniform(0, 6.28), rng.uniform(1.5, 4.0)))
    G['sky_stars'] = stars
    G['flies'] = [(rng.uniform(0.05, 0.95), rng.uniform(0.55, 0.80), rng.uniform(0, 6.28), rng.uniform(0.4, 0.9))
                  for _ in range(9)]


def backdrop(cam, t, W, H, blur=0.0):
    cv = sample(G['world'], cam, W, H)
    if blur:
        cv = cv.filter(ImageFilter.GaussianBlur(blur))
    return cv


def far_stars(cv, litcv, cam, t, W, H, glows, scale=1.0):
    """each house down the lane has its own star; they light up nearest-to-us first"""
    z = clamp_cam(cam)[2]
    for i, (u, v, s) in enumerate(FAR):
        X, Y = to_screen(cam, u, v - 0.075 * W / H * s * 1.75 - 0.004, W, H)
        R = 0.024 * W * s * z * scale
        lit = lane_light(len(FAR) - 1 - i, t)
        im = G['star']
        args = (X, Y, 2 * R / (0.88 * im.width), 6 * math.sin(t * 1.3 + i), (0.5, 0.5))
        put(cv, im, *args)
        if lit > 0.01 and litcv is not None:
            put(litcv, im, *args, alpha=min(lit, 1.0))
        glows.append((X, Y, R * 3.2, C['glow'], 0.40 * lit))
        glows.append((X, Y, R * 1.1, (1.0, 0.9, 0.7), 0.12 * lit))


def black(im):
    a = np.asarray(im).copy()
    a[..., :3] = 0
    return Image.fromarray(a, 'RGBA')


def frame(t):
    W, H = G['W'], G['H']
    k = W / 540
    sh = shot(t)
    if sh in ('surprise', 'think', 'kind', 'wave'):
        return closeup(t, sh)
    cam = camera(t)
    z = clamp_cam(cam)[2]
    cv = backdrop(cam, t, W, H)
    glows = []
    n = night(t)
    # the window's warm light
    wx, wy = to_screen(cam, *WIN, W, H)
    glows.append((wx, wy, 0.09 * W * z, C['glow'], 0.10 + 0.35 * n))
    litcv = Image.new('RGBA', (W, H), (0, 0, 0, 0))     # what shines by its own light
    far_stars(cv, litcv, cam, t, W, H, glows)
    st = star_state(t)
    # the cord from the eave to its loop
    hu, hv = hook()
    d = ImageDraw.Draw(cv)
    sway = 0.004 * math.sin(t * 4.1) * wind(t) if not (st['hold'] == (hu, hv)) else 0.0
    ex, ey = to_screen(cam, hu, EAVE + 0.012, W, H)
    lx, ly = to_screen(cam, hu + sway, hv, W, H)
    cw = max(1, int(1.8 * z * k))
    d.line([(ex, ey), (lx, ly)], fill=tuple(int(c * 255) for c in C['cord']) + (255,), width=cw)
    r = 3.0 * z * k
    d.ellipse([lx - r, ly - r * 0.3, lx + r, ly + r * 1.7], outline=tuple(int(c * 255) for c in C['cord']) + (255,),
              width=cw)
    if st['layer'] == 'back':
        X, Y, R = draw_star(cv, cam, st, t, W, H)
        draw_star(litcv, cam, st, t, W, H)
    # ---- the elephant ----
    x0, y0, s = ele_rect(W, H)
    X0, Y0 = to_screen(cam, *ELE, W, H)
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    sw_ = 0.40 * SPR['ele_sit34'].width * s * z
    ImageDraw.Draw(lay).ellipse([X0 - sw_, Y0 - 14 * k * z, X0 + sw_ * 1.1, Y0 + 12 * k * z],
                                fill=tuple(int(c * 255) for c in C['shadow']) + (90,))
    cv.alpha_composite(lay.filter(ImageFilter.GaussianBlur(7 * k * z)))
    blinks = [1.9, 4.9, 8.2, T_CATCH + 0.2, 13.0, T_GLOW + 0.15, 18.9, 23.0, 24.9]
    im = PUP['ele_sit34'].render(ele_pose(t), rig.blink_amount(t, blinks))
    w0, h0 = SPR['ele_sit34'].size
    P = rig.PAD
    anc = ((P + 0.5 * w0) / (w0 + 2 * P), (P + h0) / (h0 + 2 * P))
    put(cv, im, X0, Y0, s * z, 0.0, anc)
    put(litcv, black(im), X0, Y0, s * z, 0.0, anc)
    if st['layer'] == 'front':
        X, Y, R = draw_star(cv, cam, st, t, W, H)
        draw_star(litcv, cam, st, t, W, H)
    glows.append((X, Y, R * 2.8, C['glow'], 0.08 * st['glow'] + 0.30 * n * st['glow']))
    glows.append((X, Y, R * 1.0, (1.0, 0.92, 0.75), 0.05 * st['glow'] + 0.06 * n))
    la = np.asarray(litcv, np.float32) / 255.0
    vis = (la[..., 3] * (la[..., :3].max(-1) > 0.03))[..., None]
    rgb = finish(cv, t, vis)
    rgb = add_glows(rgb, glows + night_lights(cam, t, W, H))
    out = Image.fromarray((clamp(rgb) * 255 + 0.5).astype(np.uint8)).convert('RGBA')
    overlays(out, t)
    return np.asarray(out.convert('RGB'))


def night_lights(cam, t, W, H):
    """sky stars and fireflies once it is dark"""
    n = night(t)
    if n < 0.01:
        return []
    k = W / 540
    z = clamp_cam(cam)[2]
    out = []
    for u, v, sz, ph, rate in G['sky_stars']:
        X, Y = to_screen(cam, u, v, W, H)
        tw = 0.6 + 0.4 * math.sin(t * rate + ph)
        out.append((X, Y, 1.3 * sz * k * z, (1.0, 0.97, 0.85), 0.9 * n * tw))
    for i, (u, v, ph, sp) in enumerate(G['flies']):
        uu = u + 0.03 * math.sin(t * sp + ph)
        vv = v + 0.02 * math.sin(t * sp * 1.7 + ph * 2)
        X, Y = to_screen(cam, uu, vv, W, H)
        bl = max(0.0, math.sin(t * 2.2 + ph * 3)) ** 2
        out.append((X, Y, 3.0 * k * z, (0.85, 1.0, 0.55), 0.8 * n * bl))
    return out


def closeup(t, sh):
    W, H = G['W'], G['H']
    k = W / 540
    cam = (0.45, 0.47, 1.7)
    cv = backdrop(cam, t, W, H, blur=8 * k)
    glows = []
    n = night(t)
    a0 = {'surprise': S_SURPRISE, 'think': S_THINK, 'kind': S_KIND, 'wave': S_WAVE}[sh]
    u = t - a0
    sc = 3.35 * k * (1 + 0.02 * u)
    flapl, flapr = rig.flap(t, 0.5, 5), rig.flap(t, 0.5, 5, 0.3)
    rot, pop = 0.0, 1.0
    if sh == 'surprise':
        name = 'head_surprised'
        pop = 1 + 0.06 * math.exp(-u * 9) * math.cos(u * 30)
        e = 12 * math.exp(-u * 4) * math.cos(u * 9)
        pose = {'earl': (e + flapl, 0, 0), 'earr': (-e - flapr, 0, 0)}
        bl = rig.blink_amount(t, [S_SURPRISE + 1.2])
        # the star, far off, whirling away across the dusk sky
        v = c01((u - 0.15) / 1.3)
        sx, sy = lerp(0.95, 0.05, v) * W, (0.17 - 0.06 * math.sin(v * math.pi)) * H
        put(cv, G['star'], sx, sy, 0.045 * W / G['star'].width * 2.2, 300 * v, (0.5, 0.5))
        glows.append((sx, sy, 0.05 * W, C['glow'], 0.25))
    elif sh == 'think':
        name = 'head_thoughtful'
        rot = 3 * math.sin(u * 1.6)
        pose = {'earl': (-flapl * 0.8, 0, 0), 'earr': (flapr * 0.8, 0, 0)}
        bl = rig.blink_amount(t, [S_THINK + 0.8])
        # the empty cord swaying above him
        hx = 0.78 * W + 6 * k * math.sin(t * 3.0)
        d = ImageDraw.Draw(cv)
        d.line([(0.80 * W, -5), (hx, 0.20 * H)], fill=tuple(int(c * 255) for c in C['cord']) + (255,), width=int(3 * k))
        d.ellipse([hx - 6 * k, 0.20 * H - 2 * k, hx + 6 * k, 0.20 * H + 12 * k],
                  outline=tuple(int(c * 255) for c in C['cord']) + (255,), width=int(3 * k))
    elif sh == 'kind':
        name = 'head_kind'
        rot = 2 * math.sin(u * 1.2)
        pose = {'earl': (-flapl, 0, 0), 'earr': (flapr, 0, 0)}
        bl = rig.blink_amount(t, [S_KIND + 1.2])
        glows.append((0.92 * W, 0.40 * H, 0.42 * W, C['glow'], 0.45))     # the star's light on his face
    else:
        name = 'head_laughing'
        wave_a = -12 * math.sin(u * 2 * math.pi * 0.85) - 2
        wave_a *= c01(u / 0.3)
        pose = {'earl': (-rig.flap(t, 1.0, 7), 0, 0), 'trunk': (wave_a, 0, 0)}
        bl = 0.0
        rot = 2 * math.sin(u * 2 * math.pi * 0.85 + 0.6)
        glows.append((0.92 * W, 0.40 * H, 0.42 * W, C['glow'], 0.35))
    if n > 0.01:
        for i in range(5):
            gx, gy = (0.08 + 0.2 * i) * W, 0.30 * H + 10 * k * math.sin(i)
            glows.append((gx, gy, 0.05 * W, C['glow'], 0.25 * n))
    # the head is lit by the star, so the night darkens it less than the yard behind
    head = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    put_pup(head, name, pose, bl, W * 0.47, 0.88 * H, sc * pop, rot, (0.5, 1.0), fade=0.24)
    ha = np.asarray(head, np.float32) / 255.0
    bg = np.asarray(cv.convert('RGB'), np.float32) / 255.0
    rgb = grade(bg, t) * (1 - ha[..., 3:]) + grade(ha[..., :3], t, 0.45) * ha[..., 3:]
    rgb = rgb * G['paper'] * G['vign']
    rgb = add_glows(rgb, glows)
    out = Image.fromarray((clamp(rgb) * 255 + 0.5).astype(np.uint8)).convert('RGBA')
    overlays(out, t)
    return np.asarray(out.convert('RGB'))


def overlays(cv, t):
    """all on-screen words, composited here (never from an image model); kept out of
    the Shorts UI: the bottom 22% and the right 14% of the frame"""
    W, H = cv.size
    cx = 0.465 * W
    if t < S_TUMBLE + 0.6:
        fade = 1 - c01((t - (S_TUMBLE + 0.2)) / 0.4)
        text(cv, 'The Runaway', cx, 0.10 * H, 0.085 * W, (255, 248, 235), pop_in(t, 0.12), fade)
        text(cv, 'STAR', cx, 0.17 * H, 0.15 * W, (255, 206, 92), pop_in(t, 0.38), fade)
    if t > S_WAVE + 0.3:
        text(cv, 'Merry', cx, 0.085 * H, 0.10 * W, (255, 248, 235), pop_in(t, S_WAVE + 0.3))
        text(cv, 'Christmas!', cx, 0.15 * H, 0.13 * W, (255, 206, 92), pop_in(t, S_WAVE + 0.55))
        text(cv, 'Follow for more', cx, 0.225 * H, 0.068 * W, (255, 248, 235), pop_in(t, S_WAVE + 1.4),
             weight=b'SemiBold')


def finish(cv, t, vis=None, nk=1.0):
    a = np.asarray(cv.convert('RGB'), np.float32) / 255.0
    g = grade(a, t, nk)
    if vis is not None:                      # lanterns keep their own colour in the dark
        g = g * (1 - vis) + np.minimum(a * 1.06, 1) * vis
    return g * G['paper'] * G['vign']


# --------------------------------------------------------------------------- #
# sound on the same clock
# --------------------------------------------------------------------------- #
def synth(out_wav):
    from scipy.signal import butter, lfilter, sosfilt
    n = int(SR * DUR)
    L = np.zeros(n)
    R_ = np.zeros(n)
    rng = np.random.default_rng(5)

    def add(t, sig, pan=0.5, g=1.0):
        i = int(t * SR)
        if i >= n or i < 0:
            return
        j = min(n, i + len(sig))
        s = sig[:j - i] * g
        L[i:j] += s * math.cos(pan * math.pi / 2)
        R_[i:j] += s * math.sin(pan * math.pi / 2)

    def tt_(d):
        return np.arange(int(d * SR)) / SR

    def bp(x, lo, hi):
        return sosfilt(butter(2, [lo, hi], 'band', fs=SR, output='sos'), x)

    def lp(x, fc):
        a = math.exp(-2 * math.pi * fc / SR)
        return lfilter([1 - a], [1, -a], x)

    def mar(f, d=0.7, decay=6.0):
        t = tt_(d)
        e = np.minimum(t / 0.003, 1) * np.exp(-t * decay)
        return e * (np.sin(2 * math.pi * f * t) + 0.3 * np.sin(2 * math.pi * 4 * f * t) * np.exp(-t * 18))

    def bell(f, d=1.6):
        t = tt_(d)
        e = np.minimum(t / 0.002, 1) * np.exp(-t * 2.5)
        return e * (np.sin(2 * math.pi * f * t) + 0.5 * np.sin(2 * math.pi * f * 2.76 * t) * np.exp(-t * 4)
                    + 0.25 * np.sin(2 * math.pi * f * 5.4 * t) * np.exp(-t * 7))

    def jingle(d=0.25):
        """a cluster of tiny bells, like the ones on the star's tails"""
        t = tt_(d)
        out = np.zeros(len(t))
        for _ in range(5):
            f = rng.uniform(3800, 6200)
            o = int(rng.uniform(0, 0.03) * SR)
            e = np.exp(-t * rng.uniform(18, 30))
            out[o:] += (np.sin(2 * math.pi * f * t) * e)[:len(t) - o]
        return out + 0.3 * bp(rng.normal(0, 1, len(t)), 6000, 12000) * np.exp(-t * 40)

    def wood(f=900):
        t = tt_(0.08)
        return np.sin(2 * math.pi * f * t) * np.exp(-t * 70) + 0.3 * np.sin(2 * math.pi * 2.3 * f * t) * np.exp(-t * 120)

    def tick(f=5200):
        t = tt_(0.012)
        return np.sin(2 * math.pi * f * t) * np.exp(-t * 500)

    def hmm(f0, d):
        t = tt_(d)
        f = f0 * (1 + 0.06 * np.sin(2 * math.pi * 0.8 * t))
        ph = 2 * math.pi * np.cumsum(f) / SR
        e = np.minimum(t / 0.08, 1) * np.minimum((d - t) / 0.2, 1)
        return e * (np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph))

    def toot(f0=520, d=0.32):
        """HasthiPeel's tiny happy trumpet: a little brassy blip that bends up"""
        t = tt_(d)
        f = f0 * (0.92 + 0.08 * np.minimum(t / 0.06, 1)) * (1 + 0.015 * np.sin(2 * math.pi * 7 * t))
        ph = 2 * math.pi * np.cumsum(f) / SR
        sig = sum(np.sin(h * ph) / h ** 0.9 for h in range(1, 9))
        e = np.minimum(t / 0.02, 1) * np.minimum((d - t) / 0.08, 1)
        return lp(sig * e, 2600)

    def whoosh(d, lo=400, hi=3500):
        t = tt_(d)
        s = bp(rng.normal(0, 1, len(t)), lo, hi) * np.sin(np.pi * t / d) ** 2
        return s / np.abs(s).max()

    tt = np.arange(n) / SR
    # --- wind: a bed that follows wind(), gusts on top
    lvl = np.interp(tt, tt[::480], np.array([wind(x) for x in tt[::480]]))
    w = bp(rng.normal(0, 1, n), 200, 1600)
    w = w / np.abs(w).max()
    L += w * lvl * 0.05
    R_ += np.roll(w, 2400) * lvl * 0.05
    add(0.0, whoosh(2.2, 300, 2500), 0.5, 0.10)
    add(T_LIFT - 0.3, whoosh(2.0, 400, 3000), 0.4, 0.11)
    add(7.4, whoosh(2.2, 400, 3000), 0.3, 0.09)
    # --- the star: jingles as it swings, a snap, bounces, the catch
    for tj in np.arange(0.05, T_SNAP, 0.19):
        add(tj, jingle(0.2), 0.6, 0.05)
    t = tt_(0.06)
    add(T_SNAP, np.sin(2 * math.pi * 1900 * t) * np.exp(-t * 60) + bp(rng.normal(0, 1, len(t)), 2000, 8000)
        * np.exp(-t * 80), 0.6, 0.18)
    add(T_SNAP + 0.02, jingle(0.3), 0.6, 0.08)
    for tb, g in [(T_LAND, 0.12), (T_HOP, 0.08), (T_LIFT, 0.06)]:
        t = tt_(0.07)
        add(tb, lp(rng.normal(0, 1, len(t)), 700) * np.exp(-t * 45), 0.75, g * 2.5)
        add(tb + 0.01, jingle(0.2), 0.75, 0.06)
    # surprised: a quick rising blip
    t = tt_(0.25)
    f = 400 * (1 + 1.0 * np.minimum(t / 0.12, 1))
    add(S_SURPRISE + 0.02, np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 9), 0.5, 0.12)
    # the catch: boing, jingle, a happy toot, the ants cheer
    t = tt_(0.4)
    f = 330 * (1 + 0.5 * np.exp(-t * 12)) * (1 + 0.04 * np.sin(2 * math.pi * 11 * t))
    add(T_CATCH, np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 7), 0.6, 0.14)
    add(T_CATCH + 0.01, jingle(0.35), 0.62, 0.09)
    add(T_CATCH + 0.45, toot(523, 0.28), 0.55, 0.10)
    for j in range(8):
        add(T_CATCH + 0.3 + j * 0.06, tick(rng.uniform(4800, 7000)), 0.65, 0.04)
    # thinking
    add(S_THINK + 0.2, hmm(196, 1.3), 0.5, 0.08)
    # reaching up: a rising run; the click as it hooks on; the star glows bright
    for j, f in enumerate([392, 440, 494, 587, 659]):
        add(T_REACH + 0.1 + j * 0.22, mar(f, 0.6), 0.55, 0.09)
    add(T_HOOK, wood(1200), 0.6, 0.18)
    add(T_HOOK + 0.02, jingle(0.3), 0.6, 0.07)
    for j, f in enumerate([784, 988, 1175, 1568]):
        add(T_GLOW + j * 0.07, bell(f, 1.6), 0.6, 0.06)
    add(T_GLOW + 0.4, toot(587, 0.30), 0.5, 0.10)
    # the lane lights up, one chime per star, nearest first
    for i, f in enumerate([523.3, 587.3, 659.3, 784.0, 880.0]):
        add(T_LANE + 0.34 * i, bell(f, 1.8), 0.15 + 0.12 * i, 0.07)
    for f in [261.6, 329.6, 392.0, 523.3]:
        add(T_LANE + 1.9, bell(f, 3.0), 0.5, 0.05)
    # crickets in the dark
    nl = np.interp(tt, tt[::480], np.array([night(x) for x in tt[::480]]))
    chirp = (np.sin(2 * math.pi * 4400 * tt) * (np.sin(2 * math.pi * 30 * tt) > 0.3)
             * (np.sin(2 * math.pi * 1.6 * tt) > 0.55))
    L += chirp * nl * 0.010
    R_ += np.roll(chirp, 7000) * nl * 0.008
    # --- score: a little waltz (3/4) on marimba with bells; sparse while he wonders
    beat = 0.5
    scale_ = [392.0, 440.0, 493.9, 587.3, 659.3, 784.0]
    motif = [0, 2, 3, 2, 1, 0, 1, 2, 4, 3, 2, 1]

    def waltz(t0, t1, g=0.10, transpose=1.0, step=1.0, shaker=True):
        t = t0
        i = 0
        while t < t1 - 0.05:
            f = scale_[motif[i % len(motif)]] * transpose
            add(t, mar(f, 0.8), 0.35 + 0.3 * (i % 2), g)
            if i % 3 == 0:
                add(t, mar(f / 2, 1.2, 3.5), 0.5, g * 0.8)
            elif shaker:
                add(t, jingle(0.12), 0.45 + 0.1 * (i % 2), g * 0.25)
            t += beat * step
            i += 1

    waltz(0.0, T_SNAP + 0.2, 0.08)
    waltz(S_TUMBLE, S_SURPRISE - 0.2, 0.09, 1.0, 0.5, shaker=False)      # chasing: double time
    waltz(S_CATCH + 0.1, T_CATCH - 0.3, 0.08, 1.0, 0.5, shaker=False)
    waltz(T_CATCH + 0.7, S_THINK, 0.08)
    for j, f in enumerate([659.3, 587.3, 493.9]):
        add(S_THINK + 0.4 + j * 0.45, bell(f, 1.4), 0.5, 0.05)
    waltz(S_KIND, S_WAVE, 0.07, 1.0, 1.0)
    waltz(S_WAVE, DUR - 1.6, 0.09, 1.0, 1.0)
    add(S_WAVE + 0.3, toot(523, 0.25), 0.5, 0.11)
    add(S_WAVE + 0.6, toot(659, 0.32), 0.5, 0.11)
    for f in [196.0, 392.0, 493.9, 587.3, 784.0]:
        add(DUR - 1.6, bell(f, 2.0), 0.5, 0.06)
    add(DUR - 1.6, jingle(0.6), 0.5, 0.06)

    st = np.stack([L, R_], 1)
    fade = int(0.6 * SR)
    st[-fade:] *= np.linspace(1, 0, fade)[:, None]
    # a gentle soft limiter, so it plays at a Shorts-like level with headroom left
    st = st / np.abs(st).max()
    st = np.tanh(st * 1.7) / np.tanh(1.7)
    st = st / np.abs(st).max() * 10 ** (-3.0 / 20)
    with wave.open(out_wav, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((st * 32767).astype(np.int16).tobytes())


# --------------------------------------------------------------------------- #
def _init(W, H):
    setup(W, H)


def _frame(i):
    return frame(i / FPS).tobytes()


def render(W, H):
    import multiprocessing as mp
    os.makedirs(OUTDIR, exist_ok=True)
    wav = os.path.join(OUTDIR, f'star-lantern-{W}x{H}.wav')
    mp4 = os.path.join(OUTDIR, f'star-lantern-{W}x{H}.mp4')
    synth(wav)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', '-', '-i', wav, '-map', '0:v:0', '-map', '1:a:0',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p',
           '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
           '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', mp4]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with mp.Pool(os.cpu_count(), initializer=_init, initargs=(W, H)) as pool:
        for i, buf in enumerate(pool.imap(_frame, range(NF), chunksize=4)):
            ff.stdin.write(buf)
            if i % 120 == 0:
                print(f'frame {i}/{NF}', flush=True)
    ff.stdin.close()
    ff.wait()
    print('wrote', mp4)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['still', 'film', 'sheet'])
    ap.add_argument('--size', default='540x960')
    ap.add_argument('--t', type=float, nargs='+', default=[3.0])
    a = ap.parse_args()
    W, H = map(int, a.size.split('x'))
    if a.mode == 'still':
        os.makedirs(os.path.join(OUTDIR, 'stills'), exist_ok=True)
        setup(W, H)
        for t in a.t:
            Image.fromarray(frame(t)).save(os.path.join(OUTDIR, 'stills', f'{t:05.2f}.png'))
        print('ok')
    elif a.mode == 'sheet':                   # a contact sheet of the given times
        setup(W, H)
        ims = [Image.fromarray(frame(t)) for t in a.t]
        cols = min(6, len(ims))
        rows = (len(ims) + cols - 1) // cols
        sh = Image.new('RGB', (cols * W, rows * H), (20, 20, 20))
        for i, im in enumerate(ims):
            ImageDraw.Draw(im).text((6, 6), f'{a.t[i]:.2f}', fill=(255, 255, 0))
            sh.paste(im, ((i % cols) * W, (i // cols) * H))
        os.makedirs(OUTDIR, exist_ok=True)
        sh.save(os.path.join(OUTDIR, 'sheet.png'))
        print('ok')
    else:
        render(W, H)
