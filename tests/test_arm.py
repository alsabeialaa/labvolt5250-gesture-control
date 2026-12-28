"""Arm behaviour against a fake serial port. No hardware is touched."""
import unittest

from labvolt5250.arm import Arm, ArmError, ArmTimeout, BusyError, EStopError, LimitError

STATUS_HOMED = b'? 1 1 1 0 0 0 0 0 99 0 0 0 0 0 1 0 0 0 253 0 0 0\n\r'
LIMITS = {'base': (-90, 90), 'shoulder': (30, 140), 'elbow': (0, 100), 'wrist': (-90, 90), 'gripper_rotate': (-180, 180)}
HOME = {'base': 0, 'shoulder': 105, 'elbow': 0, 'wrist': 0, 'gripper_rotate': 0}
# Position replies are gripper-first, base-last (order used by the OSRI Matlab library's Get_Degree_Robot).
AT_HOME = b'P 0 0 0 0 0 0 0 0 \n'
AT_90S = b'P 20000 0 0 -60000 -10000 60000 0 0 \n'  # gripper 1.0, elbow 90, shoulder 90, base 90


class FakeSerial:
    """Replays scripted reply lines for each command, like the RACU on the wire.

    A script value is a list of lines, or a list of such lists to answer successive sends differently
    (the last one then repeats).
    """

    def __init__(self, script):
        self.script, self.sent, self._lines, self.is_open = script, [], [], True

    def reset_input_buffer(self):
        self._lines = []

    def write(self, data):
        command = data.decode('ascii')
        assert command.endswith('\r'), 'RACU commands must end with CR'
        self.sent.append(command[:-1])
        reply = self.script.get(command[:-1], [])
        if reply and isinstance(reply[0], list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        self._lines = list(reply)

    def flush(self):
        pass

    def readline(self):
        return self._lines.pop(0) if self._lines else b''

    def close(self):
        self.is_open = False


class Status(unittest.TestCase):
    def test_status_returns_the_status_fields(self):
        arm = Arm(FakeSerial({'remote': [b'>OK\n', STATUS_HOMED]}))
        self.assertEqual(arm.status()[:3], (1, 1, 1))

    def test_get_position_converts_counts_to_degrees(self):
        position = Arm(FakeSerial({'Get POS': [AT_90S]})).get_position()
        self.assertAlmostEqual(position['base'], 90.0, places=3)
        self.assertAlmostEqual(position['shoulder'], 90.0, places=3)
        self.assertAlmostEqual(position['elbow'], 90.0, places=3)
        self.assertAlmostEqual(position['wrist'], 0.0)
        self.assertAlmostEqual(position['gripper'], 1.0)

    def test_get_cartesian_at_home_matches_osri_get_cart_robot(self):
        # Hand-worked from Get_Cart_Robot.m at shoulder 105, elbow 0, wrist 0:
        # R = 360.4 cos105 + 228.5 + 165.4 + 3 = 303.62, Z = 384 + 360.4 sin105 = 732.12
        x, y, z = Arm(FakeSerial({'Get POS': [AT_HOME]})).get_cartesian()
        self.assertAlmostEqual(x, 303.62, delta=0.01)
        self.assertAlmostEqual(y, 0.0)
        self.assertAlmostEqual(z, 732.12, delta=0.01)


class EStopLatch(unittest.TestCase):
    """The fault of 2026-11-15: a latched RACU answers every command with >ESTOP."""

    def test_release_estop_raises_when_still_latched(self):
        arm = Arm(FakeSerial({'set estop 0': [b'>ESTOP\n']}))
        with self.assertRaises(EStopError):
            arm.release_estop()

    def test_any_command_raises_when_latched(self):
        arm = Arm(FakeSerial({'Get POS': [b'>ESTOP\n'], 'torque': [b'>ESTOP\n']}))
        with self.assertRaises(EStopError):
            arm.get_position()
        with self.assertRaises(EStopError):
            arm.torque()

    def test_busy_reply_raises_busy(self):
        arm = Arm(FakeSerial({'Get POS': [b'>BUSY\n']}))
        with self.assertRaises(BusyError):
            arm.get_position()


class HardHome(unittest.TestCase):
    def test_completes_on_end_and_reports_steps(self):
        lines = [b'>STEP 1\n', STATUS_HOMED, b'>STEP 2\n', STATUS_HOMED, b'>STEP 18\n', STATUS_HOMED, b'>END\n']
        seen = []
        arm = Arm(FakeSerial({'hardhome': lines}), on_line=seen.append)
        arm.hard_home(timeout=1)
        self.assertEqual([r.values[0] for r in seen if r.kind == 'step'], [1, 2, 18])

    def test_error_reply_raises(self):
        arm = Arm(FakeSerial({'hardhome': [b'>STEP 1\n', b'>ERR\n']}))
        with self.assertRaises(ArmError):
            arm.hard_home(timeout=1)

    def test_silence_times_out_and_sends_stop_instead_of_hanging(self):
        fake = FakeSerial({'hardhome': [b'>STEP 1\n']})
        with self.assertRaises(ArmTimeout):
            Arm(fake).hard_home(timeout=0.05)
        self.assertEqual(fake.sent, ['hardhome', 'stop'])


class WaitUntilStill(unittest.TestCase):
    """Port of Wait_For_Robot.m: the arm has stopped when two position reads in a row are equal."""

    def test_keeps_polling_while_the_position_changes(self):
        moving = [[b'P 0 0 0 0 0 100 0 0 \n'], [b'P 0 0 0 0 0 30000 0 0 \n'], [b'P 0 0 0 0 0 60000 0 0 \n']]
        fake = FakeSerial({'Get POS': moving})
        position = Arm(fake).wait_until_still(timeout=1, poll=0)
        self.assertAlmostEqual(position['base'], 90.0, places=3)
        self.assertEqual(fake.sent.count('Get POS'), 4)  # three different readings, then one repeat

    def test_busy_while_moving_is_not_an_error(self):
        fake = FakeSerial({'Get POS': [[b'>BUSY\n'], [AT_HOME]]})
        Arm(fake).wait_until_still(timeout=1, poll=0)

    def test_limit_switch_reply_raises(self):
        with self.assertRaises(ArmError):
            Arm(FakeSerial({'Get POS': [b'>LIMIT\n']})).wait_until_still(timeout=1, poll=0)

    def test_never_settling_times_out(self):
        with self.assertRaises(ArmTimeout):
            Arm(FakeSerial({'Get POS': [b'>BUSY\n']})).wait_until_still(timeout=0.05, poll=0)


class MoveTo(unittest.TestCase):
    RUN_90S = 'run 50 0 20000 0 0 -60000 -10000 60000 0 1'  # format string from Go_Robot.m

    def test_sends_run_command_then_waits_until_still(self):
        target = {'base': 90, 'shoulder': 90, 'elbow': 90, 'wrist': 0, 'gripper_rotate': 0}
        fake = FakeSerial({self.RUN_90S: [], 'Get POS': [AT_90S]})
        Arm(fake, limits=LIMITS).move_to(target, gripper=1.0, timeout=1, poll=0)
        self.assertEqual(fake.sent[0], self.RUN_90S)
        self.assertEqual(set(fake.sent[1:]), {'Get POS'})

    def test_can_return_without_waiting(self):
        fake = FakeSerial({})
        Arm(fake, limits=LIMITS).move_to(HOME, wait=False)
        self.assertEqual(fake.sent, ['run 50 0 0 0 0 0 0 0 0 1'])

    def test_not_idle_until_the_move_reports_its_end(self):
        fake = FakeSerial({})
        arm = Arm(fake, limits=LIMITS)
        self.assertTrue(arm.idle())
        arm.move_to(HOME, wait=False)
        self.assertFalse(arm.idle())
        fake._lines = [b'>RUN\n', b'>END\n']
        self.assertTrue(arm.idle())

    def test_a_real_port_is_not_read_when_nothing_is_waiting(self):
        class CountingPort(FakeSerial):  # pyserial ports have in_waiting; a readline on an empty one waits 0.2 s
            reads = 0

            @property
            def in_waiting(self):
                return sum(len(line) for line in self._lines)

            def readline(self):
                self.reads += 1
                return super().readline()

        fake = CountingPort({})
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        self.assertFalse(arm.idle())
        self.assertEqual(fake.reads, 0)
        fake._lines = [b'>RUN\n', b'>END\n']
        self.assertTrue(arm.idle())
        self.assertEqual(fake.reads, 2)

    def test_an_end_waiting_behind_another_command_still_counts(self):
        fake = FakeSerial({'Get POS': [AT_HOME]})
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        fake._lines = [b'>END\n']  # arrives before the pose poll, whose send would clear it
        arm.get_position()
        self.assertTrue(arm.idle())

    def test_an_end_arriving_during_a_pose_poll_still_counts(self):
        fake = FakeSerial({'Get POS': [b'>END\n', AT_HOME]})  # the move ends while the poll waits for its P line
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        arm.get_position()
        self.assertTrue(arm.idle())

    def test_a_lost_end_does_not_hold_for_ever(self):
        arm = Arm(FakeSerial({}), limits=LIMITS)
        arm.move_to(HOME, wait=False)
        arm.MOVE_TIMEOUT = -1  # already past it (Windows' clock can show no time passed)
        self.assertTrue(arm.idle())

    def test_an_estop_while_streaming_is_raised_not_swallowed(self):
        fake = FakeSerial({})
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        fake._lines = [b'>ESTOP\n']
        with self.assertRaises(EStopError):
            arm.idle()
        self.assertTrue(arm.idle())  # raised once; the caller decides what to do next

    def test_a_limit_switch_while_streaming_refuses_the_next_move(self):
        fake = FakeSerial({})
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        fake._lines = [b'>LIMIT\n']
        with self.assertRaises(ArmError):
            arm.move_to(HOME, wait=False)
        self.assertEqual(len(fake.sent), 1)  # the second run was not sent

    def test_a_limit_switch_seen_by_a_pose_poll_still_stops_the_stream(self):
        fake = FakeSerial({'Get POS': [b'>LIMIT\n', AT_HOME]})
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        with self.assertRaises(ArmError):
            arm.get_position()  # the poll's caller may swallow this...
        with self.assertRaises(ArmError):
            arm.move_to(HOME, wait=False)  # ...so the next streamed move must still refuse
        self.assertEqual(fake.sent.count('run 50 0 0 0 0 0 0 0 0 1'), 1)

    def test_a_waited_move_reports_its_limit_switch_once(self):
        fake = FakeSerial({'Get POS': [[b'>LIMIT\n'], [AT_HOME]]})
        arm = Arm(fake, limits=LIMITS)
        with self.assertRaises(ArmError):
            arm.move_to(HOME, timeout=1, poll=0)
        arm.move_to(HOME, wait=False)  # the caller already heard about it: no second report
        self.assertEqual(fake.sent.count('run 50 0 0 0 0 0 0 0 0 1'), 2)

    def test_recovering_clears_an_old_fault(self):
        fake = FakeSerial({'set estop 0': [b'>OK\n'], 'hardhome': [b'>END\n']})
        arm = Arm(fake, limits=LIMITS)
        arm.move_to(HOME, wait=False)
        fake._lines = [b'>ESTOP\n']
        arm._drain()  # recorded, but following had already ended, so nobody raised it
        arm.release_estop()
        arm.hard_home(timeout=1)
        arm.move_to(HOME, wait=False)  # must not raise the old e-stop
        self.assertEqual(fake.sent.count('run 50 0 0 0 0 0 0 0 0 1'), 2)

    def test_stop_ends_the_pending_move(self):
        arm = Arm(FakeSerial({}), limits=LIMITS)
        arm.move_to(HOME, wait=False)
        arm.stop()
        self.assertTrue(arm.idle())

    def test_gripper_outside_its_limits_sends_nothing(self):
        fake = FakeSerial({})
        arm = Arm(fake, limits={**LIMITS, 'gripper': (0.0, 5.5)})
        for bad in (6.0, -0.1, float('nan')):
            with self.assertRaises(LimitError):
                arm.move_to(HOME, gripper=bad, wait=False)
        self.assertEqual(fake.sent, [])

    def test_gripper_is_never_negative_or_nan_even_without_a_gripper_limit(self):
        fake = FakeSerial({})
        arm = Arm(fake, limits=LIMITS)
        for bad in (-1.0, float('nan')):
            with self.assertRaises(LimitError):
                arm.move_to(HOME, gripper=bad, wait=False)
        self.assertEqual(fake.sent, [])

    def test_a_waited_move_leaves_the_arm_idle(self):
        arm = Arm(FakeSerial({'Get POS': [AT_HOME]}), limits=LIMITS)
        arm.move_to(HOME, timeout=1, poll=0)
        self.assertTrue(arm.idle())

    def test_target_outside_limits_sends_nothing(self):
        fake = FakeSerial({})
        with self.assertRaises(LimitError):
            Arm(fake, limits=LIMITS).move_to({**HOME, 'elbow': 100.1})
        self.assertEqual(fake.sent, [])

    def test_wrist_is_limited_relative_to_the_forearm(self):
        fake = FakeSerial({})
        limits = {**LIMITS, 'wrist_vs_forearm': (-85.5, 74.0)}
        with self.assertRaises(LimitError):  # each angle is inside its own limit, but the wrist is 80 deg above the forearm
            Arm(fake, limits=limits).move_to({**HOME, 'elbow': 0, 'wrist': 80})
        self.assertEqual(fake.sent, [])
        Arm(fake, limits=limits).move_to({**HOME, 'elbow': 20, 'wrist': 80}, wait=False)  # 60 deg: allowed
        self.assertEqual(len(fake.sent), 1)

    def test_elbow_is_limited_relative_to_the_upper_arm(self):
        fake = FakeSerial({})
        limits = {**LIMITS, 'elbow_vs_upper_arm': (-118.6, 117.8)}
        with self.assertRaises(LimitError):  # each angle is inside its own limit, but the forearm is 140 deg below the upper arm
            Arm(fake, limits=limits).move_to({**HOME, 'shoulder': 140, 'elbow': 0})
        self.assertEqual(fake.sent, [])
        Arm(fake, limits=limits).move_to({**HOME, 'shoulder': 105, 'elbow': 0}, wait=False)  # 105 deg: allowed
        self.assertEqual(len(fake.sent), 1)

    def test_not_a_number_sends_nothing(self):
        fake = FakeSerial({})
        with self.assertRaises(LimitError):
            Arm(fake, limits=LIMITS).move_to({**HOME, 'base': float('nan')})
        self.assertEqual(fake.sent, [])

    def test_refuses_to_move_when_no_limits_are_configured(self):
        fake = FakeSerial({})
        with self.assertRaises(LimitError):
            Arm(fake).move_to(HOME)
        self.assertEqual(fake.sent, [])

    def test_missing_joint_sends_nothing(self):
        fake = FakeSerial({})
        with self.assertRaises(ValueError):
            Arm(fake, limits=LIMITS).move_to({'base': 0})
        self.assertEqual(fake.sent, [])


class Shutdown(unittest.TestCase):
    def test_sends_shutdown_and_closes_the_port(self):
        fake = FakeSerial({})
        Arm(fake).shutdown()
        self.assertEqual(fake.sent, ['shutdown'])
        self.assertFalse(fake.is_open)


if __name__ == '__main__':
    unittest.main()


class Silence(unittest.TestCase):
    def test_moves_that_never_end_are_counted_until_an_end_arrives(self):
        arm = Arm(FakeSerial({}), limits=LIMITS)
        arm.move_to(HOME, wait=False)
        arm.MOVE_TIMEOUT = -1
        arm.idle()
        self.assertEqual(arm.silent_moves, 1)
        fake = FakeSerial({'Get POS': [b'>END\n', AT_HOME]})
        arm._ser = fake
        arm.move_to(HOME, wait=False)
        arm.get_position()
        self.assertEqual(arm.silent_moves, 0)
