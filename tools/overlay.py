"""What tools/camera_preview.py draws over the camera picture. Saved changes show up live.

draw(image, hand, info): image is the mirrored BGR frame (drawn on in place).
hand is None, or {'points': 21 (x, y) pixels in MediaPipe's order, 'point': the palm centre the arm
follows, 'pinch': thumb-index ratio, 't': seconds}. info = {'fps': ..., 'camera': index}.
"""
import cv2

import settings
from following import pinch_to_gripper

# Brand colours in OpenCV's BGR order (docs/brand.md): blue = live, amber = safety only.
BLUE = (230, 143, 77)    # #4D8FE6, signal blue on dark
DEEP = (180, 82, 2)      # #0252B4
WHITE = (248, 248, 248)  # #F8F8F8
INK = (6, 3, 12)         # #0C0306
FONT = cv2.FONT_HERSHEY_DUPLEX

# MediaPipe hand: 0 wrist; thumb 1-4; index 5-8; middle 9-12; ring 13-16; little 17-20.
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]


def pt(p):
    return int(round(p[0])), int(round(p[1]))


def label(image, text, at, scale=0.7, color=WHITE):
    """Text on a dark plate, readable on any background."""
    (w, h), base = cv2.getTextSize(text, FONT, scale, 1)
    x, y = at
    cv2.rectangle(image, (x - 6, y - h - 8), (x + w + 6, y + base + 4), INK, -1)
    cv2.putText(image, text, (x, y), FONT, scale, color, 1, cv2.LINE_AA)


GRID_COLUMNS = 20  # squares across the picture, a guide for steady hand movement
GRID_ALPHA = 0.25  # how strongly the lines show (0 invisible, 1 solid white)


def grid(image):
    """Square cells: the window keeps the picture's shape, so equal steps in both directions look square."""
    h, w = image.shape[:2]
    step = w / GRID_COLUMNS
    lines = image.copy()
    for i in range(1, GRID_COLUMNS):
        cv2.line(lines, (round(i * step), 0), (round(i * step), h), WHITE, 1)
    for i in range(1, int(h / step) + 1):
        cv2.line(lines, (0, round(i * step)), (w, round(i * step)), WHITE, 1)
    cv2.addWeighted(lines, GRID_ALPHA, image, 1 - GRID_ALPHA, 0, dst=image)


def draw(image, hand, info):
    h, w = image.shape[:2]
    grid(image)  # first, so everything else is drawn on top of it
    label(image, f"camera {info['camera']}  {info['fps']:.0f} fps", (16, 34))
    if hand is None:
        label(image, 'no hand', (16, 70))
        return

    points = hand['points']
    for a, b in BONES:
        cv2.line(image, pt(points[a]), pt(points[b]), BLUE, 2, cv2.LINE_AA)
    for p in points:
        cv2.circle(image, pt(p), 4, WHITE, -1, cv2.LINE_AA)

    # The point the arm follows.
    cv2.circle(image, pt(hand['point']), 10, BLUE, -1, cv2.LINE_AA)
    cv2.circle(image, pt(hand['point']), 14, WHITE, 2, cv2.LINE_AA)

    # Thumb tip to index tip: the pinch.
    cv2.line(image, pt(points[4]), pt(points[8]), WHITE, 2, cv2.LINE_AA)
    text = f"pinch {hand['pinch']:.2f}"
    (tw, _), _ = cv2.getTextSize(text, FONT, 0.7, 1)
    label(image, text, (w - tw - 22, h - 34))  # fixed in the bottom-right corner

    # How open the gripper would be (measured hand range -> 0..100 %).
    if settings.PINCH_RANGE:
        percent = pinch_to_gripper(hand['pinch'], settings.PINCH_RANGE, (0.0, 100.0))
        x0, y0, bw, bh = 16, h - 60, 300, 22
        cv2.rectangle(image, (x0, y0), (x0 + bw, y0 + bh), INK, -1)
        cv2.rectangle(image, (x0, y0), (x0 + int(bw * percent / 100), y0 + bh), DEEP, -1)
        cv2.rectangle(image, (x0, y0), (x0 + bw, y0 + bh), WHITE, 1)
        label(image, f'gripper {percent:.0f} % open', (x0, y0 - 12))
