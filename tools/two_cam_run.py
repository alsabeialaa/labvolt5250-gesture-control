"""Two-camera run: the Fantech (2) faces the operator, the Logitech (0) is overhead (lab, 2026-11-26 afternoon).
Run from the project folder:  python tools/two_cam_run.py [--arm]
Needs calibration/two_cam_lock.npz and HAND_TO_ARM from tools/two_cam_directions.py, made with the cameras as they are now."""
import collections
import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the project folder
import numpy as np
import settings
import following

# Cameras and serial port come from settings.py (FRONT_CAMERA, OVERHEAD_CAMERA, PORT); on 2026-11-26 they were 2, 0 and COM6.
# Rows (arm forward, left, up) measured 2026-11-26 14:53 with tools/two_cam_directions.py and the lock it saved
# (views agreed in 96% of loops), made an exact rotation (each row moved 5-7 deg). Remeasure if either camera moves.
settings.HAND_TO_ARM = ((-0.55, -0.25, -0.8), (0.03, 0.95, -0.32), (0.84, -0.2, -0.51))
# Forward reach for the demo: the arm reaches 640 mm at home height and 690-750 mm lower (inverse() inside
# settings.LIMITS), so the box goes to 600 mm instead of 450, and hand forward counts 1.5x so it gets there.
settings.WORKSPACE = ((200, 600),) + tuple(settings.WORKSPACE[1:])
# x2.5 for the demo recordings (user, 2026-11-26): ~12 cm of hand reaches the 600 mm edge; backward stops at 200 mm anyway
settings.HAND_TO_ARM = (tuple(2.5 * v for v in settings.HAND_TO_ARM[0]),) + settings.HAND_TO_ARM[1:]
settings.MAX_VIEW_ERROR = 20.0  # px; at 8 the views' usual 12-20 px gap dropped 37% of samples (run of 2026-11-26)
settings.OVERHEAD_VIEW_FLIP = 1  # display only: mirror the overhead picture left-right so it moves the way the hand does
LENS = {}  # each camera in its own role, so each lens file under its own name
if settings.HAND_TO_ARM is None:
    sys.exit('HAND_TO_ARM not measured for this camera layout: run tools/two_cam_directions.py first')
real_load = np.load
np.load = lambda path, *a, **k: real_load(LENS.get(str(path), path), *a, **k)

counts = collections.Counter()
update = following.Follower.update


UP = np.array(settings.HAND_TO_ARM[2]) / np.linalg.norm(settings.HAND_TO_ARM[2])  # arm-up direction in hand coordinates, square to the others
DOWN_GAIN = 2.5  # user, 2026-11-26 recordings: hand DOWN counts 2.5x (~11 cm from home reaches the 450 mm floor); up stays 1x


def boost_down(hand, home):
    """Moves the hand further along UP by the extra down gain when it is below where following started."""
    down = min(0.0, float(UP @ (np.asarray(hand) - home)))
    return tuple(np.asarray(hand) + (DOWN_GAIN - 1) * down * UP)


assert np.allclose(UP @ np.array(boost_down(-UP * 10, np.zeros(3))), -25)  # 10 mm down -> 25 mm down
assert np.allclose(boost_down(UP * 10, np.zeros(3)), UP * 10)                # up unchanged


def logged(self, hand, *a, **k):
    if hand is not None and self._hand_home is not None:
        hand = boost_down(hand, np.asarray(self._hand_home))
    s = update(self, hand, *a, **k)
    counts[s] += 1
    if s == 'sent' or sum(counts.values()) % 30 == 0:
        print('%.2f' % time.monotonic(), s, round(self._grip_sent, 2), dict(counts), flush=True)
    return s


following.Follower.update = logged
import follow
follow.Follower = following.Follower


def saved_lock(frames, lenses):
    """c loads the camera positions saved by tools/two_cam_directions.py, so HAND_TO_ARM (measured in that
    lock's board frame) stays right wherever the board is now. Only valid while the cameras have not moved."""
    data = real_load(settings.CAMERA_LOCK_FILE)
    return {n: tuple(data[f'{n}_{k}'] for k in 'KdP') for n in ('front', 'overhead')}, None


follow.lock_cameras = saved_lock
sys.argv = ['follow.py'] + sys.argv[1:]
try:
    follow.main()
finally:
    print('FINAL', dict(counts), flush=True)
