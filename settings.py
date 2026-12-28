"""Values that describe THIS setup. Everything marked "measure" is a placeholder until the lab checks are done
(docs/lab-checklist.md). The arm will not move while LIMITS is None."""

PORT = 'COM6'  # 2026-11-26: adapter on the USB hub, Prolific driver 3.3.11.152 picked in Device Manager (3.9.6 refuses the chip). COM5 on the laptop's own port.
# OpenCV camera numbers. They can change when cameras are plugged into other ports or in another order.
# Checked 2026-11-22 by covering each camera: 1 is the laptop's own (HP Wide Vision), unused.
FRONT_CAMERA = 2      # Fantech Luminous C30 (wide lens), in the USB port the arm's adapter (COM5) uses; faces the operator
OVERHEAD_CAMERA = 0   # Logitech (USB 046D:081D), above the operator's head

# {joint: (min_deg, max_deg)} in RACU degrees (each link's angle above horizontal). Lab checklist step 7: each
# joint jogged to the furthest end the user judged safe (2026-11-21 and 2026-11-23, the lab notebook), then 5 deg
# taken off every end as a margin. Elbow and wrist stops are relative to the link before them, so the absolute
# elbow and wrist ranges are only what the shoulder range plus those relative ranges allow.
LIMITS = {
    'base': (-152.5, 145.1),             # ends -157.5 (CW, -104968 counts) and +150.1 (CCW, 100083)
    'shoulder': (-23.9, 116.7),          # ends -28.9 (down, -89243) and 121.7 (up, 11165)
    'elbow_vs_upper_arm': (-118.6, 117.8),  # ends -123.6 (down, 12422) and +122.8 (up, -151846), shoulder at 105
    'elbow': (-142.5, 234.5),            # shoulder range + elbow_vs_upper_arm
    'wrist_vs_forearm': (-80.5, 69.0),   # ends -85.5 and +74.0 relative to the forearm (2026-11-21)
    'wrist': (-223.0, 303.5),            # elbow range + wrist_vs_forearm
    'gripper_rotate': (-10, 10),         # roll is held fixed while following (user choice); not measured
    'gripper': (0.0, 5.5),               # OSRI gripper units: 0 after hard home; 5.5 widest without a beep (2026-11-21)
}
# Phantom limits: degrees kept free inside every joint range above, on top of the 5 deg already taken off, so no joint
# reaches the end it was measured at. Not the gripper (its range is in gripper units). Above 9 gripper_rotate closes.
PHANTOM_MARGIN = 3
LIMITS = LIMITS and {name: (low, high) if name == 'gripper' else (low + PHANTOM_MARGIN, high - PHANTOM_MARGIN)
          for name, (low, high) in LIMITS.items()}

# Tool-point fence in mm, arm frame: ((xmin, xmax), (ymin, ymax), (zmin, zmax)). measure: lab, with the area clear.
# x to 600 (2026-11-26, for forward reach): inside LIMITS the arm reaches 640 mm at home height, 690-750 mm lower.
WORKSPACE = ((200, 600), (-200, 200), (450, 800))

# Hand displacement (calibration-board frame, mm) -> arm displacement (arm frame, mm); rows are arm forward, left, up.
# Measured 2026-11-26 14:53 with tools/two_cam_directions.py (Fantech front, Logitech overhead; views agreed in 96%
# of loops), made an exact rotation (rows moved 5-7 deg); the forward row is then x1.5 so the hand need not reach as far.
# Only valid with CAMERA_LOCK_FILE from the same check: if either camera moves, run the check again.
HAND_TO_ARM = ((-0.825, -0.375, -1.2), (0.03, 0.95, -0.32), (0.84, -0.2, -0.51))
# Camera positions saved by that check. When this file exists, "lock the cameras" (c in follow.py, Calibrate in the
# web app) loads it instead of finding the board, so HAND_TO_ARM keeps matching. None: always use the board.
CAMERA_LOCK_FILE = 'calibration/two_cam_lock.npz'
# The printed ChArUco board (legacy/2026-old-folder/ChArUco gen.py): squares across and down, square and marker sizes
# in mm. measure: after any reprint, check one square with a ruler (printers often scale the page).
BOARD_SQUARES = (7, 5)
BOARD_SQUARE_MM = 36.0  # measured with a meter 2026-11-30 (the file says 38: the print came out squeezed)
BOARD_MARKER_MM = 18.0  # shortcut: scaled 19 x 36/38, assuming the print shrank evenly; measure one marker to confirm
OVERHEAD_VIEW_FLIP = 1  # display only: cv2.flip code for the overhead picture (1 = mirror left-right); None = as seen

# follow_single.py: hand displacement in the webcam's frame (x right in the image, y down, z away from the camera)
# -> arm displacement (x forward, y left, z up). Assumes the operator and the arm both face the laptop:
# hand toward the camera = arm forward, hand to the operator's left (image right) = arm left, hand up = arm up.
# check: in the dry run, each hand direction should print the matching arm direction; flip a sign if not.
SINGLE_HAND_TO_ARM = ((0, 0, -1), (1, 0, 0), (0, -1, 0))
FRONT_FOV_DEG = 81.8   # front camera (Fantech), measured horizontal field of view (calibration/front.json, 2026-11-22)
HAND_MM = 90.0         # shortcut: a typical adult's wrist-to-middle-knuckle length; measure the operator's hand to scale motion exactly
CLOSED_PINCH = 0.5     # below this the hand counts as closed (measured: closed 0.13-0.18, relaxed open 0.8-1.2, 2026-11-23)

PITCH = 0.0            # tool angle above horizontal, degrees
# What following does when the pitch asked for cannot reach the hand's target (following.py, Follower ik_method):
# 'hold' (method A) keeps the arm still; 'search' (method B, OIKS Algorithm 1) sends the nearest pitch that reaches it;
# 'sqp' (method C, needs scipy) optimises all three angles from the last ones sent, pitch kept close to the one asked for.
# Chosen 2026-12-05: on the same recorded hand motion the arm was stuck 30-67 % of loops with 'hold', 0 % with 'search'.
IK_METHOD = 'search'

# The gripper follows the hand's openness (thumb tip to index tip, divided by the hand's size).
# Until BOTH are set, following leaves the gripper at the opening it had when following started.
# (closed, open) pinch ratios of the operator's hand. measure: python hand_tracking.py, once with the
# hand pinched shut and once wide open; use the median of each.
PINCH_RANGE = (0.14, 2.19)  # measured 2026-11-22, front camera (Fantech), 10 s each, hand seen in 289 frames each: closed median 0.14 (0.01-0.40), open median 2.19 (min 1.57). Laptop webcam 2026-11-20 gave (0.15, 2.08).
# (closed, open) gripper openings in OSRI gripper units. measure: lab checklist step 10.
GRIPPER_RANGE = (0.4, 5.5)  # measured 2026-11-21: 0.4 jaws just closed; 5.5 widest without a beep (1->10, 3->45, 5->76 mm)
MAX_PAIR_GAP = 0.040    # seconds allowed between the two cameras' samples (one frame at 30 fps is 0.033)
MAX_VIEW_ERROR = 20.0   # pixels of reprojection error above which a 3D sample is dropped (8 dropped 37% on 2026-11-26; the usual gap is 12-20)
MAX_SAMPLE_SPAN = 0.15  # seconds: the longest gap between one camera's two samples that is still interpolated across
