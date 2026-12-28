"""Forward and inverse kinematics of the Lab-Volt 5250, in millimetres and degrees.

Two sets of link lengths exist in the literature and they disagree, mainly on the upper arm:
    OSRI_LINKS        from Get_Cart_Robot.m / Go_Cart_Robot.m in the OSRI Matlab library
                      (Elsharif, University of Tripoli): the code that moved this very arm.
    PAPER_2014_LINKS  from Al-Tameemi & Hadi, Eng. & Tech. Journal 32(A) no. 9, 2014, Table 1.
OSRI_LINKS is the default. Measure the arm before trusting either for accurate work.

Angles in forward() and inverse() are joint-relative, in the vertical plane through the arm:
    base      rotation about the vertical axis, 0 = straight ahead (+x)
    shoulder  upper arm above horizontal
    elbow     forearm relative to the upper arm (positive bends upward)
    wrist     gripper relative to the forearm
so the tool's pitch above horizontal is shoulder + elbow + wrist.

The RACU's angles are different: per Get_Cart_Robot.m, its shoulder, elbow and wrist values
are each link's own angle above horizontal. racu_to_geometric() and geometric_to_racu()
convert between the two. Gripper rotate does not move the tool point and is passed through.
"""
from math import acos, atan2, cos, degrees, hypot, radians, sin

# (base height, upper arm, forearm, gripper, radial offset of the shoulder axis from the base axis)
OSRI_LINKS = (384.0, 360.4, 228.5, 165.4, 3.0)
PAPER_2014_LINKS = (380.0, 380.0, 230.0, 150.0, 0.0)


def forward(angles, links=OSRI_LINKS):
    """Tool point (x, y, z) in mm for joint-relative {'base', 'shoulder', 'elbow', 'wrist'} in degrees."""
    base_height, upper_arm, forearm, gripper, offset = links
    s = radians(angles['shoulder'])
    se = s + radians(angles['elbow'])
    sew = se + radians(angles['wrist'])
    r = offset + upper_arm * cos(s) + forearm * cos(se) + gripper * cos(sew)
    z = base_height + upper_arm * sin(s) + forearm * sin(se) + gripper * sin(sew)
    b = radians(angles['base'])
    return r * cos(b), r * sin(b), z


def inverse(x, y, z, pitch, elbow_up=True, links=OSRI_LINKS):
    """Joint angles that put the tool point at (x, y, z) mm with the tool `pitch` degrees above horizontal.

    Raises ValueError if the point cannot be reached at that pitch.
    """
    base_height, upper_arm, forearm, gripper, offset = links
    p = radians(pitch)
    # Step back from the tool point along the gripper to the wrist axis, then solve the two-link triangle.
    rw = hypot(x, y) - offset - gripper * cos(p)
    zw = z - base_height - gripper * sin(p)
    cos_elbow = (rw * rw + zw * zw - upper_arm ** 2 - forearm ** 2) / (2 * upper_arm * forearm)
    if not -1 <= cos_elbow <= 1:
        raise ValueError(f'({x}, {y}, {z}) mm is out of reach at pitch {pitch} deg')
    e = -acos(cos_elbow) if elbow_up else acos(cos_elbow)
    s = atan2(zw, rw) - atan2(forearm * sin(e), upper_arm + forearm * cos(e))
    return {
        'base': degrees(atan2(y, x)),
        'shoulder': degrees(s),
        'elbow': degrees(e),
        'wrist': degrees(p - s - e),
    }


def racu_to_geometric(angles):
    """RACU degrees (each link's angle above horizontal) -> joint-relative angles. Other keys pass through."""
    return {**angles, 'elbow': angles['elbow'] - angles['shoulder'], 'wrist': angles['wrist'] - angles['elbow']}


def geometric_to_racu(angles):
    """Joint-relative angles -> RACU degrees. Other keys pass through."""
    elbow = angles['shoulder'] + angles['elbow']
    return {**angles, 'elbow': elbow, 'wrist': elbow + angles['wrist']}
