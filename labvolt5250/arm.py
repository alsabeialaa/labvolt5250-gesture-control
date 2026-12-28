"""High-level control of the Lab-Volt 5250 through its RACU serial port.

    from labvolt5250.arm import Arm
    with Arm.open('COM5', limits=MY_MEASURED_LIMITS) as arm:
        arm.release_estop()
        arm.hard_home()
        arm.move_to({'base': 20, 'shoulder': 105, 'elbow': 0, 'wrist': 0, 'gripper_rotate': 0})

Every reply is checked. A latched e-stop, a busy controller, an error reply or
silence each raise an exception instead of being ignored.
"""
import threading
import time

from .kinematics import forward, racu_to_geometric
from .protocol import parse_line, run_command
from .units import GRIPPER_COUNTS_PER_UNIT, JOINTS, counts_to_degrees, degrees_to_counts


class ArmError(Exception):
    """The RACU replied with an error, or not in the way the command expects."""


class EStopError(ArmError):
    """The RACU is latched in emergency stop and is ignoring commands."""


class BusyError(ArmError):
    """The RACU is executing something else (a move, or hand-held terminal jogging)."""


class ArmTimeout(ArmError):
    """No completing reply arrived in time."""


class LimitError(ArmError):
    """A requested joint angle is outside the configured limits. Nothing was sent."""


def limit_problem(angles, limits):
    """Why these RACU angles are outside limits ({joint: (min, max)}), or None if every joint is inside.
    Checks every joint in JOINTS and the elbow and wrist bends; not the gripper (move_to checks it)."""
    for joint in JOINTS:
        low, high = limits[joint]
        if not low <= angles[joint] <= high:  # also false for NaN
            return f'{joint} = {angles[joint]} deg is outside {low}..{high} deg'
    # The elbow's and wrist's end stops are relative to the link before them, not the horizon.
    for key, joint, before in (('elbow_vs_upper_arm', 'elbow', 'shoulder'), ('wrist_vs_forearm', 'wrist', 'elbow')):
        if key in limits:
            low, high = limits[key]
            bend = angles[joint] - angles[before]
            if not low <= bend <= high:
                return f'{joint} is {bend:.1f} deg from the {before} link, outside {low}..{high} deg'
    return None


class Arm:
    def __init__(self, ser, limits=None, on_line=None):
        """ser: an open pyserial-like port. limits: {joint: (min_deg, max_deg)}, measured
        on your arm; move_to refuses to run without them. on_line: called with every Reply."""
        self._ser = ser
        self.limits = limits
        self._on_line = on_line
        self._lock = threading.Lock()  # one command at a time; the RACU cannot interleave
        self.silent_moves = 0  # moves in a row that never reported >END (30 Nov: the arm stopped responding)

    @classmethod
    def open(cls, port, limits=None, on_line=None):
        import serial  # imported here so the package can be tested without pyserial

        ser = serial.Serial()
        ser.port, ser.baudrate, ser.timeout = port, 9600, 0.2  # 8N1, no flow control (OSRI Table I)
        ser.dtr = ser.rts = False
        ser.open()
        return cls(ser, limits, on_line)

    def close(self):
        self._ser.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # --- wire helpers -------------------------------------------------------

    def _send(self, command):
        self._drain()  # a pending move's >END may be waiting; reading it first keeps idle() right
        self._ser.reset_input_buffer()
        self._ser.write((command + '\r').encode('ascii'))
        self._ser.flush()

    def _wait(self, done, timeout):
        """Read reply lines until one whose kind is in `done`. Status, step and unknown lines are skipped."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            raw = self._ser.readline().decode('ascii', 'replace')
            if not raw.strip():
                continue
            reply = parse_line(raw)
            if self._on_line:
                self._on_line(reply)
            if reply.kind == 'end':
                self._moving_since, self.silent_moves = None, 0  # a streamed move's end can arrive while another command waits (pose poll)
            if reply.kind in ('err', 'limit') and getattr(self, '_moving_since', None) is not None:
                self._fault, self._moving_since = reply, None  # a streamed move's error: the caller may swallow this raise
            if reply.kind == 'estop':
                raise EStopError('RACU is latched in emergency stop. Release the button; '
                                 'if it stays latched, power-cycle the RACU and hard home.')
            if reply.kind == 'busy':
                raise BusyError('RACU is busy (still moving, or the hand-held terminal is in use).')
            if reply.kind == 'err':
                raise ArmError(f'RACU replied {reply.text!r}')
            if reply.kind == 'limit':
                raise ArmError('a joint reached its limit switch')
            if reply.kind in done:
                return reply
        raise ArmTimeout(f'no {"/".join(done)} reply within {timeout} s')

    def _command(self, command, done=('ok',), timeout=3):
        with self._lock:
            self._send(command)
            return self._wait(done, timeout)

    # --- commands (OSRI Table III) -------------------------------------------

    def status(self):
        """The fields of the `?` status line. Their meanings are not yet established."""
        with self._lock:
            self._send('remote')
            self._wait(('ok',), 3)
            return self._wait(('status',), 3).values

    def release_estop(self):
        self._command('set estop 0')
        self._fault = None  # the stop being recovered from is no longer news

    def torque(self):
        self._command('torque')

    def free(self):
        self._command('free')

    MOVE_TIMEOUT = 15.0  # s: a move with no >END by then is taken as over (a lost reply must not hold the arm for ever)

    def idle(self):
        """False while the last move_to has not reported its end. Never waits for the arm.

        The RACU silently ignores a run that arrives while it is moving (seen 2026-11-24: of two runs 0.3 s
        apart only the first was done, with no error), so a caller sending moves in a stream must wait for this.
        """
        if getattr(self, '_moving_since', None) is None:
            self._raise_fault()
            return True
        with self._lock:
            self._drain()
        self._raise_fault()
        if self._moving_since is not None and time.monotonic() - self._moving_since > self.MOVE_TIMEOUT:
            self._moving_since = None
            self.silent_moves += 1
        return self._moving_since is None

    @property
    def moving(self):
        """True from a move_to(wait=False) until its >END (or an error, stop or timeout) has been read. No port access."""
        return getattr(self, '_moving_since', None) is not None

    def _drain(self):
        """Read the replies already waiting (never blocks); a move's end clears the pending move."""
        while getattr(self, '_moving_since', None) is not None and getattr(self._ser, 'in_waiting', 1):
            raw = self._ser.readline().decode('ascii', 'replace')
            if not raw:
                break
            if raw.strip():
                reply = parse_line(raw)
                if self._on_line:
                    self._on_line(reply)
                if reply.kind in ('end', 'err', 'limit', 'estop'):
                    self._moving_since = None
                if reply.kind == 'end':
                    self.silent_moves = 0
                if reply.kind in ('err', 'limit', 'estop'):
                    self._fault = reply  # raised by idle() or the next move_to, never swallowed

    def _raise_fault(self):
        """Raise (once) an error reply that arrived while a move was streaming without being waited for."""
        reply, self._fault = getattr(self, '_fault', None), None
        if reply is None:
            return
        if reply.kind == 'estop':
            raise EStopError('RACU went into emergency stop during the move. Release the button; '
                             'if it stays latched, power-cycle the RACU and hard home.')
        if reply.kind == 'limit':
            raise ArmError('a joint reached its limit switch during the move')
        raise ArmError(f'RACU replied {reply.text!r} during the move')

    def stop(self):
        """Interrupt any motion. Deliberately skips the lock so it works during a move."""
        self._ser.write(b'stop\r')
        self._ser.flush()
        self._moving_since = None  # a stopped move sends no >END, so idle() must not wait 15 s for one

    def hard_home(self, timeout=120):
        """Drive every joint to its limit switch and back to home (about 38 s). Moves the whole arm."""
        try:
            self._command('hardhome', done=('end',), timeout=timeout)
        except ArmTimeout:
            self.stop()
            raise
        self._fault = None  # homed again: an error from before the home is no longer news

    def shutdown(self):
        """Shut the RACU down and release the port (Shutdown_Robot in the OSRI Matlab library)."""
        self._send('shutdown')
        self.close()

    @staticmethod
    def _position(counts):
        # Reply order is gripper, gripper rotate, wrist, elbow, shoulder, base: the order
        # Get_Degree_Robot uses in the OSRI Matlab library. (The OSRI paper's Table III says base-first.)
        position = {joint: counts_to_degrees(joint, n) for joint, n in zip(reversed(JOINTS), counts[1:6])}
        position['gripper'] = counts[0] / GRIPPER_COUNTS_PER_UNIT
        return position

    def get_position(self):
        """Joint angles in RACU degrees, plus the gripper opening in OSRI gripper units."""
        return self._position(self._command('Get POS', done=('position',)).values)

    def get_cartesian(self):
        """Tool point (x, y, z) in mm (Get_Cart_Robot in the OSRI Matlab library)."""
        return forward(racu_to_geometric(self.get_position()))

    def wait_until_still(self, timeout=30, poll=0.25):
        """Block until the arm stops moving, then return its position.

        Port of Wait_For_Robot.m: the arm is taken to have stopped when two position reads
        in a row are identical.
        shortcut: two equal reads can also happen before a move has started; if that is seen
        on the arm, also compare against the target.
        """
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                counts = self._command('Get POS', done=('position',), timeout=min(3, timeout)).values
            except BusyError:
                counts = None  # still executing
            if counts is not None and counts == last:
                return self._position(counts)
            last = counts or last
            time.sleep(poll)
        raise ArmTimeout(f'arm still moving after {timeout} s')

    def move_to(self, angles, gripper=0.0, wait=True, timeout=30, poll=0.25):
        """Move all five joints together (Go_Robot / Go_Robot_Lock in the OSRI Matlab library).

        angles: {joint: RACU degrees} for every joint in JOINTS. gripper: opening in OSRI gripper units.
        Nothing is sent unless every angle is inside self.limits. With wait=True, blocks until the arm is still.
        """
        missing = [joint for joint in JOINTS if joint not in angles]
        if missing:
            raise ValueError(f'move_to needs every joint; missing {missing}')
        if self.limits is None:
            raise LimitError('no joint limits configured; pass limits measured on your arm')
        problem = limit_problem(angles, self.limits)
        if problem:
            raise LimitError(problem)
        grip_low, grip_high = self.limits.get('gripper', (0.0, float('inf')))
        if not grip_low <= gripper <= grip_high:  # also false for NaN
            raise LimitError(f'gripper = {gripper} is outside {grip_low}..{grip_high} units')
        counts = {joint: degrees_to_counts(joint, angles[joint]) for joint in JOINTS}
        with self._lock:
            self._drain()
            self._raise_fault()  # an e-stop or limit switch during the last move: send nothing more
            self._send(run_command(counts, round(gripper * GRIPPER_COUNTS_PER_UNIT)))
            self._moving_since = time.monotonic()
        if wait:
            time.sleep(poll)
            try:
                position = self.wait_until_still(timeout, poll)
            except ArmError:
                self._fault = None  # raised to this caller already; must not be reported again by the next move
                raise
            self._moving_since = None
            return position
