#!/usr/bin/env python3
"""
"The Ant Bridge": series pilot workprint (~41 s, 16:9), made with the make-the-film method.

The characters are the owner's approved drawings from the canonical character
sheet, cut out by cutouts.py and moved as puppets (slide, bob, squash, cut
between the sheet's poses and expressions). They are never redrawn. Code paints
the world (riverbank, stream, sky), the water and dust, the tiny flower, and
synthesises all the sound on the picture's clock.

Two sentences: A little elephant is about to splash through a stream when he
sees a line of ants carrying leaves, stuck at its edge, so he lies down across
it and lets them march over him, giggling because they tickle. Once across, the
ants bring him a tiny flower, and the big friend who nearly stomped them is now
the one they thank.

  python3 cutouts.py                          # once: cut the puppets from the sheet
  python3 film.py still --t 3 15 19 --size 960x540
  python3 film.py film  --size 960x540        # workprint
"""
import argparse
import importlib.util
import math
import os
import subprocess
import wave

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
import sys  # noqa: E402
sys.path.insert(0, HERE)
import rig  # noqa: E402
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OUTDIR = os.path.join(ROOT, 'out', 'ant-bridge')

# watercolour painting helpers (generic, from the make-the-film render test)
_spec = importlib.util.spec_from_file_location(
    'wc', os.path.join(ROOT, 'tests', 'make-the-film-puddle', 'film.py'))
wc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wc)
Painter, Raster, fbm = wc.Painter, wc.Raster, wc.fbm
ellipse_pts, bezier, tube_pts = wc.ellipse_pts, wc.bezier, wc.tube_pts
clamp, smooth, blur, sm, lerp, ease_io, ease_out = wc.clamp, wc.smooth, wc.blur, wc.sm, wc.lerp, wc.ease_io, wc.ease_out

FPS = 24
DUR = 41.0
NF = int(round(FPS * DUR))
SR = 48000
WS = 1.6   # the world plate is painted at 1.6x the frame so the camera can push in


def hexc(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255.0


# palette taken from the sheet: cream paper, peach, ochre sand, sepia ink
C = dict(
    paper=hexc('#F7ECD9'), sky=hexc('#F1C7A2'), sky2=hexc('#E9A98C'), sun=hexc('#FBE3B0'),
    cloud=hexc('#EDB3A3'), far=hexc('#9FB09A'), far2=hexc('#6E8C5E'), river=hexc('#9DB8C6'),
    sand=hexc('#E6C894'), sand2=hexc('#CFA169'), path=hexc('#F0DCB4'), grass=hexc('#7C9A4E'),
    grass2=hexc('#5E7C3C'), water=hexc('#93B4C8'), water2=hexc('#5F88A3'), ink=hexc('#6A4630'),
    dust=hexc('#D8B98A'), petal=hexc('#E0573A'), petal2=hexc('#F08A4B'), centre=hexc('#F2C14E'),
    stem=hexc('#6E8B3D'), shadow=hexc('#8C6A4C'), stone=hexc('#B9A58B'),
)

# --------------------------------------------------------------------------- #
# layout, in fractions of the frame (world == frame at camera zoom 1)
# --------------------------------------------------------------------------- #
HOR = 0.43                    # far bank / river band
GROUND_WALK = 0.80            # elephant feet while walking
ANT_LANE = 0.868              # the ants' path, in front of him
LIE = (0.565, 0.845)          # bottom-centre of the lying pose, across the stream
BANK_L, BANK_R = 0.503, 0.632  # where the ants stop / come down
WALK_X0, WALK_X1 = 0.20, 0.355
WALK_X2 = 0.47                 # walks up to the water before lying down


def stream_x(v):
    return 0.567 + 0.025 * math.sin(v * 7.0)


def stream_w(v):
    return 0.016 + 0.068 * max(v - HOR - 0.03, 0)


# --------------------------------------------------------------------------- #
# timing (seconds)
# --------------------------------------------------------------------------- #
T_STOP = 5.4
T_REAR = 5.6
S_INSERT = 6.2
S_SURPRISE = 9.0
S_THINK = 10.9
S_WIDE2 = 13.2
T_LIE = 14.1
S_ZOOM = 16.0
S_LAUGH = 21.0
S_WIDE3 = 23.2
S_FLOWER = 28.0
T_FLOWER_UP = 31.4
S_FINAL = 33.0

ANT_N = 8
ANT_GAP = 0.55         # seconds between ants
ANT_T0 = 15.2          # first ant starts climbing
ANT_SPEED = 0.11       # world units per second along the path


def shot(t):
    for name, a in [('final', S_FINAL), ('flower', S_FLOWER), ('wide3', S_WIDE3), ('laugh', S_LAUGH),
                    ('wide2', S_WIDE2), ('think', S_THINK), ('surprise', S_SURPRISE), ('insert', S_INSERT)]:
        if t >= a:
            return name
    return 'wide1'


# --------------------------------------------------------------------------- #
# painting the world once
# --------------------------------------------------------------------------- #
def paint_world(W, H, seed=12):
    k = H / 540
    pt = Painter(H, W, seed, k)
    pt.rgb[:] = C['paper']
    R = Raster(W, H, 0, 0, 1.0, ss=2)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn, xn = yy / H, xx / W
    # sky: warm wash, peach low and near the sun, clouds as darker pink glazes
    pt.glaze_d(0.42 * smooth(HOR, 0.0, yn) * (0.7 + 0.4 * pt.mottle), C['sky'])
    sun = np.exp(-(((xn - 0.82) / 0.14) ** 2 + ((yn - 0.17) / 0.14 * 0.56) ** 2))
    pt.rgb = pt.rgb + (C['sun'] - pt.rgb) * (0.75 * sun)[..., None]
    cl = fbm(H, W, 90 * k, seed + 1, 4)
    pt.glaze_d(0.30 * smooth(0.58, 0.8, cl) * smooth(HOR - 0.02, 0.12, yn) * (1 - sun), C['cloud'])
    disc = pt.wobble(((xn - 0.82) ** 2 * (W / H) ** 2 + (yn - 0.17) ** 2 < 0.07 ** 2).astype(np.float32))
    pt.rgb = pt.rgb + (np.array([1.0, 0.97, 0.88]) - pt.rgb) * (0.8 * disc)[..., None]
    # far bank: soft hills and a tree line
    xs = np.arange(W)
    prof = fbm(1, W, 140 * k, seed + 2, 3)[0]
    ridge = (HOR - 0.035 - 0.05 * prof) * H
    pt.wash((yy > ridge[None, :]).astype(np.float32), C['far'], 0.45, edge=0.4, cover=False)
    rng = np.random.default_rng(seed + 3)
    blobs = []
    for _ in range(34):
        x = rng.uniform(0, W)
        r = rng.uniform(10, 26) * k
        y = np.interp(x, xs, ridge) - r * 0.3
        blobs.append(ellipse_pts(x, y, r * 1.2, r))
    tm = R.poly(*blobs)
    tm[int(HOR * H):] = 0
    pt.wash(tm, C['far2'], 0.6, edge=0.5, cover=False)
    pt.line(tm, C['ink'], 0.35)
    # river band with bright reflections
    rv = ((yn > HOR - 0.006) & (yn < HOR + 0.05)).astype(np.float32)
    pt.wash(rv, C['river'], 0.5, edge=0.4, cover=False)
    gl = smooth(0.6, 0.85, fbm(H, W, 18 * k, seed + 4, 2)) * rv * smooth(0.3, 0.0, np.abs(xn - 0.82))
    pt.rgb = pt.rgb + (1 - pt.rgb) * (0.6 * gl)[..., None]
    # sand
    edge = (HOR + 0.045 + 0.006 * np.sin(xs / W * 13)) * H
    gm = pt.wobble((yy > edge[None, :]).astype(np.float32))
    pt.glaze_d(gm * (0.42 + 0.2 * smooth(HOR, 1.0, yn)) * (0.75 + 0.4 * pt.mottle), C['sand'])
    pt.glaze_d(gm * 0.22 * smooth(0.5, 0.9, fbm(H, W, 40 * k, seed + 5, 3)), C['sand2'])
    # the path, lighter, across the frame
    lane = smooth(0.075, 0.0, np.abs(yn - 0.835)) * gm
    pt.rgb = pt.rgb + (C['path'] - pt.rgb) * (0.55 * lane * (0.7 + 0.3 * pt.mottle2))[..., None]
    # the stream, from the river to the bottom of the frame
    left, right = [], []
    for v in np.linspace(HOR + 0.03, 1.02, 60):
        left.append((stream_x(v) * W - stream_w(v) * W, v * H))
        right.append((stream_x(v) * W + stream_w(v) * W, v * H))
    sm_ = R.poly(np.array(left + right[::-1]))
    sm_ = pt.wobble(sm_, 0.3)
    wetb = R.poly(np.array([(x - 6 * k, y) for x, y in left] + [(x + 6 * k, y) for x, y in right[::-1]]))
    pt.glaze(pt.wobble(wetb, 0.35), C['sand2'], 0.5, soft=2)
    pt.wash(sm_, C['water'], 0.85, edge=0.8, cover=False)
    stripes = smooth(0.62, 0.8, fbm(H, W, 7 * k, seed + 6, 2)) * sm_
    pt.rgb = pt.rgb + (1 - pt.rgb) * (0.28 * stripes)[..., None]
    pt.line(sm_, C['ink'], 0.5)
    # pebbles and grass tufts along the banks, a few orange flowers (as on the sheet)
    stones, tufts, flowers = [], [], []
    for _ in range(26):
        v = rng.uniform(0.52, 0.98)
        side = rng.choice([-1, 1])
        x = (stream_x(v) + side * (stream_w(v) + rng.uniform(0.005, 0.05))) * W
        r = rng.uniform(2.5, 6) * k * (0.6 + v)
        stones.append(ellipse_pts(x, v * H, r * 1.4, r))
    for _ in range(70):
        x = rng.uniform(0, 1) * W
        v = rng.choice([rng.uniform(HOR + 0.05, 0.62), rng.uniform(0.9, 1.0)])
        if abs(x / W - stream_x(v)) < stream_w(v) + 0.02:
            continue
        L = rng.uniform(8, 20) * k * (0.5 + v)
        for j in range(4):
            a = (j - 1.5) * 0.35 + rng.normal(0, 0.1)
            tufts.append(tube_pts(bezier((x, v * H), (x + a * L * 0.3, v * H - L * 0.5),
                                         (x + a * L * 0.7, v * H - L * 0.85), (x + a * L, v * H - L), 6), 1.6 * k, 0.3 * k))
        if rng.random() < 0.25:
            flowers.append(ellipse_pts(x + rng.uniform(-6, 6) * k, v * H - L * 0.9, 3.5 * k, 3 * k))
    st = R.poly(*stones)
    pt.wash(st, C['stone'], 0.6, edge=0.5, cover=False)
    pt.line(st, C['ink'], 0.5)
    tf = R.poly(*tufts)
    pt.wash(tf, C['grass'], 0.65, edge=0.3, wob=False, cover=False)
    pt.glaze(tf, C['grass2'], 0.25)
    fl = R.poly(*flowers)
    pt.wash(fl, C['petal2'], 0.85, edge=0.4, wob=False, cover=False)
    return pt.rgb.copy()


# --------------------------------------------------------------------------- #
# puppets
# --------------------------------------------------------------------------- #
SPR = {}
PUP = {}


def load_sprites():
    d = os.path.join(HERE, 'assets', 'cut')
    for f in os.listdir(d):
        if f.endswith('.png'):
            SPR[f[:-4]] = Image.open(os.path.join(d, f)).convert('RGBA')
    SPR['ele_lie_m'] = SPR['ele_lie'].transpose(Image.FLIP_LEFT_RIGHT)
    for name, spec in rig.SPECS.items():
        PUP[name] = rig.Puppet(SPR[name], spec)


def put_pup(cv, name, pose, blink, x, y, scale, rot=0.0, anchor=(0.5, 1.0), sx=1.0, sy=1.0):
    """Bend the drawing with its rig, then place it like put(); the anchor is in the
    un-padded drawing's terms, so a rigged and a still drawing land in the same place."""
    im = PUP[name].render(pose, blink)
    w0, h0 = SPR[name].size
    P = rig.PAD
    a = ((P + anchor[0] * w0) / (w0 + 2 * P), (P + anchor[1] * h0) / (h0 + 2 * P))
    put(cv, im, x, y, scale, rot, a, sx, sy)


def put(canvas, name, x, y, scale, rot=0.0, anchor=(0.5, 1.0), sx=1.0, sy=1.0, alpha=1.0, flip=False):
    """Composite sprite so that its anchor point lands on screen (x, y)."""
    im = name if isinstance(name, Image.Image) else SPR[name]
    if flip:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    w, h = im.size
    ax, ay = anchor[0] * w, anchor[1] * h
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    M = np.array([[c * scale * sx, -s * scale * sy], [s * scale * sx, c * scale * sy]])
    corners = np.array([[0, 0], [w, 0], [0, h], [w, h]], float) - [ax, ay]
    fw = corners @ M.T + [x, y]
    x0, y0 = np.floor(fw.min(0)).astype(int) - 1
    x1, y1 = np.ceil(fw.max(0)).astype(int) + 1
    W, H = canvas.size
    if x1 < 0 or y1 < 0 or x0 > W or y0 > H:
        return
    Mi = np.linalg.inv(M)
    off = np.array([ax, ay]) - Mi @ np.array([x - x0, y - y0])
    data = (Mi[0, 0], Mi[0, 1], off[0], Mi[1, 0], Mi[1, 1], off[1])
    out = im.transform((x1 - x0, y1 - y0), Image.AFFINE, data, Image.BICUBIC)
    if alpha < 1:
        a = np.asarray(out).copy()
        a[..., 3] = (a[..., 3] * alpha).astype(np.uint8)
        out = Image.fromarray(a, 'RGBA')
    canvas.alpha_composite(out, (int(x0), int(y0))) if x0 >= 0 and y0 >= 0 else _paste_clip(canvas, out, x0, y0)


def _paste_clip(canvas, im, x0, y0):
    cx0, cy0 = max(0, -x0), max(0, -y0)
    im = im.crop((cx0, cy0, im.width, im.height))
    canvas.alpha_composite(im, (max(0, x0), max(0, y0)))


# scale of the pose-row drawings in the wide shot (screen px per sheet px at 960x540)
POSE_SCALE = 1.45


class WalkPath:
    """A steady walk that slows to a stop. Position and leg phase both come
    from the distance travelled, so planted feet stay put on the ground.
    speed is in sheet pixels per second (the puppet's own pixels)."""

    def __init__(self, t0, t1, slow, x1, speed=None, x0=None, phase0=0.0):
        self.t0, self.t1, self.slow, self.phase0 = t0, t1, slow, phase0
        self.ts = np.linspace(t0, t1, 4000)
        g = 1 - np.clip((self.ts - (t1 - slow)) / slow, 0, 1)
        g = 1 - (1 - g) ** 2 * (1 + 2 * g)           # smooth slow-down
        self.g = g
        self.F = np.concatenate([[0], np.cumsum((g[1:] + g[:-1]) / 2 * np.diff(self.ts))])
        spw = 540 * (16 / 9) / POSE_SCALE           # sheet pixels per world width (16:9)
        if speed is None:
            speed = (x1 - x0) * spw / self.F[-1]
        else:
            x0 = x1 - speed * self.F[-1] / spw
        self.speed, self.x0, self.x1, self.spw = speed, x0, x1, spw

    def at(self, t):
        """(x_world, phase, amt) at time t; frozen before t0 and after t1"""
        tt = min(max(t, self.t0), self.t1)
        d = self.speed * float(np.interp(tt, self.ts, self.F))
        amt = float(np.interp(tt, self.ts, self.g)) if self.t0 <= t <= self.t1 else 0.0
        return self.x0 + d / self.spw, self.phase0 + d / rig.CYCLE, amt

    def steps(self):
        """[(time, leg)] of every touch-down on this path"""
        ph = self.phase0 + self.speed * self.F / rig.CYCLE
        out = []
        for i in range(len(self.ts) - 1):
            for _, leg in rig.footfalls(ph[i], ph[i + 1]):
                out.append((float(self.ts[i]), leg))
        return out


ANT_SCALE = 0.34


# --------------------------------------------------------------------------- #
# camera and the ants' road
# --------------------------------------------------------------------------- #
WALK1 = WalkPath(0.0, T_STOP, 0.8, WALK_X1, x0=WALK_X0, phase0=0.1)
# after the close-ups he takes his last few steps to the water at the same pace
WALK2 = WalkPath(S_WIDE2, T_LIE - 0.35, 0.45, WALK_X2, speed=WALK1.speed, phase0=0.46)


def camera(t):
    """(cx, cy, zoom) in world fractions."""
    sh = shot(t)
    if sh == 'wide1':
        z = 1.0 + 0.05 * ease_io(t / S_INSERT)
        return (0.5 + 0.02 * ease_io(t / S_INSERT), 0.5 + 0.03 * ease_io(t / S_INSERT), z)
    if sh == 'insert':
        u = (t - S_INSERT) / (S_SURPRISE - S_INSERT)
        return (0.468 + 0.008 * u, 0.835, 3.0 + 0.15 * u)
    if sh == 'wide2':
        return (0.53, 0.55, 1.08)
    if sh in ('wide3',):
        return (0.565, 0.72, 1.45)
    if sh == 'flower':
        u = ease_io((t - S_FLOWER) / 1.5)
        return (lerp(0.565, 0.66, u), lerp(0.72, 0.74, u), lerp(1.45, 2.2, u))
    return (0.5, 0.5, 1.0)


def camera_full(t):
    sh = shot(t)
    if sh == 'wide2' and t >= S_ZOOM:
        u = ease_io((t - S_ZOOM) / 2.0)
        return (lerp(0.53, 0.565, u), lerp(0.55, 0.72, u), lerp(1.08, 1.45, u))
    return camera(t)


def lie_rect(W, H):
    im = SPR['ele_lie_m']
    s = POSE_SCALE * H / 540
    w, h = im.width * s, im.height * s
    return LIE[0] * W - w / 2, LIE[1] * H - h, s


def build_ant_road(W, H):
    """World-space polyline the ants follow: lane -> up his back -> down his trunk -> lane."""
    x0, y0, s = lie_rect(W, H)
    a = np.asarray(SPR['ele_lie_m'])[..., 3] > 128
    cols = np.where(a.any(0))[0]
    top = []
    for c in cols[::2]:
        r = np.argmax(a[:, c])
        top.append(((x0 + c * s) / W, (y0 + r * s) / H))
    top = np.array(top)
    lx, rx = top[0, 0], top[-1, 0]
    road = [(0.08, ANT_LANE), (BANK_L - 0.01, ANT_LANE), (lx + 0.004, LIE[1] - 0.004)]
    road += [tuple(p) for p in top[2:-2]]
    road += [(rx - 0.002, LIE[1] - 0.004), (BANK_R + 0.03, ANT_LANE), (0.76, ANT_LANE)]
    road = np.array(road)
    seg = np.linalg.norm(np.diff(road * [W / H, 1], axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    return road, cum


def road_at(road, cum, s):
    s = min(max(s, 0), cum[-1])
    i = min(np.searchsorted(cum, s, side='right') - 1, len(road) - 2)
    u = (s - cum[i]) / max(cum[i + 1] - cum[i], 1e-9)
    p = road[i] * (1 - u) + road[i + 1] * u
    d = road[min(i + 3, len(road) - 1)] - road[max(i - 2, 0)]
    ang = math.degrees(math.atan2(d[1], d[0] * 16 / 9))
    return p, ang


# --------------------------------------------------------------------------- #
# per-frame drawing
# --------------------------------------------------------------------------- #
G = {}


def setup(W, H):
    load_sprites()
    G['W'], G['H'] = W, H
    WW, WH = int(W * WS), int(H * WS)
    world = paint_world(WW, WH)
    G['world'] = Image.fromarray((clamp(world) * 255 + 0.5).astype(np.uint8))
    G['road'], G['cum'] = build_ant_road(W, H)
    G['paper'] = (0.95 + 0.05 * fbm(H, W, 2.2 * H / 540, 90, 2))[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    G['vign'] = (1 - 0.10 * (((xx / W - 0.5) * 1.5) ** 2 + ((yy / H - 0.5) * 1.6) ** 2))[..., None]
    # soft out-of-focus plates for the close-ups
    G['cu_plate'] = sample_world((0.62, 0.40, 2.4), W, H).filter(ImageFilter.GaussianBlur(9 * H / 540))
    G['final_plate'] = sample_world((0.70, 0.60, 1.5), W, H).filter(ImageFilter.GaussianBlur(5 * H / 540))


def clamp_cam(cam):
    cx, cy, z = cam
    h = 0.5 / z
    return (min(max(cx, h), 1 - h), min(max(cy, h), 1 - h), z)


def sample_world(cam, W, H):
    cx, cy, z = clamp_cam(cam)
    # output (px, py) -> world pixel ((px/W - 0.5)/z + cx) * W * WS
    a = WS / z
    data = (a, 0, (cx - 0.5 / z) * W * WS, 0, a, (cy - 0.5 / z) * H * WS)
    return G['world'].transform((W, H), Image.AFFINE, data, Image.BICUBIC)


def to_screen(cam, u, v, W, H):
    cx, cy, z = clamp_cam(cam)
    return ((u - cx) * z + 0.5) * W, ((v - cy) * z + 0.5) * H


def ant_pos(i, t):
    """Where ant i is (world fractions) and how it is tilted, or None."""
    road, cum = G['road'], G['cum']
    queue_s = cum[1] - i * 0.042          # waiting in line at the left bank
    if t < ANT_T0 + i * ANT_GAP:
        # before the bridge: march along the lane, then wait in the queue
        s = min(-0.065 - i * 0.06 + 0.16 * t, queue_s)
        if s < 0:
            p = (road[0][0] + s * 9 / 16, road[0][1])
            return np.array(p), 0.0, True
        p, ang = road_at(road, cum, s)
        return p, 0.0, s < queue_s - 1e-3
    s = queue_s + (t - ANT_T0 - i * ANT_GAP) * ANT_SPEED
    p, ang = road_at(road, cum, s)
    moving = s < cum[-1]
    return p, max(min(ang, 40), -40), moving


def draw_dust(canvas, cam, u, v, t0, t, W, H, n=7, spread=0.06):
    if not (0 <= t - t0 < 0.9):
        return
    from PIL import ImageDraw
    u_ = t - t0
    lay = Image.new('RGBA', canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    rng = np.random.default_rng(int(t0 * 100))
    z = cam[2]
    for j in range(n):
        side = -1 if j % 2 else 1
        du = side * (0.02 + rng.uniform(0, spread)) * ease_out(u_ / 0.6)
        dv = -rng.uniform(0.0, 0.03) * ease_out(u_ / 0.6)
        x, y = to_screen(cam, u + du, v + dv, W, H)
        r = (6 + 14 * u_) * H / 540 * z * rng.uniform(0.6, 1.2)
        a = int(140 * (1 - u_ / 0.9))
        col = tuple(int(c * 255) for c in C['dust'])
        d.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=col + (a,))
    canvas.alpha_composite(lay.filter(ImageFilter.GaussianBlur(2 * H / 540)))


def draw_flower(canvas, x, y, size):
    """A tiny watercolour flower, five petals, painted on a small canvas."""
    n = int(size * 2.6) + 4
    pt = Painter(n, n, 41, max(size / 14, 0.5))
    R = Raster(n, n, n / 2, n / 2, 1.0, ss=3)
    stem = R.poly(tube_pts(bezier((0, 0), (1, size * 0.4), (-1, size * 0.8), (0, size * 1.1), 10), size * 0.06, size * 0.05))
    pt.wash(stem, C['stem'], 0.8, edge=0.3, wob=False)
    petals = [ellipse_pts(math.cos(a) * size * 0.32, math.sin(a) * size * 0.32, size * 0.27, size * 0.2, a, 24)
              for a in np.linspace(0, 2 * math.pi, 5, endpoint=False) - math.pi / 2]
    pm = R.poly(*petals)
    pt.wash(pm, C['petal'], 0.85, edge=0.6)
    pt.glaze(R.poly(*[ellipse_pts(math.cos(a) * size * 0.2, math.sin(a) * size * 0.2, size * 0.12, size * 0.09, a, 16)
                      for a in np.linspace(0, 2 * math.pi, 5, endpoint=False) - math.pi / 2]), C['petal2'], 0.5)
    cm = R.poly(ellipse_pts(0, 0, size * 0.14, size * 0.14))
    pt.wash(cm, C['centre'], 0.9, edge=0.4, wob=False)
    pt.line(pm, C['ink'], 0.6)
    rgba = np.dstack([clamp(pt.rgb), pt.alpha])
    im = Image.fromarray((rgba * 255).astype(np.uint8), 'RGBA')
    canvas.alpha_composite(im, (int(x - n / 2), int(y - n / 2)))


def frame(t):
    W, H = G['W'], G['H']
    k = H / 540
    sh = shot(t)
    if sh in ('surprise', 'think', 'laugh'):
        cv = G['cu_plate'].copy().convert('RGBA')
        a0 = {'surprise': S_SURPRISE, 'think': S_THINK, 'laugh': S_LAUGH}[sh]
        u = t - a0
        name = {'surprise': 'head_surprised', 'think': 'head_thoughtful', 'laugh': 'head_laughing'}[sh]
        sc = 2.55 * k * (1 + 0.025 * u)
        pop = 1 + 0.06 * math.exp(-u * 9) * math.cos(u * 30) if sh == 'surprise' else 1.0
        rot = 0.0
        bob = 0.0
        if sh == 'think':
            rot = 3 * math.sin(u * 1.6)
        if sh == 'laugh':  # giggling: quick little shakes
            rot = 2.2 * math.sin(u * 2 * math.pi * 5.5) * (0.6 + 0.4 * math.sin(u * 3))
            bob = 4 * k * abs(math.sin(u * 2 * math.pi * 5.5))
        flapl = rig.flap(t, 0.45, 5)
        flapr = rig.flap(t, 0.45, 5, 0.3)
        if sh == 'surprise':   # ears flare out in surprise, then settle
            e = 12 * math.exp(-u * 4) * math.cos(u * 9)
            pose = {'earl': (e + flapl, 0, 0), 'earr': (-e - flapr, 0, 0), 'trunk': (3 * math.sin(u * 2.2), 0, 0)}
            bl = rig.blink_amount(t, [S_SURPRISE + 1.25])
        elif sh == 'think':    # slow ears, a blink, then they perk up at the idea
            perk = 9 * ease_out((u - 1.7) / 0.25) if u > 1.7 else 0.0
            pose = {'earl': (-flapl * 0.8 + perk, 0, 0), 'earr': (flapr * 0.8 - perk, 0, 0)}
            bl = rig.blink_amount(t, [S_THINK + 0.8])
        else:                  # laughing: trunk waves, ear flaps fast
            pose = {'trunk': (-7 * math.sin(u * 2 * math.pi * 2.2), 0, 0),
                    'earl': (12 * abs(math.sin(u * 2 * math.pi * 2.75)), 0, 0)}
            bl = 0.0
        put_pup(cv, name, pose, bl, W * 0.5, H + 8 * k - bob, sc * pop, rot, (0.5, 1.0))
        if sh == 'laugh':  # the culprits, marching across the top of his head
            top = sprite_top(name)
            im = SPR[name]
            hx0 = W * 0.5 - im.width * sc * pop / 2
            hy0 = H + 8 * k - bob - im.height * sc * pop
            for j in range(3):
                c = int((0.12 + 0.11 * j + 0.075 * u) * im.width)
                c0, c1 = max(c - 3, 0), min(c + 3, im.width - 1)
                ang = math.degrees(math.atan2((top[c1] - top[c0]) * sc, (c1 - c0) * sc))
                put(cv, 'ant_working', hx0 + c * sc * pop, hy0 + top[c] * sc * pop + 2 * k, 0.62 * k,
                    max(min(ang, 35), -35) + 5 * math.sin(u * 18 + j), (0.32, 0.95))
        return finish(cv)

    if sh == 'final':
        cv = G['final_plate'].copy().convert('RGBA')
        u = t - S_FINAL
        z = 1 + 0.07 * ease_io(u / 8.0)
        breathe = 1 + 0.008 * math.sin(u * 2 * math.pi * 0.45)
        sc = 1.62 * k * z
        # soft contact shadow
        sh_l = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        from PIL import ImageDraw
        dd = ImageDraw.Draw(sh_l)
        cxs, cys = W * 0.5, H * (0.965 + 0.0 * z)
        dd.ellipse([cxs - 190 * k * z, cys - 18 * k * z, cxs + 190 * k * z, cys + 18 * k * z],
                   fill=tuple(int(c * 255) for c in C['shadow']) + (90,))
        cv.alpha_composite(sh_l.filter(ImageFilter.GaussianBlur(8 * k)))
        pose = {'earl': (-rig.flap(u, 0.5, 6), 0, 0), 'earr': (rig.flap(u, 0.5, 6, 0.25), 0, 0),
                'trunk': (4 * math.sin(u * 1.7), 0, 0), 'head': (2 * math.sin(u * 0.9), 0, 0),
                'deerhead': (5 * math.sin(u * 1.3 + 1), 0, 0), 'tail': (15 * math.sin(u * 3.2), 0, 0)}
        bl = rig.blink_amount(t, [S_FINAL + 1.4, S_FINAL + 4.2, S_FINAL + 6.6])
        put_pup(cv, 'ele_front', pose, bl, W * 0.5, H * 0.975, sc, 0.0, (0.5, 0.985), 1.0, breathe)
        for j, (xf, ph) in enumerate([(0.24, 0.0), (0.76, 1.3), (0.84, 2.1)]):
            hop = abs(math.sin(u * 2 * math.pi * 1.1 + ph)) * 7 * k
            put(cv, 'ant_cheering', W * xf, H * 0.965 - hop, 0.95 * k * z, 5 * math.sin(u * 7 + ph))
        return finish(cv)

    cam = camera_full(t)
    cv = sample_world(cam, W, H).convert('RGBA')
    z = cam[2]

    def scr(u, v):
        return to_screen(cam, u, v, W, H)

    # ---- the elephant ---------------------------------------------------------
    if t < T_LIE:
        rot, sy = 0.0, 1.0
        x, phase, amt = (WALK2 if sh == 'wide2' else WALK1).at(t)
        pose, bob = rig.walk_pose(phase, amt, t=t)
        if sh == 'wide1' and t >= T_REAR:   # rears back and lifts a foot: about to stomp
            r = ease_out((t - T_REAR) / 0.4)
            a0, fx0, fy0 = pose['leg_nf']
            pose.update({'leg_nf': (0, lerp(fx0, 4, r), lerp(fy0, -11, r)), 'head': (-5 * r, 0, 0),
                         'trunk': (-10 * r, 0, 0), 'ear': (-8 * r, 0, 0)})
            rot = -3 * r
        if sh == 'wide2' and t > T_LIE - 0.35:   # squats down to lie across the water
            sy = 1 - 0.1 * ease_io((t - (T_LIE - 0.35)) / 0.35)
        bob *= POSE_SCALE * k
        bl = rig.blink_amount(t, [2.2, 4.4, S_WIDE2 + 0.1])
        X, Y = scr(x, GROUND_WALK)
        _shadow(cv, X, Y, 150 * k * z, 14 * k * z)
        put_pup(cv, 'ele_walk', pose, bl, X, Y + bob * z, POSE_SCALE * k * z, rot, (0.5, 0.97), 1 + (1 - sy) * 0.5, sy)
    else:
        u = t - T_LIE
        sq = 0.1 * math.exp(-u * 8) * math.cos(u * 26)
        lx, ly = LIE
        X, Y = scr(lx, ly)
        _shadow(cv, X, Y - 4 * k * z, 165 * k * z, 12 * k * z)
        put_pup(cv, 'ele_lie_m', lie_pose(t), rig.blink_amount(t, [16.6, 19.4, 25.6, 29.6]),
                X, Y, POSE_SCALE * k * z, 0.0, (0.5, 1.0), 1 - sq * 0.6, 1 + sq)
        draw_dust(cv, cam, lx, ly - 0.005, T_LIE, t, W, H)

    # ---- the deer ---------------------------------------------------------------
    if T_LIE <= t:
        u = t - T_LIE
        # leaps off his back to the far bank, then sits and cheers
        x0, y0 = LIE[0] - 0.05, LIE[1] - 0.24
        x1, y1 = 0.86, 0.80
        if u < 0.9:
            p = ease_io(u / 0.9)
            x = lerp(x0, x1, p)
            y = lerp(y0, y1, p) - 0.14 * math.sin(p * math.pi)
            X, Y = scr(x, y)
            put(cv, 'deer_running', X, Y, 1.25 * k * z, -8 + 16 * p)
        else:
            X, Y = scr(x1, y1)
            cheer = 0.0
            if S_WIDE3 + 1.0 < t < S_FLOWER:
                cheer = abs(math.sin((t - S_WIDE3) * 2 * math.pi * 1.4)) * 14 * k * z
            put(cv, 'deer_happy', X, Y - cheer, 1.25 * k * z, 0.0)

    # ---- the ants -----------------------------------------------------------------
    for i in range(ANT_N):
        p, ang, moving = ant_pos(i, t)
        X, Y = scr(p[0], p[1])
        wig = 3 * math.sin(t * 22 + i * 1.7) if moving else 1.5 * math.sin(t * 5 + i)
        bounce = abs(math.sin(t * 11 + i)) * 1.5 * k * z if moving else 0.0
        name = 'ant_working'
        if p[0] > BANK_R + 0.02 and not moving:
            name = 'ant_cheering'
        if sh == 'insert' and i == 0 and t > S_INSERT + 1.6:
            name = 'ant_happy'    # the front ant waves up at the big shadow
            wig = 8 * math.sin(t * 9)
        if sh == 'flower' and i < 3:
            continue
        put(cv, name, X, Y - bounce, ANT_SCALE * k * z, ang * 0.7 + wig, (0.32, 0.95))

    # the big shadow of a raised foot looming over the ants (insert)
    if sh == 'insert':
        u = t - S_INSERT
        grow = ease_out(min(u / 1.2, 1.0))
        X, Y = scr(0.472, 0.858)
        lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        from PIL import ImageDraw
        dd = ImageDraw.Draw(lay)
        r = (60 + 140 * grow) * k
        dd.ellipse([X - r, Y - r * 0.35, X + r, Y + r * 0.35], fill=tuple(int(c * 255) for c in C['shadow']) + (int(120 * grow),))
        cv.alpha_composite(lay.filter(ImageFilter.GaussianBlur(14 * k)))
        # re-draw the ants over the shadow
        for i in range(ANT_N):
            p, ang, moving = ant_pos(i, t)
            Xa, Ya = scr(p[0], p[1])
            name = 'ant_happy' if (i == 0 and u > 1.6) else 'ant_working'
            wig = 8 * math.sin(t * 9) if name == 'ant_happy' else 1.5 * math.sin(t * 5 + i)
            put(cv, name, Xa, Ya, ANT_SCALE * k * z, wig, (0.32, 0.95))

    # ---- the flower -------------------------------------------------------------------
    if sh == 'flower':
        u = t - S_FLOWER
        paw_b = lie_point(150, 127)
        paw_t = lie_point(145, 99)
        tip = lie_point(*trunk_tip(t))
        walk = ease_io(min(u / 2.6, 1.0))
        climb = ease_io((u - 2.6) / 0.7) if u > 2.6 else 0.0
        bx = lerp(0.76, paw_b[0] + 0.02, walk)
        by = lerp(ANT_LANE, paw_b[1], walk)
        bx, by = lerp(bx, paw_t[0] + 0.008, climb), lerp(by, paw_t[1], climb)
        for j in range(3):
            Xa, Ya = scr(bx - 0.012 + j * 0.011, by + 0.002 * (j % 2))
            hop = abs(math.sin(t * 11 + j)) * 1.5 * k * z if u < 3.3 else 0.0
            name = 'ant_working' if t < T_FLOWER_UP + 0.3 else 'ant_cheering'
            put(cv, name, Xa, Ya - hop, ANT_SCALE * k * z, 3 * math.sin(t * 20 + j), (0.32, 0.95))
        held = (bx, by - 0.035)
        up = ease_io((t - T_FLOWER_UP) / 0.5) if t > T_FLOWER_UP else 0.0
        fxw, fyw = lerp(held[0], tip[0], up), lerp(held[1], tip[1] + 0.012, up)
        Xf, Yf = scr(fxw, fyw)
        draw_flower(cv, Xf, Yf, 12 * k * z)
    return finish(cv)


_TOP = {}


def sprite_top(name):
    if name not in _TOP:
        a = np.asarray(SPR[name])[..., 3] > 128
        _TOP[name] = np.where(a.any(0), np.argmax(a, 0), a.shape[0]).astype(float)
    return _TOP[name]


def lie_point(px, py):
    """A pixel of the (mirrored) lying pose -> world fractions, at camera zoom 1."""
    W, H = G['W'], G['H']
    x0, y0, s = lie_rect(W, H)
    return (x0 + px * s) / W, (y0 + py * s) / H


LIE_TRUNK_PIVOT, LIE_TRUNK_TIP = (120, 72), (156, 76)


def trunk_lift(t):
    return -14 * ease_io((t - (T_FLOWER_UP - 0.7)) / 0.6) if t > T_FLOWER_UP - 0.7 else 0.0


def trunk_tip(t):
    """The lying pose's trunk tip after the rig lifts it (weight there is about 0.9)."""
    a = math.radians(trunk_lift(t) * 0.9)
    px, py = LIE_TRUNK_PIVOT
    dx, dy = LIE_TRUNK_TIP[0] - px, LIE_TRUNK_TIP[1] - py
    return px + math.cos(a) * dx - math.sin(a) * dy, py + math.sin(a) * dx + math.cos(a) * dy


def lie_pose(t):
    tickled = S_ZOOM + 1.0 < t < S_FLOWER and any(ant_on_back(i, t) for i in range(ANT_N))
    rate, amp = (2.0, 8.0) if tickled else (0.45, 5.0)
    pose = {'breath': (0, 0, -1.3 * math.sin(t * 2 * math.pi * 0.4)),
            'earl': (-rig.flap(t, rate, amp), 0, 0), 'earr': (rig.flap(t, rate, amp, 0.3), 0, 0),
            'tail': (10 * math.sin(t * 2.6), 0, 0), 'trunk': (trunk_lift(t) + 2 * math.sin(t * 1.3), 0, 0)}
    if tickled:   # giggling wriggle
        pose['head'] = (2.5 * math.sin(t * 2 * math.pi * 3.5), 0, 0)
    return pose


def ant_on_back(i, t):
    if t < ANT_T0 + i * ANT_GAP:
        return False
    p, _, moving = ant_pos(i, t)
    return moving and BANK_L < p[0] < BANK_R + 0.03 and p[1] < LIE[1] - 0.01


def _shadow(cv, X, Y, rx, ry):
    from PIL import ImageDraw
    W, H = cv.size
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(lay)
    dd.ellipse([X - rx, Y - ry, X + rx, Y + ry], fill=tuple(int(c * 255) for c in C['shadow']) + (80,))
    cv.alpha_composite(lay.filter(ImageFilter.GaussianBlur(max(ry * 0.6, 1))))


def finish(cv):
    a = np.asarray(cv.convert('RGB'), np.float32) / 255.0
    a = a * G['paper'] * G['vign']
    return (clamp(a) * 255 + 0.5).astype(np.uint8)


# --------------------------------------------------------------------------- #
# sound on the same clock
# --------------------------------------------------------------------------- #
def synth(out_wav, W, H):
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

    def thud(g=1.0, f0=75):
        t = tt_(0.2)
        f = f0 + 70 * np.exp(-t * 35)
        e = np.minimum(t / 0.002, 1) * np.exp(-t * 22)
        return g * (e * np.sin(2 * math.pi * np.cumsum(f) / SR) + 0.4 * lp(rng.normal(0, 1, len(t)), 700) * np.exp(-t * 45))

    def tick(f=5200):
        t = tt_(0.012)
        return np.sin(2 * math.pi * f * t) * np.exp(-t * 500)

    def wood(f=900):
        t = tt_(0.08)
        return np.sin(2 * math.pi * f * t) * np.exp(-t * 70) + 0.3 * np.sin(2 * math.pi * 2.3 * f * t) * np.exp(-t * 120)

    def hmm(f0, d):
        t = tt_(d)
        f = f0 * (1 + 0.06 * np.sin(2 * math.pi * 0.8 * t))
        ph = 2 * math.pi * np.cumsum(f) / SR
        e = np.minimum(t / 0.08, 1) * np.minimum((d - t) / 0.2, 1)
        return e * (np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph))

    def puff(d=0.5):
        t = tt_(d)
        return bp(rng.normal(0, 1, len(t)), 200, 1600) * np.exp(-t * 7) * np.minimum(t / 0.01, 1)

    # --- ambience: the stream, louder in the wide shots, birds now and then
    noise = rng.normal(0, 1, n)
    stream = bp(noise, 500, 3200) * (0.6 + 0.4 * np.abs(np.sin(np.arange(n) / SR * 2 * math.pi * 0.7)))
    lvl = np.ones(n) * 0.022
    for a, b, g in [(S_SURPRISE, S_WIDE2, 0.4), (S_LAUGH, S_WIDE3, 0.4), (S_FINAL, DUR, 0.35)]:
        lvl[int(a * SR):int(b * SR)] *= g
    stream = stream / np.abs(stream).max() * lvl
    L += stream * 0.9
    R_ += np.roll(stream, 2400)
    for tb in [1.2, 1.35, 12.2, 18.5, 18.62, 26.0, 35.5, 35.65]:
        t = tt_(0.1)
        f = 3400 + 900 * np.sin(2 * math.pi * 30 * t)
        add(tb, np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 25), rng.uniform(0.6, 0.9), 0.025)

    # --- score: a gentle pentatonic marimba, 100 bpm, quiet under everything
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

    phrase(0.0, S_INSERT - 0.3)
    phrase(S_WIDE2 + 0.6, S_LAUGH, 1.0, 0.09, 2)
    phrase(S_WIDE3, S_FLOWER, 1.125, 0.10)
    phrase(S_FINAL + 1.6, DUR - 2.5, 1.0, 0.09, 2)
    # walking: a soft footstep each time a foot touches down (from the same walk
    # paths the picture uses); near feet louder than far ones
    for path in (WALK1, WALK2):
        for tt, leg in path.steps():
            near = leg in ('leg_nb', 'leg_nf')
            add(tt, thud(1.0 if near else 0.7, 75 if near else 90), (0.40 if near else 0.22), 0.33)
    # rearing back to stomp: a rising whistle that stops dead when he sees them
    t = tt_(S_INSERT + 0.9 - T_REAR)
    f = 300 * (2.4 ** (t / t[-1]))
    add(T_REAR, np.sin(2 * math.pi * np.cumsum(f) / SR) * np.minimum(t / 0.05, 1), 0.45, 0.06)
    # the insert: tiny ant feet, a squeaky little wave
    for j in range(40):
        add(S_INSERT + j * 0.06 + rng.uniform(0, 0.03), tick(rng.uniform(4500, 6500)), rng.uniform(0.35, 0.6), 0.05)
    for j in range(3):
        add(S_INSERT + 1.7 + j * 0.13, mar(1568 + j * 200, 0.15, 25), 0.45, 0.07)
    # surprise "ooh" and thinking "hmm"
    add(S_SURPRISE + 0.02, bell(784), 0.5, 0.18)
    add(S_SURPRISE + 0.16, bell(1047), 0.5, 0.15)
    add(S_THINK + 0.2, hmm(196, 1.6), 0.5, 0.09)
    add(S_THINK + 0.6, mar(392, 1.0), 0.5, 0.08)
    add(S_THINK + 1.6, mar(523, 1.0), 0.5, 0.1)    # idea!
    add(S_THINK + 1.75, mar(659, 1.0), 0.5, 0.1)
    # lying down: a big soft flump with a puff of dust; the deer hops off
    add(T_LIE - 0.02, thud(1.0, 55), 0.55, 0.6)
    add(T_LIE, puff(0.6), 0.55, 0.12)
    add(T_LIE + 0.02, wood(1100), 0.55, 0.12)
    add(T_LIE + 0.9, wood(800), 0.8, 0.12)
    # ants marching across his back: a pitter of tiny feet
    for i in range(ANT_N):
        t0 = ANT_T0 + i * ANT_GAP
        t = t0
        while t < t0 + 6.5 and t < DUR:
            if not (S_LAUGH <= t < S_WIDE3) and not (S_FLOWER <= t):
                add(t, tick(rng.uniform(4800, 7000)), 0.4 + 0.25 * (t - t0) / 6.5, 0.022)
            t += 0.11 + rng.uniform(0, 0.04)
    # giggles while they tickle: quick wobbly trills
    for g0 in [S_LAUGH + 0.1, S_LAUGH + 0.85, S_LAUGH + 1.5]:
        for j in range(7):
            f = 880 * (1.12 ** (j % 3)) * (1 + 0.04 * rng.normal())
            add(g0 + j * 0.065, mar(f, 0.18, 18), 0.5, 0.09)
    # the deer cheers on the far bank
    for j in range(5):
        add(S_WIDE3 + 1.0 + j / 1.4 / 2 * 2, wood(950), 0.8, 0.07)
    # the flower: a little run up and a sparkle when it reaches his trunk
    for j, f in enumerate([523, 587, 659, 784]):
        add(T_FLOWER_UP - 1.2 + j * 0.25, mar(f, 0.6), 0.62, 0.08)
    for j, f in enumerate([1568, 2093, 2637]):
        add(T_FLOWER_UP + 0.15 + j * 0.07, bell(f, 1.2), 0.62, 0.07)
    # the final shot: a warm chord, then a last bright note
    for f in [261.6, 329.6, 392.0, 523.3]:
        add(S_FINAL + 0.05, bell(f, 3.0), 0.5, 0.07)
    add(DUR - 2.4, bell(784, 2.2), 0.5, 0.07)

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
    wav = os.path.join(OUTDIR, f'ant-bridge-{W}x{H}.wav')
    mp4 = os.path.join(OUTDIR, f'ant-bridge-{W}x{H}.mp4')
    synth(wav, W, H)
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
