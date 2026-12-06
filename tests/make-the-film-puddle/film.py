#!/usr/bin/env python3
"""
make-the-film render test: "The Biggest Puddle" (10 s).

THIS IS NOT THE HASTHIPEEL MASCOT. It is a code-drawn lookalike elephant built
from a text description of the canonical character sheet, made only to evaluate
how close a code-drawn elephant can get. It must not be used in any HasthiPeel
episode, Short, thumbnail or as a mascot option.

Pure Python: NumPy + Pillow + SciPy for picture, NumPy for sound, ffmpeg to encode.
No Remotion, no generative models.

  python3 film.py proof   --out DIR            # face/trunk proof stills
  python3 film.py still   --t 2.5 --out DIR    # one frame of the film
  python3 film.py film    --size 960x540 --out DIR   # workprint / master
"""
import argparse
import math
import os
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

FPS = 24
DUR = 10.0
NF = int(round(FPS * DUR))
SR = 48000


def hexc(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255.0


P = dict(
    paper=hexc('#F8F0E1'),
    body=hexc('#B3C5D4'),
    body_wet=hexc('#97AEC3'),
    far=hexc('#9AAFC2'),
    shade=hexc('#6E88A4'),
    line=hexc('#5B7594'),
    pink=hexc('#F09CAA'),
    pink_in=hexc('#F4B4BE'),
    eye=hexc('#232835'),
    nail=hexc('#F3EADB'),
    mouth=hexc('#7A3F4E'),
    tongue=hexc('#E98394'),
    sky=hexc('#9EC3DC'),
    hill=hexc('#8FAE97'),
    leaf=hexc('#6E9B63'),
    leaf_dk=hexc('#4E7A4A'),
    trunkwood=hexc('#8A6E55'),
    roof=hexc('#B5523A'),
    wall=hexc('#E9D9BF'),
    earth=hexc('#CF6A45'),
    earth_dk=hexc('#9D4A35'),
    water=hexc('#9DBBD0'),
    water_dk=hexc('#56809F'),
    white=np.array([1, 1, 1], np.float32),
)


# --------------------------------------------------------------------------- #
# small maths
# --------------------------------------------------------------------------- #
def clamp(x, a=0.0, b=1.0):
    return np.minimum(np.maximum(x, a), b)


def smooth(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3 - 2 * t)


def sm(e0, e1, x):  # scalar smoothstep
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def ease_out(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def ease_io(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def blur(a, s):
    return ndimage.gaussian_filter(a, s) if s > 0 else a


def fbm(h, w, cell, seed, octaves=4):
    """Smooth value noise in 0..1, cell = feature size in px."""
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        c = max(cell / (2 ** o), 1.5)
        gh, gw = int(h / c) + 4, int(w / c) + 4
        g = rng.random((gh, gw)).astype(np.float32)
        z = ndimage.zoom(g, c, order=3)[:h, :w]
        if z.shape != (h, w):
            z = np.pad(z, ((0, h - z.shape[0]), (0, w - z.shape[1])), mode='edge')
        out += amp * z
        tot += amp
        amp *= 0.5
    out /= tot
    lo, hi = np.percentile(out, 1), np.percentile(out, 99)
    return clamp((out - lo) / (hi - lo + 1e-6))


# --------------------------------------------------------------------------- #
# geometry -> masks
# --------------------------------------------------------------------------- #
def ellipse_pts(cx, cy, rx, ry, rot=0.0, n=72, a0=0.0, a1=2 * math.pi):
    t = np.linspace(a0, a1, n, endpoint=(a1 - a0) < 2 * math.pi - 1e-6)
    x, y = rx * np.cos(t), ry * np.sin(t)
    c, s = math.cos(rot), math.sin(rot)
    return np.stack([cx + c * x - s * y, cy + s * x + c * y], 1)


def rotate_pts(pts, ox, oy, ang):
    c, s = math.cos(ang), math.sin(ang)
    p = np.asarray(pts, np.float64) - [ox, oy]
    return np.stack([ox + c * p[:, 0] - s * p[:, 1], oy + s * p[:, 0] + c * p[:, 1]], 1)


def bezier(p0, p1, p2, p3, n=40):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = map(np.asarray, (p0, p1, p2, p3))
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def tube_pts(center, r0, r1):
    """Polygon outline of a tapered tube along a polyline, with a round tip."""
    c = np.asarray(center, np.float64)
    d = np.gradient(c, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    r = np.linspace(r0, r1, len(c))[:, None]
    left = c + nrm * r
    right = c - nrm * r
    ang = math.atan2(d[-1, 1], d[-1, 0])
    cap = ellipse_pts(c[-1, 0], c[-1, 1], r1, r1, 0, 16, ang - math.pi / 2, ang + math.pi / 2)
    # base cap so the start is rounded too
    ang0 = math.atan2(-d[0, 1], -d[0, 0])
    cap0 = ellipse_pts(c[0, 0], c[0, 1], r0, r0, 0, 16, ang0 - math.pi / 2, ang0 + math.pi / 2)
    return np.concatenate([left, cap[::-1][::-1], right[::-1], cap0], 0)


class Raster:
    """Maps character units -> pixels and rasterises anti-aliased masks."""

    def __init__(self, w, h, ox, oy, s, ss=3):
        self.w, self.h, self.ox, self.oy, self.s, self.ss = w, h, ox, oy, s, ss

    def _px(self, pts):
        p = np.asarray(pts, np.float64)
        return [((x * self.s + self.ox) * self.ss, (y * self.s + self.oy) * self.ss) for x, y in p]

    def _new(self):
        im = Image.new('L', (self.w * self.ss, self.h * self.ss), 0)
        return im, ImageDraw.Draw(im)

    def _done(self, im):
        return np.asarray(im.resize((self.w, self.h), Image.BOX), np.float32) / 255.0

    def poly(self, *polys):
        im, d = self._new()
        for pts in polys:
            d.polygon(self._px(pts), fill=255)
        return self._done(im)

    def stroke(self, pts, width):
        im, d = self._new()
        px = self._px(pts)
        wpx = max(1, int(round(width * self.s * self.ss)))
        d.line(px, fill=255, width=wpx, joint='curve')
        r = wpx / 2
        for x, y in (px[0], px[-1]):
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        return self._done(im)


# --------------------------------------------------------------------------- #
# watercolour painting
# --------------------------------------------------------------------------- #
_NOISE = {}


class Painter:
    """A float RGB canvas painted with wet-looking washes.

    wash():  opaque-ish pigment layer that replaces what is under it (one wash
             over white paper), mottled, with dark pigment pooling at its edge.
    glaze(): transparent multiply layer (shading, cheeks) on top.
    line():  soft coloured pencil line around a mask.
    """

    def __init__(self, h, w, seed, px):
        self.h, self.w, self.px = h, w, px
        self.rgb = np.ones((h, w, 3), np.float32)
        self.alpha = np.zeros((h, w), np.float32)
        key = (h, w, seed, round(px, 4))
        if key not in _NOISE:
            _NOISE[key] = (fbm(h, w, 40 * px, seed + 1, 4), fbm(h, w, 14 * px, seed + 2, 3),
                           fbm(h, w, 2.5 * px, seed + 3, 2), fbm(h, w, 6 * px, seed + 4, 3))
        self.mottle, self.mottle2, self.grain, self.edgen = _NOISE[key]

    def wobble(self, m, amt=0.22):
        s = 0.9 * self.px
        b = blur(m, s)
        return smooth(0.5 - 0.09, 0.5 + 0.09, b + (self.edgen - 0.5) * amt * (b > 0.02))

    def wash(self, m, col, dens=0.9, edge=0.7, wob=True, mottle=0.34, cover=True):
        if wob:
            m = self.wobble(m)
        inner = blur(m, 3.0 * self.px)
        e = clamp((m - inner) * 2.2)  # band just inside the edge
        d = dens * (1 - mottle + mottle * (0.65 * self.mottle + 0.35 * self.mottle2))
        d = d * (0.88 + 0.12 * self.grain) + edge * e
        d = clamp(d)
        paint = 1 - d[..., None] * (1 - col)
        a = m[..., None]
        self.rgb = self.rgb * (1 - a) + paint * a
        if cover:
            self.alpha = np.maximum(self.alpha, m)
        return m

    def glaze(self, m, col, dens=0.35, soft=0.0):
        if soft:
            m = blur(m, soft * self.px)
        d = clamp(m * dens * (0.8 + 0.4 * self.mottle))[..., None]
        self.rgb = self.rgb * (1 - d * (1 - col))

    def glaze_d(self, d, col):
        self.rgb = self.rgb * (1 - clamp(d)[..., None] * (1 - col))

    def solid(self, m, col, a=1.0):
        mm = (m * a)[..., None]
        self.rgb = self.rgb * (1 - mm) + col * mm
        self.alpha = np.maximum(self.alpha, m * a)

    def line(self, m, col=None, dens=0.55, width=1.0):
        col = P['line'] if col is None else col
        b = blur(m, 0.8 * self.px * width)
        gy, gx = np.gradient(b)
        g = np.sqrt(gx * gx + gy * gy) * (1.6 * self.px * width)
        g = clamp(g * 1.4) * dens * (0.75 + 0.5 * self.edgen)
        self.rgb = self.rgb * (1 - clamp(g)[..., None] * (1 - col))


# --------------------------------------------------------------------------- #
# the elephant (lookalike, NOT the mascot)
# --------------------------------------------------------------------------- #
# Character units: origin at the ground under the body, y grows downward, the
# whole elephant is ~420 units tall. Three-quarter view facing right, head
# turned toward camera.
U_X0, U_X1, U_Y0, U_Y1 = -300, 320, -520, 30

DEFAULT_POSE = dict(ear=0.0, ear2=0.0, eyes='open', blink=0.0, mouth='smile',
                    trunk=0.0, walk=0.0, walk_amt=0.0, wet=0.0, look=(0.0, 0.0),
                    nail_show=True)


def draw_elephant(pose, s, seed=7):
    """Render the elephant to an RGBA float image. s = pixels per unit.

    Returns (rgb[h,w,3], alpha[h,w], (ox, oy)) where (ox, oy) is the pixel
    position of the character origin (ground point) in the image.
    """
    p = dict(DEFAULT_POSE, **pose)
    w = int((U_X1 - U_X0) * s)
    h = int((U_Y1 - U_Y0) * s)
    ox, oy = -U_X0 * s, -U_Y0 * s
    R = Raster(w, h, ox, oy, s)
    px = max(s / 0.55, 0.6)  # texture scale relative to the 960x540 workprint
    pt = Painter(h, w, seed, px)
    body_col = P['body'] * (1 - p['wet']) + P['body_wet'] * p['wet']
    far_col = P['far'] * (1 - p['wet']) + (P['far'] * 0.9) * p['wet']

    # ---- walk cycle: diagonal pairs lift alternately --------------------
    ph = p['walk'] * 2 * math.pi
    a = p['walk_amt']
    lift_a = max(0.0, math.sin(ph)) * 16 * a      # near-front + far-back
    lift_b = max(0.0, math.sin(ph + math.pi)) * 16 * a  # near-back + far-front

    def leg(x, top, wd, lift):
        bw = wd * 1.12
        r = wd * 0.28
        yb = -lift
        # rounded bottom corners, flat sole
        cl = ellipse_pts(x - bw / 2 + r, yb - r, r, r, 0, 9, math.pi / 2, math.pi)[::-1]
        cr = ellipse_pts(x + bw / 2 - r, yb - r, r, r, 0, 9, 0, math.pi / 2)[::-1]
        pts = [(x - wd / 2, top)] + [tuple(q) for q in cl] + [tuple(q) for q in cr] + [(x + wd / 2, top)]
        return np.array(pts)

    def nails(x, wd, lift, n):
        bw = wd * 1.12
        xs = [x - 0.27 * bw, x, x + 0.27 * bw] if n == 3 else [x - 0.17 * bw, x + 0.17 * bw]
        return [ellipse_pts(cx, -lift - 1.5, 0.12 * bw, 7.5, 0, 24, math.pi, 2 * math.pi) for cx in xs]

    LEG_TOP = -112
    legs_far = [(-140, 48, lift_a), (66, 48, lift_b)]
    legs_near = [(-92, 58, lift_b), (14, 58, lift_a)]

    # ---- tail ------------------------------------------------------------
    tail_c = bezier((-178, -178), (-200, -175), (-212, -160), (-216, -138), 16)
    m = R.poly(tube_pts(tail_c, 7, 5))
    pt.wash(m, body_col, 0.85)
    pt.line(m)
    tuft = R.poly(ellipse_pts(-217, -128, 8, 12, 0.2))
    pt.wash(tuft, P['shade'], 0.85)

    # ---- far legs (behind body, darker) ---------------------------------
    for x, wd, lift in legs_far:
        m = R.poly(leg(x, LEG_TOP, wd, lift))
        pt.wash(m, far_col, 0.92)
        pt.line(m)
        if p['nail_show']:
            nm = R.poly(*nails(x, wd, lift, 2))
            pt.wash(nm, P['nail'], 0.85, edge=0.25, wob=False)
            pt.line(nm, dens=0.45)

    yy = np.linspace(U_Y0, U_Y1, h)[:, None] * np.ones((1, w))
    xx = np.linspace(U_X0, U_X1, w)[None, :] * np.ones((h, 1))
    # ---- near legs ----------------------------------------------------------
    for x, wd, lift in legs_near:
        m = R.poly(leg(x, LEG_TOP, wd, lift))
        pt.wash(m, body_col, 0.92)
        pt.glaze(m * (1 - smooth(-75, -40, yy)), P['shade'], 0.3, soft=4)
        pt.line(m)
        if p['nail_show']:
            nm = R.poly(*nails(x, wd, lift, 3))
            pt.wash(nm, P['nail'], 0.85, edge=0.25, wob=False)
            pt.line(nm, dens=0.45)

    # ---- body -------------------------------------------------------------
    body = R.poly(ellipse_pts(-42, -150, 142, 92))
    body = pt.wash(body, body_col, 0.92)
    pt.glaze(body * smooth(-140, -70, yy), P['shade'], 0.35, soft=6)
    pt.line(body)

    # ---- head geometry ------------------------------------------------------
    HX, HY, HRX, HRY = 45, -268, 120, 108
    head_pts = ellipse_pts(HX, HY, HRX, HRY)

    # ---- ears (behind head) ---------------------------------------------------
    def ear(ax, ay, cx, cy, rx, ry, icx, icy, irx, iry, ang, rot):
        o = ellipse_pts(ax + cx, ay + cy, rx, ry, rot)
        i = ellipse_pts(ax + icx, ay + icy, irx, iry, rot)
        return rotate_pts(o, ax, ay, ang), rotate_pts(i, ax, ay, ang)

    eo, ei = ear(-40, -292, -58, 22, 80, 96, -52, 24, 55, 70, math.radians(p['ear']), 0.15)
    m = R.poly(eo)
    pt.wash(m, body_col, 0.92)
    mi = R.poly(ei)
    pt.wash(mi, P['pink_in'], 0.8, edge=0.4)
    pt.glaze(mi, P['pink'], 0.25, soft=4)
    pt.line(m)

    eo, ei = ear(138, -300, 44, 16, 56, 80, 40, 18, 37, 57, -math.radians(p['ear2']), -0.15)
    m = R.poly(eo)
    pt.wash(m, far_col, 0.92)
    mi = R.poly(ei)
    pt.wash(mi, P['pink_in'] * 0.97, 0.8, edge=0.4)
    pt.line(m)

    # ---- head -----------------------------------------------------------------
    head = R.poly(head_pts)
    head = pt.wash(head, body_col, 0.92)
    # form shading: lower-left crescent and a soft shadow on the body below it
    off = R.poly(ellipse_pts(HX + 22, HY - 26, HRX, HRY))
    pt.glaze(clamp(head - off), P['shade'], 0.35, soft=10)
    pt.line(head)

    # ---- tuft of hair -----------------------------------------------------------
    for c in [((22, -370), (8, -392), (14, -408), (30, -404)),
              ((40, -374), (36, -402), (48, -416), (60, -408)),
              ((56, -370), (68, -392), (82, -396), (86, -384))]:
        m = R.poly(tube_pts(bezier(*c, 18), 6.5, 3.5))
        pt.wash(m, P['shade'], 0.85, edge=0.3, wob=False)

    # ---- cheeks -------------------------------------------------------------------
    ck = R.poly(ellipse_pts(-6, -242, 24, 18), ellipse_pts(128, -246, 18, 15))
    ck = blur(ck, 5 * px)
    pt.rgb = pt.rgb * (1 - 0.7 * ck[..., None]) + P['pink'] * 0.7 * ck[..., None]

    # ---- eyes ---------------------------------------------------------------------
    lx, ly = p['look']
    eyes = [(14, -285, 18, 23), (106, -287, 16, 21)]
    for ex, ey, rx, ry in eyes:
        if p['eyes'] == 'happy':
            arc = ellipse_pts(ex, ey + 6, rx * 1.05, ry * 0.75, 0, 20, math.pi * 1.1, math.pi * 1.9)
            m = R.stroke(arc, 7)
            pt.wash(m, P['eye'], 0.95, edge=0.1, wob=False)
            continue
        sc = 1.15 if p['eyes'] == 'wide' else 1.0
        bl = 1.0 - p['blink']
        if bl < 0.15:
            arc = ellipse_pts(ex, ey - 2, rx * 1.05, ry * 0.5, 0, 20, math.pi * 0.05, math.pi * 0.95)
            m = R.stroke(arc, 6)
            pt.wash(m, P['eye'], 0.95, edge=0.1, wob=False)
            continue
        m = R.poly(ellipse_pts(ex, ey + (1 - bl) * ry * 0.5, rx * sc, ry * sc * bl))
        pt.wash(m, P['eye'], 0.95, edge=0.15, wob=False, mottle=0.08)
        if bl > 0.6:
            hl = R.poly(ellipse_pts(ex + 5 * sc + lx * 4, ey - 8 * sc + ly * 4, 6.5 * sc, 6.5 * sc),
                        ellipse_pts(ex - 6 * sc + lx * 3, ey + 9 * sc + ly * 3, 3 * sc, 3 * sc))
            pt.solid(hl * m, P['white'], 0.95)

    # ---- mouth (left of the trunk; the trunk covers its middle) ----------------
    if p['mouth'] == 'smile':
        m = R.stroke(bezier((2, -238), (10, -226), (24, -222), (38, -226), 16), 5)
        pt.wash(m, P['line'], 0.85, edge=0.1, wob=False)
        m = R.stroke(bezier((96, -228), (104, -224), (112, -227), (118, -234), 12), 4.5)
        pt.wash(m, P['line'], 0.8, edge=0.1, wob=False)
    elif p['mouth'] == 'o':
        m = R.poly(ellipse_pts(22, -224, 10, 12))
        pt.wash(m, P['mouth'], 0.9, edge=0.2, wob=False)
        pt.line(m, dens=0.6)
    elif p['mouth'] == 'grin':
        shape = np.concatenate([bezier((-2, -238), (6, -206), (34, -200), (46, -222), 20),
                                [(40, -232), (10, -236)]])
        m = R.poly(shape)
        pt.wash(m, P['mouth'], 0.92, edge=0.2, wob=False)
        t = R.poly(ellipse_pts(24, -212, 13, 7))
        pt.solid(t * m, P['tongue'], 0.9)
        pt.line(m, dens=0.7)
        m = R.stroke(bezier((96, -228), (104, -222), (114, -224), (120, -233), 12), 4.5)
        pt.wash(m, P['line'], 0.8, edge=0.1, wob=False)

    # ---- trunk: exactly one, short, tip curling outward ---------------------
    k = p['trunk']
    c0 = np.array([(62, -268), (64, -205), (78, -162), (110, -170)], float)
    c1 = np.array([(62, -268), (66, -205), (150, -200), (176, -262)], float)
    cc = c0 * (1 - k) + c1 * k
    tc = bezier(*cc, 40)
    tm = R.poly(tube_pts(tc, 29, 16))
    tm = pt.wash(tm, body_col, 0.92)
    # shade the trunk's left side a touch
    pt.glaze(tm * smooth(70, 40, xx + (yy + 200) * 0.0), P['shade'], 0.2, soft=4)
    # wrinkles across the trunk
    d = np.gradient(tc, axis=0)
    for t, ln in ((0.45, 0.55), (0.6, 0.5), (0.74, 0.45)):
        i = int(t * (len(tc) - 1))
        dv = d[i] / (np.linalg.norm(d[i]) + 1e-9)
        nv = np.array([-dv[1], dv[0]])
        rr = 29 + (16 - 29) * t
        seg = [tc[i] - nv * rr * ln + dv * 2, tc[i] + dv * 4, tc[i] + nv * rr * ln + dv * 2]
        m = R.stroke(bezier(seg[0], seg[1], seg[1], seg[2], 8), 2.6)
        pt.wash(m * tm, P['line'], 0.55, edge=0.0, wob=False)
    # tip: a darker little nostril oval
    tip = tc[-1]
    dv = d[-1] / (np.linalg.norm(d[-1]) + 1e-9)
    no = R.poly(ellipse_pts(*(tip - dv * 3), 5, 8, math.atan2(dv[1], dv[0])))
    pt.glaze(no, P['line'], 0.6, soft=1)
    pt.line(tm)

    # ---- wetness: little bright beads on the skin -----------------------------
    if p['wet'] > 0.05:
        rng = np.random.default_rng(seed + 99)
        beads = []
        for _ in range(16):
            bx, by = rng.uniform(-150, 150), rng.uniform(-360, -120)
            beads.append(ellipse_pts(bx, by, 4.5, 6.5))
        bm = R.poly(*beads) * pt.alpha
        pt.solid(bm, P['white'], 0.7 * p['wet'])
        pt.line(bm, P['shade'], 0.35 * p['wet'])

    # unify: a pass of paper grain on the figure
    pt.rgb *= (0.965 + 0.035 * pt.grain)[..., None]
    return pt.rgb, pt.alpha, (ox, oy)


# --------------------------------------------------------------------------- #
# proof
# --------------------------------------------------------------------------- #
def to_img(rgb):
    return Image.fromarray((clamp(rgb) * 255 + 0.5).astype(np.uint8))


def over_paper(rgb, a, paper):
    return rgb * a[..., None] + paper * (1 - a[..., None])


def proof(out):
    os.makedirs(out, exist_ok=True)
    tiles = []
    for pose in [dict(), dict(eyes='wide', mouth='o', ear=-14, ear2=-14),
                 dict(eyes='happy', mouth='grin', trunk=1.0), dict(walk=0.25, walk_amt=1.0)]:
        rgb, a, _ = draw_elephant(pose, 1.0)
        tiles.append(to_img(over_paper(rgb, a, P['paper'])))
    W = sum(t.width for t in tiles[:2])
    sheet = Image.new('RGB', (W, tiles[0].height * 2), (248, 240, 225))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 2) * t.width, (i // 2) * t.height))
    sheet.save(os.path.join(out, 'proof-poses.png'))
    rgb, a, _ = draw_elephant(dict(), 2.0)
    to_img(over_paper(rgb, a, P['paper'])).save(os.path.join(out, 'proof-face-large.png'))
    print('wrote proof stills to', out)


# --------------------------------------------------------------------------- #
# the film: timing
# --------------------------------------------------------------------------- #
# Two sentences: A little grey-blue elephant ambles past two small puddles and
# finds the biggest puddle in town, so he wiggles, crouches and leaps. He lands
# with a big splash that throws water everywhere and soaks him, and he ends
# standing in it, wet through and delighted, trunk up.
T_STOP = 2.05      # stops at the edge
T_SEE = 2.25       # sees it: surprise
T_JOY = 2.9        # delight
T_WIG = 3.3        # wiggle
T_CROUCH = 3.95    # anticipation
T_JUMP = 4.45      # takeoff
T_LAND = 5.2       # SPLASH
BOUNCES = (7.55, 8.25)
T_TRUNK = 8.75     # trunk up, hold to the end

X_START, X_STOP = 0.17, 0.372
GY0 = 0.80                                 # ground line of the approach (frac of H)
PUD = (0.655, 0.828, 0.205, 0.074)         # big puddle cx, cy (fracs W,H), rx (frac W), ry (frac H)
SMALL_PUDDLES = [(0.095, 0.935, 0.05, 0.026), (0.455, 0.668, 0.034, 0.014)]
X_LAND, GY_LAND = PUD[0], 0.815


def walk_x(t):
    u = min(t / T_STOP, 1.0)
    return lerp(X_START, X_STOP, math.sin(u * math.pi / 2) * 0.35 + u * 0.65 - (0.0 if u < 1 else 0))


def blink_at(t, times, dur=0.12):
    for b in times:
        if b <= t < b + dur:
            return math.sin((t - b) / dur * math.pi)
    return 0.0


def state(t):
    """Everything about the elephant at time t (seconds)."""
    st = dict(x=X_START, gy=GY0, lift=0.0, sx=1.0, sy=1.0, rot=0.0)
    pose = dict(eyes='open', mouth='smile', ear=0.0, ear2=0.0, wet=0.0, trunk=0.0,
                walk=0.0, walk_amt=0.0, look=(0.0, 0.0))
    # approach
    if t < T_STOP:
        st['x'] = walk_x(t)
        pose['walk'] = t * 1.7
        pose['walk_amt'] = 1.0 - sm(T_STOP - 0.35, T_STOP, t)
        st['lift'] = abs(math.sin(t * 1.7 * 2 * math.pi)) * 4 * pose['walk_amt'] / 540
        pose['ear'] = 4 * math.sin(t * 1.7 * 2 * math.pi)
        pose['ear2'] = 4 * math.sin(t * 1.7 * 2 * math.pi + 0.5)
        pose['blink'] = blink_at(t, [1.15])
    else:
        st['x'] = X_STOP
    # sees the puddle
    if T_SEE <= t < T_JOY:
        u = (t - T_SEE)
        pose.update(eyes='wide', mouth='o', look=(0.6, 0.8))
        pose['ear'] = pose['ear2'] = -16 * sm(0, 0.12, u)
        st['lift'] = 14 / 540 * math.sin(min(u / 0.28, 1) * math.pi)
    elif T_STOP <= t < T_SEE:
        pose['look'] = (0.6, 0.8)
    # delight + wiggle
    if T_JOY <= t < T_CROUCH:
        pose.update(eyes='happy', mouth='grin')
        f = math.sin((t - T_JOY) * 2 * math.pi * 3.2)
        pose['ear'] = 10 * f
        pose['ear2'] = 10 * f
        if t >= T_WIG:
            st['rot'] = 5 * math.sin((t - T_WIG) * 2 * math.pi * 3.0) * (1 - sm(T_CROUCH - 0.15, T_CROUCH, t))
    # crouch (anticipation)
    if T_CROUCH <= t < T_JUMP:
        u = ease_io((t - T_CROUCH) / (T_JUMP - T_CROUCH - 0.05))
        st['sy'] = 1 - 0.16 * u
        st['sx'] = 1 + 0.10 * u
        pose.update(eyes='open', mouth='smile', look=(0.7, 0.9))
        pose['ear'] = pose['ear2'] = 6 * u
    # the jump
    if T_JUMP <= t < T_LAND:
        u = (t - T_JUMP) / (T_LAND - T_JUMP)
        st['x'] = lerp(X_STOP, X_LAND, ease_io(u) * 0.3 + u * 0.7)
        st['gy'] = lerp(GY0, GY_LAND, u)
        st['lift'] = 0.235 * 4 * u * (1 - u)
        stretch = 0.13 * (1 - sm(0.0, 0.45, u)) + 0.05 * sm(0.75, 1.0, u)
        st['sy'] = 1 + stretch
        st['sx'] = 1 - stretch * 0.7
        st['rot'] = lerp(-9, 7, u)
        pose.update(eyes='wide', mouth='grin', look=(0.5, 0.9 * u))
        pose['ear'] = pose['ear2'] = lerp(-22, 18, ease_io(u))
    # landing and after
    if t >= T_LAND:
        st['x'], st['gy'] = X_LAND, GY_LAND
        u = t - T_LAND
        sq = 0.24 * math.exp(-u * 7.0) * math.cos(u * 22)  # damped spring
        st['sy'] = 1 - sq
        st['sx'] = 1 + sq * 0.8
        pose['wet'] = sm(0.0, 0.25, u)
        pose['ear'] = pose['ear2'] = 22 * math.exp(-u * 5) * math.cos(u * 18)
        if u < 0.55:
            pose.update(eyes='happy', mouth='grin')
        elif t < BOUNCES[0] - 0.15:
            pose.update(eyes='open', mouth='smile', look=(-0.3 + 0.6 * sm(6.3, 6.6, t), -0.2))
            pose['blink'] = blink_at(t, [5.95, 6.12, 6.9])
            pose['mouth'] = 'grin' if t > 6.6 else 'smile'
        else:
            pose.update(eyes='happy', mouth='grin')
        for b in BOUNCES:  # small happy hops in the puddle
            if b - 0.12 <= t < b:
                v = (t - (b - 0.12)) / 0.12
                st['sy'], st['sx'] = 1 - 0.1 * math.sin(v * math.pi / 2), 1 + 0.07 * math.sin(v * math.pi / 2)
            if b <= t < b + 0.42:
                v = (t - b) / 0.42
                st['lift'] = 0.05 * 4 * v * (1 - v)
                st['sy'], st['sx'] = 1 + 0.06 * (1 - v), 1 - 0.04 * (1 - v)
            if b + 0.42 <= t < b + 0.7:
                v = t - b - 0.42
                sq = 0.1 * math.exp(-v * 9) * math.cos(v * 25)
                st['sy'], st['sx'] = 1 - sq, 1 + sq * 0.8
        if t >= BOUNCES[0] - 0.2:
            pose['ear'] = 9 * math.sin((t - BOUNCES[0]) * 2 * math.pi * 1.4)
            pose['ear2'] = 9 * math.sin((t - BOUNCES[0]) * 2 * math.pi * 1.4 + 0.6)
        if t >= T_TRUNK:
            pose['trunk'] = ease_io((t - T_TRUNK) / 0.45)
            pose['ear'] = 7 * math.sin((t - T_TRUNK) * 2 * math.pi * 0.9)
            pose['ear2'] = 7 * math.sin((t - T_TRUNK) * 2 * math.pi * 0.9 + 0.6)
    return st, pose


# --------------------------------------------------------------------------- #
# water: droplets as closed-form ballistic particles (so any frame renders alone)
# --------------------------------------------------------------------------- #
def make_drops(W, H):
    k = H / 540
    g = 1500 * k
    drops = []

    def burst(t0, cx, cy, n, spread, vmin, vmax, seed, sizes=(2.4, 6.5)):
        rng = np.random.default_rng(seed)
        for _ in range(n):
            side = rng.choice([-1, 1])
            x0 = cx + side * rng.uniform(0.15, 1.0) * spread
            y0 = cy + rng.uniform(-6, 8) * k
            vx = side * rng.uniform(40, 330) * k * (vmax / 640) + rng.normal(0, 25) * k
            vy = -rng.uniform(vmin, vmax) * k
            r = rng.uniform(*sizes) * k
            y_land = y0 + rng.uniform(-4, 22) * k
            # time to come back down to y_land
            a, b, c = 0.5 * g, vy, y0 - y_land
            tl = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
            drops.append(dict(t0=t0 + rng.uniform(0, 0.05), x0=x0, y0=y0, vx=vx, vy=vy, r=r, g=g,
                              tl=tl, xl=x0 + vx * tl, yl=y_land))

    s = H / 1000 * 0.95
    cx, cy = X_LAND * W, GY_LAND * H
    burst(T_LAND, cx, cy, 90, 150 * s * 1.0, 260, 680, 11)
    for i, b in enumerate(BOUNCES):
        burst(b + 0.42, cx, cy, 18, 120 * s, 120, 300, 20 + i, (1.8, 4.0))
    # drips falling off the soaked elephant
    rng = np.random.default_rng(31)
    for i in range(9):
        t0 = T_LAND + 0.7 + i * 0.33 + rng.uniform(0, 0.12)
        ux = rng.choice([-150, -110, 120, 150, -40, 30])
        uy = rng.uniform(-260, -170)
        x0, y0 = cx + ux * s, cy + uy * s
        yl = cy + rng.uniform(-2, 10) * k
        tl = math.sqrt(2 * (yl - y0) / g)
        drops.append(dict(t0=t0, x0=x0, y0=y0, vx=0.0, vy=0.0, r=2.3 * k, g=g, tl=tl, xl=x0, yl=yl, drip=True))
    return drops


def in_puddle(x, y, W, H, pad=1.0):
    return ((x - PUD[0] * W) / (PUD[2] * W * pad)) ** 2 + ((y - PUD[1] * H) / (PUD[3] * H * pad)) ** 2 < 1


# --------------------------------------------------------------------------- #
# background (painted once)
# --------------------------------------------------------------------------- #
def palm(R, x, y, hgt, lean, seed):
    rng = np.random.default_rng(seed)
    top = (x + lean, y - hgt)
    trunk = R.poly(tube_pts(bezier((x, y), (x, y - hgt * 0.4), (x + lean * 0.6, y - hgt * 0.8), top, 30), hgt * 0.035, hgt * 0.022))
    fronds = []
    for i in range(7):
        a = -math.pi / 2 + (i - 3) * 0.48 + rng.normal(0, 0.08)
        L = hgt * rng.uniform(0.42, 0.55)
        tip = (top[0] + math.cos(a) * L, top[1] + math.sin(a) * L * 0.25 + L * 0.5 * abs(math.cos(a)))
        mid = (top[0] + math.cos(a) * L * 0.5, top[1] + math.sin(a) * L * 0.55 - L * 0.12)
        c = bezier(top, mid, mid, tip, 20)
        fronds.append(tube_pts(c, hgt * 0.04, hgt * 0.004))
    return trunk, R.poly(*fronds)


def paint_background(W, H, seed=5):
    k = H / 540
    pt = Painter(H, W, seed, k)
    pt.rgb[:] = P['paper']
    R = Raster(W, H, 0, 0, 1.0, ss=2)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = yy / H
    hor = 0.60
    # sky: wet-in-wet blue, darker at the top, cloud holes left as paper
    clouds = fbm(H, W, 140 * k, seed + 10, 4)
    d = 0.55 * smooth(hor, 0.0, yn) ** 1.1 * (0.75 + 0.3 * pt.mottle)
    d *= 1 - 0.85 * smooth(0.52, 0.72, clouds) * smooth(hor, 0.15, yn)
    pt.glaze_d(d, P['sky'])
    # distant hills
    xs = np.arange(W)
    prof = fbm(1, W, 220 * k, seed + 11, 3)[0]
    ridge = (hor - 0.02 - 0.09 * prof) * H
    hm = (yy > ridge[None, :]).astype(np.float32)
    pt.wash(hm, P['hill'], 0.42, edge=0.35, cover=False)
    # a village house (Mangalore-tile roof) and trees, far back
    hx, hy = 0.84 * W, (hor + 0.005) * H
    wall = R.poly([(hx - 52 * k, hy), (hx - 52 * k, hy - 46 * k), (hx + 52 * k, hy - 46 * k), (hx + 52 * k, hy)])
    pt.wash(wall, P['wall'], 0.75, edge=0.4, cover=False)
    door = R.poly([(hx - 10 * k, hy), (hx - 10 * k, hy - 28 * k), (hx + 10 * k, hy - 28 * k), (hx + 10 * k, hy)])
    pt.wash(door, P['trunkwood'], 0.7, edge=0.4, cover=False)
    roof = R.poly([(hx - 72 * k, hy - 40 * k), (hx - 30 * k, hy - 80 * k), (hx + 30 * k, hy - 80 * k), (hx + 72 * k, hy - 40 * k)])
    pt.wash(roof, P['roof'], 0.75, edge=0.5, cover=False)
    for i in range(1, 5):  # tile courses
        yv = hy - 40 * k - i * 8 * k
        m = R.stroke([(hx - 72 * k + i * 8.5 * k, yv), (hx + 72 * k - i * 8.5 * k, yv)], 1.6 * k)
        pt.glaze(m, P['earth_dk'], 0.5)
    for (x, hgt, lean, sd) in [(0.06, 250, 18, 1), (0.93, 270, -22, 2), (0.71, 200, 14, 3)]:
        tr, fr = palm(R, x * W, (hor + 0.01) * H, hgt * k, lean * k, sd)
        pt.wash(tr, P['trunkwood'], 0.6, edge=0.4, cover=False)
        pt.wash(fr, P['leaf'] * 0.92, 0.7, edge=0.5, cover=False)
    # soft round bushes along the field edge
    rng = np.random.default_rng(seed + 20)
    for (x, sz) in [(0.17, 34), (0.23, 26), (0.52, 30), (0.585, 22), (0.99, 30)]:
        blobs = [ellipse_pts(x * W + rng.uniform(-1, 1) * sz * k, (hor + 0.012) * H - rng.uniform(0.2, 1.0) * sz * k,
                             sz * k * rng.uniform(0.55, 0.85), sz * k * rng.uniform(0.45, 0.7)) for _ in range(4)]
        bm = R.poly(*blobs)
        bm[int((hor + 0.012) * H):] = 0
        pt.wash(bm, P['leaf'], 0.5, edge=0.6, cover=False)
        pt.glaze(bm * smooth((hor - 0.03) * H, (hor + 0.01) * H, yy), P['leaf_dk'], 0.4, soft=3)
    # red laterite earth
    edge = (hor + 0.005 * np.sin(xs / W * 17) + 0.01 * (fbm(1, W, 60 * k, seed + 12, 2)[0] - 0.5)) * H
    gm = (yy > edge[None, :]).astype(np.float32)
    gm = pt.wobble(gm)
    gran = fbm(H, W, 3.5 * k, seed + 13, 2)
    d = gm * (0.42 + 0.22 * smooth(hor, 1.0, yn)) * (0.7 + 0.45 * pt.mottle) * (0.85 + 0.3 * gran)
    pt.glaze_d(d, P['earth'])
    pt.glaze_d(gm * 0.22 * smooth(0.35, 0.95, fbm(H, W, 45 * k, seed + 14, 3)), P['earth_dk'])
    # a worn lane, lighter, along the approach
    lane = smooth(0.11, 0.0, np.abs(yn - 0.8)) * gm
    pt.rgb = pt.rgb + (1 - pt.rgb) * (0.18 * lane * pt.mottle2)[..., None]
    # grass tufts along the far edge of the earth
    rng = np.random.default_rng(seed + 15)
    blades = []
    for _ in range(140):
        x = rng.uniform(0, W)
        y0 = np.interp(x, xs, edge) + rng.uniform(-2, 10) * k
        L = rng.uniform(6, 16) * k
        a = rng.uniform(-0.5, 0.5)
        blades.append(tube_pts(bezier((x, y0), (x + a * L * 0.3, y0 - L * 0.5), (x + a * L * 0.8, y0 - L * 0.8), (x + a * L, y0 - L), 6), 1.4 * k, 0.3 * k))
    pt.wash(R.poly(*blades), P['leaf'], 0.6, edge=0.2, wob=False, cover=False)
    # puddles: wet dark halo, then water reflecting the sky
    for (cx, cy, rx, ry) in SMALL_PUDDLES + [PUD]:
        cx, cy, rx, ry = cx * W, cy * H, rx * W, ry * H
        halo = R.poly(ellipse_pts(cx, cy, rx * 1.08 + 4 * k, ry * 1.2 + 3 * k))
        pt.glaze(pt.wobble(halo, 0.35), P['earth_dk'], 0.45, soft=3)
        m = R.poly(ellipse_pts(cx, cy, rx, ry))
        m = pt.wobble(m, 0.3)
        e = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
        pt.wash(m, P['water'], 0.55, edge=0.9, cover=False)
        # sky reflection: lighter streak, darker far rim
        pt.rgb = pt.rgb + (1 - pt.rgb) * (m * 0.55 * smooth(0.95, 0.1, e) * smooth(0.25, -0.3, (yy - cy) / ry))[..., None]
        pt.glaze(m * smooth(0.45, 1.0, e) * (yy < cy), P['water_dk'], 0.35, soft=2)
    return pt.rgb.copy()


def puddle_mask(W, H):
    R = Raster(W, H, 0, 0, 1.0, ss=2)
    return R.poly(ellipse_pts(PUD[0] * W, PUD[1] * H, PUD[2] * W, PUD[3] * H))


# --------------------------------------------------------------------------- #
# compositing one frame
# --------------------------------------------------------------------------- #
G = {}


def setup(W, H):
    G['W'], G['H'] = W, H
    G['bg'] = paint_background(W, H)
    G['pm'] = puddle_mask(W, H)
    G['drops'] = make_drops(W, H)
    G['fx'] = Painter(H, W, 77, H / 540)
    G['paper'] = 0.955 + 0.045 * fbm(H, W, 2.2 * H / 540, 90, 2)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    G['yy'], G['xx'] = yy, xx
    G['vign'] = 1 - 0.07 * (((xx / W - 0.5) * 1.6) ** 2 + ((yy / H - 0.5) * 1.6) ** 2)


def place(rgb, a, origin, X, Y, sx, sy, rot, W, H):
    """Affine-place the premultiplied character into a W x H frame."""
    ox, oy = origin
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    # forward: out = T + Rot @ Scale @ (in - origin); invert for PIL
    M = np.array([[c * sx, -s * sy], [s * sx, c * sy]])
    Mi = np.linalg.inv(M)
    off = np.array([ox, oy]) - Mi @ np.array([X, Y])
    data = (Mi[0, 0], Mi[0, 1], off[0], Mi[1, 0], Mi[1, 1], off[1])
    chans = [rgb[..., i] * a for i in range(3)] + [a]
    out = []
    for ch in chans:
        im = Image.fromarray(ch.astype(np.float32), 'F')
        out.append(np.asarray(im.transform((W, H), Image.AFFINE, data, Image.BICUBIC), np.float32))
    pre = np.stack(out[:3], -1)
    al = clamp(out[3])
    return clamp(pre), al


def ring(e, r, w):
    return np.exp(-((e - r) / w) ** 2)


def frame(t):
    W, H = G['W'], G['H']
    k = H / 540
    yy, xx = G['yy'], G['xx']
    rgb = G['bg'].copy()
    pm = G['pm']
    st, pose = state(t)
    X, Y = st['x'] * W, st['gy'] * H
    lift = st['lift'] * H
    s = H / 1000 * 0.95
    cx, cy = PUD[0] * W, PUD[1] * H
    e = np.sqrt(((xx - cx) / (PUD[2] * W)) ** 2 + ((yy - cy) / (PUD[3] * H)) ** 2)

    # ripples on the big puddle
    rip = np.zeros((H, W), np.float32)
    for t0, amp in [(T_LAND, 1.0), (T_LAND + 0.16, 0.8), (T_LAND + 0.34, 0.6)] + \
                   [(b + 0.42, 0.45) for b in BOUNCES] + [(b + 0.47, 0.35) for b in BOUNCES]:
        if t > t0:
            u = t - t0
            r = 0.12 + 0.55 * u
            if r < 1.15:
                rip += amp * math.exp(-u * 1.1) * ring(e, r, 0.03 + 0.02 * u)
    # small rings where droplets land
    fxp = G['fx']
    small = np.zeros((H, W), np.float32)
    wet = np.zeros((H, W), np.float32)
    for d in G['drops']:
        tl = d['t0'] + d['tl']
        if t > tl:
            u = t - tl
            if in_puddle(d['xl'], d['yl'], W, H):
                if u < 0.9:
                    ee = np.sqrt(((xx - d['xl']) / (1.0)) ** 2 + ((yy - d['yl']) / 0.35) ** 2)
                    rr = (4 + 40 * u) * k * (d['r'] / (4 * k)) ** 0.5
                    small += 0.7 * (1 - u / 0.9) * np.exp(-((ee - rr) / (1.6 * k)) ** 2)
            else:
                ee = ((xx - d['xl']) / (d['r'] * 1.6)) ** 2 + ((yy - d['yl']) / (d['r'] * 0.7)) ** 2
                wet += np.exp(-ee * 1.5)
    fxp.rgb = rgb
    fxp.glaze_d(clamp(wet) * 0.5, P['earth_dk'])
    rp = clamp(rip + small) * pm
    fxp.glaze_d(rp * 0.45, P['water_dk'])
    rgb = fxp.rgb
    rgb = rgb + (1 - rgb) * (np.roll(rp, int(2 * k), 0) * 0.5)[..., None]

    # character
    crgb, ca, origin = draw_elephant(pose, s)
    pre, al = place(crgb, ca, origin, X, Y - lift, st['sx'], st['sy'], st['rot'], W, H)

    # soft contact shadow on the ground / water
    hf = 1 - min(lift / (0.25 * H), 1) * 0.7
    sh = np.exp(-(((xx - X) / (125 * s * hf * st['sx'])) ** 2 + ((yy - Y - 2 * k) / (16 * s * 1.6)) ** 2) * 2.2)
    fxp.rgb = rgb
    fxp.glaze_d(sh * 0.38 * hf, P['shade'] * 0.8)
    rgb = fxp.rgb

    # reflection in the big puddle (flipped about the elephant's ground line)
    Yi = int(round(Y))
    if 0 < Yi < H:
        rows = np.clip(2 * Yi - np.arange(Yi, H), 0, H - 1)
        refl_pre = np.zeros_like(pre)
        refl_a = np.zeros_like(al)
        refl_pre[Yi:] = pre[rows]
        refl_a[Yi:] = al[rows]
        wob = np.sin(yy * 0.5 / k + t * 9) * 1.2 * k * (0.3 + rp)
        shift = np.round(wob).astype(int)
        refl_a = np.take_along_axis(refl_a, np.clip(xx.astype(int) + shift, 0, W - 1), 1)
        ra = blur(refl_a, 1.5 * k) * pm * 0.3
        rcol = blur(refl_pre[..., 0], 1.2 * k), blur(refl_pre[..., 1], 1.2 * k), blur(refl_pre[..., 2], 1.2 * k)
        rcol = np.stack(rcol, -1) / np.maximum(blur(refl_a, 1.2 * k), 1e-3)[..., None]
        rcol = clamp(rcol) * P['water'] * 0.95
        rgb = rgb * (1 - ra[..., None]) + rcol * ra[..., None]

    # composite the elephant
    rgb = rgb * (1 - al[..., None]) + pre

    # water over the feet once he is standing in the puddle
    if t >= T_LAND - 0.02:
        wl = smooth(Y - 7 * k - lift, Y - 5 * k - lift, yy) * pm * al
        fxp.rgb = rgb
        fxp.glaze_d(wl * 0.5, P['water_dk'])
        lip = np.exp(-((yy - (Y - 6 * k - lift)) / (1.0 * k)) ** 2) * pm * blur(al, 2 * k)
        rgb = fxp.rgb + (1 - fxp.rgb) * (lip * 0.5)[..., None]

    # crown of the splash
    crown = np.zeros((H, W), np.float32)
    if T_LAND <= t < T_LAND + 0.55:
        u = t - T_LAND
        grow = ease_out(u / 0.16)
        fade = 1 - sm(0.12, 0.4, u)
        R = Raster(W, H, 0, 0, 1.0, ss=2)
        rng = np.random.default_rng(3)
        strokes = []
        for i in range(22):
            side = -1 if i % 2 else 1
            a = rng.uniform(0.15, 1.0)
            bx = cx + side * a * 130 * s
            by = Y + rng.uniform(-4, 6) * k
            L = (40 + 70 * (1 - a) + rng.uniform(0, 40)) * s * 1.6 * grow
            ang = -math.pi / 2 + side * (0.35 + 0.75 * a) + rng.normal(0, 0.1)
            tip = (bx + math.cos(ang) * L, by + math.sin(ang) * L)
            mid = (bx + math.cos(ang) * L * 0.5, by + math.sin(ang) * L * 0.55)
            w0 = (5 + 6 * (1 - a)) * s * 1.6 * fade
            if w0 > 0.4:
                strokes.append(tube_pts(bezier((bx, by), mid, mid, tip, 14), w0, max(w0 * 0.35, 0.5)))
        if strokes:
            crown = R.poly(*strokes)
    # droplets in flight
    R = Raster(W, H, 0, 0, 1.0, ss=2)
    dps = []
    for d in G['drops']:
        u = t - d['t0']
        if 0 <= u < d['tl']:
            x = d['x0'] + d['vx'] * u
            y = d['y0'] + d['vy'] * u + 0.5 * d['g'] * u * u
            vx, vy = d['vx'], d['vy'] + d['g'] * u
            sp = math.hypot(vx, vy) + 1e-6
            st_ = 1 + min(sp / (900 * k), 1.2)
            dps.append(ellipse_pts(x, y, d['r'] * st_, d['r'] / st_ ** 0.3, math.atan2(vy, vx), 14))
    dm = R.poly(*dps) if dps else np.zeros((H, W), np.float32)
    wm = clamp(crown + dm)
    if wm.max() > 0:
        fxp.rgb = rgb
        fxp.alpha = np.zeros((H, W), np.float32)
        before = rgb.copy()
        wm2 = fxp.wash(wm, P['water'], 0.75, edge=1.0, wob=False, mottle=0.2)
        fxp.rgb = before * 0.3 + fxp.rgb * 0.7
        # a glint on each blob, up and to the left
        gl = clamp(wm2 - np.roll(np.roll(blur(wm2, 1.2 * k), int(2 * k), 0), int(2 * k), 1)) * 1.4
        fxp.rgb = fxp.rgb + (1 - fxp.rgb) * clamp(gl)[..., None] * 0.8
        fxp.line(wm2, P['water_dk'], 0.5)
        rgb = fxp.rgb

    rgb = rgb * G['paper'][..., None] * G['vign'][..., None]
    return (clamp(rgb) * 255 + 0.5).astype(np.uint8)


# --------------------------------------------------------------------------- #
# sound, synthesised on the same clock
# --------------------------------------------------------------------------- #
def synth(W, H, out_wav):
    n = int(SR * DUR)
    L = np.zeros(n, np.float64)
    Rr = np.zeros(n, np.float64)
    rng = np.random.default_rng(4)

    def add(t, sig, pan=0.5, gain=1.0):
        i = int(t * SR)
        if i >= n:
            return
        j = min(n, i + len(sig))
        sig = sig[:j - i] * gain
        L[i:j] += sig * math.cos(pan * math.pi / 2)
        Rr[i:j] += sig * math.sin(pan * math.pi / 2)

    def env(dur, a=0.005, decay=8.0):
        tt = np.arange(int(dur * SR)) / SR
        return np.minimum(tt / a, 1) * np.exp(-tt * decay), tt

    def lp_fast(x, fc):  # one-pole, vectorised via scipy
        from scipy.signal import lfilter
        a = math.exp(-2 * math.pi * fc / SR)
        return lfilter([1 - a], [1, -a], x)

    def bp(x, lo, hi):
        from scipy.signal import butter, sosfilt
        return sosfilt(butter(2, [lo, hi], 'band', fs=SR, output='sos'), x)

    def marimba(f, dur=0.6, g=1.0):
        e, tt = env(dur, 0.002, 7)
        return g * e * (np.sin(2 * math.pi * f * tt) + 0.25 * np.sin(2 * math.pi * f * 4 * tt) * np.exp(-tt * 20))

    def thud(g=1.0):
        e, tt = env(0.16, 0.002, 28)
        f = 70 + 60 * np.exp(-tt * 40)
        ph = 2 * math.pi * np.cumsum(f) / SR
        nz = lp_fast(rng.normal(0, 1, len(tt)), 900) * np.exp(-tt * 60)
        return g * (e * np.sin(ph) + 0.5 * nz)

    def plip(g=1.0, f0=900):
        e, tt = env(0.07, 0.001, 55)
        f = f0 * (1 + 1.2 * tt / 0.07)
        ph = 2 * math.pi * np.cumsum(f) / SR
        return g * e * np.sin(ph)

    def splash(dur=1.0, g=1.0, bright=4000):
        tt = np.arange(int(dur * SR)) / SR
        nz = rng.normal(0, 1, len(tt))
        body = bp(nz, 300, bright) * np.exp(-tt * 4.5) * np.minimum(tt / 0.004, 1)
        low = np.sin(2 * math.pi * (55 + 40 * np.exp(-tt * 20)) * tt) * np.exp(-tt * 12)
        crackle = bp(nz * (rng.random(len(tt)) > 0.985), 2000, 9000) * np.exp(-tt * 3) * 3
        return g * (0.9 * body + 0.8 * low + 0.35 * crackle)

    def whoosh(dur, g=1.0):
        tt = np.arange(int(dur * SR)) / SR
        nz = rng.normal(0, 1, len(tt))
        out = np.zeros_like(tt)
        seg = 2400
        for i in range(0, len(tt), seg):
            u = i / len(tt)
            fc = 400 + 2400 * math.sin(u * math.pi)
            out[i:i + seg] = bp(nz[i:i + seg + 2000], fc * 0.6, fc * 1.4)[:len(out[i:i + seg])]
        return g * out * np.sin(np.linspace(0, math.pi, len(tt))) ** 1.5

    def slide(f0, f1, dur, g=1.0):
        tt = np.arange(int(dur * SR)) / SR
        f = f0 * (f1 / f0) ** (tt / dur)
        vib = 1 + 0.01 * np.sin(2 * math.pi * 6 * tt)
        ph = 2 * math.pi * np.cumsum(f * vib) / SR
        e = np.minimum(tt / 0.03, 1) * np.minimum((dur - tt) / 0.05, 1)
        return g * e * (np.sin(ph) + 0.2 * np.sin(2 * ph))

    def chirp(g=1.0):
        e, tt = env(0.09, 0.005, 25)
        f = 3200 + 900 * np.sin(2 * math.pi * 28 * tt)
        return g * e * np.sin(2 * math.pi * np.cumsum(f) / SR)

    pan = lambda xfrac: 0.15 + 0.7 * xfrac
    # ambience: breeze + a few birds
    br = lp_fast(rng.normal(0, 1, n), 500)
    br = br / np.abs(br).max() * 0.02
    L += br
    Rr += np.roll(br, 3000)
    for tb in [0.6, 0.75, 3.1, 6.8, 6.95, 9.3]:
        add(tb, chirp(), rng.uniform(0.6, 0.95), 0.05)
    # footsteps on the approach: a foot lands every half walk cycle
    t = 0.25
    while t < T_STOP:
        add(t, thud(), pan(walk_x(t)), 0.42)
        t += 0.5 / 1.7
    # sees it: a little rising "ooh"
    add(T_SEE + 0.02, marimba(784), pan(X_STOP), 0.32)
    add(T_SEE + 0.14, marimba(1047), pan(X_STOP), 0.3)
    # delight: quick ascending plucks, wiggle ticks
    for i, f in enumerate([523, 659, 784, 1047]):
        add(T_JOY + i * 0.07, marimba(f, 0.4), pan(X_STOP), 0.22)
    tt = T_WIG
    while tt < T_CROUCH - 0.05:
        add(tt, marimba(1568, 0.08, 1.0) * 0.8, pan(X_STOP) + 0.05 * math.sin(tt * 20), 0.12)
        tt += 1 / 6.0
    # crouch: rising slide whistle; takeoff whoosh
    add(T_CROUCH, slide(330, 880, T_JUMP - T_CROUCH), pan(X_STOP), 0.16)
    add(T_JUMP - 0.02, thud(), pan(X_STOP), 0.35)
    add(T_JUMP, whoosh(T_LAND - T_JUMP), pan((X_STOP + X_LAND) / 2), 0.5)
    # SPLASH
    add(T_LAND, splash(1.1), pan(X_LAND), 0.95)
    for i, b in enumerate(BOUNCES):
        add(b + 0.42, splash(0.45, 1.0, 3000), pan(X_LAND), 0.35)
    # every droplet that lands makes a sound where it lands
    for d in make_drops(W, H):
        tl = d['t0'] + d['tl']
        if tl < DUR:
            inside = in_puddle(d['xl'], d['yl'], W, H)
            gsz = (d['r'] / (4 * H / 540)) ** 1.2
            if inside:
                add(tl, plip(1.0, rng.uniform(700, 1300)), pan(d['xl'] / W), 0.11 * gsz)
            else:
                add(tl, bp(rng.normal(0, 1, 900), 1500, 6000) * np.exp(-np.arange(900) / 120), pan(d['xl'] / W), 0.05 * gsz)
    # delight at the end: a happy little four-note figure as the trunk goes up
    for i, f in enumerate([523, 659, 784, 1047]):
        add(T_TRUNK + 0.1 + i * 0.13, marimba(f, 0.9), pan(X_LAND), 0.25)
    add(T_TRUNK + 0.1 + 4 * 0.13, marimba(1047, 1.2) + marimba(1319, 1.2) * 0.6, pan(X_LAND), 0.22)

    st = np.stack([L, Rr], 1)
    st[-int(0.15 * SR):] *= np.linspace(1, 0, int(0.15 * SR))[:, None]
    peak = np.abs(st).max()
    st = st / peak * 10 ** (-4.0 / 20)   # -4 dBFS sample peak; AAC can overshoot
    pcm = (st * 32767).astype(np.int16)
    with wave.open(out_wav, 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #
def _init(W, H):
    setup(W, H)


def _frame(i):
    return frame(i / FPS).tobytes()


def render_film(W, H, out):
    import multiprocessing as mp
    os.makedirs(out, exist_ok=True)
    wav = os.path.join(out, f'puddle-{W}x{H}.wav')
    mp4 = os.path.join(out, f'puddle-{W}x{H}.mp4')
    synth(W, H, wav)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', '-', '-i', wav, '-map', '0:v:0', '-map', '1:a:0',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p',
           '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
           '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', mp4]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with mp.Pool(os.cpu_count(), initializer=_init, initargs=(W, H)) as pool:
        for i, buf in enumerate(pool.imap(_frame, range(NF), chunksize=4)):
            ff.stdin.write(buf)
            if i % 24 == 0:
                print(f'frame {i}/{NF}', flush=True)
    ff.stdin.close()
    ff.wait()
    print('wrote', mp4)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['proof', 'still', 'film'])
    ap.add_argument('--out', default='out/mtf-puddle')
    ap.add_argument('--size', default='960x540')
    ap.add_argument('--t', type=float, nargs='+', default=[2.5])
    args = ap.parse_args()
    W, H = map(int, args.size.split('x'))
    if args.mode == 'proof':
        proof(args.out)
    elif args.mode == 'still':
        os.makedirs(args.out, exist_ok=True)
        setup(W, H)
        for t in args.t:
            Image.fromarray(frame(t)).save(os.path.join(args.out, f'still-{t:05.2f}.png'))
        print('ok')
    else:
        render_film(W, H, args.out)
