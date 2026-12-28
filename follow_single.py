"""The arm follows the operator's hand seen by ONE camera (the laptop webcam): position, openness and bend.

    python follow_single.py          dry run: the camera and maths are real, arm commands are only printed
    python follow_single.py --arm    send commands to the real arm (needs settings.LIMITS and a hard-homed arm)

Depth comes from how big the hand looks, so it is coarser than the two-camera follow.py, but it needs no
lens calibration and no board. Keys: s = start following, h = hold (stop following), q = quit (stops the arm).
"""
import time

import settings
from following import Follower

HAND_MM = settings.HAND_MM
FOV_DEG = settings.FRONT_FOV_DEG


def hand_position(sample, width, height, fov_deg=FOV_DEG, hand_mm=HAND_MM):
    """Sample -> (x, y, z) mm in the camera frame: x right in the image, y down, z away from the camera."""
    from math import radians, tan

    focal = (width / 2) / tan(radians(fov_deg) / 2)
    depth = focal * hand_mm / sample.size
    u, v = sample.point
    return ((u - width / 2) * depth / focal, (v - height / 2) * depth / focal, depth)


CLOSED_PINCH = settings.CLOSED_PINCH


def held_depth(hand, pinch, open_depth):
    """A closing hand tips and looks smaller, which reads as moving about 18 cm away (lab, 2026-11-23).
    So while the hand is closed its depth is held at the last open reading. Returns (hand, open_depth)."""
    if hand is None:
        return None, open_depth
    if pinch < CLOSED_PINCH and open_depth is not None:
        return (hand[0], hand[1], open_depth), open_depth
    return hand, hand[2]


def inside(point, box):
    return all(low <= value <= high for value, (low, high) in zip(point, box))


def main():
    import argparse

    import cv2

    from follow import DryRunArm
    from hand_tracking import HandCamera
    from labvolt5250.arm import Arm

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--arm', action='store_true', help='send commands to the real arm')
    args = parser.parse_args()

    limits = settings.LIMITS or {}
    arm = Arm.open(settings.PORT, limits=settings.LIMITS) if args.arm else DryRunArm()
    follower = Follower(arm, settings.WORKSPACE, settings.SINGLE_HAND_TO_ARM, settings.PITCH,
                        pinch_range=settings.PINCH_RANGE, gripper_range=settings.GRIPPER_RANGE,
                        wrist_range=limits.get('wrist_vs_forearm'), ik_method=settings.IK_METHOD)
    camera = HandCamera(settings.FRONT_CAMERA, 1280, 720)
    following, status, last_t, open_depth = False, 'show your hand, then press s', None, None
    try:
        while True:
            frame, sample, points = camera.view()
            if frame is None:
                time.sleep(0.02)
                continue
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            if key == ord('h'):
                following, status = False, 'holding; press s to follow again'
            height, width = frame.shape[:2]
            hand = hand_position(sample, width, height) if sample else None
            hand, open_depth = held_depth(hand, sample.pinch if sample else None, open_depth)
            tilt = sample.tilt if sample else None
            if key == ord('s'):
                if not inside(arm.get_cartesian(), settings.WORKSPACE):  # else the first move would jump onto the fence
                    status = 'arm is outside the workspace fence: hard home it first'
                elif hand is None or tilt is None:
                    status = 'hand not seen: show your hand, then press s'
                else:
                    follower.start(hand, sample.t, sample.pinch, tilt)
                    following, last_t = True, sample.t
            if following and sample is None:
                status = follower.update(None, time.monotonic())
            elif following and sample.t != last_t:
                last_t = sample.t
                status = follower.update(hand, sample.t, sample.pinch, tilt)
            view = cv2.flip(frame, 1)  # mirrored for display only, so it behaves like a mirror
            for x, y in points or ():
                cv2.circle(view, (int(width - x), int(y)), 4, (180, 82, 2), -1)
            if sample:
                status_line = f'{status} | open {sample.pinch:.2f} | bend {tilt or 0:+.0f} deg'
            else:
                status_line = status
            cv2.putText(view, ('FOLLOWING  ' if following else '') + status_line, (16, 36),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (43, 173, 248) if following else (248, 248, 248), 2)
            cv2.imshow('Follow, one camera (s start, h hold, q quit)', view)
    finally:
        arm.stop()
        arm.close()
        camera.close()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    main()
