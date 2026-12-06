#!/usr/bin/env python3
"""
"The Leaf Umbrella": series pilot workprint (41 s, 16:9), made with the make-the-film method.

Two sentences: A little elephant is lying in the meadow when a monsoon shower
catches a line of ants carrying food home, out in the open with puddles rising.
He catches a torn banana leaf on his trunk and holds it over them like an
umbrella until the rain passes, and when the rainbow comes out the ants bring
him a tiny flower.

The characters are the owner's approved drawings from the canonical sheet, cut
out by films/ant-bridge/cutouts.py and moved with the deformation rig in
films/ant-bridge/rig.py (breathing, blinks, ear flaps, a small trunk lift).
Nothing about them is redrawn. Code paints the world, the weather, the leaf, the
flower and the rainbow, and synthesises all the sound on the picture's clock.
He never walks: a single drawing cannot walk convincingly, so the story is
staged around what the drawings can do.

  python3 ../ant-bridge/cutouts.py            # once: cut the puppets from the sheet
  python3 film.py still --t 3 12 22 34 --size 960x540
  python3 film.py film  --size 960x540        # workprint
"""
import argparse
import importlib.util
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
AB = os.path.join(ROOT, 'films', 'ant-bridge')
OUTDIR = os.path.join(ROOT, 'out', 'leaf-umbrella')
sys.path.insert(0, AB)
import rig  # noqa: E402

# the ant-bridge film supplies the sprite loader, put(), the flower and the
# watercolour helpers (which it takes from the make-the-film render test)
_spec = importlib.util.spec_from_file_location('ab', os.path.join(AB, 'film.py'))
ab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ab)
Painter, Raster, fbm = ab.Painter, ab.Raster, ab.fbm
ellipse_pts, bezier, tube_pts = ab.ellipse_pts, ab.bezier, ab.tube_pts
clamp, smooth, sm, lerp, ease_io, ease_out = ab.clamp, ab.smooth, ab.sm, ab.lerp, ab.ease_io, ab.ease_out
put, SPR, PUP, hexc = ab.put, ab.SPR, ab.PUP, ab.hexc

FPS = 24
DUR = 41.0
NF = int(round(FPS * DUR))
SR = 48000
WS = 1.6

C = dict(ab.C)
C.update(
    sky=hexc('#F3CDA6'), sky_top=hexc('#E7B99A'), hill=hexc('#A7B98E'), hill2=hexc('#6F8F5A'),
    grass=hexc('#B5C27A'), grass2=hexc('#7E9A4C'), grass3=hexc('#5C7A3A'), earth=hexc('#C9774A'),
    earth2=hexc('#A85A36'), banana=hexc('#7FA34A'), banana2=hexc('#55803A'), banana_lt=hexc('#B9CF7A'),
    trunk=hexc('#9C8A5A'), palm=hexc('#55704A'), storm=hexc('#7D8A9C'), storm2=hexc('#5E6B80'),
    puddle=hexc('#8FA6B8'), rain=hexc('#E8F0F6'),
)
RAINBOW = [hexc(h) for h in ('#E46A5A', '#F0A35A', '#F2D36B', '#93C47D', '#79A9D6', '#8C7FC4')]

# --------------------------------------------------------------------------- #
# layout (world fractions; world == frame at camera zoom 1)
# --------------------------------------------------------------------------- #
HOR = 0.50
LIE = (0.36, 0.80)          # bottom-centre of the lying pose
LANE = 0.845                # the ants' path, in front of him
POSE_SCALE = 1.45
ANT_SCALE = 0.34
DEER_AT = (0.86, 0.81)
BANANA = (0.10, 0.70)       # foot of the banana plant
FLOWER_AT = (0.665, 0.836)
PUDDLE = (0.745, 0.875)
ANT_N = 6
LEAF_LEN = 0.21             # held leaf, world widths from stem to tip
LEAF_SLOPE = 23.0           # held leaf slopes down from his trunk to the grass: a lean-to
SHELTER = 0.806             # ground level under the leaf, just in front of his paws

# --------------------------------------------------------------------------- #
# timing (seconds)
# --------------------------------------------------------------------------- #
S_DROP = 7.4       # close-up: he looks up; a drop lands on his head
T_PLIP = 8.1
S_RAIN = 9.6       # wide: the rain comes; the fawn runs off; the ants are stuck
T_ANTS_STOP = 10.2
S_ANTS = 11.9      # insert: the ants shivering by a rising puddle
S_GUST = 13.1      # wide: the wind tears a piece off the banana plant
T_GUST = 13.3
S_THINK = 14.6     # close-up: what can he do? a leaf flies past -> idea
T_LEAF_PAST = 15.8
S_CATCH = 16.6     # wide: he catches the leaf on his trunk and holds it over them
T_CATCH = 17.8
T_HURRY = 18.4
T_PUSH = 20.5
S_KIND = 26.6      # close-up: a gentle smile while it rains
S_CLEAR = 28.8     # wide: rain stops, rainbow, the ants bring a flower
T_LEAF_DOWN = 30.6
T_FAWN_BACK = 31.2
T_ANTS_OUT = 31.0
T_CARRY = 32.4
T_FLOWER_UP = 35.0


def shot(t):
    for name, a in [('clear', S_CLEAR), ('kind', S_KIND), ('catch', S_CATCH), ('think', S_THINK),
                    ('gust', S_GUST), ('ants', S_ANTS), ('rain', S_RAIN), ('drop', S_DROP)]:
        if t >= a:
            return name
    return 'open'


def c01(x):
    return min(max(x, 0.0), 1.0)


def storm(t):
    """0 = sunny, 1 = full monsoon light"""
    return ease_io(c01((t - 4.5) / 5.1)) * (1 - ease_io(c01((t - S_CLEAR) / 2.2)))


def rain(t):
    if t < S_RAIN:
        return 0.18 * c01((t - 8.6) / 0.5) if t > 8.6 else 0.0
    return ease_io(c01((t - S_RAIN) / 0.8)) * (1 - ease_io(c01((t - S_CLEAR) / 1.2)))


def rainbow(t):
    return ease_io(c01((t - 30.0) / 2.5))


# --------------------------------------------------------------------------- #
# painting the world once
# --------------------------------------------------------------------------- #
def paint_world(W, H, seed=21):
    k = H / 540
    pt = Painter(H, W, seed, k)
    pt.rgb[:] = C['paper']
    R = Raster(W, H, 0, 0, 1.0, ss=2)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn, xn = yy / H, xx / W
    xs = np.arange(W)
    # sky: warm wash, a little deeper at the top
    pt.glaze_d(0.40 * smooth(HOR, 0.0, yn) * (0.7 + 0.4 * pt.mottle), C['sky'])
    pt.glaze_d(0.25 * smooth(0.3, 0.0, yn), C['sky_top'])
    cl = fbm(H, W, 90 * k, seed + 1, 4)
    pt.glaze_d(0.22 * smooth(0.6, 0.82, cl) * smooth(HOR - 0.05, 0.1, yn), C['cloud'])
    # far hills and a tree line, coconut palms on the right
    prof = fbm(1, W, 160 * k, seed + 2, 3)[0]
    ridge = (HOR - 0.07 - 0.06 * prof) * H
    sky_mask = (yy < ridge[None, :]).astype(np.float32)
    pt.wash(1 - sky_mask, C['hill'], 0.5, edge=0.4, cover=False)
    rng = np.random.default_rng(seed + 3)
    blobs = []
    for _ in range(40):
        x = rng.uniform(0, W)
        r = rng.uniform(10, 24) * k
        y = np.interp(x, xs, ridge) + rng.uniform(0.0, 0.05) * H
        blobs.append(ellipse_pts(x, y, r * 1.25, r))
    tm = R.poly(*blobs)
    tm[int((HOR + 0.02) * H):] = 0
    pt.wash(tm, C['hill2'], 0.55, edge=0.5, cover=False)
    pt.line(tm, C['ink'], 0.3)
    # the meadow
    edge = (HOR + 0.01 + 0.006 * np.sin(xs / W * 11)) * H
    gm = pt.wobble((yy > edge[None, :]).astype(np.float32))
    pt.glaze_d(gm * (0.45 + 0.2 * smooth(HOR, 1.0, yn)) * (0.75 + 0.4 * pt.mottle), C['grass'])
    pt.glaze_d(gm * 0.25 * smooth(0.5, 0.85, fbm(H, W, 40 * k, seed + 5, 3)), C['grass2'])
    # a red laterite footpath, where the ants walk
    lane = smooth(0.05, 0.0, np.abs(yn - (LANE - 0.004) - 0.01 * np.sin(xn * 6))) * gm
    pt.glaze_d(0.55 * lane * (0.7 + 0.4 * pt.mottle2), C['earth'])
    pt.glaze_d(0.18 * lane * smooth(0.55, 0.8, fbm(H, W, 14 * k, seed + 6, 2)), C['earth2'])
    # the banana plant at the left
    bx, by = BANANA[0] * W, BANANA[1] * H
    stem = R.poly(tube_pts(bezier((bx, by), (bx + 2 * k, by - 0.12 * H), (bx - 3 * k, by - 0.22 * H),
                                  (bx + 1 * k, by - 0.30 * H), 10), 13 * k, 8 * k))
    pt.wash(stem, C['trunk'], 0.7, edge=0.4, cover=False)
    plant = stem.copy()
    pt.line(stem, C['ink'], 0.4)
    top = (bx + 1 * k, by - 0.30 * H)
    for a, L in [(-2.6, 0.17), (-2.0, 0.19), (-1.4, 0.19), (-0.8, 0.18), (-0.25, 0.14), (-3.0, 0.13)]:
        L *= W * 0.75
        tip = (top[0] + math.cos(a) * L, top[1] + math.sin(a) * L * 0.55 + L * 0.42)
        mid = bezier(top, (top[0] + math.cos(a) * L * 0.4, top[1] + math.sin(a) * L * 0.55),
                     (tip[0], tip[1] - L * 0.2), tip, 16)
        blade = tube_pts(mid, 2 * k, 2 * k)
        # the blade's width runs across the midrib (along its normal)
        mid = np.asarray(mid)
        d = np.gradient(mid, axis=0)
        nrm = np.stack([d[:, 1], -d[:, 0]], 1) / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
        if nrm[len(nrm) // 2, 1] > 0:
            nrm = -nrm                       # the wide side faces up
        u = np.linspace(0, 1, len(mid))[:, None]
        wdt = (0.05 + 0.95 * np.sin(u * math.pi) ** 0.6) * L
        wide = list(mid + nrm * wdt * 0.20) + list((mid - nrm * wdt * 0.06)[::-1])
        lm = R.poly(np.array(wide))
        plant = np.maximum(plant, lm)
        pt.wash(lm, C['banana'], 0.8, edge=0.5, cover=False)
        pt.glaze(lm * smooth(0.5, 0.75, fbm(H, W, 6 * k, seed + 7, 2)), C['banana2'], 0.3)
        pt.line(lm, C['ink'], 0.45)
        pt.glaze(R.poly(blade), C['banana_lt'], 0.5)
    # grass tufts and little flowers
    tufts, flowers = [], []
    for _ in range(90):
        x = rng.uniform(0, 1) * W
        v = rng.uniform(HOR + 0.03, 1.0)
        if abs(v - LANE) < 0.035:
            continue
        L = rng.uniform(8, 20) * k * (0.5 + v)
        for j in range(4):
            a = (j - 1.5) * 0.35 + rng.normal(0, 0.1)
            tufts.append(tube_pts(bezier((x, v * H), (x + a * L * 0.3, v * H - L * 0.5),
                                         (x + a * L * 0.7, v * H - L * 0.85), (x + a * L, v * H - L), 6), 1.6 * k, 0.3 * k))
        if rng.random() < 0.2:
            flowers.append(ellipse_pts(x + rng.uniform(-6, 6) * k, v * H - L * 0.9, 3.5 * k, 3 * k))
    tf = R.poly(*tufts)
    pt.wash(tf, C['grass2'], 0.65, edge=0.3, wob=False, cover=False)
    pt.glaze(tf, C['grass3'], 0.25)
    pt.wash(R.poly(*flowers), C['petal2'], 0.8, edge=0.4, wob=False, cover=False)
    sky_only = sky_mask * (1 - np.clip(plant * 1.2, 0, 1))
    return pt.rgb.copy(), sky_only


def paint_clouds(W, H, sky, seed=33):
    """Monsoon clouds as their own watercolour layer (RGBA), faded in with storm()."""
    k = H / 540
    pt = Painter(H, W, seed, k)
    pt.rgb[:] = C['storm']
    yy = np.mgrid[0:H, 0:W][0].astype(np.float32)
    yn = yy / H
    n = fbm(H, W, 200 * k, seed, 3)
    reach = smooth(HOR, 0.25, yn) * 0.35 + 0.65
    pt.wash(reach, C['storm'] * 0.5 + C['paper'] * 0.5, 0.8, edge=0.1)     # an overcast sky
    m1 = smooth(0.40, 0.56, n * 0.85 + 0.25 * smooth(0.35, 0.0, yn)) * reach
    pt.glaze(m1, C['storm'], 0.6, soft=6 * k)
    m2 = smooth(0.55, 0.72, n + 0.15 * smooth(0.3, 0.0, yn)) * reach
    pt.glaze(m2, C['storm2'], 0.45, soft=8 * k)
    a = np.clip(pt.alpha, 0, 1) * 0.92 * sky
    return Image.fromarray((np.dstack([clamp(pt.rgb), a]) * 255).astype(np.uint8), 'RGBA')


def paint_rainbow(W, H, sky):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy, r = 0.70 * W, 0.70 * H, 0.44 * H
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    rgb = np.zeros((H, W, 3), np.float32)
    a = np.zeros((H, W), np.float32)
    bw = 0.012 * H
    for i, col in enumerate(RAINBOW):
        rr = r - i * bw
        band = np.exp(-((d - rr) / (bw * 0.65)) ** 2)
        rgb += band[..., None] * col
        a += band
    rgb = rgb / np.maximum(a, 1e-4)[..., None]
    a = np.clip(a, 0, 1) * 0.55 * sky * smooth(0.0, 0.25, (cy - yy) / H + 0.05)
    a = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2 * H / 540)), np.float32) / 255
    return Image.fromarray((np.dstack([clamp(rgb), a]) * 255).astype(np.uint8), 'RGBA')


def paint_leaf(n=420, seed=5):
    """A torn piece of banana leaf, stem at the left, tip at the right (RGBA).
    Returns the image and its top-edge points (for raindrop splashes)."""
    h = int(n * 0.42)
    pt = Painter(h, n, seed, n / 420)
    R = Raster(n, h, 0, 0, 1.0, ss=3)
    mid_y = h * 0.55
    top, bot = [], []
    rng = np.random.default_rng(seed)
    for i in range(41):
        u = i / 40
        x = n * (0.04 + 0.94 * u)
        wdt = h * (0.08 + 0.92 * math.sin(min(u * 1.15, 1) * math.pi * 0.5) ** 0.7) * (1 - 0.25 * u ** 3)
        y = mid_y + 0.05 * h * math.sin(u * 3)
        top.append((x, y - 0.55 * wdt))
        bot.append((x, y + 0.40 * wdt))
    top[-1] = bot[-1] = (n * 0.985, mid_y + 0.06 * h)
    # tears in the blade, as banana leaves split along their veins
    for j in (12, 24, 33):
        x, y = bot[j]
        bot[j] = (x + 0.02 * n, y - 0.25 * h)
    for j in (17, 29):
        x, y = top[j]
        top[j] = (x + 0.015 * n, y + 0.18 * h)
    poly = np.array(top + bot[::-1])
    m = R.poly(poly)
    pt.wash(m, C['banana'], 0.88, edge=0.6)
    pt.glaze(m * smooth(0.45, 0.75, fbm(h, n, 9, seed + 1, 2)), C['banana2'], 0.35)
    # parallel side veins and the pale midrib
    veins = []
    for i in range(3, 40, 2):
        x, y = top[i][0], mid_y + 0.05 * h * math.sin(i / 40 * 3)
        veins.append(tube_pts(np.array([(x, y), (x + 0.05 * n, top[i][1] + 2)]), 0.6, 0.4))
        veins.append(tube_pts(np.array([(x, y), (x + 0.05 * n, bot[i][1] - 2)]), 0.6, 0.4))
    pt.glaze(R.poly(*veins) * m, C['banana2'], 0.35)
    rib = R.poly(tube_pts(np.array([(0, mid_y)] + [((a[0] + b[0]) / 2, mid_y + 0.05 * h * math.sin(i / 40 * 3))
                                                  for i, (a, b) in enumerate(zip(top, bot))]), 3.5, 1.2))
    pt.wash(rib, C['banana_lt'], 0.85, edge=0.3, wob=False)
    pt.line(m, C['ink'], 0.55)
    rgba = np.dstack([clamp(pt.rgb), np.maximum(pt.alpha, rib)])
    _ = rng
    return Image.fromarray((rgba * 255).astype(np.uint8), 'RGBA'), np.array(top), (0.0, mid_y)


# --------------------------------------------------------------------------- #
# camera
# --------------------------------------------------------------------------- #
def camera(t):
    sh = shot(t)
    if sh == 'open':
        u = ease_io(t / S_DROP)
        return (0.48, lerp(0.53, 0.55, u), lerp(1.0, 1.06, u))
    if sh in ('rain', 'gust'):
        u = (t - S_RAIN) / (S_THINK - S_RAIN)
        return (0.50, 0.55, 1.08 + 0.02 * u)
    if sh == 'ants':
        u = (t - S_ANTS) / (S_GUST - S_ANTS)
        return (0.735 + 0.004 * u, 0.80, 3.0 + 0.15 * u)
    if sh == 'catch':
        u = ease_io(c01((t - T_PUSH) / (S_KIND - T_PUSH - 0.6)))
        return (lerp(0.49, 0.555, u), lerp(0.56, 0.715, u), lerp(1.1, 1.85, u))
    if sh == 'clear':
        u = ease_io(c01((t - 33.0) / 2.6))
        v = ease_io(c01((t - 36.0) / 5.0))
        return (lerp(0.50, 0.50, u), lerp(0.50, 0.665, u), lerp(1.0, 1.62, u) + 0.06 * v)
    return (0.5, 0.5, 1.0)


def clamp_cam(cam):
    cx, cy, z = cam
    h = 0.5 / z
    return (min(max(cx, h), 1 - h), min(max(cy, h), 1 - h), z)


def sample(img, cam, W, H, dx=0.0):
    cx, cy, z = clamp_cam(cam)
    a = WS / z
    data = (a, 0, (cx + dx - 0.5 / z) * W * WS, 0, a, (cy - 0.5 / z) * H * WS)
    return img.transform((W, H), Image.AFFINE, data, Image.BICUBIC)


def to_screen(cam, u, v, W, H):
    cx, cy, z = clamp_cam(cam)
    return ((u - cx) * z + 0.5) * W, ((v - cy) * z + 0.5) * H


# --------------------------------------------------------------------------- #
# the elephant: lying, his trunk catching and holding the leaf
# --------------------------------------------------------------------------- #
TRUNK_PIVOT, TRUNK_TIP = (120, 72), (156, 76)
HEAD_PIVOT = (108, 112)


def trunk_angle(t):
    """rig degrees; negative lifts the trunk"""
    a = 2 * math.sin(t * 1.3)
    if t > T_CATCH - 0.5:                       # reaches up to catch, settles to hold
        a += -12 * ease_io(c01((t - (T_CATCH - 0.5)) / 0.5)) + 4 * ease_io(c01((t - T_CATCH) / 0.5))
        a -= 2 * math.sin(t * 1.3) * ease_io(c01((t - T_CATCH) / 0.5))   # steady while holding
        a += 1.2 * math.exp(-(t - T_CATCH) * 5) * math.sin((t - T_CATCH) * 30) if t > T_CATCH else 0
    if t > T_LEAF_DOWN:                         # lowers it after the rain
        a += 8 * ease_io(c01((t - T_LEAF_DOWN) / 0.7))
    if t > T_FLOWER_UP - 0.7:                   # lifts to take the flower
        a += -14 * ease_io(c01((t - (T_FLOWER_UP - 0.7)) / 0.6))
    return a


def head_angle(t):
    a = 0.0
    if S_RAIN <= t < S_THINK:                   # looks up at the rain, then down at the ants
        u = t - S_RAIN
        a = -3 * ease_out(c01(u / 0.4)) + 3 * ease_io(c01((u - 1.6) / 0.6))
    if t > T_CATCH:                             # a little nod as he catches it
        a += 2.0 * math.exp(-(t - T_CATCH) * 3) * math.sin((t - T_CATCH) * 9)
    return a


def rot_about(p, c, deg):
    a = math.radians(deg)
    dx, dy = p[0] - c[0], p[1] - c[1]
    return c[0] + math.cos(a) * dx - math.sin(a) * dy, c[1] + math.sin(a) * dx + math.cos(a) * dy


def trunk_tip(t):
    """The trunk tip in the drawing's pixels, after the rig moves it (weights about 0.9)."""
    p = rot_about(TRUNK_TIP, TRUNK_PIVOT, trunk_angle(t) * 0.9)
    return rot_about(p, HEAD_PIVOT, head_angle(t) * 0.95)


def lie_pose(t):
    s = storm(t)
    rate, amp = lerp(0.45, 0.3, s), lerp(5.0, 3.0, s)
    if t > S_CLEAR + 2.0:                       # happy again
        rate, amp = 0.8, 7.0
    pose = {'breath': (0, 0, -1.3 * math.sin(t * 2 * math.pi * 0.4)),
            'earl': (-rig.flap(t, rate, amp), 0, 0), 'earr': (rig.flap(t, rate, amp, 0.3), 0, 0),
            'tail': (10 * math.sin(t * 2.6) * (1 - 0.6 * s), 0, 0), 'trunk': (trunk_angle(t), 0, 0),
            'head': (head_angle(t), 0, 0)}
    return pose


def lie_rect(W, H):
    s = POSE_SCALE * H / 540
    im = SPR['ele_lie_m']
    return LIE[0] * W - im.width * s / 2, LIE[1] * H - im.height * s, s


def lie_point(px, py):
    W, H = G['W'], G['H']
    x0, y0, s = lie_rect(W, H)
    return (x0 + px * s) / W, (y0 + py * s) / H


def put_pup(cv, name, pose, blink, x, y, scale, rot=0.0, anchor=(0.5, 1.0), sx=1.0, sy=1.0):
    im = PUP[name].render(pose, blink)
    w0, h0 = SPR[name].size
    P = rig.PAD
    a = ((P + anchor[0] * w0) / (w0 + 2 * P), (P + anchor[1] * h0) / (h0 + 2 * P))
    put(cv, im, x, y, scale, rot, a, sx, sy)


# --------------------------------------------------------------------------- #
# the leaf
# --------------------------------------------------------------------------- #
def leaf_state(t):
    """(world x, world y of the stem end, rotation deg, flip sy, layer) or None.
    layer: 'front' while it flies, 'held' (behind his trunk tip), 'ground'."""
    if t < T_GUST + 0.25:
        return None
    if t < S_THINK:                             # torn off, tumbling up and away to the right
        u = (t - T_GUST - 0.25) / (S_THINK - T_GUST - 0.25)
        x = lerp(0.15, 0.62, u) + 0.03 * math.sin(u * 7)
        y = lerp(0.40, -0.12, ease_io(u)) + 0.04 * math.sin(u * 9)
        return x, y, 40 * math.sin(t * 5.5), math.cos(t * 7.0), 'front', 0.55 + 0.25 * u
    if t < S_CATCH:
        return None
    if t < T_CATCH:                             # flutters down onto his trunk
        tip = lie_point(*trunk_tip(t))
        u = (t - S_CATCH) / (T_CATCH - S_CATCH)
        e = ease_io(u)
        x = lerp(0.62, tip[0], e) + 0.06 * math.sin(u * 8.5) * (1 - e)
        y = lerp(-0.10, tip[1], e ** 0.85) - 0.0
        rot = 30 * math.sin(u * 10) * (1 - e) + lerp(0, LEAF_SLOPE + trunk_angle(t) * 0.9, e)
        return x, y, rot, lerp(math.cos(u * 13), 1.0, e ** 2), 'front', lerp(0.8, 1.0, e)
    if t < T_LEAF_DOWN + 0.5:                   # held out over the ants
        tip = lie_point(*trunk_tip(t))
        wob = 0.0
        if rain(t) > 0.05:                      # raindrops knock it about a little
            wob = rain(t) * (1.4 * math.sin(t * 13) + 0.8 * math.sin(t * 29 + 1))
        land = 3 * math.exp(-(t - T_CATCH) * 5) * math.sin((t - T_CATCH) * 25)
        return tip[0], tip[1], trunk_angle(t) * 0.9 + LEAF_SLOPE + wob + land, 1.0, 'held', 1.0
    # slides off his trunk and settles on the grass
    u = ease_io(c01((t - T_LEAF_DOWN - 0.5) / 0.7))
    tip = lie_point(*trunk_tip(min(t, T_LEAF_DOWN + 0.5)))
    x = lerp(tip[0], 0.545, u)
    y = lerp(tip[1], 0.862, u)
    return x, y, lerp(LEAF_SLOPE, 2, u), lerp(1.0, 0.32, u), 'ground' if u >= 1 else 'front', 1.0


def draw_leaf(cv, cam, st, W, H):
    x, y, rot, sy, _, size = st
    X, Y = to_screen(cam, x, y, W, H)
    z = cam[2]
    leaf = G['leaf']
    scale = LEAF_LEN * W / leaf.width * z * size
    sy = sy if abs(sy) > 0.08 else 0.08 * (1 if sy >= 0 else -1)
    anc = (G['leaf_stem'][0] / leaf.width, G['leaf_stem'][1] / leaf.height)
    put(cv, leaf, X, Y, scale, rot, anc, 1.0, sy)
    return X, Y, scale, rot, sy


def leaf_points(cam, st, pts, W, H):
    """leaf sprite points -> screen"""
    x, y, rot, sy, _, size = st
    X, Y = to_screen(cam, x, y, W, H)
    leaf = G['leaf']
    scale = LEAF_LEN * W / leaf.width * cam[2] * size
    a = math.radians(rot)
    c, s = math.cos(a), math.sin(a)
    out = []
    for px, py in pts:
        dx, dy = (px - G['leaf_stem'][0]) * scale, (py - G['leaf_stem'][1]) * scale * sy
        out.append((X + c * dx - s * dy, Y + s * dx + c * dy))
    return np.array(out)


# --------------------------------------------------------------------------- #
# the ants and the fawn
# --------------------------------------------------------------------------- #
def ant_state(i, t):
    """(world x, world y, sprite, flip, moving)"""
    march = 0.12 - i * 0.05 + 0.06 * min(t, T_ANTS_STOP)
    huddle = 0.712 + 0.012 * i
    under = 0.488 + 0.019 * i
    out_x = [0.50, 0.56, 0.60, 0.70, 0.74, 0.78][i]
    if t < T_ANTS_STOP:
        return march, LANE, 'ant_working', False, True
    if t < T_HURRY + 0.15 * i:                  # bunch up, out in the open
        u = ease_io(c01((t - T_ANTS_STOP) / 1.2))
        return lerp(march, huddle, u), LANE + 0.007 * u * ((i % 2) - 0.5), 'ant_working', False, u < 1
    t0 = T_HURRY + 0.15 * i
    if t < T_ANTS_OUT:                          # hurry under the leaf
        u = ease_io(c01((t - t0) / 1.3))
        name = 'ant_happy' if (i == 2 and 22.4 < t < 24.2) else 'ant_working'
        y0 = LANE + 0.007 * ((i % 2) - 0.5)
        y1 = SHELTER + 0.005 * ((i * 7 % 3) - 1)
        flip = u < 1 or (i % 3 == 1)
        return lerp(huddle, under, u), lerp(y0, y1, u), name, flip, u < 1
    if i < 3 and t >= T_CARRY - 0.6:            # three carry the flower
        return None
    u = ease_io(c01((t - T_ANTS_OUT - 0.08 * i) / 0.8))
    return lerp(under, out_x, u), lerp(SHELTER, LANE, u), 'ant_cheering', False, u < 1


def flower_state(t):
    """(world x, y of the flower head, carriers' (x, y) base) or None if still growing"""
    if t < T_CARRY:
        return None
    paw_b = lie_point(150, 127)
    paw_t = lie_point(145, 99)
    tip = lie_point(*trunk_tip(t))
    u = t - T_CARRY
    walk = ease_io(c01(u / 1.5))
    climb = ease_io(c01((u - 1.5) / 0.7))
    bx = lerp(FLOWER_AT[0], paw_b[0] + 0.02, walk)
    by = lerp(LANE, paw_b[1], walk)
    bx, by = lerp(bx, paw_t[0] + 0.008, climb), lerp(by, paw_t[1], climb)
    held = (bx, by - 0.035)
    up = ease_io(c01((t - T_FLOWER_UP) / 0.5))
    return lerp(held[0], tip[0], up), lerp(held[1], tip[1] + 0.012, up), (bx, by), up


def deer_state(t):
    """(x, y, sprite, flip, rot)"""
    x0, y0 = DEER_AT
    if t < 10.0:
        return x0, y0, 'deer_happy', True, 0.0
    if t < 11.0:                                # springs up and bounds off home
        u = (t - 10.0) / 1.0
        hop = abs(math.sin(u * 2 * math.pi))
        return lerp(x0, 1.16, u), y0 - 0.09 * hop, 'deer_running', False, -6 + 12 * (u * 2 % 1)
    if t < T_FAWN_BACK:
        return None
    if t < T_FAWN_BACK + 1.0:                   # bounds back in
        u = (t - T_FAWN_BACK) / 1.0
        hop = abs(math.sin(u * 2 * math.pi))
        return lerp(1.16, x0, ease_out(u)), y0 - 0.09 * hop, 'deer_running', True, 6 - 12 * (u * 2 % 1)
    cheer = 0.0
    if 33.0 < t < 34.6 or 35.3 < t < 37.0:
        cheer = abs(math.sin((t - 33.0) * 2 * math.pi * 1.4)) * 0.022
    return x0, y0 - cheer, 'deer_happy', True, 0.0


# --------------------------------------------------------------------------- #
# weather
# --------------------------------------------------------------------------- #
RAIN_N = 700
SLANT = -0.16      # the rain drifts left as it falls


def rain_shadow(leaf_alpha, W, H):
    """Where the leaf keeps the rain off: everything below the leaf, along the
    rain's slant. leaf_alpha is the leaf drawn alone on a full frame."""
    f = 4
    a = np.asarray(leaf_alpha.resize((W // f, H // f), Image.BILINEAR), np.float32) / 255
    acc = np.zeros_like(a)
    run = np.zeros(a.shape[1], np.float32)
    carry = 0.0
    for r in range(a.shape[0]):
        carry += SLANT
        if abs(carry) >= 1:
            sh = int(carry)
            run = np.roll(run, sh)
            if sh < 0:
                run[sh:] = 0
            else:
                run[:sh] = 0
            carry -= sh
        run = np.maximum(run, a[r])
        acc[r] = run
    sh = Image.fromarray((acc * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
    return np.asarray(sh.filter(ImageFilter.GaussianBlur(3)), np.float32) / 255


def draw_rain(cv, t, amount, W, H, shadow=None, near=1.0):
    if amount <= 0.01:
        return
    k = H / 540
    rng = np.random.default_rng(77)
    n = int(RAIN_N * amount * W / 960)
    x0 = rng.uniform(-0.1, 1.25, RAIN_N)[:n] * W
    y0 = rng.uniform(0, 1, RAIN_N)[:n] * H
    spd = rng.uniform(1.5, 2.3, RAIN_N)[:n] * H * near
    L = rng.uniform(16, 30, RAIN_N)[:n] * k * near
    a = rng.uniform(120, 215, RAIN_N)[:n]
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    col = tuple(int(c * 255) for c in C['rain'])
    for j in range(n):
        y = (y0[j] + spd[j] * t) % (H + 60) - 30
        x = x0[j] + SLANT * y
        d.line([(x, y), (x + SLANT * L[j], y + L[j])], fill=col + (int(a[j]),), width=max(1, int(round(1.4 * k * near))))
    # splashes on the ground: new ones every frame
    fr = int(t * FPS)
    r2 = np.random.default_rng(1000 + fr)
    m = int(70 * amount * W / 960)
    for _ in range(m):
        x = r2.uniform(0, W)
        y = r2.uniform(0.62, 1.0) * H
        rx = r2.uniform(2.5, 6) * k
        d.arc([x - rx, y - rx * 0.35, x + rx, y + rx * 0.35], 180, 360, fill=col + (150,), width=1)
    arr = np.asarray(lay).copy()
    if shadow is not None:
        arr[..., 3] = (arr[..., 3] * (1 - shadow)).astype(np.uint8)
    cv.alpha_composite(Image.fromarray(arr, 'RGBA'))


def draw_puddle(cv, cam, t, W, H):
    s = rain(t) if t < S_CLEAR else 1.0
    grow = ease_io(c01((t - 10.4) / 4.0)) if t < S_CLEAR else 1.0
    if grow <= 0:
        return
    z = cam[2]
    k = H / 540
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for (px, py, rw) in [(PUDDLE[0], PUDDLE[1], 0.07), (0.20, 0.905, 0.05), (0.93, 0.93, 0.045)]:
        X, Y = to_screen(cam, px, py, W, H)
        rx, ry = rw * W * z * grow, rw * W * z * grow * 0.22
        d.ellipse([X - rx, Y - ry, X + rx, Y + ry], fill=tuple(int(c * 255) for c in C['puddle']) + (150,))
        d.ellipse([X - rx * 0.7, Y - ry * 0.8, X + rx * 0.3, Y - ry * 0.1], fill=(240, 246, 250, 70))
        if s > 0.1:                             # rings where drops land
            fr = int(t * FPS)
            r2 = np.random.default_rng(500 + fr + int(px * 100))
            for _ in range(int(4 * s)):
                u, v = r2.uniform(-0.8, 0.8), r2.uniform(-0.6, 0.6)
                rr = r2.uniform(3, 8) * k * z
                cx_, cy_ = X + u * rx, Y + v * ry
                d.ellipse([cx_ - rr, cy_ - rr * 0.3, cx_ + rr, cy_ + rr * 0.3], outline=(235, 242, 248, 160))
    cv.alpha_composite(lay.filter(ImageFilter.GaussianBlur(0.8 * k)))


def draw_drips(cv, cam, st, t, W, H):
    """Water running off the leaf: drops fall from its tip and lower edge."""
    if rain(t) < 0.05:
        return
    pts = leaf_points(cam, st, G['leaf_drip'], W, H)
    k, z = H / 540, cam[2]
    ground = to_screen(cam, 0, LANE + 0.005, W, H)[1]
    d = ImageDraw.Draw(cv)
    for j, (px, py) in enumerate(pts):
        period = 0.42 + 0.11 * j
        u = ((t + j * 0.17) % period) / period
        fall = u * 1.6
        y = py + 0.5 * 2.2 * H * fall ** 2 / 1.6
        if y > ground:
            continue
        r = 2.0 * k * z
        d.ellipse([px - r * 0.8, y - r * 1.3, px + r * 0.8, y + r], fill=(232, 240, 247, 210))


def grade(rgb, t):
    """monsoon light: cooler, darker, a little grey; after the rain, warm"""
    s = storm(t)
    if s > 0.001:
        lum = rgb @ np.array([0.3, 0.59, 0.11], np.float32)
        cool = rgb * 0.45 + lum[..., None] * np.array([0.86, 0.93, 1.03], np.float32) * 0.55
        rgb = rgb * (1 - 0.5 * s) + cool * 0.86 * (0.5 * s)
    w = ease_io(c01((t - 30.0) / 2.0))
    if w > 0:
        rgb = rgb * (1 + 0.05 * w * np.array([1.0, 0.6, -0.4], np.float32))
    return rgb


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
    G['clouds'] = paint_clouds(WW, WH, sky)
    G['rainbow'] = paint_rainbow(WW, WH, sky)
    leaf, top, stem = paint_leaf()
    G['leaf'], G['leaf_top'], G['leaf_stem'] = leaf, top, stem
    G['leaf_drip'] = [(leaf.width * 0.97, leaf.height * 0.47), (leaf.width * 0.64, leaf.height * 0.80),
                      (leaf.width * 0.80, leaf.height * 0.74)]
    G['paper'] = (0.95 + 0.05 * fbm(H, W, 2.2 * H / 540, 90, 2))[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    G['vign'] = (1 - 0.10 * (((xx / W - 0.5) * 1.5) ** 2 + ((yy / H - 0.5) * 1.6) ** 2))[..., None]


def backdrop(cam, t, W, H, blur=0.0):
    cv = sample(G['world'], cam, W, H)
    s = storm(t)
    if s > 0.01:
        cl = sample(G['clouds'], cam, W, H, dx=-0.004 * t)
        a = np.asarray(cl).copy()
        a[..., 3] = (a[..., 3] * s).astype(np.uint8)
        cv.alpha_composite(Image.fromarray(a, 'RGBA'))
    rb = rainbow(t)
    if rb > 0.01:
        r = sample(G['rainbow'], cam, W, H)
        a = np.asarray(r).copy()
        a[..., 3] = (a[..., 3] * rb).astype(np.uint8)
        cv.alpha_composite(Image.fromarray(a, 'RGBA'))
    if blur:
        cv = cv.filter(ImageFilter.GaussianBlur(blur))
    return cv


def frame(t):
    W, H = G['W'], G['H']
    k = H / 540
    sh = shot(t)
    if sh in ('drop', 'think', 'kind'):
        return closeup(t, sh)
    # (the 'ants' insert is the same world, closer)

    cam = camera(t)
    z = cam[2]
    cv = backdrop(cam, t, W, H)
    draw_puddle(cv, cam, t, W, H)

    def scr(u, v):
        return to_screen(cam, u, v, W, H)

    lf = leaf_state(t)
    # the leaf lying on the grass, under everything
    if lf is not None and lf[4] == 'ground':
        draw_leaf(cv, cam, lf, W, H)
    # the held leaf goes behind him, so his trunk tip holds its stem
    if lf is not None and lf[4] == 'held':
        draw_leaf(cv, cam, lf, W, H)

    # ---- the elephant ----
    X, Y = scr(*LIE)
    _shadow(cv, X, Y - 4 * k * z, 165 * k * z, 12 * k * z)
    blinks = [2.4, 5.6, 9.9, 12.1, T_CATCH + 0.25, 21.5, 24.8, 30.3, 33.1, 36.4, 39.2]
    put_pup(cv, 'ele_lie_m', lie_pose(t), rig.blink_amount(t, blinks), X, Y, POSE_SCALE * k * z)

    # ---- the fawn ----
    ds = deer_state(t)
    if ds is not None:
        x, y, name, flip, rot = ds
        Xd, Yd = scr(x, y)
        put(cv, name, Xd, Yd, 1.25 * k * z, rot, (0.5, 1.0), flip=flip)

    # ---- the leaf's shadow on the grass: the dry spot the ants shelter in ----
    if lf is not None and lf[4] == 'held':
        X0, Y0 = scr(0.47, SHELTER)
        X1, Y1 = scr(0.65, SHELTER)
        lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(lay).ellipse([X0, Y0 - 9 * k * z, X1, Y1 + 7 * k * z],
                                    fill=tuple(int(c * 255) for c in C['grass3']) + (110,))
        cv.alpha_composite(lay.filter(ImageFilter.GaussianBlur(6 * k * z)))
    # ---- the flower in the grass, then carried ----
    fs = flower_state(t)
    if fs is None:
        Xf, Yf = scr(*FLOWER_AT)
        ab.draw_flower(cv, Xf, Yf - 12 * k * z, 12 * k * z)
    # ---- the ants ----
    for i in range(ANT_N):
        a = ant_state(i, t)
        if a is None:
            continue
        x, y, name, flip, moving = a
        Xa, Ya = scr(x, y)
        if moving:
            wig, bounce = 3 * math.sin(t * 22 + i * 1.7), abs(math.sin(t * 11 + i)) * 1.5 * k * z
        elif T_ANTS_STOP < t < T_HURRY:          # out in the rain: shivering
            wig, bounce = 4 * math.sin(t * 40 + i * 2.1), 0.0
        elif name == 'ant_cheering':
            wig, bounce = 6 * math.sin(t * 8 + i), abs(math.sin(t * 2 * math.pi * 1.3 + i)) * 6 * k * z
        else:
            wig, bounce = 1.5 * math.sin(t * 5 + i), 0.0
        if name == 'ant_happy':
            wig = 8 * math.sin(t * 9)
        put(cv, name, Xa, Ya - bounce, ANT_SCALE * k * z, wig, (0.32, 0.95), flip=flip)
    if fs is not None:
        fx, fy, (bx, by), up = fs
        for j in range(3):
            Xa, Ya = scr(bx - 0.012 + j * 0.011, by + 0.002 * (j % 2))
            hop = abs(math.sin(t * 11 + j)) * 1.5 * k * z if t < T_FLOWER_UP - 0.2 else 0.0
            name = 'ant_working' if t < T_FLOWER_UP + 0.3 else 'ant_cheering'
            if t > T_FLOWER_UP + 0.3:
                hop = abs(math.sin(t * 2 * math.pi * 1.3 + j)) * 5 * k * z
            put(cv, name, Xa, Ya - hop, ANT_SCALE * k * z, 3 * math.sin(t * 20 + j), (0.32, 0.95))
        Xf, Yf = scr(fx, fy)
        ab.draw_flower(cv, Xf, Yf, 12 * k * z)

    # the flying leaf is in front of everything
    if lf is not None and lf[4] == 'front':
        draw_leaf(cv, cam, lf, W, H)

    # ---- weather ----
    r = rain(t)
    shadow = None
    if lf is not None and lf[4] == 'held' and r > 0.01:
        la = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        draw_leaf(la, cam, lf, W, H)
        shadow = rain_shadow(la.getchannel('A'), W, H)
        draw_drips(cv, cam, lf, t, W, H)
        # raindrops bouncing off the top of the leaf
        tops = leaf_points(cam, lf, G['leaf_top'][::3], W, H)
        d = ImageDraw.Draw(cv)
        r2 = np.random.default_rng(3000 + int(t * FPS))
        for _ in range(int(7 * r)):
            px, py = tops[r2.integers(1, len(tops) - 1)]
            rr = r2.uniform(2, 4) * k * z
            d.arc([px - rr, py - rr * 0.8, px + rr, py + rr * 0.4], 190, 350, fill=(240, 246, 250, 200), width=1)
    draw_rain(cv, t, r, W, H, shadow, near=1.0 + 0.2 * (z - 1))
    return finish(cv, t)


def closeup(t, sh):
    W, H = G['W'], G['H']
    k = H / 540
    cam = (0.40, 0.42, 2.4)
    cv = backdrop(cam, t, W, H, blur=9 * k)
    a0 = {'drop': S_DROP, 'think': S_THINK, 'kind': S_KIND}[sh]
    u = t - a0
    sc = 2.55 * k * (1 + 0.025 * u)
    flapl, flapr = rig.flap(t, 0.4, 5), rig.flap(t, 0.4, 5, 0.3)
    rot = 0.0
    pop = 1.0
    if sh == 'drop':
        if t < T_PLIP:                          # curious: looking up at the darkening sky
            name = 'head_curious'
            pose = {'earl': (-flapl * 0.7, 0, 0), 'earr': (flapr * 0.7, 0, 0)}
            bl = rig.blink_amount(t, [S_DROP + 0.25])
        else:                                   # plip! a drop on his head
            name = 'head_surprised'
            v = t - T_PLIP
            pop = 1 + 0.06 * math.exp(-v * 9) * math.cos(v * 30)
            e = 12 * math.exp(-v * 4) * math.cos(v * 9)
            pose = {'earl': (e + flapl, 0, 0), 'earr': (-e - flapr, 0, 0)}
            bl = rig.blink_amount(t, [T_PLIP + 0.03, T_PLIP + 1.0])
    elif sh == 'think':
        name = 'head_thoughtful'
        rot = 3 * math.sin(u * 1.6)
        perk = 9 * ease_out(c01((t - (T_LEAF_PAST + 0.25)) / 0.25))
        pose = {'earl': (-flapl * 0.8 + perk, 0, 0), 'earr': (flapr * 0.8 - perk, 0, 0)}
        bl = rig.blink_amount(t, [S_THINK + 0.7])
    else:
        name = 'head_kind'
        rot = 2 * math.sin(u * 1.2)
        pose = {'earl': (-flapl, 0, 0), 'earr': (flapr, 0, 0)}
        bl = rig.blink_amount(t, [S_KIND + 1.1])
    put_pup(cv, name, pose, bl, W * 0.5, H + 8 * k, sc * pop, rot, (0.5, 1.0))
    if sh == 'drop' and t < T_PLIP + 0.5:
        im = SPR['head_surprised']
        hx0 = W * 0.5 - im.width * sc / 2
        hy0 = H + 8 * k - im.height * sc
        fx, fy = hx0 + 92 * sc, hy0 + 22 * sc     # top of his head
        d = ImageDraw.Draw(cv)
        if t < T_PLIP:
            v = (t - (T_PLIP - 0.45)) / 0.45
            if v > 0:
                y = lerp(-20 * k, fy, v * v)
                r = 6 * k
                d.ellipse([fx - r * 0.75, y - r * 1.4, fx + r * 0.75, y + r * 0.9], fill=(225, 236, 246, 235))
        else:
            v = (t - T_PLIP) / 0.5
            for j in range(6):
                ang = math.pi * (1.1 + 0.16 * j)
                dist = 40 * k * ease_out(v)
                px = fx + math.cos(ang) * dist
                py = fy + math.sin(ang) * dist * 0.8 + 60 * k * v * v
                r = 3.5 * k * (1 - v)
                d.ellipse([px - r, py - r, px + r, py + r], fill=(225, 236, 246, int(230 * (1 - v))))
    if sh == 'think' and T_LEAF_PAST - 0.3 < t < T_LEAF_PAST + 0.6:
        # the torn leaf whips past above him
        v = (t - (T_LEAF_PAST - 0.3)) / 0.9
        put(cv, G['leaf'], lerp(-0.2, 1.2, v) * W, lerp(0.16, 0.06, v) * H, 0.9 * k, 30 * math.sin(v * 9),
            (0.5, 0.5), 1.0, math.cos(v * 14))
    near = 1.6
    draw_rain(cv, t, rain(t) * (0.8 if sh != 'kind' else 0.6), W, H, None, near=near)
    return finish(cv, t)


def _shadow(cv, X, Y, rx, ry):
    W, H = cv.size
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).ellipse([X - rx, Y - ry, X + rx, Y + ry], fill=tuple(int(c * 255) for c in C['shadow']) + (80,))
    cv.alpha_composite(lay.filter(ImageFilter.GaussianBlur(max(ry * 0.6, 1))))


def finish(cv, t):
    a = np.asarray(cv.convert('RGB'), np.float32) / 255.0
    a = grade(a, t)
    a = a * G['paper'] * G['vign']
    return (clamp(a) * 255 + 0.5).astype(np.uint8)


# --------------------------------------------------------------------------- #
# sound on the same clock
# --------------------------------------------------------------------------- #
def synth(out_wav):
    from scipy.signal import butter, lfilter, sosfilt
    n = int(SR * DUR)
    L = np.zeros(n)
    R_ = np.zeros(n)
    rng = np.random.default_rng(9)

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

    def plip(f0=1500):
        t = tt_(0.09)
        f = f0 * np.exp(-t * 14) + 400
        return np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 40) * np.minimum(t / 0.001, 1)

    tt = np.arange(n) / SR
    # --- rain: a hiss that follows rain(), a softer body, and countless tiny drops
    lvl = np.array([rain(x) for x in tt[::480]])
    lvl = np.interp(tt, tt[::480], lvl)
    noise = rng.normal(0, 1, n)
    hiss = bp(noise, 1500, 9000)
    body = bp(rng.normal(0, 1, n), 250, 1200)
    hiss = hiss / np.abs(hiss).max()
    body = body / np.abs(body).max()
    under = np.array([1.0 if T_CATCH <= x < T_LEAF_DOWN + 0.5 else 0.0 for x in tt[::480]])
    under = np.interp(tt, tt[::480], under)
    cu = np.array([1.0 if shot(x) in ('drop', 'think', 'kind') else 0.0 for x in tt[::480]])
    cu = np.interp(tt, tt[::480], cu)
    lvl_h = lvl * (0.10 - 0.04 * cu - 0.03 * under * c01(1))
    L += hiss * lvl_h + body * lvl * 0.07
    R_ += np.roll(hiss, 1700) * lvl_h + np.roll(body, 900) * lvl * 0.07
    t = S_RAIN - 1.2
    while t < S_CLEAR + 1.4:
        if rain(t) > 0.02 or 8.6 < t < S_RAIN:
            add(t, plip(rng.uniform(1200, 2600)), rng.uniform(0.1, 0.9), 0.02 * max(rain(t), 0.4))
        t += rng.uniform(0.02, 0.07) / max(rain(t), 0.3)
    # drops drumming on the leaf while he holds it: a hollow, woody patter
    t = T_CATCH
    while t < S_CLEAR + 1.2:
        if shot(t) not in ('kind',) and rain(t) > 0.05:
            add(t, wood(rng.uniform(1300, 2100)), 0.62, 0.05 * rain(t))
        t += rng.uniform(0.06, 0.16)
    # birds in the sun, before and after
    for tb in [1.0, 1.15, 4.1, 4.22, 31.8, 31.95, 37.2, 37.35, 38.9]:
        t = tt_(0.1)
        f = 3400 + 900 * np.sin(2 * math.pi * 30 * t)
        add(tb, np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 25), rng.uniform(0.6, 0.9), 0.025)
    # wind: a gust as the clouds come, a bigger one that tears the leaf off
    for t0, d, g in [(5.6, 2.2, 0.05), (T_GUST - 0.4, 2.0, 0.09)]:
        t = tt_(d)
        sw = bp(rng.normal(0, 1, len(t)), 300, 2500) * np.sin(np.pi * t / d) ** 2
        add(t0, sw / np.abs(sw).max(), 0.3, g)
    t = tt_(0.18)
    add(T_GUST + 0.25, bp(rng.normal(0, 1, len(t)), 1500, 6000) * np.exp(-t * 20), 0.2, 0.08)   # rip
    # a soft, far-off rumble before the rain (gentle; nothing scary)
    t = tt_(2.5)
    rum = lp(rng.normal(0, 1, len(t)), 90) * np.minimum(t / 0.3, 1) * np.exp(-t * 1.6)
    add(S_RAIN - 0.6, rum / np.abs(rum).max(), 0.5, 0.12)

    # --- score: pentatonic marimba in the sun, sparse bells in the rain
    beat = 0.6
    scale = [261.6, 293.7, 329.6, 392.0, 440.0, 523.3, 587.3, 659.3]
    motif = [0, 2, 4, 2, 3, 1, 2, 0]

    def phrase(t0, t1, transpose=1.0, g=0.11, step=1):
        t = t0
        i = 0
        while t < t1 - 0.05:
            f = scale[motif[i % len(motif)]] * transpose
            add(t, mar(f, 0.9), 0.35 + 0.3 * (i % 2), g)
            if i % 4 == 0:
                add(t, mar(f / 2, 1.2, 3.5), 0.5, g * 0.8)
            t += beat / 2 * step
            i += 1

    phrase(0.0, S_DROP - 0.4)
    for j, f in enumerate([440.0, 392.0, 329.6, 293.7, 329.6, 261.6]):   # the rain: slow, a bit wistful
        add(S_RAIN + 0.8 + j * 0.95, bell(f, 2.0), 0.4 + 0.2 * (j % 2), 0.05)
    # the drop
    add(T_PLIP, plip(1700), 0.5, 0.22)
    add(T_PLIP + 0.02, bell(1047, 1.0), 0.5, 0.06)
    # ants stuck in the rain: a shivery little trill
    for j in range(10):
        add(T_ANTS_STOP + 1.3 + j * 0.05, tick(rng.uniform(4500, 6500)), 0.7, 0.05)
    # the fawn bounds away, and back
    for tb in (10.25, 10.75, T_FAWN_BACK + 0.25, T_FAWN_BACK + 0.75, T_FAWN_BACK + 1.0):
        add(tb, wood(700), 0.85, 0.09)
    # thinking, and the leaf flying past: the idea
    add(S_THINK + 0.2, hmm(196, 1.3), 0.5, 0.08)
    t = tt_(0.5)
    sw = bp(rng.normal(0, 1, len(t)), 600, 4000) * np.sin(np.pi * t / 0.5) ** 2
    add(T_LEAF_PAST - 0.3, sw / np.abs(sw).max(), 0.5, 0.08)
    add(T_LEAF_PAST + 0.25, mar(523, 1.0), 0.5, 0.11)
    add(T_LEAF_PAST + 0.4, mar(659, 1.0), 0.5, 0.11)
    # the catch: a soft boing as the leaf lands on his trunk
    t = tt_(0.4)
    f = 330 * (1 + 0.5 * np.exp(-t * 12)) * (1 + 0.04 * np.sin(2 * math.pi * 11 * t))
    add(T_CATCH, np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 7), 0.4, 0.14)
    # the ants hurry under: a pitter of tiny feet
    for i in range(ANT_N):
        t = T_HURRY + 0.15 * i
        while t < T_HURRY + 0.15 * i + 1.3:
            add(t, tick(rng.uniform(4800, 7000)), 0.55, 0.03)
            t += 0.06 + rng.uniform(0, 0.03)
    # under the leaf: a lullaby, soft and slow
    phrase(T_PUSH - 1.0, S_KIND, 1.0, 0.07, 2)
    add(S_KIND + 0.1, bell(523.3, 2.5), 0.5, 0.06)
    add(S_KIND + 0.9, bell(659.3, 2.5), 0.5, 0.05)
    # the sun comes back: a rising shimmer and the rainbow chord
    for j, f in enumerate([523.3, 587.3, 659.3, 784.0, 880.0, 1046.5]):
        add(30.2 + j * 0.12, bell(f, 1.6), 0.3 + 0.08 * j, 0.05)
    for f in [261.6, 329.6, 392.0, 523.3]:
        add(30.9, bell(f, 3.0), 0.5, 0.06)
    # the ants cheer
    for j in range(8):
        add(T_ANTS_OUT + 0.3 + j * 0.11, mar(1568 + 180 * (j % 3), 0.15, 25), 0.55, 0.05)
    phrase(T_CARRY, T_FLOWER_UP, 1.125, 0.08)
    # the flower: a run up and a sparkle when it reaches his trunk
    for j, f in enumerate([523, 587, 659, 784]):
        add(T_FLOWER_UP - 1.0 + j * 0.25, mar(f, 0.6), 0.45, 0.08)
    for j, f in enumerate([1568, 2093, 2637]):
        add(T_FLOWER_UP + 0.15 + j * 0.07, bell(f, 1.2), 0.45, 0.07)
    phrase(T_FLOWER_UP + 1.2, DUR - 2.4, 1.0, 0.08, 2)
    for f in [261.6, 329.6, 392.0, 523.3]:
        add(DUR - 2.4, bell(f, 2.4), 0.5, 0.06)

    st = np.stack([L, R_], 1)
    fade = int(0.8 * SR)
    st[-fade:] *= np.linspace(1, 0, fade)[:, None]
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
    wav = os.path.join(OUTDIR, f'leaf-umbrella-{W}x{H}.wav')
    mp4 = os.path.join(OUTDIR, f'leaf-umbrella-{W}x{H}.mp4')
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
    ap.add_argument('mode', choices=['still', 'film'])
    ap.add_argument('--size', default='960x540')
    ap.add_argument('--t', type=float, nargs='+', default=[3.0])
    a = ap.parse_args()
    W, H = map(int, a.size.split('x'))
    if a.mode == 'still':
        os.makedirs(os.path.join(OUTDIR, 'stills'), exist_ok=True)
        setup(W, H)
        for t in a.t:
            Image.fromarray(frame(t)).save(os.path.join(OUTDIR, 'stills', f'{t:05.2f}.png'))
        print('ok')
    else:
        render(W, H)
