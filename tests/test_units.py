"""Degrees <-> RACU counts. Expected values are worked by hand from OSRI (CIT2017) Eqs. 1-5."""
import unittest

from labvolt5250.units import counts_to_degrees, degrees_to_counts


class UnitConversion(unittest.TestCase):
    def test_home_pose_is_all_zero_counts(self):
        # Observed 2026-11-15: after hard home, `Get POS` reads 0 for every joint.
        # OSRI gives the home pose as shoulder 105 deg, the others 0 deg.
        home = {'base': 0, 'shoulder': 105, 'elbow': 0, 'wrist': 0, 'gripper_rotate': 0}
        for joint, deg in home.items():
            self.assertEqual(degrees_to_counts(joint, deg), 0, joint)

    def test_degrees_to_counts_worked_examples(self):
        self.assertEqual(degrees_to_counts('base', 90), 60000)             # 90 * 666.667
        self.assertEqual(degrees_to_counts('shoulder', 90), -10000)        # (90 - 105) / 0.0015
        self.assertEqual(degrees_to_counts('elbow', 90), -60000)           # -90 * 666.66667
        self.assertEqual(degrees_to_counts('wrist', 90), -52972)           # -90 / 0.001699
        self.assertEqual(degrees_to_counts('gripper_rotate', 180), 94500)  # 180 * 525

    def test_counts_to_degrees_worked_examples(self):
        self.assertAlmostEqual(counts_to_degrees('base', 60000), 90.0, places=3)
        self.assertAlmostEqual(counts_to_degrees('shoulder', -10000), 90.0, places=3)
        self.assertAlmostEqual(counts_to_degrees('elbow', -60000), 90.0, places=3)
        self.assertAlmostEqual(counts_to_degrees('wrist', -52972), 90.0, places=2)
        self.assertAlmostEqual(counts_to_degrees('gripper_rotate', 94500), 180.0, places=3)

    def test_unknown_joint_is_rejected(self):
        with self.assertRaises(ValueError):
            degrees_to_counts('gripper', 10)  # OSRI gives no equation for the gripper


if __name__ == '__main__':
    unittest.main()
