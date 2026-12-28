"""Single-camera hand position: palm centre and apparent hand size -> mm in the camera frame."""
import unittest

from follow_single import hand_position, held_depth, inside
from hand_tracking import Sample


class HandPosition(unittest.TestCase):
    def test_centred_hand_is_on_the_camera_axis(self):
        x, y, z = hand_position(Sample(0.0, (640, 360), 1.0, size=100), 1280, 720)
        self.assertAlmostEqual(x, 0)
        self.assertAlmostEqual(y, 0)
        self.assertGreater(z, 0)

    def test_a_hand_twice_as_big_is_twice_as_close(self):
        far = hand_position(Sample(0.0, (640, 360), 1.0, size=100), 1280, 720)[2]
        near = hand_position(Sample(0.0, (640, 360), 1.0, size=200), 1280, 720)[2]
        self.assertAlmostEqual(far, 2 * near)

    def test_image_offset_scales_with_depth(self):
        # 60 deg field of view: the image edge is tan(30 deg) * depth to the side
        x, _, z = hand_position(Sample(0.0, (1280, 360), 1.0, size=100), 1280, 720, fov_deg=60)
        self.assertAlmostEqual(x / z, 0.57735, places=4)

    def test_closed_hand_keeps_the_last_open_depth(self):
        hand, depth = held_depth((10, 20, 400), 1.0, None)  # open: depth taken from the hand
        self.assertEqual((hand, depth), ((10, 20, 400), 400))
        hand, depth = held_depth((15, 25, 580), 0.15, depth)  # closed: looks further away, depth held
        self.assertEqual((hand, depth), ((15, 25, 400), 400))
        self.assertEqual(held_depth(None, None, 400), (None, 400))

    def test_inside_the_fence(self):
        box = ((200, 450), (-200, 200), (450, 800))
        self.assertTrue(inside((303.6, 0, 732.1), box))
        self.assertFalse(inside((303.6, 0, 900), box))


if __name__ == '__main__':
    unittest.main()
