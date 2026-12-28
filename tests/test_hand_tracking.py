"""Pure parts of hand tracking: features from landmarks, and pairing two cameras' samples by time."""
import time
import unittest
from collections import namedtuple

from hand_tracking import Sample, hand_features, hand_tilt, paired

Landmark = namedtuple('Landmark', 'x y')


def hand(scale=1.0, pinch_gap=0.10):
    """21 landmarks of a made-up hand in normalised image coordinates; only the ones used are meaningful."""
    lm = [Landmark(0.5, 0.5)] * 21
    lm[0] = Landmark(0.50, 0.80)                               # wrist
    lm[5] = Landmark(0.50 - 0.06 * scale, 0.80 - 0.20 * scale)  # index knuckle
    lm[9] = Landmark(0.50, 0.80 - 0.20 * scale)                 # middle knuckle
    lm[13] = Landmark(0.50 + 0.04 * scale, 0.80 - 0.20 * scale)
    lm[17] = Landmark(0.50 + 0.07 * scale, 0.80 - 0.15 * scale)
    lm[4] = Landmark(0.40, 0.60)                                # thumb tip
    lm[8] = Landmark(0.40 + pinch_gap * scale, 0.60)            # index tip
    return lm


class Features(unittest.TestCase):
    def test_hand_point_is_the_palm_centre_in_pixels(self):
        features = hand_features(hand(), width=640, height=480)
        # Mean of wrist and the four knuckles: x = (0.50+0.44+0.50+0.54+0.57)/5 = 0.51, y = (0.80+0.60*3+0.65)/5 = 0.65
        self.assertAlmostEqual(features['point'][0], 0.51 * 640, places=3)
        self.assertAlmostEqual(features['point'][1], 0.65 * 480, places=3)

    def test_pinch_is_normalised_by_hand_size(self):
        near = hand_features(hand(scale=1.0), 640, 480)['pinch']
        far = hand_features(hand(scale=0.5), 640, 480)['pinch']   # same hand shape, half the size in the image
        self.assertAlmostEqual(near, far, places=6)
        # thumb-index gap 0.10 * 640 px = 64 px; wrist-to-middle-knuckle 0.20 * 480 px = 96 px
        self.assertAlmostEqual(near, 64 / 96, places=6)

    def test_closing_the_fingers_lowers_pinch(self):
        self.assertLess(hand_features(hand(pinch_gap=0.01), 640, 480)['pinch'],
                        hand_features(hand(pinch_gap=0.10), 640, 480)['pinch'])


class Tilt(unittest.TestCase):
    P = namedtuple('P', 'x y z')

    def tilt(self, knuckle):
        world = [self.P(0, 0, 0)] * 21
        world[9] = self.P(*knuckle)
        return hand_tilt(world)

    def test_fingers_up_ahead_down(self):
        self.assertAlmostEqual(self.tilt((0, -0.09, 0)), 90)    # y is down in MediaPipe, so up is -y
        self.assertAlmostEqual(self.tilt((0, 0, 0.09)), 0)      # pointing away from the camera
        self.assertAlmostEqual(self.tilt((0.09, 0, 0)), 0)      # pointing sideways
        self.assertAlmostEqual(self.tilt((0, 0.09, 0)), -90)
        self.assertAlmostEqual(self.tilt((0, -0.05, 0.05)), 45)


class Pairing(unittest.TestCase):
    def sample(self, t):
        return Sample(t=t, point=(1.0, 2.0), pinch=0.5)

    def test_samples_close_in_time_pair(self):
        self.assertTrue(paired(self.sample(10.000), self.sample(10.020), max_gap=0.030))

    def test_samples_far_apart_do_not_pair(self):
        self.assertFalse(paired(self.sample(10.000), self.sample(10.060), max_gap=0.030))

    def test_a_missing_hand_never_pairs(self):
        self.assertFalse(paired(None, self.sample(10.0), max_gap=0.030))
        self.assertFalse(paired(self.sample(10.0), None, max_gap=0.030))


if __name__ == '__main__':
    unittest.main()


class AtSameTime(unittest.TestCase):
    def s(self, t, x):
        return Sample(t, (x, 2 * x), 0.5)

    def test_the_newer_camera_is_moved_back_to_the_older_ones_moment(self):
        from hand_tracking import at_same_time
        a, b = at_same_time(None, self.s(10.03, 0), self.s(10.00, 100), self.s(10.06, 160))  # b moved 100 -> 160 in 60 ms
        self.assertEqual(a.t, b.t)
        self.assertAlmostEqual(b.t, 10.03)
        self.assertAlmostEqual(b.point[0], 130)
        self.assertAlmostEqual(b.point[1], 260)

    def test_works_whichever_camera_is_newer(self):
        from hand_tracking import at_same_time
        a, b = at_same_time(self.s(10.00, 100), self.s(10.06, 160), None, self.s(10.03, 0))
        self.assertAlmostEqual(a.point[0], 130)
        self.assertAlmostEqual(b.point[0], 0)

    def test_no_hand_in_one_camera(self):
        from hand_tracking import at_same_time
        self.assertIsNone(at_same_time(None, self.s(10.0, 0), None, None))

    def test_without_a_previous_sample_only_close_samples_pair(self):
        from hand_tracking import at_same_time
        self.assertIsNotNone(at_same_time(None, self.s(10.00, 0), None, self.s(10.02, 0), max_gap=0.03))
        self.assertIsNone(at_same_time(None, self.s(10.00, 0), None, self.s(10.08, 0), max_gap=0.03))

    def test_a_long_gap_between_samples_is_not_bridged(self):
        from hand_tracking import at_same_time
        self.assertIsNone(at_same_time(None, self.s(10.3, 0), self.s(10.0, 0), self.s(10.5, 0), max_gap=0.03, max_span=0.15))


class GrabberTest(unittest.TestCase):
    def test_keeps_only_the_newest_frame(self):
        import itertools
        import threading
        from hand_tracking import HandCamera

        frames = itertools.count()

        class Cap:  # a camera that sends frames 0, 1, 2, ... as fast as they are read
            def read(self):
                return True, next(frames)

        camera = HandCamera.__new__(HandCamera)  # no real camera or MediaPipe
        camera._cap, camera._running, camera._newest = Cap(), True, None
        grabber = threading.Thread(target=camera._grab, daemon=True)
        grabber.start()
        time.sleep(0.05)
        first = camera._newest[0]
        time.sleep(0.05)
        camera._running = False
        grabber.join()
        self.assertGreater(camera._newest[0], first)  # a slow reader always gets a fresh frame, not a queued one


class ChooseHand(unittest.TestCase):
    def test_the_hand_nearest_the_last_one_is_kept_else_the_largest(self):
        from hand_tracking import choose_hand
        hands = [Sample(0, (100, 100), 0.5, 40), Sample(0, (400, 300), 0.5, 90)]
        self.assertEqual(choose_hand(hands), 1)  # nothing to follow yet: the largest, nearest the camera
        self.assertEqual(choose_hand(hands, near=(110, 95)), 0)
        self.assertIsNone(choose_hand([]))
