"""3D position from two calibrated cameras, in millimetres in the calibration board's frame.

Workflow:
    1. Per camera, once: calibrate_intrinsics() from 10 or more views of the board -> K, dist.
    2. Per session: with the board lying still where both cameras see it, camera_pose() for each
       camera, then projection_matrix() -> P_front, P_overhead.
    3. Per frame pair: undistort() each camera's pixel, then triangulate().

Board frame (OpenCV convention): origin at the board's first corner, x along its long side,
y along its short side, z pointing INTO the board. A hand above a board on a table has negative z.

Place the board so each camera sees it at an angle: a head-on view of a flat board fixes the
camera's position less well (about 8 mm error at 700 mm in a synthetic test, against 1-2 mm at an angle).

Never mirror (cv2.flip) an image before using it here: mirrored markers cannot be decoded
and a mirrored view breaks the geometry. Mirror only the copy shown on screen.
"""
from collections import namedtuple

import cv2
import numpy as np

import settings



def set_board(square_mm, marker_mm):
    """Use the printed board's measured sizes from now on (the web app's Setup page sets them; a print can come out
    squeezed). Every function here reads BOARD and _DETECTOR when called, so no restart is needed."""
    global BOARD, _DETECTOR
    BOARD = cv2.aruco.CharucoBoard(settings.BOARD_SQUARES, float(square_mm), float(marker_mm),
                                   cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_5X5_100))
    _DETECTOR = cv2.aruco.CharucoDetector(BOARD)


# The printed board, sizes from settings.py (7 x 5 squares; measured 36 mm with 18 mm markers on 2026-11-30).
set_board(settings.BOARD_SQUARE_MM, settings.BOARD_MARKER_MM)

Detection = namedtuple('Detection', 'corners ids')


def detect_board(gray):
    """Find the board's inner corners in a greyscale image. None if fewer than 6 are visible."""
    corners, ids, _, _ = _DETECTOR.detectBoard(gray)
    if ids is None or len(ids) < 6:
        return None
    return Detection(corners, ids)


def calibrate_intrinsics(detections, image_size):
    """Lens parameters from several views of the board. Returns (K, dist, rms reprojection error in px).

    image_size is (width, height). An rms above about 1 px means the views were poor; retake them.
    """
    points = [BOARD.matchImagePoints(d.corners, d.ids) for d in detections]
    rms, K, dist, _, _ = cv2.calibrateCamera([p[0] for p in points], [p[1] for p in points], image_size, None, None)
    return K, dist, rms


def camera_pose(detection, K, dist):
    """Where the board is relative to the camera: (R, t) with camera_point = R @ board_point + t."""
    object_points, image_points = BOARD.matchImagePoints(detection.corners, detection.ids)
    ok, rvec, tvec = cv2.solvePnP(object_points, image_points, K, dist)
    if not ok:
        raise ValueError('could not solve the camera pose from this view of the board')
    return cv2.Rodrigues(rvec)[0], tvec.ravel()


def pose_error(detection, K, dist, R, t):
    """How well a pose fits its view: RMS pixel distance between the corners seen and where the pose puts them."""
    object_points, image_points = BOARD.matchImagePoints(detection.corners, detection.ids)
    projected, _ = cv2.projectPoints(object_points, cv2.Rodrigues(R)[0], t, K, dist)
    return float(np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - image_points.reshape(-1, 2)) ** 2, axis=1))))


def camera_centre(K, P):
    """Where a camera is, in the board frame (mm), from its projection matrix P = K [R | t]."""
    Rt = np.linalg.inv(K) @ P
    return -Rt[:, :3].T @ Rt[:, 3]


def projection_matrix(K, R, t):
    return K @ np.column_stack([R, t])


def lens_summary(K, dist, rms, size):
    """The lens calibration as plain values for people to read (the .npz next to it is what the code loads)."""
    w, h = (int(v) for v in size)
    d = [float(v) for v in np.ravel(dist)]
    fov = lambda f, n: round(float(np.degrees(2 * np.arctan(n / (2 * f)))), 1)
    return {
        'picture_size_px': [w, h],
        'focal_length_px': {'fx': round(float(K[0, 0]), 2), 'fy': round(float(K[1, 1]), 2)},
        'principal_point_px': {'cx': round(float(K[0, 2]), 2), 'cy': round(float(K[1, 2]), 2)},
        'field_of_view_deg': {'horizontal': fov(K[0, 0], w), 'vertical': fov(K[1, 1], h)},
        'distortion': dict(zip(('k1', 'k2', 'p1', 'p2', 'k3'), (round(v, 5) for v in d))),
        'reprojection_error_px': round(float(rms), 3),
    }


def undistort(uv, K, dist):
    """Remove lens distortion from one pixel coordinate; the result is still in pixels."""
    return cv2.undistortPoints(np.asarray(uv, dtype=np.float64).reshape(1, 1, 2), K, dist, P=K).ravel()


def triangulate(P1, P2, uv1, uv2):
    """3D point seen at pixel uv1 by camera 1 and uv2 by camera 2 (both undistorted).

    Returns (xyz, error): error is the larger reprojection error in pixels. A large error means
    the two detections do not agree (different moments, a wrong landmark, or stale calibration);
    the caller should drop that sample. It cannot catch everything: a disagreement along the other
    camera's line of sight only changes the depth and leaves the error small, so pair frames by
    timestamp as well.
    """
    uv1, uv2 = (np.asarray(uv, dtype=np.float64).reshape(2, 1) for uv in (uv1, uv2))
    homogeneous = cv2.triangulatePoints(P1, P2, uv1, uv2)
    xyz = (homogeneous[:3] / homogeneous[3]).ravel()

    def reprojection_error(P, uv):
        p = P @ np.append(xyz, 1.0)
        return float(np.linalg.norm(p[:2] / p[2] - uv.ravel()))

    return xyz, max(reprojection_error(P1, uv1), reprojection_error(P2, uv2))
