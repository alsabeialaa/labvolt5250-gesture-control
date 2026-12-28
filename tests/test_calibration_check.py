import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import calibration_check as cc  # noqa: E402

# A camera layout: rows are the arm's forward, left, up in the board frame (an exact rotation, det +1)
TRUE = np.array([[0.0, -0.6, -0.8], [-1.0, 0.0, 0.0], [0.0, 0.8, -0.6]])


def samples(rows=TRUE, move=150.0, still=None, noise=0.5, n=10):
    """What a careful person gives: still, 15 cm along each arm axis and back, a few samples at the end of each phase."""
    rng = np.random.default_rng(1)
    start = np.array([0.0, 50.0, 400.0])
    rows = np.asarray(rows, float)
    at = {'hold': start, 'forward': start + move * rows[0], 'back1': start, 'left': start + move * rows[1],
          'back2': start, 'up': start + move * rows[2]}
    spread = {name: noise for name in at} | ({'hold': still} if still else {})
    return {name: [tuple(p + rng.normal(0, spread[name], 3)) for _ in range(n)] for name, p in at.items()}


def run(s=None, loops=100, seen=None, disagree=0, disagree_px=()):
    return cc.directions(samples() if s is None else s, loops, seen or {'front': loops, 'overhead': loops}, disagree, list(disagree_px))


def codes(result):
    return [p['code'] for p in result['problems']]


class Directions(unittest.TestCase):
    def test_a_good_check_gives_back_the_true_rotation(self):
        result = run()
        self.assertEqual(codes(result), [])
        np.testing.assert_allclose(result['rotation'], TRUE, atol=0.01)
        self.assertAlmostEqual(np.linalg.det(result['rotation']), 1.0, places=3)

    def test_measured_rows_are_made_an_exact_rotation(self):
        crooked = TRUE + np.array([[0.05, 0, 0], [0, 0.08, 0], [0.0, 0, 0.06]])
        rotation, angles, det = cc.orthonormal(crooked)
        np.testing.assert_allclose(rotation @ rotation.T, np.eye(3), atol=1e-9)
        self.assertGreater(det, 0)
        self.assertGreater(min(angles), 80)

    def test_the_forward_row_gets_the_gain(self):
        m = np.array(cc.with_gain(TRUE, 1.5))
        self.assertAlmostEqual(np.linalg.norm(m[0]), 1.5, places=3)
        self.assertAlmostEqual(np.linalg.norm(m[1]), 1.0, places=3)

    def test_a_short_move_is_not_registered(self):
        s = samples()
        s['left'] = list(s['back1'])  # the hand never went left
        result = run(s)
        self.assertEqual(codes(result), ['short_move'])
        self.assertIn('left move', result['problems'][0]['message'])
        self.assertIsNone(result['rotation'])

    def test_directions_too_close_together_are_inconsistent(self):
        bent = TRUE.copy()
        bent[1] = (TRUE[0] + 0.3 * TRUE[1]) / np.linalg.norm(TRUE[0] + 0.3 * TRUE[1])  # "left" nearly along "forward"
        result = run(samples(bent))
        self.assertEqual(codes(result), ['inconsistent'])
        self.assertIsNone(result['rotation'])

    def test_a_mirror_image_is_inconsistent(self):
        mirrored = TRUE * np.array([[1], [-1], [1]])  # left and right swapped: det -1
        result = run(samples(mirrored))
        self.assertEqual(codes(result), ['inconsistent'])
        self.assertIn('mirror', result['problems'][0]['message'])

    def test_disagreeing_views_mean_a_poor_lock(self):
        result = run(disagree=30, disagree_px=(25, 108, 190))
        self.assertEqual(codes(result), ['views_disagree'])
        self.assertIn('108 px', result['problems'][0]['message'])
        self.assertIsNone(result['rotation'])
        self.assertEqual(codes(run(disagree=15, disagree_px=(30,))), [])  # 15 % is tolerated

    def test_a_camera_that_loses_the_hand_should_be_aimed(self):
        result = run(seen={'front': 100, 'overhead': 60})
        self.assertEqual(codes(result), ['hand_out_of_view'])
        self.assertIn('overhead camera saw the hand only 60 %', result['problems'][0]['message'])

    def test_jitter_is_a_warning_only(self):
        result = run(samples(still=6.0))
        self.assertEqual(codes(result), ['jitter'])
        self.assertFalse(result['problems'][0]['blocking'])
        self.assertIsNotNone(result['rotation'])

    def test_a_phase_without_positions_is_named(self):
        s = samples()
        s['up'] = []
        result = run(s)
        self.assertEqual(codes(result), ['no_position'])
        self.assertIn('up', result['problems'][0]['message'])


class Timing(unittest.TestCase):
    def test_phases_follow_the_script_and_keep_the_settled_second(self):
        check = cc.DirectionCheck(start=0.0)
        self.assertEqual(check.phase(1.0)[0], -1)  # getting ready
        t, s = 0.0, samples(n=1)
        while check.phase(t)[0] < len(cc.PHASES):
            i, name, _, _ = check.phase(t)
            check.feed(t, s[name][0] if i >= 0 else None, None, front_t=t, overhead_t=t)
            t += 0.05
        self.assertAlmostEqual(t, cc.GET_READY + sum(p[2] for p in cc.PHASES), delta=0.06)
        self.assertTrue(all(18 <= len(v) <= 22 for v in check.samples.values()), check.samples)  # the last second at 20 a second
        self.assertEqual(codes(check.finish()), [])

    def test_disagreements_and_missing_cameras_are_counted(self):
        check = cc.DirectionCheck(start=-cc.GET_READY)
        check.feed(0.1, None, 'views disagree (42 px)', front_t=0.1, overhead_t=None)
        self.assertEqual((check.loops, check.disagree, check.disagree_px), (1, 1, [42]))
        self.assertEqual(check.seen, {'front': 1, 'overhead': 0})


class Lenses(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.file = Path(self.folder.name) / 'front.npz'

    def tearDown(self):
        self.folder.cleanup()

    def test_a_missing_lens_file_says_how_to_make_it(self):
        p = cc.lens_problem(self.file)
        self.assertEqual(p['code'], 'lens_missing')
        self.assertIn('calibrate_camera.py', p['message'])

    def test_the_lens_must_match_the_picture_size(self):
        np.savez(self.file, K=np.eye(3), dist=np.zeros(5), rms=0.4, size=(1280, 720))
        self.assertEqual(cc.lens_problem(self.file)['code'], 'lens_size')
        np.savez(self.file, K=np.eye(3), dist=np.zeros(5), rms=0.4, size=(640, 480))
        self.assertIsNone(cc.lens_problem(self.file))

    def test_a_rough_lens_calibration_is_a_warning(self):
        np.savez(self.file, K=np.eye(3), dist=np.zeros(5), rms=1.7, size=(640, 480))
        p = cc.lens_problem(self.file)
        self.assertEqual((p['code'], p['blocking']), ('lens_rough', False))


class Lock(unittest.TestCase):
    def test_board_not_seen(self):
        text = cc.lock_advice('board not visible to: overhead')
        self.assertIn('overhead camera', text)
        self.assertIn('Tilt the board toward that camera', text)

    def test_too_few_corners(self):
        text = cc.lock_advice('the front camera sees only 7 of the 24 board corners (needs 12); show it the whole board, less edge-on')
        self.assertIn('only 7', text)
        self.assertIn('fills more of the picture', text)

    def test_poor_fit(self):
        self.assertIn('Hold the board still', cc.lock_advice('the board fits poorly in the view of the front camera (3.1 px)'))


class Saving(unittest.TestCase):
    def test_saved_directions_load_only_with_the_same_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            lock, out = Path(folder) / 'lock.npz', Path(folder) / 'hand_to_arm.json'
            lock.write_bytes(b'lock one')
            cc.save_directions(out, run(), lock, forward_gain=1.0)
            rows, source = cc.load_hand_to_arm(out, lock, default='settings')
            np.testing.assert_allclose(rows, TRUE, atol=0.01)
            self.assertEqual(source, 'hand_to_arm.json')
            lock.write_bytes(b'lock two')  # the cameras were locked again since
            self.assertEqual(cc.load_hand_to_arm(out, lock, default='settings')[0], 'settings')

    def test_a_blocked_result_is_not_saved(self):
        s = samples()
        s['up'] = []
        with self.assertRaises(ValueError):
            cc.save_directions('unused.json', run(s), 'unused.npz')


if __name__ == '__main__':
    unittest.main()


class MovedBar(unittest.TestCase):
    def test_the_distance_from_the_held_start_is_live(self):
        from calibration_check import DirectionCheck, GET_READY
        check = DirectionCheck(0.0)
        check.feed(GET_READY + 0.1, (0.0, 0.0, 400.0), None)  # holding still: the start
        self.assertAlmostEqual(check.moved_mm, 0.0)
        check.feed(GET_READY + 3.5, (0.0, 120.0, 400.0), None)  # forward phase: 12 cm away
        self.assertAlmostEqual(check.moved_mm, 120.0)
