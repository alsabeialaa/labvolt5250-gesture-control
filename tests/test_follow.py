"""The step that turns two cameras' hand samples into one 3D position. Synthetic cameras; no hardware."""
import unittest

import numpy as np

import vision3d
from follow import locate
from hand_tracking import Sample
from test_vision3d import K, look_at, project

FRONT = look_at((0, -900, 300), (0, 0, 300), down=(0, 0, -1))
OVERHEAD = look_at((0, 0, 1500), (0, 0, 0), down=(0, 1, 0))
NO_DISTORTION = np.zeros(5)
CALIBRATION = {
    'front': (K, NO_DISTORTION, vision3d.projection_matrix(K, *FRONT)),
    'overhead': (K, NO_DISTORTION, vision3d.projection_matrix(K, *OVERHEAD)),
}
HAND = (120.0, 50.0, 280.0)


def sample(view, t, shift=(0, 0)):
    return Sample(t=t, point=tuple(project(*view, HAND) + shift), pinch=0.5)


class Locate(unittest.TestCase):
    def test_two_agreeing_views_give_the_hand_position(self):
        xyz, reason = locate(sample(FRONT, 5.000), sample(OVERHEAD, 5.010), CALIBRATION)
        np.testing.assert_allclose(xyz, HAND, atol=0.01)
        self.assertIsNone(reason)

    def test_hand_missing_from_one_camera(self):
        xyz, reason = locate(sample(FRONT, 5.0), None, CALIBRATION)
        self.assertIsNone(xyz)
        self.assertEqual(reason, 'hand not seen by both cameras at the same moment')

    def test_samples_too_far_apart_in_time(self):
        xyz, reason = locate(sample(FRONT, 5.0), sample(OVERHEAD, 5.2), CALIBRATION)
        self.assertIsNone(xyz)
        self.assertEqual(reason, 'hand not seen by both cameras at the same moment')

    def test_views_that_disagree_are_dropped(self):
        xyz, reason = locate(sample(FRONT, 5.0), sample(OVERHEAD, 5.0, shift=(40, 0)), CALIBRATION)
        self.assertIsNone(xyz)
        self.assertIn('views disagree', reason)


class Recording(unittest.TestCase):
    def test_timed_arm_notes_when_a_command_was_sent_and_passes_everything_else_through(self):
        from follow import DryRunArm, TimedArm
        arm = TimedArm(DryRunArm())
        self.assertIsNone(arm.sent_at)
        arm.move_to({'base': 0})
        self.assertIsNotNone(arm.sent_at)
        self.assertEqual(arm.get_cartesian(), DryRunArm().get_cartesian())

    def test_row_has_every_field_and_blanks_what_is_missing(self):
        from follow import RECORD_FIELDS, record_row
        row = record_row(10.0, sample(FRONT, 9.95), None, (1.0, 2.0, 3.0), 'sent', 10.02)
        self.assertEqual(tuple(row), RECORD_FIELDS)
        self.assertEqual((row['front_t'], row['overhead_t'], row['x'], row['sent_t']), ('9.9500', '', '1.00', '10.0200'))
        self.assertEqual(record_row(10.0, None, None, None, 'held', None)['z'], '')


if __name__ == '__main__':
    unittest.main()


class LockCameras(unittest.TestCase):
    centre = (133, 95, 0)

    def frames(self, keep_rows=None):
        """BGR pictures of the board from two angles; keep_rows blanks all but those picture rows of the overhead view."""
        import cv2
        from test_vision3d import render_board
        views = {'front': look_at((400, 95, -600), self.centre, down=(0, 1, 0)),
                 'overhead': look_at((-150, 300, -650), self.centre, down=(0, 1, 0))}
        frames = {name: cv2.cvtColor(render_board(*view), cv2.COLOR_GRAY2BGR) for name, view in views.items()}
        if keep_rows:
            frames['overhead'][: keep_rows[0]] = 255
            frames['overhead'][keep_rows[1]:] = 255
        return views, frames

    def test_good_views_lock_each_camera_where_it_is(self):
        from follow import lock_cameras
        views, frames = self.frames()
        locked, problem = lock_cameras(frames, {name: (K, NO_DISTORTION) for name in frames}, use_saved=False)
        self.assertIsNone(problem)
        for name, (R, t) in views.items():
            np.testing.assert_allclose(vision3d.camera_centre(K, locked[name][2]), -R.T @ t, atol=5)

    def test_a_sliver_of_the_board_is_refused(self):
        from follow import lock_cameras
        import vision3d as v
        _, frames = self.frames(keep_rows=(200, 262))
        seen = v.detect_board(__import__('cv2').cvtColor(frames['overhead'], __import__('cv2').COLOR_BGR2GRAY))
        self.assertTrue(seen is None or len(seen.ids) < 12, 'the test picture should show only part of the board')
        locked, problem = lock_cameras(frames, {name: (K, NO_DISTORTION) for name in frames}, use_saved=False)
        self.assertIsNone(locked)
        self.assertIn('overhead', problem)


class MatchHands(unittest.TestCase):
    """30 Nov: the overhead camera followed the hand on the keyboard while the front one followed the operator's."""

    def test_the_pair_whose_views_agree_is_chosen(self):
        from follow import match_hands
        other = Sample(t=5.0, point=tuple(project(*OVERHEAD, (-250.0, 300.0, 0.0))), pinch=0.5)  # a hand on the keyboard
        self.assertEqual(match_hands([sample(FRONT, 5.0)], [other, sample(OVERHEAD, 5.0)], CALIBRATION), (0, 1))

    def test_no_pair_agreeing_gives_none(self):
        from follow import match_hands
        self.assertIsNone(match_hands([sample(FRONT, 5.0)], [sample(OVERHEAD, 5.0, shift=(60, 0))], CALIBRATION))
