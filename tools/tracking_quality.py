"""Two-camera tracking quality without ground truth, from the 21 landmarks stored in each session. No hardware.

    python tools/tracking_quality.py 20261130-165718 20261130-172949 ... [--json out.json]

Every paired frame (both views within MAX_GAP s) is triangulated for all 21 MediaPipe points, then:
  reprojection   pixels between each view's landmark and the triangulated point projected back; this is the views'
                 agreement (internal consistency), not accuracy
  bone spread    a hand's bones keep their length, so the spread (MAD x 1.4826, a robust SD) of each bone's length
                 over a session is a lower bound on the 3-D noise of its two end points
  palm length    median wrist (0) to middle-finger base (9) in mm; checked against a ruler on the operator's hand it
                 gives the scale error of the board-frame millimetres without any other reference
  by depth       bone spread split by the hand's distance from the front camera (thirds of the session)
Literature: bone-length variability as a no-ground-truth consistency check (MDPI Sensors 26(12):3730, 2026);
reprojection error is consistency, not accuracy (protocols.io three-view hand protocol, 2026).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.home_accuracy import MAX_GAP, cameras, load  # noqa: E402

# MediaPipe hand skeleton: the 21 (from, to) connections it draws
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]
PALM = (0, 9)
INDEX = [(5, 6), (6, 7), (7, 8)]   # the index finger, whose tip the follower uses
DISAGREE_PX = 20                   # frames whose median reprojection is above this are left out (views disagree)


def robust_sd(x):
    x = np.asarray(x, float)
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def triangulate_all(cams, front, over):
    """21x3 points and 21x2 reprojection errors (px, front and overhead) for one paired frame."""
    import cv2
    uv = []
    for (K, d, _), flat in ((cams['front'], front), (cams['overhead'], over)):
        uv.append(cv2.undistortPoints(np.asarray(flat, float).reshape(-1, 1, 2), K, d, P=K).reshape(-1, 2).T)
    P1, P2 = cams['front'][2], cams['overhead'][2]
    h = cv2.triangulatePoints(P1, P2, uv[0], uv[1])
    xyz = (h[:3] / h[3]).T
    errs = []
    for P, u in ((P1, uv[0]), (P2, uv[1])):
        p = P @ np.vstack([xyz.T, np.ones(len(xyz))])
        errs.append(np.linalg.norm(p[:2] / p[2] - u, axis=0))
    return xyz, np.column_stack(errs)


def frames(rows, cams):
    out, last = [], None
    for r in rows:
        f, o = r.get('front_landmarks'), r.get('overhead_landmarks')
        if not f or not o or len(f) != 42 or len(o) != 42 or r.get('front_t') is None or r.get('overhead_t') is None:
            continue
        if abs(r['front_t'] - r['overhead_t']) > MAX_GAP or r['front_t'] == last:
            continue  # unpaired, or the same frame seen again by a later loop
        last = r['front_t']
        out.append((r['front_t'], *triangulate_all(cams, f, o)))
    return out


def front_centre(cams):
    K, _, P = cams['front']
    Rt = np.linalg.inv(K) @ P
    return -Rt[:, :3].T @ Rt[:, 3]


def session_quality(stem):
    rows, meta = load(stem)
    try:
        cams = cameras(meta)
    except (KeyError, TypeError):
        return {'session': stem, 'note': 'no two-camera calibration stored'}
    fr = frames(rows, cams)
    if len(fr) < 30:
        return {'session': stem, 'frames': len(fr)}
    xyz = np.array([x for _, x, _ in fr])
    reproj = np.array([e.max(axis=1) for _, _, e in fr])                   # frames x 21, the worse view
    ok = np.median(reproj, axis=1) < DISAGREE_PX
    xyz, reproj = xyz[ok], reproj[ok]
    lengths = np.linalg.norm(xyz[:, [a for a, _ in BONES]] - xyz[:, [b for _, b in BONES]], axis=2)
    spread = [robust_sd(lengths[:, i]) for i in range(len(BONES))]
    palm = np.linalg.norm(xyz[:, PALM[0]] - xyz[:, PALM[1]], axis=1)
    depth = np.linalg.norm(xyz[:, 0] - front_centre(cams), axis=1)
    cuts = np.quantile(depth, [1 / 3, 2 / 3])
    by_depth = {}
    for name, sel in (('near', depth <= cuts[0]), ('middle', (depth > cuts[0]) & (depth <= cuts[1])),
                      ('far', depth > cuts[1])):
        by_depth[name] = {'depth_mm': round(float(np.median(depth[sel]))),
                          'bone_spread_mm': round(float(np.median([robust_sd(lengths[sel, i]) for i in range(len(BONES))])), 2),
                          'reprojection_px': round(float(np.median(reproj[sel])), 2)}
    # hand size per frame relative to its session median (median over bones); a slope against depth is a scale bias
    size = np.median(lengths / np.median(lengths, axis=0), axis=1)
    slope, _ = np.polyfit(depth, size, 1)
    r = float(np.corrcoef(depth, size)[0, 1])
    return {
        'session': stem, 'task': meta.get('task'), 'frames': int(ok.sum()), 'dropped_disagree': int((~ok).sum()),
        'depth_mm_range': [round(float(np.percentile(depth, 5))), round(float(np.percentile(depth, 95)))],
        'size_change_%_per_100mm': round(float(slope) * 100 * 100, 1), 'size_depth_r': round(r, 2),
        'reprojection_px_median': round(float(np.median(reproj)), 2),
        'reprojection_px_p95': round(float(np.percentile(reproj, 95)), 2),
        'reprojection_px_tip_median': round(float(np.median(reproj[:, 8])), 2),
        'bone_spread_mm_median': round(float(np.median(spread)), 2),
        'bone_spread_mm_index': round(float(np.median([spread[BONES.index(b)] for b in INDEX])), 2),
        'palm_mm_median': round(float(np.median(palm)), 1),
        'palm_mm_spread': round(robust_sd(palm), 2),
        'by_depth': by_depth,
    }


def _check():
    assert abs(robust_sd([0, 0, 1, 1, 2, 2, 100]) - 1.4826) < 1e-9   # one outlier does not move it
    assert len(BONES) == 21 and all(b in BONES for b in INDEX)


_check()

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('sessions', nargs='+')
    ap.add_argument('--json')
    args = ap.parse_args()
    results = [session_quality(s) for s in args.sessions]
    for r in results:
        print(json.dumps(r))
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1), encoding='utf-8')
