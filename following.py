"""Following: turn a stream of hand positions into safe arm commands.

The hand is followed by displacement, not by absolute position: when following starts, the hand's
position is remembered and the arm stays where it is; after that the tool moves by the same amount
the hand has moved (after axis mapping and scaling). So starting never makes the arm jump.
"""
from math import atan2, degrees, dist, hypot, radians

from filters import OneEuroFilter
from labvolt5250.arm import LimitError, limit_problem
from labvolt5250.kinematics import OSRI_LINKS, forward, geometric_to_racu, inverse, racu_to_geometric

IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
IK_METHODS = ('hold', 'search', 'sqp')
SEARCH_SPAN = 90  # degrees either side of the pitch asked for that methods B and C may send (B in 1 degree steps)
SQP_REACH_MM = 0.5  # method 'sqp' counts as converged when the tool point lands this close to the target


def pinch_to_gripper(pinch, pinch_range, gripper_range):
    """Hand openness -> gripper opening, linear between the two ends and clamped to them.

    pinch_range   (closed, open) pinch ratios of the operator's hand (hand_tracking.py prints them).
    gripper_range (closed, open) gripper openings in OSRI gripper units (lab checklist step 10).
    """
    (p_closed, p_open), (g_closed, g_open) = pinch_range, gripper_range
    fraction = min(max((pinch - p_closed) / (p_open - p_closed), 0.0), 1.0)
    return g_closed + fraction * (g_open - g_closed)


class Follower:
    def __init__(self, arm, workspace, hand_to_arm=IDENTITY, pitch=0.0, smoothing=(1.0, 0.05),
                 min_step=5.0, min_interval=0.2, pinch_range=None, gripper_range=None, min_grip_step=0.05,
                 wrist_range=None, min_tilt_step=3.0, ik_method='hold'):
        """
        arm          labvolt5250 Arm (or anything with get_cartesian and move_to).
        workspace    ((xmin, xmax), (ymin, ymax), (zmin, zmax)) in mm, arm frame. Targets are clamped into it.
        hand_to_arm  3x3 matrix taking a hand displacement (camera/board frame) to an arm displacement.
                     It carries the axis mapping, any mirroring, and the scale.
        pitch        tool angle above horizontal, degrees, held constant unless update() is given the hand's tilt.
        smoothing    (min_cutoff, beta) for a One-Euro filter per axis, or None for no filtering.
        min_step     mm the target must move before a new command is sent (ignores hand shake).
        min_interval seconds between commands (the RACU cannot take them faster).
        pinch_range, gripper_range  see pinch_to_gripper. The gripper follows the hand only when both are
                     set; until then it stays at the opening it had when following started.
        min_grip_step fraction of the gripper range the gripper target must change before it alone sends a command.
        wrist_range  (low, high) wrist angle relative to the forearm, degrees. A hand tilt that would pass it is
                     clamped to it. None: no clamping (the arm's own limits still refuse a bad move).
        min_tilt_step degrees the tool pitch must change before it alone sends a command.
        ik_method    how a pitch that cannot reach the target is handled (the two are compared in the thesis):
                     'hold'   (method A) solve at the pitch asked for; only a wrist bend past wrist_range is
                              moved back toward the last pitch sent. A target that pitch cannot reach is held.
                     'search' (method B, Algorithm 1 of Elsharif, Drawil & Elbuni 2017) try pitches 1 degree
                              further from the one asked for, up to SEARCH_SPAN, the side nearer the last pitch
                              sent first, and send the first that reaches the target inside arm.limits.
                     'sqp'    (method C, the paper's SQP) an optimiser (scipy SLSQP) finds the link angles that put
                              the tool on the target with the pitch nearest the one asked for, inside arm.limits.
                              It starts from the angles last sent (_sqp_start). Needs scipy.
        """
        if ik_method not in IK_METHODS:
            raise ValueError(f'ik_method must be one of {IK_METHODS}, not {ik_method!r}')
        self.ik_method = ik_method
        self.arm, self.workspace, self.hand_to_arm, self.pitch = arm, workspace, hand_to_arm, pitch
        self.smoothing, self.min_step, self.min_interval = smoothing, min_step, min_interval
        self.pinch_range, self.gripper_range = pinch_range, gripper_range
        self.drives_gripper = pinch_range is not None and gripper_range is not None
        self.min_grip_step = min_grip_step * abs(gripper_range[1] - gripper_range[0]) if self.drives_gripper else 0.0
        self.wrist_range, self.min_tilt_step = wrist_range, min_tilt_step
        self._hand_home = None

    def start(self, hand, t, pinch=None, tilt=None):
        """Begin following from the hand's current position and tilt, and the arm's current position,
        gripper and tool pitch. Following the tilt needs a tilt here and in every update().
        Raises LimitError if the arm is outside the workspace: its first move would jump onto the fence in one go."""
        arm_home = tuple(self.arm.get_cartesian())
        if not all(low <= value <= high for value, (low, high) in zip(arm_home, self.workspace)):
            where = ', '.join(f'{v:.0f}' for v in arm_home)
            raise LimitError(f'The arm is outside the workspace fence (tool point {where} mm). Hard home it, then start.')
        self._hand_home, self._tilt_home = hand, tilt
        self._arm_home = self._last_sent = arm_home
        position = self.arm.get_position()
        self._grip_sent = max(position['gripper'], 0.0)  # a reading a count below zero must not get every move refused
        # the RACU wrist angle is measured from horizontal, so it is the tool pitch
        self._pitch_home = self._pitch_sent = position.get('wrist', self.pitch) if tilt is not None else self.pitch
        self._pitch_asked = self._pitch_sent  # methods B and C send other pitches: compare the hand with what it asked
        self._angles_sent = {j: position[j] for j in ('shoulder', 'elbow', 'wrist')} if 'shoulder' in position else None
        self._last_time = float('-inf')
        self._filters = [OneEuroFilter(*self.smoothing) for _ in range(5)] if self.smoothing else None  # x y z pinch tilt
        if self._filters:
            for f, value in zip(self._filters, hand):
                f(value, t)
            if pinch is not None:
                self._filters[3](pinch, t)
            if tilt is not None:
                self._filters[4](tilt, t)

    def pitch_target(self, tilt, t):
        """Tool pitch: the pitch at start plus how much the hand has bent since; unchanged when not followed."""
        if tilt is None or self._tilt_home is None:  # methods B and C return to the start pitch once they can
            return self._pitch_sent if self.ik_method == 'hold' else self._pitch_home
        if self._filters:
            tilt = self._filters[4](tilt, t)
        return self._pitch_home + tilt - self._tilt_home

    def _solve(self, target, pitch):
        """RACU angles for the target and the pitch they were solved for. A pitch past wrist_range is
        replaced by the one nearest to it that stays inside, found by halving the gap to the last pitch
        sent (the elbow moves when the pitch changes, so the range cannot simply be clamped).
        Raises ValueError if the target is out of reach."""
        if self.ik_method == 'search':
            return self._search(target, pitch)
        if self.ik_method == 'sqp':
            return self._sqp(target, pitch)
        angles = geometric_to_racu(inverse(*target, pitch=pitch))
        if self.wrist_range is None or self._bend_ok(angles):
            return angles, pitch
        good, bad = self._pitch_sent, pitch
        for _ in range(20):  # 20 halvings: well under 0.001 degrees
            middle = (good + bad) / 2
            try:
                inside = self._bend_ok(geometric_to_racu(inverse(*target, pitch=middle)))
            except ValueError:
                inside = False
            good, bad = (middle, bad) if inside else (good, middle)
        return geometric_to_racu(inverse(*target, pitch=good)), good  # the arm's limits judge the result

    def _search(self, target, pitch):
        """Method B: the pitch nearest to the one asked for at which the target is inside the arm's limits.
        Raises ValueError if no pitch within SEARCH_SPAN reaches it."""
        limits = getattr(self.arm, 'limits', None)  # none: reach alone decides; the arm refuses the move anyway
        side = 1 if self._pitch_sent >= pitch else -1  # ties go toward the last pitch sent, so it does not flip
        for step in range(SEARCH_SPAN + 1):
            for tried in dict.fromkeys((pitch + side * step, pitch - side * step)):
                try:
                    angles = geometric_to_racu(inverse(*target, pitch=tried))
                except ValueError:
                    continue
                if (limits is None or limit_problem({**angles, 'gripper_rotate': 0}, limits) is None) and (
                        self.wrist_range is None or self._bend_ok(angles)):
                    return angles, tried
        raise ValueError(f'no pitch within {SEARCH_SPAN} deg of {pitch:.0f} reaches {target}')

    def _sqp_start(self, target, pitch):
        """Method C's first guess, RACU degrees (shoulder, elbow, wrist): the angles last sent, or 0, 0, 0 before any.
        Kept apart so tools/compare_ik.py can try the paper's other starts (zeros, its fuzzy systems)."""
        sent = self._angles_sent
        return (sent['shoulder'], sent['elbow'], sent['wrist']) if sent else (0.0, 0.0, 0.0)

    def _sqp(self, target, pitch):
        """Method C: the RACU angles a1, a2, a3 (each link above horizontal, as in the paper) minimising the squared
        distance of the tool point from the target (mm^2, the paper's objective) plus (a3 - pitch)^2 (rad^2), which
        picks the pitch nearest the one asked for among the many that reach (it moves the point by micrometres).
        Inside arm.limits: the joint ranges as bounds, the elbow and wrist bends as linear inequalities (the
        paper's A theta <= b). Raises ValueError unless it lands within SQP_REACH_MM of the target."""
        import numpy as np
        from scipy.optimize import minimize
        base_height, *lengths, offset = OSRI_LINKS
        lengths = np.array(lengths)
        x, y, z = target
        r, h = hypot(x, y) - offset, z - base_height  # the target in the arm's plane, from the shoulder axis
        limits = getattr(self.arm, 'limits', None)
        tiny = 1e-4  # degrees kept inside every limit so a solver's rounding never lands a hair outside
        bounds, bends = [(None, None), (None, None), (radians(pitch - SEARCH_SPAN), radians(pitch + SEARCH_SPAN))], []
        if limits:
            bounds = [(radians(limits[j][0] + tiny), radians(limits[j][1] - tiny)) for j in ('shoulder', 'elbow', 'wrist')]
            low, high = bounds[2]  # the same span as method B, so the two are compared on equal terms
            bounds[2] = (max(low, radians(pitch - SEARCH_SPAN)), min(high, radians(pitch + SEARCH_SPAN)))
            for key, i in (('elbow_vs_upper_arm', 0), ('wrist_vs_forearm', 1)):
                if key in limits:
                    bends.append((i, *limits[key]))
        if self.wrist_range:
            bends.append((1, *self.wrist_range))
        constraints = []
        for i, low, high in bends:  # bend = a[i + 1] - a[i]
            constraints += [{'type': 'ineq', 'fun': lambda a, i=i, low=low: a[i + 1] - a[i] - radians(low + tiny)},
                            {'type': 'ineq', 'fun': lambda a, i=i, high=high: radians(high - tiny) - (a[i + 1] - a[i])}]
        aim = radians(pitch)

        def cost(a):
            dr, dh = lengths @ np.cos(a) - r, lengths @ np.sin(a) - h
            gradient = 2 * (-dr * lengths * np.sin(a) + dh * lengths * np.cos(a))
            gradient[2] += 2 * (a[2] - aim)
            return dr * dr + dh * dh + (a[2] - aim) ** 2, gradient

        result = minimize(cost, np.radians(self._sqp_start(target, pitch)), jac=True, method='SLSQP',
                          bounds=bounds, constraints=constraints, options={'maxiter': 200, 'ftol': 1e-12})
        angles = {'base': degrees(atan2(y, x)), **dict(zip(('shoulder', 'elbow', 'wrist'), map(degrees, result.x)))}
        landed = forward(racu_to_geometric(angles))
        if dist(landed, target) > SQP_REACH_MM or (limits and limit_problem({**angles, 'gripper_rotate': 0}, limits)) or (
                self.wrist_range and not self._bend_ok(angles)):
            raise ValueError(f'SQP did not reach {target} inside the limits ({result.message})')
        return angles, angles['wrist']

    def _bend_ok(self, angles):
        low, high = self.wrist_range
        return low <= angles['wrist'] - angles['elbow'] <= high

    def gripper_target(self, pinch, t):
        """Where the hand says the gripper should be; the current opening when it is not driven or not seen."""
        if not self.drives_gripper or pinch is None:
            return self._grip_sent
        if self._filters:
            pinch = self._filters[3](pinch, t)
        return pinch_to_gripper(pinch, self.pinch_range, self.gripper_range)

    def update(self, hand, t, pinch=None, tilt=None):
        """Feed one hand position (or None if tracking was lost) and its pinch ratio, taken at time t seconds.

        Returns 'sent', or 'held: <reason>' when the arm was deliberately left where it is.
        """
        if self._hand_home is None:
            raise RuntimeError('call start() before update()')
        if hand is None:
            return 'held: tracking lost'
        if self._filters:
            hand = [f(value, t) for f, value in zip(self._filters, hand)]
        moved = [h - h0 for h, h0 in zip(hand, self._hand_home)]
        target = tuple(
            min(max(home + sum(m * d for m, d in zip(row, moved)), low), high)
            for home, row, (low, high) in zip(self._arm_home, self.hand_to_arm, self.workspace)
        )
        grip = self.gripper_target(pinch, t)
        pitch = self.pitch_target(tilt, t)
        hand_moved = dist(target, self._last_sent) >= self.min_step
        grip_moved = self.drives_gripper and abs(grip - self._grip_sent) >= self.min_grip_step
        tilt_moved = abs(pitch - (self._pitch_sent if self.ik_method == 'hold' else self._pitch_asked)) >= self.min_tilt_step
        if not (hand_moved or grip_moved or tilt_moved):
            return 'held: target has not moved enough'
        if t - self._last_time < self.min_interval:
            return 'held: too soon after the last command'
        if not getattr(self.arm, 'idle', lambda: True)():  # the RACU drops a run sent while it is still moving
            return 'held: arm still moving'
        if not hand_moved:
            target = self._last_sent  # only the gripper or the tilt changes: the tool point stays put
        asked = pitch
        try:
            angles, pitch = self._solve(target, pitch)
        except ValueError:
            return 'held: target out of reach'
        try:
            self.arm.move_to({**angles, 'gripper_rotate': 0}, gripper=grip, wait=False)
        except LimitError:
            return 'held: joint limit'
        self._last_sent, self._grip_sent, self._pitch_sent, self._last_time = target, grip, pitch, t
        self._pitch_asked, self._angles_sent = asked, angles
        return 'sent'
