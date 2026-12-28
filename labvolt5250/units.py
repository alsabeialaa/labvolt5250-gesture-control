"""Degrees <-> RACU counts for the Lab-Volt 5250.

The RACU only accepts integer joint positions ("counts"). The linear maps are
Eqs. (1)-(5) of Elsharif, Drawil & Osman, "Open Source Interfacing for LabVolt
5250 Robotic Arm", CIT2017, and match Go_Robot.m / Get_Degree_Robot in their Matlab library.
"""

# joint: (degrees per count, degrees at zero counts)
_MAP = {
    'base': (1 / 666.667, 0.0),
    'shoulder': (0.0015, 105.0),
    'elbow': (-1 / 666.66667, 0.0),
    'wrist': (-0.001699, 0.0),
    'gripper_rotate': (1 / 525, 0.0),
}
JOINTS = tuple(_MAP)

# Gripper opening: counts per unit, from Go_Robot.m (x(1) = grip*20000). The physical unit is not
# documented; the Matlab pick-and-place code uses values around 5.5 to 5.7 for an open gripper.
GRIPPER_COUNTS_PER_UNIT = 20000


def _joint(joint):
    try:
        return _MAP[joint]
    except KeyError:
        raise ValueError(f"unknown joint {joint!r}; expected one of {JOINTS}") from None


def degrees_to_counts(joint: str, degrees: float) -> int:
    scale, offset = _joint(joint)
    return round((degrees - offset) / scale)


def counts_to_degrees(joint: str, counts: int) -> float:
    scale, offset = _joint(joint)
    return offset + counts * scale
