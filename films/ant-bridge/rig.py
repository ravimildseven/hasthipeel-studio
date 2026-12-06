"""
Deformation rig for the sheet's drawings: the approved art is bent, never redrawn.

Each drawing gets named parts (ear, head, trunk, legs, tail, ...): a soft weight
map and a pivot. Per frame each part gets a small rotation and offset; their
displacements are blended by weight into one smooth warp field and the drawing
is resampled through it (the idea behind puppet pins and Live2D). A blink fills
the eye from the drawing's own surrounding skin and draws a brown lid line.

Amplitudes stay small (a few degrees, a few sheet pixels): the warp is inverted
approximately and big moves would smear the watercolour.

Coordinates are sheet pixels of each cut-out, read off a grid overlay.
"""
import math

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

PAD = 18
INK = np.array([0.34, 0.21, 0.13], np.float32)


def _grid(h, w):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return xx, yy


def _shape(h, w, shape, feather):
    kind = shape[0]
    if kind == 'ellipse':
        _, cx, cy, rx, ry = shape
        xx, yy = _grid(h, w)
        m = ((((xx - cx - PAD) / rx) ** 2 + ((yy - cy - PAD) / ry) ** 2) <= 1).astype(np.float32)
    else:
        im = Image.new('L', (w * 2, h * 2), 0)
        ImageDraw.Draw(im).polygon([((x + PAD) * 2, (y + PAD) * 2) for x, y in shape[1]], fill=255)
        m = np.asarray(im.resize((w, h), Image.BOX), np.float32) / 255
    return ndimage.gaussian_filter(m, feather) if feather else m


def _ramp(h, w, px, py, length, power):
    xx, yy = _grid(h, w)
    d = np.sqrt((xx - px - PAD) ** 2 + (yy - py - PAD) ** 2)
    return np.clip(d / length, 0, 1) ** power


def _vramp(h, w, y0, y1):
    _, yy = _grid(h, w)
    t = np.clip((yy - y0 - PAD) / max(y1 - y0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


class Puppet:
    """spec = {'parts': {name: dict(shape=..., pivot=(x, y), feather=2, ramp=(len, pow),
                                    vramp=(y0, y1), add=[names], minus=[names])},
               'eyes': [(cx, cy, rx, ry)]}"""

    def __init__(self, img, spec):
        a = np.asarray(img, np.float32) / 255.0
        a = np.pad(a, ((PAD, PAD), (PAD, PAD), (0, 0)))
        self.h, self.w = h, w = a.shape[:2]
        self.alpha = a[..., 3]
        self.rgb = a[..., :3] * self.alpha[..., None]      # premultiplied
        self.xx, self.yy = _grid(h, w)
        raw = {}
        for name, p in spec.get('parts', {}).items():
            raw[name] = _shape(h, w, p['shape'], p.get('feather', 2.0))
        self.parts = {}
        self.layers = []
        for name, p in spec.get('parts', {}).items():
            m = raw[name].copy()
            for o in p.get('add', []):
                m = np.maximum(m, raw[o] * 0.95)
            for o in p.get('minus', []):
                m = m * (1 - raw[o])
            if 'ramp' in p:
                m = m * _ramp(h, w, p['pivot'][0], p['pivot'][1], *p['ramp'])
            if 'vramp' in p:
                m = m * _vramp(h, w, *p['vramp'])
            self.parts[name] = (m, (p['pivot'][0] + PAD, p['pivot'][1] + PAD))
            if p.get('layer'):
                hard = (_shape(h, w, p['shape'], 0) > 0.5).astype(np.float32)
                self.layers.append((p['layer'], name, hard, hard * (m >= 0.3)))
        self.eyes = []
        for cx, cy, rx, ry in spec.get('eyes', []):
            cx, cy = cx + PAD, cy + PAD
            eye = ((((self.xx - cx) / (rx * 1.45)) ** 2 + ((self.yy - cy) / (ry * 1.35)) ** 2) <= 1)
            # skin around the eye, without other dark ink (brows, outlines)
            lum = self.rgb @ np.array([0.3, 0.59, 0.11], np.float32)
            src = (~eye) & (self.alpha > 0.9) & (lum > 0.45 * self.alpha)
            num = np.stack([ndimage.gaussian_filter(self.rgb[..., c] * src, rx * 0.9) for c in range(3)], -1)
            den = ndimage.gaussian_filter(src.astype(np.float32), rx * 0.9)[..., None]
            fill = num / np.maximum(den, 1e-4)
            self.eyes.append((cx, cy, rx, ry, ndimage.gaussian_filter(eye.astype(np.float32), 0.7), fill))

    def _blink(self, rgb, amount):
        if amount <= 0.05 or not self.eyes:
            return rgb
        rgb = rgb.copy()
        for cx, cy, rx, ry, eye, fill in self.eyes:
            top = cy - ry * 1.35
            lid = top + min(amount, 1.0) * ry * 2.5
            cover = eye * np.clip((lid - self.yy) / 1.2 + 0.5, 0, 1)
            rgb = rgb * (1 - cover[..., None]) + fill * cover[..., None]
            if amount > 0.85:     # closed: a soft downward arc, like the sheet's own lid lines
                yline = cy + 0.25 * ry + 0.35 * ry * (1 - ((self.xx - cx) / (rx * 1.15)) ** 2)
                band = (np.abs(self.yy - yline) < 0.75) & (np.abs(self.xx - cx) < rx * 1.1)
            else:
                band = (np.abs(self.yy - lid) < 0.75) & (eye > 0.5)
            lm = ndimage.gaussian_filter(band.astype(np.float32), 0.45)[..., None] * 0.95
            rgb = rgb * (1 - lm) + INK * lm * self.alpha[..., None]
        return rgb

    def _field(self, pose, only=None):
        dx = np.zeros((self.h, self.w), np.float32)
        dy = np.zeros((self.h, self.w), np.float32)
        for name, (ang, tx, ty) in pose.items():
            if name not in self.parts or (ang == 0 and tx == 0 and ty == 0):
                continue
            if only is not None and name != only:
                continue
            wgt, (px, py) = self.parts[name]
            c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            rx, ry = self.xx - px, self.yy - py
            dx += wgt * (c * rx - s * ry + px + tx - self.xx)
            dy += wgt * (s * rx + c * ry + py + ty - self.yy)
        return dx, dy

    def _warp(self, rgb, alpha, dx, dy):
        """premultiplied rgb, alpha -> warped (rgb, alpha), still premultiplied"""
        sx, sy = self.xx, self.yy
        for _ in range(3):   # invert the forward field: src = out - D(src)
            ddx = ndimage.map_coordinates(dx, [sy, sx], order=1, mode='nearest')
            ddy = ndimage.map_coordinates(dy, [sy, sx], order=1, mode='nearest')
            sx, sy = self.xx - ddx, self.yy - ddy
        o = np.empty((self.h, self.w, 4), np.float32)
        for c in range(3):
            o[..., c] = ndimage.map_coordinates(rgb[..., c], [sy, sx], order=1, mode='constant')
        o[..., 3] = ndimage.map_coordinates(alpha, [sy, sx], order=1, mode='constant')
        return o

    def render(self, pose, blink=0.0):
        """pose: {part: (angle_deg, dx, dy)} -> RGBA PIL image, padded by PAD on every side."""
        rgb = self._blink(self.rgb, blink)
        if not self.layers:
            out = self._warp(rgb, self.alpha, *self._field(pose))
        else:
            # the body keeps the top of every leg (where it barely moves) so no seam
            # opens; the moving lower legs come only from their own layers
            keep = np.ones((self.h, self.w), np.float32)
            for _, _, _, low in self.layers:
                keep = keep * (1 - low)
            out = self._warp(rgb * keep[..., None], self.alpha * keep, *self._field(pose))
            for depth in ('back', 'front'):
                for kind, name, hard, _ in self.layers:
                    if kind != depth:
                        continue
                    lay = self._warp(rgb * hard[..., None], self.alpha * hard, *self._field(pose, only=name))
                    if depth == 'back':      # behind everything drawn so far
                        out = out + lay * (1 - out[..., 3:4])
                    else:                    # in front
                        out = lay + out * (1 - lay[..., 3:4])
        a = np.clip(out[..., 3:4], 1e-4, 1)
        out[..., :3] = np.clip(out[..., :3] / a, 0, 1)
        return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGBA')


def E(cx, cy, rx, ry):
    return ('ellipse', cx, cy, rx, ry)


def Pg(*pts):
    return ('poly', list(pts))


# --------------------------------------------------------------------------- #
# rig specs, one per drawing
# --------------------------------------------------------------------------- #
SPECS = {
    'ele_walk': dict(
        parts={
            'ear_s': dict(shape=Pg((114, 74), (84, 76), (70, 96), (74, 116), (100, 126), (120, 118), (124, 90)), pivot=(116, 78)),
            'trunk_s': dict(shape=Pg((160, 92), (196, 74), (216, 46), (222, 70), (206, 96), (178, 116), (160, 112)), pivot=(168, 100)),
            'deer': dict(shape=Pg((60, 72), (62, 40), (78, 6), (124, 2), (126, 50), (110, 78)), pivot=(92, 72)),
            'head': dict(shape=E(150, 86, 54, 46), pivot=(120, 112), feather=4, add=['ear_s', 'trunk_s'], minus=['deer']),
            'ear': dict(shape=Pg((114, 74), (84, 76), (70, 96), (74, 116), (100, 126), (120, 118), (124, 90)), pivot=(116, 78), ramp=(40, 0.8), feather=2.5),
            'trunk': dict(shape=Pg((160, 92), (196, 74), (216, 46), (222, 70), (206, 96), (178, 116), (160, 112)), pivot=(168, 100), ramp=(45, 1.3)),
            'tail': dict(shape=Pg((30, 106), (0, 128), (4, 150), (22, 140), (34, 118)), pivot=(30, 110), ramp=(34, 1.0)),
            # legs bend from the hip/shoulder down (vramp). Each leg is also its own
            # layer, drawn in depth order (far legs, body, near legs), so legs that
            # cross hide each other properly instead of tearing
            'leg_nb': dict(shape=Pg((8, 132), (46, 132), (46, 184), (8, 184)), pivot=(27, 134), vramp=(140, 172), feather=1.5, layer='front'),
            'leg_fb': dict(shape=Pg((55, 145), (90, 145), (90, 182), (55, 182)), pivot=(73, 147), vramp=(150, 172), feather=1.5, layer='back'),
            'leg_ff': dict(shape=Pg((90, 150), (108, 150), (108, 182), (90, 182)), pivot=(99, 150), vramp=(152, 172), feather=1.5, layer='back'),
            'leg_nf': dict(shape=Pg((108, 122), (147, 122), (147, 188), (108, 188)), pivot=(126, 124), vramp=(136, 176), feather=1.5, layer='front'),
        },
        eyes=[(137, 86, 5.0, 6.0), (165, 76, 3.6, 5.0)]),
    'ele_lie_m': dict(
        parts={
            'earl_s': dict(shape=Pg((76, 38), (40, 34), (30, 60), (36, 92), (62, 100), (80, 80)), pivot=(75, 42)),
            'earr_s': dict(shape=Pg((148, 34), (166, 30), (176, 60), (172, 92), (152, 90)), pivot=(150, 42)),
            'trunk_s': dict(shape=Pg((116, 62), (140, 64), (162, 68), (164, 84), (140, 84), (116, 82)), pivot=(120, 72)),
            'head': dict(shape=E(112, 60, 56, 54), pivot=(108, 112), feather=4, add=['earl_s', 'earr_s', 'trunk_s']),
            'earl': dict(shape=Pg((76, 38), (40, 34), (30, 60), (36, 92), (62, 100), (80, 80)), pivot=(75, 42), ramp=(40, 0.8), feather=2.5),
            'earr': dict(shape=Pg((148, 34), (166, 30), (176, 60), (172, 92), (152, 90)), pivot=(150, 42), ramp=(35, 0.8), feather=2.5),
            'trunk': dict(shape=Pg((116, 62), (140, 64), (162, 68), (164, 84), (140, 84), (116, 82)), pivot=(120, 72), ramp=(40, 1.2)),
            'tail': dict(shape=Pg((4, 92), (30, 94), (32, 118), (4, 120)), pivot=(30, 100), ramp=(26, 1.0)),
            'breath': dict(shape=Pg((0, 0), (176, 0), (176, 130), (0, 130)), pivot=(88, 130), vramp=(125, 20), feather=0),
        },
        eyes=[(100, 60, 5.0, 6.0), (137, 62, 4.0, 5.5)]),
    'ele_front': dict(
        parts={
            'earl_s': dict(shape=Pg((74, 124), (40, 118), (12, 150), (18, 190), (56, 200), (78, 170)), pivot=(72, 130)),
            'earr_s': dict(shape=Pg((182, 100), (220, 92), (242, 130), (236, 180), (200, 188), (184, 150)), pivot=(185, 110)),
            'trunk_s': dict(shape=Pg((136, 150), (166, 150), (178, 180), (198, 194), (194, 218), (160, 214), (140, 182)), pivot=(150, 160)),
            'deer': dict(shape=Pg((26, 110), (30, 80), (60, 40), (96, 8), (132, 30), (132, 70), (110, 104)), pivot=(90, 100)),
            'deerhead': dict(shape=Pg((58, 42), (96, 6), (132, 28), (130, 66), (96, 72), (66, 62)), pivot=(98, 70), feather=2),
            'head': dict(shape=E(126, 142, 78, 64), pivot=(126, 214), feather=4, add=['earl_s', 'earr_s', 'trunk_s', 'deer']),
            'earl': dict(shape=Pg((74, 124), (40, 118), (12, 150), (18, 190), (56, 200), (78, 170)), pivot=(72, 130), ramp=(50, 0.8), feather=2.5),
            'earr': dict(shape=Pg((182, 100), (220, 92), (242, 130), (236, 180), (200, 188), (184, 150)), pivot=(185, 110), ramp=(50, 0.8), feather=2.5),
            'trunk': dict(shape=Pg((136, 150), (166, 150), (178, 180), (198, 194), (194, 218), (160, 214), (140, 182)), pivot=(150, 160), ramp=(55, 1.2)),
            'tail': dict(shape=Pg((34, 236), (6, 240), (4, 270), (30, 264)), pivot=(34, 244), ramp=(30, 1.0)),
        },
        eyes=[(102, 143, 8.5, 10.0), (163, 135, 8.0, 10.0)]),
    'ele_sit34': dict(
        parts={
            'earl_s': dict(shape=Pg((100, 100), (60, 108), (38, 150), (45, 182), (80, 188), (102, 176)), pivot=(97, 110)),
            'earr_s': dict(shape=Pg((185, 78), (200, 78), (213, 100), (209, 134), (198, 138), (190, 110)), pivot=(188, 85)),
            'trunk_s': dict(shape=Pg((196, 124), (222, 118), (222, 82), (272, 82), (274, 134), (250, 144), (215, 157), (186, 161)), pivot=(188, 142)),
            'deer': dict(shape=Pg((18, 8), (100, 8), (100, 66), (88, 82), (62, 126), (18, 126)), pivot=(55, 116)),
            'deerhead': dict(shape=Pg((34, 8), (100, 8), (100, 64), (56, 72), (34, 50)), pivot=(70, 64), feather=2),
            'head': dict(shape=E(150, 118, 72, 60), pivot=(140, 186), feather=4, add=['earl_s', 'earr_s', 'trunk_s', 'deer']),
            'earl': dict(shape=Pg((100, 100), (60, 108), (38, 150), (45, 182), (80, 188), (102, 176)), pivot=(97, 110), ramp=(45, 0.8), feather=2.5, minus=['deer']),
            'earr': dict(shape=Pg((185, 78), (200, 78), (213, 100), (209, 134), (198, 138), (190, 110)), pivot=(188, 85), ramp=(35, 0.8), feather=2.5),
            'trunk': dict(shape=Pg((196, 124), (222, 118), (222, 82), (272, 82), (274, 134), (250, 144), (215, 157), (186, 161)), pivot=(188, 142), ramp=(50, 1.2)),
            'breath': dict(shape=Pg((0, 0), (274, 0), (274, 280), (0, 280)), pivot=(137, 280), vramp=(272, 60), feather=0),
        },
        eyes=[(140, 127, 6.0, 7.5), (187, 115, 4.5, 7.0)]),
    'head_surprised': dict(
        parts={
            'earl': dict(shape=Pg((46, 50), (16, 46), (0, 80), (8, 110), (40, 112)), pivot=(45, 55), ramp=(40, 0.8), feather=2.5),
            'earr': dict(shape=Pg((114, 30), (132, 22), (148, 50), (146, 92), (122, 84)), pivot=(115, 35), ramp=(40, 0.8), feather=2.5),
            'trunk': dict(shape=Pg((92, 66), (118, 74), (138, 84), (136, 98), (112, 98), (92, 90)), pivot=(95, 72), ramp=(40, 1.2)),
        },
        eyes=[(68, 64, 7.0, 8.0), (110, 55, 6.0, 8.0)]),
    'head_thoughtful': dict(
        parts={
            'earl': dict(shape=Pg((46, 50), (16, 48), (2, 80), (10, 112), (42, 112)), pivot=(45, 55), ramp=(40, 0.8), feather=2.5),
            'earr': dict(shape=Pg((114, 28), (132, 22), (150, 50), (148, 96), (122, 88)), pivot=(115, 32), ramp=(40, 0.8), feather=2.5),
        },
        eyes=[(69, 65, 7.0, 8.0), (109, 58, 6.0, 8.0)]),
    'head_curious': dict(
        parts={
            'earl': dict(shape=Pg((48, 55), (18, 50), (0, 82), (6, 116), (46, 116)), pivot=(47, 60), ramp=(40, 0.8), feather=2.5),
            'earr': dict(shape=Pg((112, 24), (128, 18), (152, 46), (150, 92), (124, 86)), pivot=(113, 30), ramp=(40, 0.8), feather=2.5),
        },
        eyes=[(72, 69, 7.0, 8.0), (110, 56, 6.0, 8.0)]),
    'head_kind': dict(
        parts={
            'earl': dict(shape=Pg((46, 45), (18, 42), (0, 75), (4, 104), (44, 112)), pivot=(45, 52), ramp=(40, 0.8), feather=2.5),
            'earr': dict(shape=Pg((118, 30), (134, 26), (152, 55), (150, 95), (126, 90)), pivot=(120, 36), ramp=(40, 0.8), feather=2.5),
        },
        eyes=[(75, 66, 6.0, 6.5), (116, 60, 5.0, 6.5)]),
    'head_laughing': dict(
        parts={
            'earl': dict(shape=Pg((56, 60), (22, 60), (4, 92), (12, 126), (50, 126)), pivot=(55, 65), ramp=(45, 0.8), feather=2.5),
            'trunk': dict(shape=Pg((112, 70), (126, 0), (164, 0), (162, 40), (138, 86), (118, 92)), pivot=(120, 82), ramp=(60, 1.2)),
        },
        eyes=[]),
}


# --------------------------------------------------------------------------- #
# motion helpers
# --------------------------------------------------------------------------- #
# footfall order: near hind, far fore, near fore, far hind, evenly spaced, so
# the near legs alternate on the half beat (a "diagonal couplets" walk)
GAIT = (('leg_nb', 0.00, 1.0), ('leg_ff', 0.25, 0.75), ('leg_nf', 0.50, 1.0), ('leg_fb', 0.75, 0.75))
CYCLE = 30.0      # sheet pixels the body travels per full cycle
DUTY = 0.65       # fraction of the cycle each foot is on the ground


def leg_phase(phase, footfall):
    """0 at the moment this foot touches down."""
    return (phase - footfall) % 1.0


def walk_pose(phase, amt=1.0, t=0.0):
    """Return (pose, bob). Every planted foot slides back exactly as far as the
    body travels (phase must advance by distance / CYCLE), so feet never skid.
    amt (0..1) fades the lift and the secondary motion as he slows down.
    bob is the body's dip in sheet pixels (positive = lower)."""
    pose = {}
    reach = CYCLE * DUTY / 2           # foot travel either side of where it was drawn
    for name, ff, lift_k in GAIT:
        p = leg_phase(phase, ff)
        if p < DUTY:                   # planted: front of the stride -> back
            fx, lift = reach * (1 - 2 * p / DUTY), 0.0
        else:                          # swinging forward, lifted
            u = (p - DUTY) / (1 - DUTY)
            fx = reach * (-1 + 2 * (u * u * (3 - 2 * u)))
            lift = 6.0 * lift_k * math.sin(u * math.pi) ** 1.5
        pose[name] = (0.0, fx, -lift * amt)
    # the body settles a little onto each foot as it lands (4 even dips), a bit
    # more on the near feet (2 even dips): symmetric, so no limp
    b4 = 0.5 - 0.5 * math.cos(2 * math.pi * 4 * (phase - 0.06))
    b2 = 0.5 - 0.5 * math.cos(2 * math.pi * 2 * (phase - 0.08))
    bob = (0.6 * b4 + 1.2 * b2) * amt
    c2 = 2 * math.pi * 2 * phase
    pose['head'] = (1.6 * math.sin(c2 - 1.9) * amt, 0.0, 0.8 * math.cos(c2 - 0.5) * amt)
    pose['ear'] = (6 * math.sin(c2 - 2.6) * amt + 2 * math.sin(t * 1.3), 0.0, 0.0)
    pose['trunk'] = (4 * math.sin(2 * math.pi * phase - 1.0) * amt + 2 * math.sin(t * 1.1), 0.0, 0.0)
    pose['tail'] = (12 * math.sin(2 * math.pi * phase + 0.5) * amt + 4 * math.sin(t * 2.3), 0.0, 0.0)
    pose['deer'] = (2.0 * math.sin(c2 - 2.2) * amt, 0.0, 1.2 * math.cos(c2 - 0.9) * amt)
    return pose, bob


def footfalls(phase0, phase1):
    """[(phase, leg_name)] for every touch-down between two phases."""
    out = []
    for name, ff, _ in GAIT:
        n = math.ceil(phase0 - ff)
        while n + ff < phase1:
            if n + ff >= phase0:
                out.append((n + ff, name))
            n += 1
    return sorted(out)


def flap(t, rate=0.55, amp=5.0, ph=0.0):
    """Lazy ear flap with a quick out-stroke and slow return."""
    x = (t * rate + ph) % 1.0
    return amp * (math.sin(x * math.pi) ** 2 if x < 0.5 else math.sin(x * math.pi) ** 6)


def blink_amount(t, times, close=0.07, hold=0.05, open_=0.1):
    for b in times:
        u = t - b
        if 0 <= u < close:
            return u / close
        if close <= u < close + hold:
            return 1.0
        if close + hold <= u < close + hold + open_:
            return 1 - (u - close - hold) / open_
    return 0.0
