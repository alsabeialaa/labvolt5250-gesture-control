"""tools/compare_ik.py: the offline A-vs-B replay on a made-up session. No hardware."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import compare_ik  # noqa: E402


def session(points):
    """A dual-camera session whose hand (identity mapping) asks for these tool points, 0.5 s apart."""
    columns = ['t', 'x', 'y', 'z', 'bend', 'status']
    rows = [[0.5 * i, *(p - h for p, h in zip(point, compare_ik.HOME)), 0.0, ''] for i, point in enumerate(points)]
    return {'cameraMode': 'dual', 'metadata': {'hand_to_arm_used': ((1, 0, 0), (0, 1, 0), (0, 0, 1))},
            'columns': columns, 'rows': rows}


class Replay(unittest.TestCase):
    # home, then a point that pitch 0 cannot reach inside settings.LIMITS but another pitch can
    S = session([compare_ik.HOME, (400.0, 0.0, 700.0)] + [(210.0, 0.0, 790.0 - i % 2 * 6) for i in range(20)])  # inside the fence; held there so the filter catches up

    def test_hold_is_stuck_where_search_follows(self):
        hold = compare_ik.summary(*compare_ik.replay(self.S, 'hold', follow_tilt=False))
        search = compare_ik.summary(*compare_ik.replay(self.S, 'search', follow_tilt=False))
        self.assertGreater(hold['stuck_%'], 0)
        self.assertGreater(hold['error_mm_p95'], 50)
        self.assertEqual(search['stuck_%'], 0)
        self.assertAlmostEqual(search['error_mm_p95'], 0, places=3)
        self.assertGreater(search['pitch_change_p95'], 0)


if __name__ == '__main__':
    unittest.main()
