"""settings.py: the phantom margin keeps every move a few degrees inside the measured limits."""
import unittest

import settings
from labvolt5250.arm import Arm, LimitError
from tests.test_arm import FakeSerial


class PhantomMargin(unittest.TestCase):
    def test_every_range_stays_open(self):
        for name, (low, high) in settings.LIMITS.items():
            self.assertLess(low, high, name)

    def test_the_gripper_opening_is_not_shrunk(self):  # it is in gripper units, not degrees
        self.assertEqual(settings.LIMITS['gripper'], (0.0, 5.5))

    def test_a_move_inside_the_old_limit_but_in_the_margin_sends_nothing(self):
        low = settings.LIMITS['base'][0]
        target = {'base': low - settings.PHANTOM_MARGIN / 2, 'shoulder': 105, 'elbow': 105, 'wrist': 105, 'gripper_rotate': 0}
        fake = FakeSerial({})
        with self.assertRaises(LimitError):
            Arm(fake, limits=settings.LIMITS).move_to(target, wait=False)
        self.assertEqual(fake.sent, [])


if __name__ == '__main__':
    unittest.main()
