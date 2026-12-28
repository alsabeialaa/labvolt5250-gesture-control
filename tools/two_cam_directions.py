"""Measure HAND_TO_ARM for today's two-camera layout. Moves nothing (no serial port is opened).
Run from the project folder:  python tools/two_cam_directions.py
Press c with the board visible to both cameras, then follow the prompts on screen. q quits."""
import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the project folder
import cv2
import numpy as np

from follow import locate, lock_cameras
from hand_tracking import HandCamera
import settings

CAMERAS = {'front': settings.FRONT_CAMERA, 'overhead': settings.OVERHEAD_CAMERA}  # 2 and 0 on 2026-11-26 (Fantech front, Logitech overhead)
LOCK_FILE = settings.CAMERA_LOCK_FILE  # camera positions from the last c; tools/two_cam_run.py loads it
assert LOCK_FILE, 'set settings.CAMERA_LOCK_FILE: this check saves the camera positions there'
LENSES = {'front': 'front', 'overhead': 'overhead'}  # front.npz is the Fantech's lens, overhead.npz the Logitech's
PHASES = [('hold', 'HOLD STILL', 3), ('forward', 'move FORWARD (arm away from its base) ~15 cm, hold', 4), ('back1', 'back to start', 3),
          ('left', "move to the ARM'S LEFT ~15 cm, hold", 4), ('back2', 'back to start', 3),
          ('up', 'move UP ~15 cm, hold', 4), ('end', 'done', 1)]


def unit_rows(starts, ends):
    """Mean hand position at the start and end of each move -> the hand's direction for each arm axis, as unit rows."""
    rows = []
    for axis in ('forward', 'left', 'up'):
        d = np.mean(ends[axis], axis=0) - np.mean(starts[axis], axis=0)
        print(f'{axis:8s} hand moved {np.round(d).astype(int)} mm in the board frame ({np.linalg.norm(d):.0f} mm)')
        rows.append(d / np.linalg.norm(d))
    return np.array(rows)


if __name__ == '__main__':
    lenses = {}
    for name, file in LENSES.items():
        data = np.load(f'calibration/{file}.npz')
        lenses[name] = (data['K'], data['dist'])
    cameras = {name: HandCamera(index) for name, index in CAMERAS.items()}
    calibration, phase, phase_t, samples, disagree, seen = None, None, None, {}, 0, 0
    import collections
    sees, reasons = collections.Counter(), collections.Counter()
    status = 'press c with the board visible to both cameras'
    try:
        while True:
            frames = {name: camera.frame() for name, camera in cameras.items()}
            if any(f is None for f in frames.values()):
                time.sleep(0.05)
                continue
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            if key == ord('c'):
                calibration, problem = lock_cameras(frames, lenses, use_saved=False)  # this check makes the saved lock
                for name, frame in frames.items():  # what each camera saw at the lock, to judge a bad lock afterwards
                    cv2.imwrite(f'calibration/two_cam_lock_{name}.jpg', frame)
                status = problem or 'locked; put the board away, show your hand'
                if calibration:  # the run reuses this lock, so the directions hold wherever the board goes next
                    np.savez(LOCK_FILE, **{f'{n}_{k}': v for n, parts in calibration.items() for k, v in zip('KdP', parts)})
                phase, phase_t = (0, time.monotonic() + 3) if calibration else (None, None)
            if calibration and phase is not None:
                now = time.monotonic()
                xyz, reason = locate(cameras['front'].latest(), cameras['overhead'].latest(), calibration,
                                     cameras['front'].previous(), cameras['overhead'].previous())
                if now >= phase_t:
                    if phase == len(PHASES) - 1:
                        break
                    name, text, seconds = PHASES[phase]
                    if now - phase_t < seconds:
                        status = f'{text}  ({seconds - (now - phase_t):.0f} s)'
                        seen += 1
                        front_now, over_now = cameras['front'].latest(), cameras['overhead'].latest()
                        sees['front'] += front_now is not None and front_now.t > now - 0.3
                        sees['overhead'] += over_now is not None and over_now.t > now - 0.3
                        reasons[reason or 'ok'] += 1
                        if xyz is None:
                            disagree += 'disagree' in (reason or '')
                        elif now - phase_t > seconds - 1.0:  # the last second of each phase: the hand has settled
                            samples.setdefault(name, []).append(np.asarray(xyz))
                    else:
                        phase, phase_t = phase + 1, phase_t + seconds
                else:
                    status = f'get ready: {PHASES[0][1]} in {phase_t - now:.0f} s'
            view = np.hstack([cv2.flip(frames['front'], 1), frames['overhead']])
            cv2.putText(view, status, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            cv2.imshow('Two-camera direction check (front | overhead)', view)
    finally:
        for camera in cameras.values():
            camera.close()
        cv2.destroyAllWindows()
    print(f'loops {seen}, views disagree {disagree}; samples per phase', {k: len(v) for k, v in samples.items()})
    print('loops where each camera had a hand from the last 0.3 s:', dict(sees), '| reasons:', dict(reasons))
    if all(k in samples for k in ('hold', 'forward', 'back1', 'left', 'back2', 'up')):
        hold = np.array(samples['hold'])
        print('hand jitter while still (mm, std x y z):', np.round(hold.std(axis=0), 1))
        M = unit_rows({'forward': samples['hold'], 'left': samples['back1'], 'up': samples['back2']},
                      {'forward': samples['forward'], 'left': samples['left'], 'up': samples['up']})
        print('measured HAND_TO_ARM (rows: arm forward, left, up):')
        print(np.round(M, 2))
        print('nearest signed axes:', tuple(tuple(int(round(v)) if abs(v) > 0.6 else 0 for v in row) for row in M))
