"""Main program: the arm follows the operator's hand, seen by two cameras.

    python follow.py              dry run: cameras and maths are real, arm commands are only printed
    python follow.py --arm        send commands to the real arm (needs settings.LIMITS and a hard-homed arm)

Before the first run, calibrate each camera's lens once:  python calibrate_camera.py --camera 0 --name front
Keys:  c = lock the camera positions (board visible to both)   s = start following   q = quit (stops the arm)
"""
import time

import settings
import vision3d
from following import Follower
from hand_tracking import at_same_time


def locate(front, overhead, calibration, front_prev=None, overhead_prev=None,
           max_gap=settings.MAX_PAIR_GAP, max_error=settings.MAX_VIEW_ERROR):
    """Two cameras' newest hand samples -> (xyz in mm in the board frame, None), or (None, reason).
    With each camera's previous sample too, the two views are brought to the same moment (at_same_time)."""
    pair = at_same_time(front_prev, front, overhead_prev, overhead, max_gap, settings.MAX_SAMPLE_SPAN)
    if pair is None:
        return None, 'hand not seen by both cameras at the same moment'
    front, overhead = pair
    pixels, matrices = [], []
    for sample, name in ((front, 'front'), (overhead, 'overhead')):
        K, dist, P = calibration[name]
        pixels.append(vision3d.undistort(sample.point, K, dist))
        matrices.append(P)
    xyz, error = vision3d.triangulate(matrices[0], matrices[1], pixels[0], pixels[1])
    if error > max_error:
        return None, f'views disagree ({error:.0f} px)'
    return xyz, None


def match_hands(front_hands, overhead_hands, calibration, max_error=settings.MAX_VIEW_ERROR):
    """Each camera may see more than one hand (the other hand on the keyboard, seen by the overhead camera on 30 Nov).
    Every pairing of a front hand with an overhead hand -> (front index, overhead index) of the pair whose views
    agree best, or None if no pair agrees within max_error px. Hands from the same frame, so no time alignment."""
    best = None
    for i, front in enumerate(front_hands):
        for j, overhead in enumerate(overhead_hands):
            pixels = [vision3d.undistort(s.point, *calibration[name][:2]) for s, name in ((front, 'front'), (overhead, 'overhead'))]
            error = vision3d.triangulate(calibration['front'][2], calibration['overhead'][2], *pixels)[1]
            if error <= max_error and (best is None or error < best[0]):
                best = (error, i, j)
    return best and best[1:]


MIN_BOARD_CORNERS = 12  # of the board's 24: a sliver of the board, seen edge-on, can give a wildly wrong pose
MAX_POSE_ERROR = 2.0    # px: a pose that does not fit its own view this well is not trusted


def lock_cameras(frames, lenses, use_saved=True):
    """Camera positions from the calibration board seen in each frame, or from settings.CAMERA_LOCK_FILE when it
    exists and use_saved is true (the directions check saves it, and HAND_TO_ARM is measured in its frame).

    frames: {name: BGR image}. lenses: {name: (K, dist)}. Returns ({name: (K, dist, P)}, None),
    or (None, message) if the board is not seen well enough by every camera.
    """
    import cv2
    import numpy as np
    from pathlib import Path

    saved = getattr(settings, 'CAMERA_LOCK_FILE', None) if use_saved else None
    if saved and (Path(__file__).resolve().parent / saved).exists():  # HAND_TO_ARM was measured in this lock's frame
        data = np.load(Path(__file__).resolve().parent / saved)
        return {name: tuple(data[f'{name}_{k}'] for k in 'KdP') for name in frames}, None
    boards = {name: vision3d.detect_board(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)) for name, frame in frames.items()}
    missing = [name for name, board in boards.items() if not board]
    if missing:
        return None, 'board not visible to: ' + ', '.join(missing)
    locked = {}
    for name, board in boards.items():
        K, dist = lenses[name]
        if len(board.ids) < MIN_BOARD_CORNERS:
            return None, (f'the {name} camera sees only {len(board.ids)} of the 24 board corners (needs {MIN_BOARD_CORNERS}); '
                          'show it the whole board, less edge-on')
        R, t = vision3d.camera_pose(board, K, dist)
        error = vision3d.pose_error(board, K, dist, R, t)
        if error > MAX_POSE_ERROR:
            return None, f'the board fits poorly in the view of the {name} camera ({error:.1f} px); show it the whole board, less edge-on'
        locked[name] = (K, dist, vision3d.projection_matrix(K, R, t))
    return locked, None


class TimedArm:
    """Wraps the arm and notes when each move command has been sent, for latency measurement."""

    def __init__(self, arm):
        self.arm, self.sent_at = arm, None

    def move_to(self, *args, **kwargs):
        result = self.arm.move_to(*args, **kwargs)
        self.sent_at = time.monotonic()
        return result

    def __getattr__(self, name):
        return getattr(self.arm, name)


RECORD_FIELDS = ('t', 'front_t', 'overhead_t', 'x', 'y', 'z', 'status', 'sent_t')


def record_row(now, front, overhead, xyz, status, sent_at):
    """One CSV row per loop. Times are time.monotonic() seconds, positions mm in the board frame.
    Latency of a command = sent_t - max(front_t, overhead_t); jitter = spread of x, y, z while the hand is still."""
    x, y, z = ('', '', '') if xyz is None else (f'{v:.2f}' for v in xyz)
    stamp = lambda v: '' if v is None else f'{v:.4f}'
    return {'t': stamp(now), 'front_t': stamp(front and front.t), 'overhead_t': stamp(overhead and overhead.t),
            'x': x, 'y': y, 'z': z, 'status': status, 'sent_t': stamp(sent_at)}


class DryRunArm:
    """Stands in for the arm: starts at the hard-home tool point and prints each command."""

    def get_cartesian(self):
        return (303.62, 0.0, 732.12)

    def get_position(self):
        return {'gripper': 0.0}  # hard home leaves the gripper reading 0

    def move_to(self, angles, gripper=0.0, wait=True):
        print('  would move to', {joint: round(value, 1) for joint, value in angles.items()}, f'gripper {gripper:.2f}')

    def stop(self):
        print('  would send stop')

    def close(self):
        pass


def main():
    import argparse

    import cv2
    import numpy as np

    from hand_tracking import HandCamera
    from labvolt5250.arm import Arm, LimitError

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--arm', action='store_true', help='send commands to the real arm')
    parser.add_argument('--record', metavar='FILE.csv', help='log every loop (times, hand position, commands)')
    args = parser.parse_args()
    import csv

    lenses = {}
    for name in ('front', 'overhead'):
        data = np.load(f'calibration/{name}.npz')
        lenses[name] = (data['K'], data['dist'])
    cameras = {'front': HandCamera(settings.FRONT_CAMERA), 'overhead': HandCamera(settings.OVERHEAD_CAMERA)}
    arm = TimedArm(Arm.open(settings.PORT, limits=settings.LIMITS) if args.arm else DryRunArm())
    follower = Follower(arm, settings.WORKSPACE, settings.HAND_TO_ARM, settings.PITCH,
                        pinch_range=settings.PINCH_RANGE, gripper_range=settings.GRIPPER_RANGE, ik_method=settings.IK_METHOD)
    if not follower.drives_gripper:
        print('Gripper will NOT follow the hand: set PINCH_RANGE and GRIPPER_RANGE in settings.py.')
    log_file = open(args.record, 'w', newline='') if args.record else None
    log = csv.DictWriter(log_file, RECORD_FIELDS) if log_file else None
    if log:
        log.writeheader()
    calibration, following, status = None, False, 'press c with the board visible to both cameras'
    refused = None  # why the last s was refused; shown until a start succeeds
    try:
        while True:
            frames = {name: camera.frame() for name, camera in cameras.items()}
            if any(frame is None for frame in frames.values()):
                time.sleep(0.05)
                continue
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            if key == ord('c'):
                locked, problem = lock_cameras(frames, lenses)
                if locked:
                    calibration = locked
                    following, status = False, 'camera positions locked; press s to start following'
                else:
                    status = problem
            if calibration:
                now = time.monotonic()
                front, overhead = cameras['front'].latest(), cameras['overhead'].latest()
                xyz, reason = locate(front, overhead, calibration, cameras['front'].previous(), cameras['overhead'].previous())
                pinch = front.pinch if front else None  # the front camera faces the hand
                if key == ord('s') and xyz is not None:
                    try:
                        follower.start(tuple(xyz), now, pinch)
                        following, refused = True, None
                    except LimitError as e:  # the arm is outside the fence: say so, do not start
                        refused = str(e)
                if following:
                    status = follower.update(None if xyz is None else tuple(xyz), now, pinch)
                    if reason:
                        status += f' ({reason})'
                elif xyz is not None:
                    status = refused or 'hand at ' + ', '.join(f'{v:.0f}' for v in xyz) + ' mm; press s to start following'
                if log:
                    log.writerow(record_row(now, front, overhead, None if xyz is None else tuple(xyz), status, arm.sent_at))
                    arm.sent_at = None
            # The front view is mirrored for display only, so it behaves like a mirror for the operator.
            flip = getattr(settings, 'OVERHEAD_VIEW_FLIP', None)  # cv2.flip code for the overhead picture, display only
            overhead = frames['overhead'] if flip is None else cv2.flip(frames['overhead'], flip)
            view = np.hstack([cv2.flip(frames['front'], 1), overhead])
            cv2.putText(view, status, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            cv2.imshow('Following (front | overhead)', view)
    finally:
        arm.stop()
        arm.close()
        if log_file:
            log_file.close()  # flushes the rows; the recording survives a crash in the loop
        for camera in cameras.values():
            camera.close()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    main()
