#!/usr/bin/env python3
"""Cut the puppets out of the canonical character sheet.

The characters are the owner's approved drawings, used as they are: they are
cropped and masked here, never redrawn. Each box below is in sheet pixels
(1320x880 sheet). The background is flood-filled from the crop border through
pixels close to the panel colour; the brown ink outlines stop the fill, so
anything enclosed (white belly, cream foot pads) stays part of the character.

  python3 cutouts.py        -> assets/cut/*.png and out/ant-bridge/cutouts-check.png
"""
import os

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET = os.path.join(HERE, 'assets', 'character-sheet-canonical.jpg')
OUT = os.path.join(HERE, 'assets', 'cut')

# name: (x0, y0, x1, y1, threshold, keep) ; keep = 'largest' or 'all'
BOXES = {
    'ele_walk':      (322, 660, 545, 845, 120, 'ink'),
    'ele_lie':       (580, 696, 756, 826, 120, 'ink'),
    'ele_front':     (22, 108, 266, 396, 120, 'ink'),
    'ele_sit34':     (258, 110, 532, 390, 120, 'ink'),
    'head_curious':   (166, 466, 318, 608, 26, 'largest'),
    'head_surprised': (318, 466, 466, 608, 26, 'largest'),
    'head_thoughtful': (466, 466, 616, 608, 26, 'largest'),
    'head_laughing':  (614, 456, 772, 608, 26, 'largest'),
    'head_kind':      (770, 466, 922, 608, 26, 'largest'),
    'deer_happy':    (957, 461, 1040, 542, 26, 'largest'),
    'deer_running':  (1212, 455, 1294, 543, 26, 'largest'),
    'ant_working':   (1135, 565, 1230, 619, 26, 'all'),
    'ant_cheering':  (1238, 565, 1290, 617, 26, 'all'),
    'ant_happy':     (970, 565, 1020, 617, 26, 'all'),
}


GROW = {BOXES['ele_walk']: 3, BOXES['ele_lie']: 3, BOXES['ele_sit34']: 2}


def border_colour(a):
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return np.median(edge, axis=0)


def cut_ink(a, lum_max, grow=1):
    """For busy backgrounds: the character is whatever its dark ink outline encloses."""
    lum = a @ np.array([0.3, 0.59, 0.11], np.float32)
    ink = ndimage.binary_dilation(lum < lum_max, iterations=grow)
    lab, n = ndimage.label(~ink)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    fg = ~np.isin(lab, list(border))
    lab2, n2 = ndimage.label(fg)
    sizes = ndimage.sum(fg, lab2, range(1, n2 + 1))
    fg = lab2 == (1 + int(np.argmax(sizes)))
    fg = ndimage.binary_fill_holes(fg)
    return ndimage.binary_erosion(fg, iterations=grow)


def cut(img, box):
    x0, y0, x1, y1, thr, keep = box
    a = np.asarray(img.crop((x0, y0, x1, y1)).convert('RGB'), np.float32)
    if keep == 'ink':
        fg = cut_ink(a, thr, GROW.get(tuple(box), 1))
        alpha = np.clip(ndimage.gaussian_filter(fg.astype(np.float32), 0.6) * 1.2, 0, 1)
        return Image.fromarray(np.dstack([a, alpha * 255]).astype(np.uint8), 'RGBA')
    # the panel colour drifts across a crop, so compare to a heavily blurred
    # estimate of the background built from border-like pixels
    bg0 = border_colour(a)
    d0 = np.linalg.norm(a - bg0, axis=2)
    like = d0 < thr * 1.6
    est = np.stack([ndimage.gaussian_filter(np.where(like, a[..., c], bg0[c]), 12) for c in range(3)], -1)
    d = np.linalg.norm(a - est, axis=2)
    bgish = d < thr
    lab, n = ndimage.label(bgish)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    bg = np.isin(lab, list(border))
    fg = ~bg
    fg = ndimage.binary_opening(fg, iterations=1)
    lab2, n2 = ndimage.label(fg)
    if n2 == 0:
        raise SystemExit(f'nothing found in {box}')
    sizes = ndimage.sum(fg, lab2, range(1, n2 + 1))
    if keep == 'largest':
        fg = lab2 == (1 + int(np.argmax(sizes)))
    else:
        fg = np.isin(lab2, [i + 1 for i, s in enumerate(sizes) if s > 12])
    fg = ndimage.binary_fill_holes(fg)
    # soft edge: one pixel of feather, never a halo of panel colour
    alpha = ndimage.gaussian_filter(ndimage.binary_erosion(fg, iterations=1).astype(np.float32), 0.7)
    alpha = np.clip(alpha * 1.25, 0, 1)
    rgba = np.dstack([a, alpha * 255]).astype(np.uint8)
    return Image.fromarray(rgba, 'RGBA')


# patches of a crop to clear after cutting (crop pixel boxes): the sheet's own
# ants touching the lying pose's paw; this film's ants are separate puppets
ERASE = {'ele_lie': [(0, 108, 70, 130)]}
# leftover sheet background trapped inside a drawing (crop pixel boxes)
CREAM = {'ele_walk': [(80, 148, 106, 172), (12, 110, 28, 130)]}


def main():
    os.makedirs(OUT, exist_ok=True)
    sheet = Image.open(SHEET)
    tiles = []
    for name, box in BOXES.items():
        im = cut(sheet, box)
        for (ex0, ey0, ex1, ey1) in ERASE.get(name, []):
            a = np.asarray(im).copy()
            r, g, bb = (a[..., i].astype(int) for i in range(3))
            red = (r > 120) & (r - bb > 60) & (r - g > 45)
            box_m = np.zeros(red.shape, bool)
            box_m[ey0:ey1, ex0:ex1] = True
            kill = ndimage.binary_dilation(red & box_m, iterations=3) & box_m
            a[kill, 3] = 0
            keep = a[..., 3] > 20
            lab, n = ndimage.label(keep)
            sizes = ndimage.sum(keep, lab, range(1, n + 1))
            a[lab != 1 + int(np.argmax(sizes)), 3] = 0
            im = Image.fromarray(a, 'RGBA')
        for (ex0, ey0, ex1, ey1) in CREAM.get(name, []):
            a = np.asarray(im).copy()
            px = a[ey0:ey1, ex0:ex1].astype(int)
            lum = px[..., :3] @ np.array([0.3, 0.59, 0.11])
            cream = (lum > 195) & (px[..., 0] - px[..., 2] > 12)
            cream = ndimage.binary_dilation(cream, iterations=1)
            a[ey0:ey1, ex0:ex1, 3][cream] = 0
            im = Image.fromarray(a, 'RGBA')
        im.save(os.path.join(OUT, name + '.png'))
        tiles.append(im)
    # a check sheet on a dark ground so any leftover panel colour shows
    sc = 2
    W = 1600
    x = y = 10
    rowh = 0
    canvas = Image.new('RGB', (W, 1200), (40, 44, 52))
    for im in tiles:
        im2 = im.resize((im.width * sc, im.height * sc), Image.LANCZOS)
        if x + im2.width > W:
            x, y, rowh = 10, y + rowh + 10, 0
        canvas.paste(im2, (x, y), im2)
        x += im2.width + 10
        rowh = max(rowh, im2.height)
    canvas = canvas.crop((0, 0, W, y + rowh + 10))
    out = os.path.join(HERE, '..', '..', 'out', 'ant-bridge')
    os.makedirs(out, exist_ok=True)
    canvas.save(os.path.join(out, 'cutouts-check.png'))
    print('cut', len(tiles), 'puppets')


if __name__ == '__main__':
    main()
