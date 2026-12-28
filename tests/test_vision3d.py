"""Two-camera 3D reconstruction, checked with synthetic cameras and rendered board images. No camera is used."""
import unittest

import cv2
import numpy as np

import vision3d

K = np.array([[800.0, 0, 320], [0, 800.0, 240], [0, 0, 1]])
SIZE = (640, 480)


def look_at(camera_pos, target, down):
    """Rotation and translation of a camera at camera_pos looking at target (world -> camera)."""
    z = np.subtract(target, camera_pos, dtype=float)
    z /= np.linalg.norm(z)
    x = np.cross(down, z)
    x /= np.linalg.norm(x)
    R = np.stack([x, np.cross(z, x), z])
    return R, -R @ np.asarray(camera_pos, dtype=float)


def project(R, t, point):
    p = K @ (R @ np.asarray(point, dtype=float) + t)
    return p[:2] / p[2]


def render_board(R, t):
    """Picture of the flat board (in the world z = 0 plane) as seen by the camera (K, R, t)."""
    px_per_mm = 4
    (across, down), square = vision3d.BOARD.getChessboardSize(), vision3d.BOARD.getSquareLength()
    flat = vision3d.BOARD.generateImage((int(across * square * px_per_mm), int(down * square * px_per_mm)))
    to_mm = np.diag([1 / px_per_mm, 1 / px_per_mm, 1])
    homography = K @ np.column_stack([R[:, 0], R[:, 1], t]) @ to_mm
    return cv2.warpPerspective(flat, homography, SIZE, borderValue=255)


class Triangulate(unittest.TestCase):
    # Front camera looks along +y at the workspace; overhead camera looks straight down.
    front = look_at((0, -900, 300), (0, 0, 300), down=(0, 0, -1))
    overhead = look_at((0, 0, 1500), (0, 0, 0), down=(0, 1, 0))

    def setUp(self):
        self.P1 = vision3d.projection_matrix(K, *self.front)
        self.P2 = vision3d.projection_matrix(K, *self.overhead)

    def test_recovers_a_known_point(self):
        hand = (120.0, 50.0, 280.0)
        xyz, error = vision3d.triangulate(self.P1, self.P2, project(*self.front, hand), project(*self.overhead, hand))
        np.testing.assert_allclose(xyz, hand, atol=1e-3)
        self.assertLess(error, 1e-3)

    def test_reports_reprojection_error_when_the_views_disagree(self):
        hand = (120.0, 50.0, 280.0)
        # Sideways to the front camera's line of sight. (A shift along that line only changes the depth
        # and is nearly invisible to this check: 0.9 px for the same 12 px.)
        shifted = project(*self.overhead, hand) + (12, 0)
        _, error = vision3d.triangulate(self.P1, self.P2, project(*self.front, hand), shifted)
        self.assertGreater(error, 3)


class Board(unittest.TestCase):
    # OpenCV's board frame: x right, y down the printed page, z INTO the board.
    # A camera that sees the printed side is therefore at negative z.
    centre = (133, 95, 0)
    pose = look_at((133, 95, -700), centre, down=(0, 1, 0))

    def test_finds_the_board_in_a_rendered_view(self):
        detection = vision3d.detect_board(render_board(*self.pose))
        self.assertGreaterEqual(len(detection.ids), 20)  # a 7x5 board has 24 inner corners

    def test_no_board_gives_none(self):
        self.assertIsNone(vision3d.detect_board(np.full((480, 640), 255, np.uint8)))

    def test_camera_pose_from_the_board(self):
        # Viewed at an angle. A head-on view of a flat board is the weak case: about 8 mm off at 700 mm.
        view = look_at((400, 95, -600), self.centre, down=(0, 1, 0))
        R, t = vision3d.camera_pose(vision3d.detect_board(render_board(*view)), K, None)
        camera_position = -R.T @ t
        np.testing.assert_allclose(camera_position, (400, 95, -600), atol=3)

    def test_intrinsics_from_several_views(self):
        views = [look_at(pos, self.centre, down=(0, 1, 0))
                 for pos in [(133, 95, -700), (400, 95, -600), (-150, 95, -600), (133, 380, -600), (133, -200, -600),
                             (380, 350, -650), (-100, -150, -650)]]
        detections = [vision3d.detect_board(render_board(*v)) for v in views]
        K_found, dist, rms = vision3d.calibrate_intrinsics(detections, SIZE)
        self.assertLess(rms, 1.0)
        self.assertAlmostEqual(K_found[0, 0], 800, delta=40)
        self.assertAlmostEqual(K_found[0, 2], 320, delta=25)


if __name__ == '__main__':
    unittest.main()
