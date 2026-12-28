"""Camera-only accuracy tests from web-app sessions recorded at home: real cameras, pretend arm. No arm needed.

    python tools/home_accuracy.py corners SESSION_ID     E3: fingertip held on board corners
    python tools/home_accuracy.py scale SESSION_ID       G1 (camera half): hand moved 0,3,6,9,12,9,6,3,0 cm along a meter
    python tools/home_accuracy.py still SESSION_ID       E4: hand held still

Procedure: docs/home-tests.md. Every row of a session holds both cameras' 21 landmarks in raw pixels, and the metadata
holds each lens (K, dist) and each camera's projection P into the board frame (mm, z = 0 on the board). So:
  corners  the index fingertip (landmark 8) is triangulated in every row with both views; each still hold is snapped
           to the nearest inner corner of the board (BOARD_SQUARE_MM grid) and its error reported. The fingertip
           landmark sits inside the finger, so z is reported apart from the error along the board.
  scale    the hand point the system uses (columns x, y, z) at each hold, projected on the line of motion, against
           the meter: slope (camera scale, 1.0 = exact), straightness (R^2) and out-and-back difference (hysteresis).
  still    spread of the hand point over the session (std per axis, mm).
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import settings  # noqa: E402

TIP = 8               # MediaPipe index fingertip
STILL_MM = 4.0        # a hold: the point stays within this of its median ...
STILL_S = 1.5         # ... for at least this long
MAX_GAP = 0.04        # s between the two views' samples
MAX_VIEW_ERROR = settings.MAX_VIEW_ERROR
SCALE_STOPS = (0, 3, 6, 9, 12, 9, 6, 3, 0)  # cm, the run sheet's G1 stops


def load(stem):
    s = json.loads((ROOT / 'webapp' / 'sessions' / f'{stem}.json').read_text(encoding='utf-8'))
    return [dict(zip(s['columns'], r)) for r in s['rows']], s['metadata']


def cameras(meta):
    cal = meta['calibration']
    return {name: (np.array(cal['lenses'][name]['K']), np.array(cal['lenses'][name]['dist']),
                   np.array(cal['lock'][name]['P'])) for name in ('front', 'overhead')}


def triangulate(cams, uv_front, uv_over):
    import cv2  # only here, so the self-check below runs without OpenCV
    uv = []
    for (K, d, _), p in ((cams['front'], uv_front), (cams['overhead'], uv_over)):
        uv.append(cv2.undistortPoints(np.asarray(p, float).reshape(1, 1, 2), K, d, P=K).reshape(2, 1))
    P1, P2 = cams['front'][2], cams['overhead'][2]
    h = cv2.triangulatePoints(P1, P2, uv[0], uv[1])
    xyz = (h[:3] / h[3]).ravel()
    err = max(np.linalg.norm((P @ np.append(xyz, 1))[:2] / (P @ np.append(xyz, 1))[2] - u.ravel())
              for P, u in ((P1, uv[0]), (P2, uv[1])))
    return xyz, err


def fingertips(rows, cams):
    out = []
    for r in rows:
        f, o = r.get('front_landmarks'), r.get('overhead_landmarks')
        if not f or not o or r['front_t'] is None or r['overhead_t'] is None or abs(r['front_t'] - r['overhead_t']) > MAX_GAP:
            continue
        xyz, err = triangulate(cams, f[2 * TIP:2 * TIP + 2], o[2 * TIP:2 * TIP + 2])
        if err <= MAX_VIEW_ERROR:
            out.append((r['t'], xyz))
    return out


def holds(points):
    """[(t_start, t_end, median xyz)] for stretches of at least STILL_S where the point stays within STILL_MM."""
    found, run = [], []
    for t, p in points:
        run.append((t, np.asarray(p, float)))
        centre = np.median([q for _, q in run], axis=0)
        if np.linalg.norm(run[-1][1] - centre) > STILL_MM:
            if run[-2][0] - run[0][0] >= STILL_S:
                found.append((run[0][0], run[-2][0], np.median([q for _, q in run[:-1]], axis=0)))
            run = [run[-1]]
    if run and run[-1][0] - run[0][0] >= STILL_S:
        found.append((run[0][0], run[-1][0], np.median([q for _, q in run], axis=0)))
    return found


def snap(xyz, square=settings.BOARD_SQUARE_MM, squares=settings.BOARD_SQUARES):
    """Nearest inner corner of the board, (x, y, 0) in mm."""
    i = min(max(round(xyz[0] / square), 1), squares[0] - 1)
    j = min(max(round(xyz[1] / square), 1), squares[1] - 1)
    return np.array([i * square, j * square, 0.0])


def corners(rows, meta):
    found = holds(fingertips(rows, cams := cameras(meta)))
    table = []
    for t0, t1, p in found:
        c = snap(p)
        table.append({'t': round(t0, 1), 'seconds': round(t1 - t0, 1), 'corner_mm': c[:2].tolist(),
                      'error_along_board_mm': float(np.linalg.norm(p[:2] - c[:2])), 'z_mm': float(p[2])})
    pairs = [(a, b) for i, a in enumerate(found) for b in found[i + 1:]]
    dist_err = [abs(np.linalg.norm(a[2][:2] - b[2][:2]) - np.linalg.norm(snap(a[2])[:2] - snap(b[2])[:2]))
                for a, b in pairs if not np.allclose(snap(a[2]), snap(b[2]))]
    e = [r['error_along_board_mm'] for r in table]
    return {'holds': table, 'error_along_board_mm_median': statistics.median(e) if e else None,
            'error_along_board_mm_max': max(e) if e else None,
            'z_mm_median': statistics.median(r['z_mm'] for r in table) if table else None,
            'distance_error_mm_median': statistics.median(dist_err) if dist_err else None,
            'distance_error_mm_max': max(dist_err) if dist_err else None}


def scale(rows, meta, stops=SCALE_STOPS):
    points = [(r['t'], (r['x'], r['y'], r['z'])) for r in rows if r['x'] is not None]
    found = holds(points)
    if len(found) != len(stops):
        return {'holds_found': len(found), 'holds_expected': len(stops),
                'note': 'hold each stop 3 s and move between stops in under a second; or pass --stops'}
    p = np.array([h[2] for h in found])
    direction = np.linalg.svd(p - p.mean(axis=0))[2][0]
    along = (p - p[0]) @ direction
    if along[int(np.argmax(stops))] < 0:
        along = -along
    cm = np.array(stops, float)
    slope, intercept = np.polyfit(cm * 10, along, 1)
    fit = slope * cm * 10 + intercept
    r2 = 1 - ((along - fit) ** 2).sum() / ((along - along.mean()) ** 2).sum()
    back = [abs(along[i] - along[len(stops) - 1 - i]) for i in range(len(stops) // 2)]
    off_line = float(np.linalg.norm((p - p.mean(axis=0)) - np.outer((p - p.mean(axis=0)) @ direction, direction), axis=1).max())
    return {'camera_mm': [round(float(v), 1) for v in along], 'meter_mm': [10 * s for s in stops],
            'slope': float(slope), 'r2': float(r2), 'hysteresis_mm_max': float(max(back)),
            'largest_offset_from_line_mm': off_line}


def still(rows, meta):
    p = np.array([(r['x'], r['y'], r['z']) for r in rows if r['x'] is not None])
    return {'samples': len(p), 'std_mm': [round(float(v), 2) for v in p.std(axis=0)],
            'spread_mm': float(np.sqrt((p.var(axis=0)).sum()))}


def _check():
    """Holds are found and snapped; a scale run with the hand moving 1.1x the meter gives slope 1.1."""
    t, pts = 0.0, []
    for target in ((36.0, 36.0, 5.0), (108.0, 72.0, 6.0)):
        for _ in range(40):
            pts.append((t, target))
            t += 0.05
        for k in range(5):  # moving between holds
            pts.append((t, (target[0] + 20 * (k + 1), target[1], 5.0)))
            t += 0.05
    found = holds(pts)
    assert len(found) == 2 and np.allclose(snap(found[1][2]), (108, 72, 0)), found
    rows, t = [], 0.0
    for cm in SCALE_STOPS:
        for _ in range(40):
            rows.append({'t': t, 'x': 11.0 * cm, 'y': 0.0, 'z': 0.0})
            t += 0.05
        for _ in range(3):
            rows.append({'t': t, 'x': None, 'y': None, 'z': None})
            t += 0.05
    result = scale(rows, {})
    assert abs(result['slope'] - 1.1) < 1e-6 and result['r2'] > 0.999, result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('test', choices=('corners', 'scale', 'still'))
    parser.add_argument('session')
    parser.add_argument('--stops', type=float, nargs='+', help='cm stops in order, if not 0 3 6 9 12 9 6 3 0')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    rows, meta = load(args.session)
    if args.test == 'scale':
        result = scale(rows, meta, tuple(args.stops) if args.stops else SCALE_STOPS)
    else:
        result = {'corners': corners, 'still': still}[args.test](rows, meta)
    text = json.dumps(result, indent=1)
    print(text)
    if args.json:
        args.json.write_text(text, encoding='utf-8')


_check()

if __name__ == '__main__':
    main()
