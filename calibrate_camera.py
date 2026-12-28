"""Measure one camera's lens parameters from views of the printed ChArUco board.

    python calibrate_camera.py --camera 0 --name front
    python calibrate_camera.py --camera 1 --name overhead

Hold the board in front of the camera and keep changing its angle and distance; tilt it, do not
only hold it flat-on. A view is taken automatically about every 1.5 s while the board is visible.
The result is saved to calibration/<name>.npz. Press q to stop early.
"""
import argparse
import json
import os
from datetime import datetime
import time

import cv2
import numpy as np

import vision3d

parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument('--camera', type=int, required=True)
parser.add_argument('--name', required=True, help='front or overhead')
parser.add_argument('--views', type=int, default=20)
parser.add_argument('--size', type=int, nargs=2, default=(640, 480), metavar=('W', 'H'),
                    help='picture size; must match the one the session uses (HandCamera: 640 x 480)')
args = parser.parse_args()

capture = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
if not capture.isOpened():
    raise SystemExit(f'camera {args.camera} could not be opened')
capture.set(cv2.CAP_PROP_FRAME_WIDTH, args.size[0])
capture.set(cv2.CAP_PROP_FRAME_HEIGHT, args.size[1])
detections, last_taken, size = [], 0.0, None
while len(detections) < args.views:
    ok, frame = capture.read()
    if not ok:
        continue
    size = (frame.shape[1], frame.shape[0])
    detection = vision3d.detect_board(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    if detection is not None and len(detection.ids) >= 12 and time.monotonic() - last_taken > 1.5:
        detections.append(detection)
        last_taken = time.monotonic()
    if detection is not None:
        cv2.aruco.drawDetectedCornersCharuco(frame, detection.corners, detection.ids)
    cv2.putText(frame, f'{len(detections)} / {args.views} views', (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.imshow('Lens calibration (q to stop)', frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break
capture.release()
cv2.destroyAllWindows()

if len(detections) < 8:
    raise SystemExit(f'only {len(detections)} views; at least 8 are needed. Nothing was saved.')
K, dist, rms = vision3d.calibrate_intrinsics(detections, size)
os.makedirs('calibration', exist_ok=True)
np.savez(f'calibration/{args.name}.npz', K=K, dist=dist, rms=rms, size=size)
summary = {'camera': args.name, 'opencv_index': args.camera, 'calibrated': datetime.now().isoformat(timespec='minutes'),
           'views': len(detections), 'board': '7 x 5 ChArUco, DICT_5X5_100 (vision3d.BOARD)', **vision3d.lens_summary(K, dist, rms, size)}
with open(f'calibration/{args.name}.json', 'w') as f:
    json.dump(summary, f, indent=2)
print(f'{len(detections)} views, reprojection error {rms:.2f} px (under 1 px is good), saved to calibration/{args.name}.npz')
print('focal length (px):', round(float(K[0, 0]), 1), round(float(K[1, 1]), 1))
