"""Prepare the hover animation for the web app from the hand-drawn GIF.

Input : assets/arm/arm-motion-source.gif (drawn by Alaa Alsabei)
        assets/arm/arm-upright-closed.png (one of the still poses, sets the frame)
Output: webapp/img/arm-motion.webp (the same frames and timing, transparent)

The frames are only scaled and shifted so the base sits exactly where the stills' base
sits, so swapping still -> animation on hover does not jump. Nothing is redrawn.
Run from the project folder: python tools/make_motion.py
"""
import cv2
import numpy as np
from PIL import Image, ImageSequence

WIDTH = 480  # output width in pixels; the stage shows it at about 150 css px (3x for sharp screens)


def base_box(alpha):
    """Bounding box of the lowest fifth of the drawing: the base, which never moves."""
    ys, xs = np.nonzero(alpha > 8)
    top, bottom = ys.min(), ys.max()
    low = ys > bottom - (bottom - top) // 5
    return xs[low].min(), xs[low].max(), bottom


def main():
    gif = Image.open('assets/arm/arm-motion-source.gif')
    durations = [f.info.get('duration', 100) for f in ImageSequence.Iterator(gif)]
    frames = [np.array(f.convert('RGBA')) for f in ImageSequence.Iterator(Image.open('assets/arm/arm-motion-source.gif'))]
    poses = ['upright-closed', 'high-open', 'high-closed', 'forward-open', 'forward-closed']
    stills = [np.array(Image.open(f'assets/arm/arm-{p}.png').convert('RGBA')) for p in poses]
    sx0, sx1, sb = base_box(stills[0][..., 3])
    gx0, gx1, gb = base_box(frames[0][..., 3])
    s = (sx1 - sx0) / (gx1 - gx0)
    # Work on a padded canvas in still-pixel units, so GIF frames that reach past the stills' frame
    # (the gripper, top left) are kept; then crop everything to the union of all drawings.
    pad = 600
    h, w = stills[0].shape[:2]
    canvas = (w + 2 * pad, h + 2 * pad)
    m = np.float32([[s, 0, pad + sx0 - s * gx0], [0, s, pad + sb - s * gb]])
    moved = [cv2.warpAffine(f, m, canvas, flags=cv2.INTER_AREA, borderValue=(0, 0, 0, 0)) for f in frames]
    placed = [cv2.copyMakeBorder(st, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0)) for st in stills]
    alpha = np.max([im[..., 3] for im in moved + placed], axis=0)
    ys, xs = np.nonzero(alpha > 8)
    y0, y1, x0, x1 = ys.min() - 8, ys.max() + 9, xs.min() - 8, xs.max() + 9
    k = WIDTH / (x1 - x0)
    size = (WIDTH, round((y1 - y0) * k))
    fit = lambda im: Image.fromarray(cv2.resize(im[y0:y1, x0:x1], size, interpolation=cv2.INTER_AREA), 'RGBA')
    out = [fit(im) for im in moved]
    out[0].save('webapp/img/arm-motion.webp', save_all=True, append_images=out[1:],
                duration=durations, loop=0, quality=92)
    for p, im in zip(poses, placed):  # the stills share the frame, so nothing jumps on hover
        fit(im).save(f'webapp/img/arm-{p}.webp', quality=92)
    print(f'{len(out)} frames, {size[0]}x{size[1]} (aspect {size[0]} / {size[1]}), durations {set(durations)} ms')


if __name__ == '__main__':
    main()
