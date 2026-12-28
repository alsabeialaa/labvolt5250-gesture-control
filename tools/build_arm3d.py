# Cut the Watson arm drawing (Asset 195, gripper closed; Asset 198, open) into the parts that move, for the
# 3D model in models/arm3d/. Each part keeps the drawing's own coordinates, styles and gradients, cropped to
# itself, plus its outline shapes (extruded into a solid in 3D). The gripper is written in several openings.
# Usage: python tools/build_arm3d.py assets/arm/watson-closed.svg assets/arm/watson-open.svg models/arm3d/arm-parts.js
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from animate_gripper import ARGS, SHAPE, attr, corners, matched, moving_pairs, points  # noqa: E402

# Shape indexes in the drawing (its stacking order), checked below so a changed drawing fails loudly.
PARTS = {
    'pedestal': [67, 68, 69, 70],      # fixed: the lower block with the CAUTION label
    'housing': list(range(114, 125)),  # turns with the waist
    'upper': list(range(71, 114)),     # upper arm: Lab-Volt logo, elbow pin, screws
    'forearm': [0] + list(range(40, 67)),
    'gripper': list(range(1, 40)),
}
# Joint centres in drawing units. Shoulder: on the upper arm's axis inside the housing; elbow: the elbow pin's
# centre; wrist: the centre of the dark collar where the gripper meets the forearm.
JOINTS = {'shoulder': (407.0, 1250.0), 'elbow': (992.5, 143.0), 'wrist': (1973.0, 218.0)}
UPPER_ARM_MM = 360.4  # shoulder to elbow, OSRI library (webapp/js/kinematics.js): sets the model's scale
# Thickness of each part across the arm, mm (as the classic page's 3D arm, webapp/js/views3d.js)
DEPTH_MM = {'pedestal': 210, 'housing': 250, 'upper': 120, 'forearm': 92, 'gripper': 46}
GRIPPER_STEPS = 9  # openings from closed to open
SOLID_SHARE = 0.02  # a shape this large a share of its part's box becomes a solid; smaller ones are only drawn


def box(els, pad=4.0):
    pts = [p for el in els for p in points(el)]
    x0, y0 = min(p[0] for p in pts) - pad, min(p[1] for p in pts) - pad
    return [x0, y0, max(p[0] for p in pts) + pad - x0, max(p[1] for p in pts) + pad - y0]


def styles(svg):
    """The drawing's CSS rules and gradient elements, for picking out what one part uses."""
    defs = svg[:svg.index('</defs>')]
    rules = re.findall(r'([^{}<>]+)\{([^}]*)\}', re.search(r'<style>(.*?)</style>', defs, re.S).group(1))
    grads = {m.group(2): m.group(0) for m in re.finditer(
        r'<(linearGradient|radialGradient)\b[^>]*\bid="([^"]+)"[^>]*?(?:/>|>.*?</\1>)', defs, re.S)}
    return rules, grads


def defs_for(els, rules, grads):
    used = {c for el in els for c in (attr(el, 'class') or '').split()}
    used |= set(re.findall(r'class="([^"]+)"', ''.join(els)))
    kept = [(sel, body) for sel, body in rules if {s.strip().lstrip('.') for s in sel.split(',')} & used]
    want, out = set(re.findall(r'url\(#([^)]+)\)', ''.join(b for _, b in kept))), []
    while want:  # follow xlink:href chains (gradients that borrow another's stops)
        gid = want.pop()
        if gid in grads and grads[gid] not in out:
            out.append(grads[gid])
            want |= set(re.findall(r'xlink:href="#([^"]+)"', grads[gid]))
    css = ''.join(f'{sel.strip()}{{{body.strip()}}}' for sel, body in kept)
    return f'<defs><style>{css}</style>{"".join(out)}</defs>'


def colour(el, rules, grads):
    """A flat colour for a shape's solid: its fill, or its gradient's first stop."""
    cls = attr(el, 'class')
    body = next((b for sel, b in rules if cls in {s.strip().lstrip('.') for s in sel.split(',')}), '')
    m = re.search(r'fill:\s*(#[0-9a-fA-F]{3,6})', body)
    if m:
        return m.group(1)
    gid = re.search(r'url\(#([^)]+)\)', body)
    while gid and gid.group(1) in grads:
        g = grads[gid.group(1)]
        stop = re.search(r'stop-color="(#[0-9a-fA-F]{3,6})"', g)
        if stop:
            return stop.group(1)
        gid = re.search(r'xlink:href="#([^"]+)"', g)
    return '#d9d9d9'


def outline(d, step=6.0):
    """A path's outline as polygons (one per subpath), curves sampled about every `step` drawing units."""
    tokens = re.findall(r'[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?', d)
    polys, poly, x, y, sx, sy, cmd, i, last_ctrl = [], [], 0.0, 0.0, 0.0, 0.0, 'M', 0, None

    def curve(pts):  # Bezier through control points pts (start included), sampled
        n = max(2, int(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) / step))
        for k in range(1, n + 1):
            t, q = k / n, list(pts)
            while len(q) > 1:
                q = [(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])) for a, b in zip(q, q[1:])]
            poly.append(q[0])
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in 'Zz':
                if poly:
                    polys.append(poly)
                poly, x, y, last_ctrl = [], sx, sy, None
                continue
        up, n = cmd.upper(), ARGS[cmd.upper()]
        v = [float(t) for t in tokens[i:i + n]]
        i += n
        ox, oy = (x, y) if cmd.islower() else (0.0, 0.0)
        if up == 'M':
            if poly:
                polys.append(poly)
            x, y = ox + v[0], oy + v[1]
            sx, sy, poly, last_ctrl = x, y, [(x, y)], None
            cmd = 'l' if cmd.islower() else 'L'
            continue
        if up in 'LT':
            nx, ny = ox + v[0], oy + v[1]
            if up == 'T' and last_ctrl:
                c = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1])
                curve([(x, y), c, (nx, ny)])
                last_ctrl = c
            else:
                poly.append((nx, ny))
                last_ctrl = None
        elif up in 'HV':
            nx, ny = (ox + v[0], y) if up == 'H' else (x, oy + v[0])
            poly.append((nx, ny))
            last_ctrl = None
        elif up == 'C':
            c1, c2, (nx, ny) = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3]), (ox + v[4], oy + v[5])
            curve([(x, y), c1, c2, (nx, ny)])
            last_ctrl = c2
        elif up == 'S':
            c1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_ctrl else (x, y)
            c2, (nx, ny) = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3])
            curve([(x, y), c1, c2, (nx, ny)])
            last_ctrl = c2
        elif up == 'Q':
            c, (nx, ny) = (ox + v[0], oy + v[1]), (ox + v[2], oy + v[3])
            curve([(x, y), c, (nx, ny)])
            last_ctrl = c
        else:  # A: drawn straight (the drawing's paths have no arcs; circles are handled apart)
            nx, ny = ox + v[5], oy + v[6]
            poly.append((nx, ny))
            last_ctrl = None
        x, y = nx, ny
    if poly:
        polys.append(poly)
    return [[(round(a, 2), round(b, 2)) for a, b in p] for p in polys if len(p) >= 3]


def polygons(el):
    if el.startswith('<circle'):
        cx, cy, r = (float(attr(el, k)) for k in ('cx', 'cy', 'r'))
        n = max(16, int(2 * math.pi * r / 6))
        return [[(round(cx + r * math.cos(2 * math.pi * k / n), 2), round(cy + r * math.sin(2 * math.pi * k / n), 2)) for k in range(n)]]
    if el.startswith('<path'):
        return outline(attr(el, 'd'))
    return [[(round(a, 2), round(b, 2)) for a, b in corners(el)]]


def solids(els, rules, grads):
    x, y, w, h = box(els)
    out = []
    for el in els:
        pts = points(el)
        share = (max(p[0] for p in pts) - min(p[0] for p in pts)) * (max(p[1] for p in pts) - min(p[1] for p in pts)) / (w * h)
        if share >= SOLID_SHARE:
            out.append({'polys': polygons(el), 'color': colour(el, rules, grads)})
    return out


def svg_doc(els, frame, defs, extra=''):
    x, y, w, h = frame
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="{x:.2f} {y:.2f} {w:.2f} {h:.2f}" '
            f'width="{2 * w:.0f}" height="{2 * h:.0f}">{defs}{"".join(els)}{extra}</svg>')


def opened(els, pairs, f):
    """The gripper's shapes a fraction f of the way from closed to open."""
    lerp = lambda a, b: a + f * (b - a)
    swap = {}
    for a, b in pairs:
        cls = attr(a, 'class')
        if a.startswith('<circle'):
            cx, cy = (lerp(float(attr(a, k)), float(attr(b, k))) for k in ('cx', 'cy'))
            swap[a] = f'<circle class="{cls}" cx="{cx:.2f}" cy="{cy:.2f}" r="{attr(a, "r")}"/>'
        else:
            pa = corners(a)
            pts = [(lerp(p[0], q[0]), lerp(p[1], q[1])) for p, q in zip(pa, matched(pa, corners(b)))]
            swap[a] = f'<polygon class="{cls}" points="{" ".join(f"{x:.2f} {y:.2f}" for x, y in pts)}"/>'
    return [swap.get(el, el) for el in els]


def main(closed_path, open_path, out_js):
    closed, opened_svg = (Path(p).read_text(encoding='utf-8') for p in (closed_path, open_path))
    body = closed[closed.index('</defs>'):]
    shapes = SHAPE.findall(body)
    open_shapes = SHAPE.findall(opened_svg[opened_svg.index('</defs>'):])
    assert len(shapes) == 125 and attr(shapes[71], 'class') == 'cls-101' and attr(shapes[114], 'class') == 'cls-101', \
        'the drawing has changed: check the PARTS indexes'
    assert sorted(i for ids in PARTS.values() for i in ids) == list(range(125)), 'every shape in exactly one part'
    rules, grads = styles(closed)
    texts = re.findall(r'<text\b.*?</text>', body, re.S)  # the pedestal's CAUTION lettering
    pairs = moving_pairs(shapes, open_shapes)
    gripper_ids = set(PARTS['gripper'])
    assert all(shapes.index(a) in gripper_ids for a, _ in pairs), 'only the gripper should change between the drawings'

    scale = UPPER_ARM_MM / math.dist(JOINTS['shoulder'], JOINTS['elbow'])  # mm per drawing unit
    out = {'mmPerUnit': scale, 'joints': JOINTS, 'parts': {}, 'gripperStates': []}
    for name, ids in PARTS.items():
        els = [shapes[i] for i in ids]
        frame = box(els)
        defs = defs_for(els + (texts if name == 'pedestal' else []), rules, grads)
        near = svg_doc(els, frame, defs, ''.join(texts) if name == 'pedestal' else '')
        # the far side shows the same part mirrored: leave off lettering and the logo, which would read backwards
        far = svg_doc([el for el in els if attr(el, 'class') != 'cls-80'], frame, defs)
        out['parts'][name] = {'box': frame, 'depth': DEPTH_MM[name] / scale, 'near': near, 'far': far,
                              'solids': solids(els, rules, grads)}
    g = out['parts']['gripper']
    frame = box([shapes[i] for i in PARTS['gripper']] + [open_shapes[i] for i in PARTS['gripper']])
    g['box'] = frame  # wide enough for the open jaws
    for k in range(GRIPPER_STEPS):
        els = opened([shapes[i] for i in PARTS['gripper']], pairs, k / (GRIPPER_STEPS - 1))
        doc = svg_doc(els, frame, defs_for(els, rules, grads))
        out['gripperStates'].append({'svg': doc, 'solids': solids(els, rules, grads)})
    g['near'] = g['far'] = None  # the gripper is drawn from gripperStates
    Path(out_js).parent.mkdir(parents=True, exist_ok=True)
    Path(out_js).write_text('// Generated by tools/build_arm3d.py from the Watson arm drawing. Do not edit by hand.\n'
                            f'export const ARM = {json.dumps(out)}\n', encoding='utf-8', newline='\n')
    print(f'{len(PARTS)} parts, {GRIPPER_STEPS} gripper openings, {scale:.4f} mm per unit, '
          f'{Path(out_js).stat().st_size // 1024} KB; solids: ' + ', '.join(f'{n} {len(p["solids"])}' for n, p in out['parts'].items()))


if __name__ == '__main__':
    main(*sys.argv[1:4])
