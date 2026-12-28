"""Forward and inverse kinematics of the 5250.

The independent check is the worked example in Al-Tameemi & Hadi (2014), Table 2 and
Eq. 39: DH angles (45, 30, 30, 45) give the tool at (0.4165, 0.4165, 0.8080) m, which
the authors also measured on the physical arm as (0.415, 0.415, 0.804) m.
Their theta4 = 45 deg is wrist = -45 deg here (their frame 4 carries a 90 deg offset).
"""
import unittest

from labvolt5250.kinematics import OSRI_LINKS, PAPER_2014_LINKS, forward, geometric_to_racu, inverse, racu_to_geometric

PAPER_ANGLES = {'base': 45, 'shoulder': 30, 'elbow': 30, 'wrist': -45}
PAPER_TOOL_MM = (416.5, 416.5, 808.0)


class Forward(unittest.TestCase):
    def test_reproduces_published_worked_example(self):
        for got, expected in zip(forward(PAPER_ANGLES, PAPER_2014_LINKS), PAPER_TOOL_MM):
            self.assertAlmostEqual(got, expected, delta=0.1)

    def test_arm_stretched_out_horizontally(self):
        # Every link in line: reach = 380 + 230 + 150, height = base height 380.
        x, y, z = forward({'base': 0, 'shoulder': 0, 'elbow': 0, 'wrist': 0}, PAPER_2014_LINKS)
        self.assertAlmostEqual(x, 760.0)
        self.assertAlmostEqual(y, 0.0)
        self.assertAlmostEqual(z, 380.0)

    def test_arm_pointing_straight_up(self):
        x, y, z = forward({'base': 0, 'shoulder': 90, 'elbow': 0, 'wrist': 0}, PAPER_2014_LINKS)
        self.assertAlmostEqual(x, 0.0)
        self.assertAlmostEqual(z, 380.0 + 760.0)


class Inverse(unittest.TestCase):
    def test_recovers_published_worked_example(self):
        # Tool pitch = shoulder + elbow + wrist = 15 deg; the paper's pose bends the elbow upward.
        angles = inverse(*PAPER_TOOL_MM, pitch=15, elbow_up=False, links=PAPER_2014_LINKS)
        for joint, expected in PAPER_ANGLES.items():
            self.assertAlmostEqual(angles[joint], expected, delta=0.05, msg=joint)

    def test_round_trip_over_the_workspace(self):
        for target in [(350, 0, 200), (300, -200, 400), (450, 150, 100), (200, 200, 600)]:
            for pitch in (0, -45, -90):
                for elbow_up in (True, False):
                    angles = inverse(*target, pitch=pitch, elbow_up=elbow_up)
                    for got, expected in zip(forward(angles), target):
                        self.assertAlmostEqual(got, expected, places=6, msg=(target, pitch, elbow_up))
                    self.assertAlmostEqual(angles['shoulder'] + angles['elbow'] + angles['wrist'], pitch)

    def test_elbow_up_puts_the_elbow_above_the_wrist_line(self):
        up = inverse(350, 0, 300, pitch=0, elbow_up=True)
        down = inverse(350, 0, 300, pitch=0, elbow_up=False)
        self.assertGreater(up['shoulder'], down['shoulder'])

    def test_out_of_reach_is_an_error_not_a_guess(self):
        with self.assertRaises(ValueError):
            inverse(900, 0, 380, pitch=0, links=PAPER_2014_LINKS)      # beyond full stretch (760 mm)
        with self.assertRaises(ValueError):
            inverse(160, 0, 380, pitch=0, links=PAPER_2014_LINKS)      # too close: links cannot fold that far


class RacuAngles(unittest.TestCase):
    """The RACU reports each link's angle from horizontal (Get_Cart_Robot.m); the model uses joint-relative angles."""

    def test_home_pose_matches_osri_get_cart_robot(self):
        # Hand-worked: R = 360.4 cos105 + 228.5 + 165.4 + 3 = 303.62, Z = 384 + 360.4 sin105 = 732.12
        home = {'base': 0, 'shoulder': 105, 'elbow': 0, 'wrist': 0}
        x, y, z = forward(racu_to_geometric(home), OSRI_LINKS)
        self.assertAlmostEqual(x, 303.62, delta=0.01)
        self.assertAlmostEqual(z, 732.12, delta=0.01)

    def test_relative_angles_are_differences_of_absolute_ones(self):
        geometric = racu_to_geometric({'base': 10, 'shoulder': 60, 'elbow': -20, 'wrist': -90})
        self.assertEqual(geometric, {'base': 10, 'shoulder': 60, 'elbow': -80, 'wrist': -70})

    def test_conversion_round_trips(self):
        racu = {'base': 10, 'shoulder': 60, 'elbow': -20, 'wrist': -90}
        self.assertEqual(geometric_to_racu(racu_to_geometric(racu)), racu)


if __name__ == '__main__':
    unittest.main()
