"""How long the arm takes to make one move, per joint and per size of move. MOVES THE ARM.

    python tools/move_timing.py COM5 --json docs/move-timing-2026-12-05.json

Hard homes, then from home moves one joint at a time by 5, 10, 20 and 40 degrees (base also 80) and back, then all
four joints together by 20 degrees. Each move is sent without waiting and timed from the send to the controller's
>END, read every 10 ms. Every target goes through Arm.move_to's limit check (settings.LIMITS). The fit
seconds = start + degrees / speed per joint says how much of following's ~1 s per move is fixed and how much is travel.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import settings  # noqa: E402
from labvolt5250.arm import Arm  # noqa: E402

PLAN = [('base', 1, (5, 10, 20, 40, 80)), ('shoulder', -1, (5, 10, 20, 40)),
        ('elbow', 1, (5, 10, 20, 40)), ('wrist', 1, (5, 10, 20, 40))]


def timed_move(arm, angles, gripper):
    start = time.monotonic()
    arm.move_to(angles, gripper=gripper, wait=False)
    while not arm.idle():
        time.sleep(0.01)
    return time.monotonic() - start


def fit(rows):
    """{joint: (start s, deg per s)} by least squares of seconds on degrees."""
    out = {}
    for joint in sorted({r['joint'] for r in rows if r['joint'] != 'all'}):
        d = np.array([r['degrees'] for r in rows if r['joint'] == joint], float)
        s = np.array([r['seconds'] for r in rows if r['joint'] == joint], float)
        slope, start = np.polyfit(d, s, 1)
        out[joint] = (round(float(start), 3), round(float(1 / slope), 1) if slope > 0 else None)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('port')
    ap.add_argument('--json', type=Path)
    args = ap.parse_args()
    rows = []
    with Arm.open(args.port, limits=settings.LIMITS) as arm:
        try:
            arm.hard_home()
            home = arm.get_position()
            grip = home.get('gripper', 0.0)
            joints = {j: home[j] for j in home if j != 'gripper'}
            for joint, sign, sizes in PLAN:
                for deg in sizes:
                    target = {**joints, joint: joints[joint] + sign * deg}
                    for leg, angles in (('out', target), ('back', joints)):
                        rows.append({'joint': joint, 'degrees': deg, 'leg': leg, 'seconds': round(timed_move(arm, angles, grip), 3)})
                        print(rows[-1], flush=True)
                        time.sleep(0.3)
            together = {**joints, 'base': joints['base'] + 20, 'shoulder': joints['shoulder'] - 20,
                        'elbow': joints['elbow'] + 20, 'wrist': joints['wrist'] + 20}
            for leg, angles in (('out', together), ('back', joints)):
                rows.append({'joint': 'all', 'degrees': 20, 'leg': leg, 'seconds': round(timed_move(arm, angles, grip), 3)})
                print(rows[-1], flush=True)
        finally:
            arm.stop()
    result = {'moves': rows, 'fit_start_s_and_deg_per_s': fit(rows)}
    print(json.dumps(result['fit_start_s_and_deg_per_s']))
    if args.json:
        args.json.write_text(json.dumps(result, indent=1), encoding='utf-8')


def _check():
    rows = [{'joint': 'base', 'degrees': d, 'seconds': 0.4 + d / 20} for d in (5, 10, 20, 40)]
    assert fit(rows) == {'base': (0.4, 20.0)}


_check()

if __name__ == '__main__':
    main()
