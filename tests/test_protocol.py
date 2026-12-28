"""Reply parsing and command building. Reply lines are copied from the real RACU (2026-11-15)."""
import unittest

from labvolt5250.protocol import parse_line, run_command


class ParseRealReplies(unittest.TestCase):
    def test_simple_replies(self):
        self.assertEqual(parse_line('>OK').kind, 'ok')
        self.assertEqual(parse_line('>ESTOP').kind, 'estop')
        self.assertEqual(parse_line('>BUSY').kind, 'busy')
        self.assertEqual(parse_line('>END').kind, 'end')

    def test_replies_handled_by_the_osri_matlab_library(self):
        # Spellings from Wait_For_Robot.m; not yet seen on our arm.
        self.assertEqual(parse_line('>ERR').kind, 'err')
        self.assertEqual(parse_line('>LIMIT').kind, 'limit')
        self.assertEqual(parse_line('>GRIP_OBJECT').kind, 'grip_object')

    def test_spellings_from_the_osri_paper_text(self):
        self.assertEqual(parse_line('BSY').kind, 'busy')
        self.assertEqual(parse_line('ERR').kind, 'err')

    def test_homing_step(self):
        reply = parse_line('>STEP 14')
        self.assertEqual((reply.kind, reply.values), ('step', (14,)))

    def test_status_line(self):
        reply = parse_line('? 1 1 0 0 0 0 0 16 75 0 2 6976 -3257 2118 0 0 0 0 253 0 0 0')
        self.assertEqual(reply.kind, 'status')
        self.assertEqual(len(reply.values), 22)
        self.assertEqual(reply.values[11:14], (6976, -3257, 2118))

    def test_position_line_with_trailing_space(self):
        reply = parse_line('P 0 0 0 0 0 1 0 0 \n')
        self.assertEqual((reply.kind, reply.values), ('position', (0, 0, 0, 0, 0, 1, 0, 0)))

    def test_garbage_is_unknown_not_an_exception(self):
        self.assertEqual(parse_line('P 12 x 9').kind, 'unknown')
        self.assertEqual(parse_line('hello').kind, 'unknown')
        self.assertEqual(parse_line('').kind, 'unknown')


class BuildRunCommand(unittest.TestCase):
    def test_matches_string_the_original_driver_sent(self):
        # robot_driver.py: f"run 50 0 {grip_open} {grip_rot} {wrist} {elbow} {shoulder} {base} 0 1"
        counts = {'base': 60000, 'shoulder': -10000, 'elbow': -60000, 'wrist': -52972, 'gripper_rotate': 94500}
        self.assertEqual(run_command(counts, gripper=1), 'run 50 0 1 94500 -52972 -60000 -10000 60000 0 1')

    def test_rejects_non_integers(self):
        counts = {'base': 0.5, 'shoulder': 0, 'elbow': 0, 'wrist': 0, 'gripper_rotate': 0}
        with self.assertRaises(ValueError):
            run_command(counts, gripper=0)


if __name__ == '__main__':
    unittest.main()
