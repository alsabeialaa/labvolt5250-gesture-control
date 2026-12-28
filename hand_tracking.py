"""Hand tracking from one or two cameras.

Each HandCamera runs its own thread: it grabs frames, stamps each with the time it arrived, runs
MediaPipe Hands, and keeps only the newest result. Two cameras therefore never wait for each other,
and paired() tells the caller whether their newest results are close enough in time to combine.

Run this file to try a camera:   python hand_tracking.py --seconds 10
(It opens the camera. No images are saved or shown.)
"""
import threading
import time
from collections import namedtuple
from math import atan2, degrees, dist, hypot

# t: seconds (monotonic). point: (u, v) pixels. pinch: ratio. size: wrist to middle knuckle, pixels.
# tilt: hand_tilt() in degrees, or None. size and tilt default to None so older code can leave them out.
Sample = namedtuple('Sample', 't point pinch size tilt', defaults=(None, None))

PALM = (0, 5, 9, 13, 17)  # wrist and the four finger knuckles: steadier than the wrist alone


def hand_features(landmarks, width, height):
    """From MediaPipe's 21 normalised landmarks: the palm centre in pixels and the pinch ratio.

    pinch = thumb-tip to index-tip distance divided by wrist to middle-knuckle distance, so it does
    not change when the hand moves nearer or farther. Not mirrored: do not flip the image first.
    """
    px = [(lm.x * width, lm.y * height) for lm in landmarks]
    point = (sum(px[i][0] for i in PALM) / len(PALM), sum(px[i][1] for i in PALM) / len(PALM))
    size = dist(px[0], px[9])
    return {'point': point, 'pinch': dist(px[4], px[8]) / size, 'size': size}


def hand_tilt(world):
    """How far the hand is bent up, in degrees: the wrist-to-middle-knuckle direction above horizontal.

    world: MediaPipe's 21 world landmarks (metres, x right, y down, z away from an upright camera).
    Fingers pointing up = +90, pointing straight ahead or sideways = 0, pointing down = -90.
    """
    dx, dy, dz = (world[9].x - world[0].x, world[9].y - world[0].y, world[9].z - world[0].z)
    return degrees(atan2(-dy, hypot(dx, dz)))


def paired(a, b, max_gap=0.030):
    """True if both cameras have a hand and their samples are at most max_gap seconds apart."""
    return a is not None and b is not None and abs(a.t - b.t) <= max_gap


def at_same_time(a_prev, a, b_prev, b, max_gap=0.030, max_span=0.15):
    """Two unsynchronised cameras' newest hand samples, brought to one moment: (a, b) with equal t, or None.

    The cameras' frames arrive at different times. The camera with the newer sample has its point moved
    back along its last two samples (linear) to the time of the older one, so both views show the hand at
    the same instant. Needs that camera's previous sample to be no later than the other's newest, and its
    two samples at most max_span apart (the hand tracked throughout). Without that, the samples are used
    as they are only if they are at most max_gap apart.
    """
    if a is None or b is None:
        return None
    if a.t > b.t:
        pair = at_same_time(b_prev, b, a_prev, a, max_gap, max_span)
        return pair and (pair[1], pair[0])
    if b.t - a.t <= 1e-4:
        return a, b
    if b_prev is not None and b_prev.t <= a.t and b.t - b_prev.t <= max_span:
        f = (a.t - b_prev.t) / (b.t - b_prev.t)
        point = tuple(p + f * (q - p) for p, q in zip(b_prev.point, b.point))
        return a, b._replace(t=a.t, point=point)
    return (a, b) if b.t - a.t <= max_gap else None


def choose_hand(samples, near=None):
    """Index of the hand to track among those seen in one frame: the one nearest `near` (the hand tracked last, or
    the one the other camera agrees on), else the largest (nearest the camera). None if no hand."""
    if not samples:
        return None
    if near is not None:
        return min(range(len(samples)), key=lambda k: dist(samples[k].point, near))
    return max(range(len(samples)), key=lambda k: samples[k].size or 0)


class HandCamera:
    """Background thread: camera frames -> newest Sample (or None while no hand is seen)."""

    def __init__(self, index, width=640, height=480):
        import cv2  # imported here so the pure functions above can be tested without OpenCV or MediaPipe
        import mediapipe as mp

        self._cv2 = cv2
        self._cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        if not self._cap.isOpened():
            raise RuntimeError(f'camera {index} could not be opened')
        self._hands = mp.solutions.hands.Hands(max_num_hands=2, min_detection_confidence=0.7,
                                               min_tracking_confidence=0.7)
        self._lock = threading.Lock()
        self._sample, self._previous, self._frame, self._points, self.frames = None, None, None, None, 0
        self._running, self._newest = True, None
        self._grabber = threading.Thread(target=self._grab, daemon=True)
        self._grabber.start()
        self._hand = None  # MediaPipe's (handedness, score) for the newest hand
        self._others, self._prefer = [], None  # the other hands in the newest frame; a point to switch to
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _grab(self):
        """Reads frames as fast as the camera sends them and keeps only the newest. Detection is slower than the
        camera; read in turn with it, frames queue in the driver and every picture (and arm move) comes late."""
        while self._running:
            ok, frame = self._cap.read()
            if ok:
                self._newest = (frame, time.monotonic())  # stamped on arrival, before the slow detection step
            else:
                time.sleep(0.01)

    def _run(self):
        while self._running:
            newest, self._newest = self._newest, None
            if newest is None:
                time.sleep(0.003)
                continue
            frame, t = newest
            result = self._hands.process(self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB))
            height, width = frame.shape[:2]
            hands = []  # (sample, the 21 points in pixels, (handedness, score)) for every hand in this frame
            world, labels = result.multi_hand_world_landmarks or [], result.multi_handedness or []
            for k, found in enumerate(result.multi_hand_landmarks or []):
                landmarks = found.landmark
                features = hand_features(landmarks, width, height)
                tilt = hand_tilt(world[k].landmark) if k < len(world) else None
                best = labels[k].classification[0] if k < len(labels) else None  # as in the raw (unmirrored) picture
                hands.append((Sample(t, features['point'], features['pinch'], features['size'], tilt),
                              [(lm.x * width, lm.y * height) for lm in landmarks], best and (best.label, round(float(best.score), 3))))
            near = self._prefer or (self._sample.point if self._sample else None)
            if hands:
                self._prefer = None  # kept until a frame with a hand uses it
            k = choose_hand([h[0] for h in hands], near)
            sample, points, hand = hands[k] if k is not None else (None, None, None)
            others = [h[0] for i, h in enumerate(hands) if i != k]
            with self._lock:
                self._previous = self._sample if sample is not None else None  # for at_same_time
                self._sample, self._frame, self._points, self._hand = sample, frame, points, hand
                self._others = others
                self.frames += 1

    def latest(self):
        """The newest Sample, or None if the newest frame had no hand."""
        with self._lock:
            return self._sample

    def previous(self):
        """The Sample before the newest one, or None if the hand was not seen in that frame or since."""
        with self._lock:
            return self._previous

    def frame(self):
        """The newest raw frame (for display or board calibration)."""
        with self._lock:
            return self._frame

    def view(self):
        """(frame, sample, the 21 hand points in pixels) from the same frame, for drawing; None parts if no hand."""
        with self._lock:
            return self._frame, self._sample, self._points

    def handedness(self):
        """('Left' or 'Right', score) for the newest hand, or None."""
        with self._lock:
            return self._hand

    def others(self):
        """Samples of the other hands in the newest frame (two hands are tracked; the one followed is latest())."""
        with self._lock:
            return list(self._others)

    def prefer(self, point):
        """From the next frame on, follow the hand nearest this pixel point (the one the other camera agrees on)."""
        self._prefer = tuple(point)

    def close(self):
        self._running = False
        self._thread.join(timeout=2)
        self._grabber.join(timeout=2)
        self._cap.release()
        self._hands.close()


if __name__ == '__main__':
    import argparse
    import statistics

    parser = argparse.ArgumentParser(description='Try hand tracking on one camera and print statistics.')
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--seconds', type=float, default=10)
    args = parser.parse_args()

    camera = HandCamera(args.camera)
    seen, last_t, points, pinches = 0, None, [], []
    start = time.monotonic()
    while time.monotonic() - start < args.seconds:
        sample = camera.latest()
        if sample and sample.t != last_t:
            last_t = sample.t
            seen += 1
            points.append(sample.point)
            pinches.append(sample.pinch)
        time.sleep(0.005)
    elapsed = time.monotonic() - start
    frames = camera.frames
    camera.close()
    print(f'{frames} frames in {elapsed:.1f} s = {frames / elapsed:.1f} fps; hand seen in {seen} of them')
    if len(points) > 2:
        print(f'hand point spread (std): u {statistics.pstdev(p[0] for p in points):.1f} px, '
              f'v {statistics.pstdev(p[1] for p in points):.1f} px')
        print(f'pinch ratio: min {min(pinches):.2f}, median {statistics.median(pinches):.2f}, max {max(pinches):.2f}')
