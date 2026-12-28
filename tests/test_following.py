"""The following controller: hand position in, safe arm commands out. Uses a fake arm."""
import unittest

from following import Follower, pinch_to_gripper
from labvolt5250.arm import LimitError, limit_problem
from labvolt5250.kinematics import forward, racu_to_geometric

ARM_HOME = (303.62, 0.0, 732.12)  # tool point at the hard-home pose (see test_arm)
BOX = ((150, 500), (-300, 300), (300, 800))  # workspace in mm, arm frame
HAND_HOME = (10.0, 20.0, -250.0)  # wherever the hand happens to be when following starts


class FakeArm:
    def __init__(self, refuse=False):
        self.moves, self.refuse = [], refuse

    def get_cartesian(self):
        return ARM_HOME

    def get_position(self):
        return {'gripper': 2.0}  # wherever the gripper happens to be

    def move_to(self, angles, gripper=0.0, wait=True):
        if self.refuse:
            raise LimitError('outside limits')
        self.moves.append((angles, gripper, wait))

    def tool(self, index=-1):
        return forward(racu_to_geometric(self.moves[index][0]))


def moved(hand_delta):
    return tuple(h + d for h, d in zip(HAND_HOME, hand_delta))


class Following(unittest.TestCase):
    def follower(self, arm, **options):
        f = Follower(arm, workspace=BOX, smoothing=None, **options)
        f.start(HAND_HOME, t=0.0)
        return f

    def test_starting_does_not_move_the_arm(self):
        arm = FakeArm()
        f = self.follower(arm)
        self.assertEqual(f.update(HAND_HOME, t=1.0), 'held: target has not moved enough')
        self.assertEqual(arm.moves, [])

    def test_hand_displacement_becomes_the_same_tool_displacement(self):
        arm = FakeArm()
        self.assertEqual(self.follower(arm).update(moved((50, -30, 20)), t=1.0), 'sent')
        for got, expected in zip(arm.tool(), (353.62, -30.0, 752.12)):
            self.assertAlmostEqual(got, expected, delta=0.01)
        self.assertFalse(arm.moves[0][2], 'following must not block waiting for each move')
        self.assertEqual(arm.moves[0][0]['gripper_rotate'], 0)

    def test_axes_can_be_remapped_and_scaled(self):
        arm = FakeArm()
        swap_xy_half = ((0, 0.5, 0), (0.5, 0, 0), (0, 0, 0.5))
        self.follower(arm, hand_to_arm=swap_xy_half).update(moved((100, 40, 0)), t=1.0)
        for got, expected in zip(arm.tool(), (323.62, 50.0, 732.12)):
            self.assertAlmostEqual(got, expected, delta=0.01)

    def test_tracking_lost_holds_position(self):
        arm = FakeArm()
        self.assertEqual(self.follower(arm).update(None, t=1.0), 'held: tracking lost')
        self.assertEqual(arm.moves, [])

    def test_target_is_clamped_to_the_workspace(self):
        arm = FakeArm()
        self.follower(arm).update(moved((0, 5000, 0)), t=1.0)
        self.assertAlmostEqual(arm.tool()[1], 300.0, delta=0.01)

    def test_small_shake_sends_nothing(self):
        arm = FakeArm()
        f = self.follower(arm, min_step=5.0)
        for i in range(10):
            f.update(moved((2 if i % 2 else -2, 0, 0)), t=1.0 + i)
        self.assertEqual(arm.moves, [])

    def test_commands_are_rate_limited(self):
        arm = FakeArm()
        f = self.follower(arm, min_interval=0.2)
        self.assertEqual(f.update(moved((50, 0, 0)), t=1.00), 'sent')
        self.assertEqual(f.update(moved((100, 0, 0)), t=1.05), 'held: too soon after the last command')
        self.assertEqual(f.update(moved((100, 0, 0)), t=1.25), 'sent')
        self.assertEqual(len(arm.moves), 2)

    def test_unreachable_target_holds(self):
        arm = FakeArm()
        f = Follower(arm, workspace=((0, 2000), (-300, 300), (0, 2000)), smoothing=None)
        f.start(HAND_HOME, t=0.0)
        self.assertEqual(f.update(moved((1500, 0, 0)), t=1.0), 'held: target out of reach')
        self.assertEqual(arm.moves, [])

    def test_joint_limit_refusal_holds_and_keeps_following(self):
        arm = FakeArm(refuse=True)
        f = self.follower(arm)
        self.assertEqual(f.update(moved((50, 0, 0)), t=1.0), 'held: joint limit')
        arm.refuse = False
        self.assertEqual(f.update(moved((50, 0, 0)), t=2.0), 'sent')

    def test_holds_while_the_arm_is_still_moving(self):
        arm = FakeArm()
        arm.idle = lambda: False  # the RACU would drop a run sent now
        f = self.follower(arm)
        self.assertEqual(f.update(moved((50, 0, 0)), t=1.0), 'held: arm still moving')
        self.assertEqual(arm.moves, [])
        arm.idle = lambda: True
        self.assertEqual(f.update(moved((50, 0, 0)), t=2.0), 'sent')

    def test_smoothing_makes_the_arm_trail_a_sudden_jump(self):
        arm = FakeArm()
        f = Follower(arm, workspace=BOX, smoothing=(1.0, 0.0))
        f.start(HAND_HOME, t=0.0)
        f.update(moved((100, 0, 0)), t=1 / 30)
        self.assertLess(arm.tool()[0], ARM_HOME[0] + 50)

    def test_update_before_start_is_an_error(self):
        with self.assertRaises(RuntimeError):
            Follower(FakeArm(), workspace=BOX).update(HAND_HOME, t=0.0)

    def test_starting_with_the_arm_outside_the_fence_is_refused(self):
        arm = FakeArm()
        arm.get_cartesian = lambda: (ARM_HOME[0], ARM_HOME[1], 900.0)  # above the fence's top (800)
        f = Follower(arm, workspace=BOX, smoothing=None)
        with self.assertRaises(LimitError):  # else the first move would jump the arm onto the fence in one go
            f.start(HAND_HOME, t=0.0)
        with self.assertRaises(RuntimeError):  # and it did not start
            f.update(moved((0, 0, 50)), t=1.0)
        self.assertEqual(arm.moves, [])


PINCH = (0.2, 1.0)  # made-up hand ratios, closed and open
GRIP = (0.0, 5.0)   # made-up gripper units, closed and open


class Gripper(unittest.TestCase):
    def follower(self, arm, **options):
        f = Follower(arm, workspace=BOX, smoothing=None, pinch_range=PINCH, gripper_range=GRIP, **options)
        f.start(HAND_HOME, t=0.0, pinch=0.6)
        return f

    def test_pinch_maps_linearly_and_clamps(self):
        self.assertEqual(pinch_to_gripper(0.2, PINCH, GRIP), 0.0)
        self.assertAlmostEqual(pinch_to_gripper(0.6, PINCH, GRIP), 2.5)
        self.assertEqual(pinch_to_gripper(1.0, PINCH, GRIP), 5.0)
        self.assertEqual(pinch_to_gripper(3.0, PINCH, GRIP), 5.0)
        self.assertEqual(pinch_to_gripper(-1.0, PINCH, GRIP), 0.0)

    def test_closing_the_hand_closes_the_gripper_with_the_arm_still(self):
        arm = FakeArm()
        self.assertEqual(self.follower(arm).update(HAND_HOME, t=1.0, pinch=0.2), 'sent')
        angles, gripper, _ = arm.moves[0]
        self.assertEqual(gripper, 0.0)
        for got, expected in zip(arm.tool(), ARM_HOME):
            self.assertAlmostEqual(got, expected, delta=0.01)

    def test_moving_the_hand_also_sends_its_openness(self):
        arm = FakeArm()
        self.follower(arm).update(moved((50, 0, 0)), t=1.0, pinch=1.0)
        self.assertEqual(arm.moves[0][1], 5.0)

    def test_a_small_change_in_openness_sends_nothing(self):
        arm = FakeArm()
        f = self.follower(arm)
        f.update(HAND_HOME, t=1.0, pinch=1.0)  # gripper 5.0
        self.assertEqual(f.update(HAND_HOME, t=2.0, pinch=0.98), 'held: target has not moved enough')  # 0.125 < 5 % of 5
        self.assertEqual(len(arm.moves), 1)

    def test_gripper_changes_are_rate_limited_too(self):
        arm = FakeArm()
        f = self.follower(arm)
        f.update(HAND_HOME, t=1.0, pinch=1.0)
        self.assertEqual(f.update(HAND_HOME, t=1.05, pinch=0.2), 'held: too soon after the last command')

    def test_hand_not_seen_keeps_the_gripper_where_it_was(self):
        arm = FakeArm()
        f = self.follower(arm)
        f.update(HAND_HOME, t=1.0, pinch=1.0)
        f.update(moved((50, 0, 0)), t=2.0, pinch=None)
        self.assertEqual(arm.moves[-1][1], 5.0)

    def test_without_measured_ranges_the_gripper_holds_its_opening(self):
        arm = FakeArm()
        f = Follower(arm, workspace=BOX, smoothing=None)  # gripper range not measured yet
        f.start(HAND_HOME, t=0.0)
        self.assertFalse(f.drives_gripper)
        self.assertEqual(f.update(HAND_HOME, t=1.0, pinch=0.2), 'held: target has not moved enough')
        f.update(moved((50, 0, 0)), t=2.0, pinch=0.2)
        self.assertEqual(arm.moves[-1][1], 2.0, 'must keep the opening read at start, not send 0')



class Wrist(unittest.TestCase):
    """The tool pitch follows how far the hand has bent since following started (hand_tracking.hand_tilt)."""

    def follower(self, arm, **options):
        f = Follower(arm, workspace=BOX, smoothing=None, **options)
        f.start(HAND_HOME, t=0.0, tilt=10.0)  # FakeArm reports no wrist angle, so the pitch at start is 0
        return f

    def test_bending_the_hand_tilts_the_tool_with_the_tool_point_still(self):
        arm = FakeArm()
        self.assertEqual(self.follower(arm).update(HAND_HOME, t=1.0, tilt=40.0), 'sent')
        self.assertAlmostEqual(arm.moves[0][0]['wrist'], 30.0, places=6)  # RACU wrist = pitch above horizontal
        for got, expected in zip(arm.tool(), ARM_HOME):
            self.assertAlmostEqual(got, expected, delta=0.01)

    def test_a_small_bend_sends_nothing(self):
        arm = FakeArm()
        self.assertEqual(self.follower(arm).update(HAND_HOME, t=1.0, tilt=12.0), 'held: target has not moved enough')

    def test_a_bend_past_the_wrist_range_is_clamped_to_it(self):
        arm = FakeArm()
        self.assertEqual(self.follower(arm, wrist_range=(-20.0, 20.0)).update(HAND_HOME, t=1.0, tilt=90.0), 'sent')
        angles = arm.moves[0][0]
        self.assertLessEqual(angles['wrist'] - angles['elbow'], 20.0 + 1e-6)
        self.assertGreater(angles['wrist'] - angles['elbow'], 19.0)  # pushed to the end stop, not left level


# settings.LIMITS on 2026-11-27 (measured ends, 5 + 3 degrees off each), copied so the tests do not move with settings.py
LIMITS = {'base': (-149.5, 142.1), 'shoulder': (-20.9, 113.7), 'elbow_vs_upper_arm': (-115.6, 114.8),
          'elbow': (-139.5, 231.5), 'wrist_vs_forearm': (-77.5, 66.0), 'wrist': (-220.0, 300.5),
          'gripper_rotate': (-7, 7), 'gripper': (0.0, 5.5)}


class LimitedArm(FakeArm):
    """Refuses a move outside its limits, as Arm.move_to does, and reports the hard-home pose (ARM_HOME) like the arm."""
    limits = LIMITS

    def get_position(self):
        return {'base': 0.0, 'shoulder': 105.0, 'elbow': 0.0, 'wrist': 0.0, 'gripper_rotate': 0.0, 'gripper': 2.0}

    def move_to(self, angles, gripper=0.0, wait=True):
        problem = limit_problem(angles, self.limits)
        if problem:
            raise LimitError(problem)
        super().move_to(angles, gripper, wait)


def to(target):
    """Hand position that asks for this tool point (identity hand_to_arm, start at ARM_HOME)."""
    return moved(tuple(t - a for t, a in zip(target, ARM_HOME)))


class PitchSearch(unittest.TestCase):
    """Method B (ik_method='search'): a pitch that cannot reach the target is replaced by the nearest one that can."""
    NEEDS_PITCH = (500.0, 0.0, 400.0)  # at pitch 0 the elbow bends past its stop; inside the limits from -6 deg
    UNREACHABLE = (250.0, 0.0, 350.0)  # no pitch reaches it

    def follower(self, method, arm=None):
        f = Follower(arm or LimitedArm(), workspace=BOX, smoothing=None, ik_method=method)
        f.start(HAND_HOME, t=0.0)
        return f

    def test_hold_keeps_the_arm_still_where_search_reaches_with_another_pitch(self):
        self.assertEqual(self.follower('hold').update(to(self.NEEDS_PITCH), t=1.0), 'held: joint limit')
        arm = LimitedArm()
        self.assertEqual(self.follower('search', arm).update(to(self.NEEDS_PITCH), t=1.0), 'sent')
        for got, expected in zip(arm.tool(), self.NEEDS_PITCH):
            self.assertAlmostEqual(got, expected, delta=0.01)
        self.assertAlmostEqual(arm.moves[0][0]['wrist'], -6.0)  # the nearest pitch, in 1 degree steps

    def test_a_pitch_that_works_is_sent_unchanged(self):
        arm = LimitedArm()
        self.follower('search', arm).update(to((400.0, 50.0, 700.0)), t=1.0)
        self.assertAlmostEqual(arm.moves[0][0]['wrist'], 0.0)

    def test_without_a_tilt_the_pitch_returns_once_it_can(self):
        arm = LimitedArm()
        f = self.follower('search', arm)
        f.update(to(self.NEEDS_PITCH), t=1.0)
        self.assertEqual(f.update(to((400.0, 0.0, 700.0)), t=2.0), 'sent')
        self.assertAlmostEqual(arm.moves[-1][0]['wrist'], 0.0)

    def test_a_target_no_pitch_reaches_is_held(self):
        self.assertEqual(self.follower('search').update(to(self.UNREACHABLE), t=1.0), 'held: target out of reach')

    def test_an_unknown_method_is_refused(self):
        with self.assertRaises(ValueError):
            Follower(LimitedArm(), workspace=BOX, ik_method='fuzzy')



class Optimiser(unittest.TestCase):
    """Method C (ik_method='sqp'): the paper's SQP finds the pitch nearest the one asked for, without 1 degree steps."""

    def follower(self, arm=None):
        f = Follower(arm or LimitedArm(), workspace=BOX, smoothing=None, ik_method='sqp')
        f.start(HAND_HOME, t=0.0)
        return f

    def test_reaches_where_the_pitch_asked_for_cannot(self):
        arm = LimitedArm()
        self.assertEqual(self.follower(arm).update(to(PitchSearch.NEEDS_PITCH), t=1.0), 'sent')
        for got, expected in zip(arm.tool(), PitchSearch.NEEDS_PITCH):
            self.assertAlmostEqual(got, expected, delta=0.5)
        self.assertTrue(-6.0 <= arm.moves[0][0]['wrist'] <= -5.0)  # method B's -6, without the 1 degree step

    def test_a_pitch_that_works_is_kept(self):
        arm = LimitedArm()
        self.follower(arm).update(to((400.0, 50.0, 700.0)), t=1.0)
        self.assertAlmostEqual(arm.moves[0][0]['wrist'], 0.0, places=2)

    def test_a_target_no_pitch_reaches_is_held(self):
        self.assertEqual(self.follower().update(to(PitchSearch.UNREACHABLE), t=1.0), 'held: target out of reach')

    def test_it_starts_from_the_angles_last_sent(self):
        f = self.follower()
        self.assertEqual(f._sqp_start(None, 0), (105.0, 0.0, 0.0))  # nothing sent yet: the pose read at start
        f.update(to((400.0, 50.0, 700.0)), t=1.0)
        sent = f._angles_sent
        self.assertEqual(f._sqp_start(None, 0), (sent['shoulder'], sent['elbow'], sent['wrist']))

    def test_the_start_matters(self):  # the paper's point: from all zeros SQP stops short of this reachable point
        f = self.follower()
        f._sqp_start = lambda target, pitch: (0.0, 0.0, 0.0)
        with self.assertRaises(ValueError):
            f._sqp(PitchSearch.NEEDS_PITCH, 0.0)


if __name__ == '__main__':
    unittest.main()
