# Make the landing page's moving arm: Asset 195 (gripper closed) and Asset 198 (open) from the Arm Components
# illustration differ only in the gripper's parts, so each of those parts is animated between its two positions.
# Usage: python tools/animate_gripper.py assets/arm/watson-closed.svg assets/arm/watson-open.svg webapp/ui/src/assets/
import math
import re
import sys
from pathlib import Path

SHAPE = re.compile(r'<(?:path|polygon|rect|circle)\b[^>]*/?>')
DUR, KEY_TIMES = '3.2s', '0;0.35;0.5;0.85;1'  # open, hold, close, hold
SPLINES = ';'.join(['.45 0 .55 1'] * 4)


def attr(el, name):
    m = re.search(rf'\s{name}="([^"]*)"', el)
    return m.group(1) if m else None


def corners(el):
    """A polygon's or rect's corners in drawing coordinates."""
    if el.startswith('<polygon'):
        v = [float(n) for n in attr(el, 'points').split()]
        return list(zip(v[::2], v[1::2]))
    x, y, w, h = (float(attr(el, k) or 0) for k in ('x', 'y', 'width', 'height'))
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    t = attr(el, 'transform')
    if t:
        tx, ty, a = (float(n) for n in re.findall(r'-?[\d.]+', t))
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        pts = [(tx + c * px - s * py, ty + s * px + c * py) for px, py in pts]
    return pts


def matched(a, b):
    """b's corners re-ordered to line up with a's (a rect may swap width and height between the drawings)."""
    if len(a) != 4:
        return b
    return min((b[i:] + b[:i] for i in range(4)), key=lambda s: sum(math.dist(p, q) for p, q in zip(a, s)))


# The pose shown on the page (degrees, clockwise): the whole arm leans back about the shoulder, the forearm rises
# about the elbow. The pivots are points of the drawing: the elbow pin's centre, and the shoulder axis inside the housing.
SHOULDER, SHOULDER_TURN = (407.0, 1250.0), -52
ELBOW, ELBOW_TURN = (992.5, 143.0), 35
BOTTOM = 1700  # the frame's bottom edge, through the shoulder housing; it sits under the page's footer
ARGS = dict(M=2, L=2, H=1, V=1, C=6, S=4, Q=4, T=2, A=7, Z=0)


def path_points(d):
    """End points of a path's segments (control points ignored): enough for its size."""
    tokens = re.findall(r'[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?', d)
    x = y = sx = sy = 0.0
    pts, cmd, i = [], 'M', 0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in 'Zz':
                x, y = sx, sy
                continue
        n = ARGS[cmd.upper()]
        v = [float(t) for t in tokens[i:i + n]]
        i += n
        rel = cmd.islower()
        if cmd.upper() == 'H':
            x = x + v[0] if rel else v[0]
        elif cmd.upper() == 'V':
            y = y + v[0] if rel else v[0]
        else:
            x, y = (x + v[-2], y + v[-1]) if rel else (v[-2], v[-1])
        if cmd.upper() == 'M':
            sx, sy = x, y
            cmd = 'l' if rel else 'L'  # further pairs after M are line-tos
        pts.append((x, y))
    return pts


def points(el):
    if el.startswith('<path'):
        return path_points(attr(el, 'd'))
    if el.startswith('<circle'):
        cx, cy, r = (float(attr(el, k)) for k in ('cx', 'cy', 'r'))
        return [(cx - r, cy - r), (cx + r, cy + r)]
    return corners(el)


def parts(shapes):
    """Indexes of the forearm's shapes (gripper included) and of the upper arm's, by the drawing's stacking order:
    the forearm is drawn first, then the upper arm (the first tall shape), then the shoulder housing (a wide path)."""
    def box(el):
        pts = points(el)
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    upper = next(i for i, el in enumerate(shapes) if box(el)[3] - box(el)[1] > 1000)
    housing = next(i for i in range(upper + 1, len(shapes)) if shapes[i].startswith('<path') and box(shapes[i])[2] - box(shapes[i])[0] > 500)
    fore = {i for i in range(upper) if box(shapes[i])[3] < 450}
    return fore, set(range(upper, housing))


TURN_UPPER = f'rotate({SHOULDER_TURN} {SHOULDER[0]} {SHOULDER[1]})'
TURN_FORE = f'{TURN_UPPER} rotate({ELBOW_TURN} {ELBOW[0]} {ELBOW[1]})'


def turned(pt, fore):
    """Where a point of the drawing ends up in the pose."""
    def rot(p, c, deg):
        a = math.radians(deg)
        x, y = p[0] - c[0], p[1] - c[1]
        return c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a)
    if fore:
        pt = rot(pt, ELBOW, ELBOW_TURN)
    return rot(pt, SHOULDER, SHOULDER_TURN)


def viewbox(shapes):
    """The frame around the posed arm, cut at BOTTOM."""
    fore, upper = parts(shapes)
    pts = [turned(p, i in fore) if i in fore | upper else p for i, el in enumerate(shapes) for p in points(el)]
    x0, x1, y0 = min(p[0] for p in pts) - 30, max(p[0] for p in pts) + 30, min(p[1] for p in pts) - 30
    return f'{x0:.0f} {y0:.0f} {x1 - x0:.0f} {BOTTOM - y0:.0f}'


def pose(body):
    """Puts the arm in the page's pose by turning the upper arm and the forearm about their joints."""
    shapes = SHAPE.findall(body)
    fore, upper = parts(shapes)
    n = iter(range(len(shapes)))

    def one(m):
        el, i = m.group(0), next(n)
        turn = TURN_FORE if i in fore else TURN_UPPER if i in upper else None
        if not turn:
            return el
        t = attr(el, 'transform')
        if t:
            return el.replace(f'transform="{t}"', f'transform="{turn} {t}"')
        return re.sub(r'\s*(/?>)$', lambda e: f' transform="{turn}"{e.group(1)}', el)
    return SHAPE.sub(one, body)


def moving_pairs(a_els, b_els):
    """The gripper's parts that differ between the closed (a) and open (b) drawings, as (closed, open) element pairs."""
    assert len(a_els) == len(b_els), 'the two drawings must have the same parts'
    a_moved = [a for a in a_els if a not in set(b_els)]  # parts found unchanged (even if restacked) stay as drawn
    b_moved = [b for b in b_els if b not in set(a_els)]
    for a, b in zip(a_moved, b_moved):
        assert attr(a, 'class') == attr(b, 'class'), (a, b)
    return list(zip(a_moved, b_moved))


def animate(name, a, b):
    return (f'<animate attributeName="{name}" values="{a};{b};{b};{a};{a}" keyTimes="{KEY_TIMES}" calcMode="spline" '
            f'keySplines="{SPLINES}" dur="{DUR}" repeatCount="indefinite"/>')


def main(closed_path, open_path, out_dir):
    closed, opened = Path(closed_path).read_text(encoding='utf-8'), Path(open_path).read_text(encoding='utf-8')
    cut = closed.index('</defs>')
    a_els = SHAPE.findall(closed[cut:])
    b_els = SHAPE.findall(opened[opened.index('</defs>'):])
    body, moving = closed[cut:], 0
    fmt = lambda pts: ' '.join(f'{x:.2f} {y:.2f}' for x, y in pts)
    for a, b in moving_pairs(a_els, b_els):
        moving += 1
        cls = attr(a, 'class')
        if a.startswith('<circle'):
            new = (f'<circle class="{cls}" cx="{attr(a, "cx")}" cy="{attr(a, "cy")}" r="{attr(a, "r")}">'
                   + animate('cx', attr(a, 'cx'), attr(b, 'cx')) + animate('cy', attr(a, 'cy'), attr(b, 'cy')) + '</circle>')
        else:
            pa = corners(a)
            new = f'<polygon class="{cls}" points="{fmt(pa)}">' + animate('points', fmt(pa), fmt(matched(pa, corners(b)))) + '</polygon>'
        body = body.replace(a, new, 1)
    assert moving == 20, f'expected the 20 gripper parts to differ, found {moving}'
    box = viewbox(a_els)
    head = re.sub(r'viewBox="[^"]*"', f'viewBox="{box}"', closed[:cut])
    head = re.sub(r'<svg id="[^"]*" data-name="[^"]*"', '<svg', head)
    out = Path(out_dir)
    (out / 'watson-arm-moving.svg').write_text(head + pose(body), encoding='utf-8')
    (out / 'watson-arm-still.svg').write_text(head + pose(closed[cut:]), encoding='utf-8')  # shown when motion is reduced
    print(f'{moving} gripper parts animated; frame {box}')


if __name__ == '__main__':
    main(*sys.argv[1:4])
