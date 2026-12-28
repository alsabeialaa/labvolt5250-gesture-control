"""Lab step 10: move ONLY the gripper to a value in OSRI gripper units, and print the position after.

    python tools/set_gripper.py 1.0

The joints are sent back exactly where they are, under temporary limits of +-2 degrees around the
current pose, so the library refuses anything that would move another joint.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import settings  # noqa: E402
from labvolt5250.arm import Arm  # noqa: E402
from labvolt5250.units import JOINTS  # noqa: E402

value = float(sys.argv[1])
low, high = settings.LIMITS['gripper']
assert low <= value <= high, f'gripper units outside {low}..{high} (settings.LIMITS)'  # checked before the port opens
with Arm.open(settings.PORT, on_line=print) as arm:
    pose = arm.get_position()
    arm.limits = {joint: (pose[joint] - 2, pose[joint] + 2) for joint in JOINTS} | {'gripper': (low, high)}
    arm.move_to({joint: pose[joint] for joint in JOINTS}, gripper=value)
    print('AFTER:', arm.get_position())
