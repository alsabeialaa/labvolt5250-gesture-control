"""One-Euro filter (Casiez, Roussel & Vogel, CHI 2012)."""
import statistics
import unittest
from math import pi

from filters import OneEuroFilter

# With cutoff 1 Hz and dt = 1/(2*pi) s, the smoothing factor is exactly 0.5 (worked by hand from the paper's formula).
HALF_DT = 1 / (2 * pi)


class OneEuro(unittest.TestCase):
    def test_first_sample_passes_through(self):
        self.assertEqual(OneEuroFilter()(42.0, t=0.0), 42.0)

    def test_step_response_matches_hand_worked_values(self):
        f = OneEuroFilter(min_cutoff=1.0, beta=0.0)
        self.assertEqual(f(0.0, t=0.0), 0.0)
        self.assertAlmostEqual(f(10.0, t=HALF_DT), 5.0)
        self.assertAlmostEqual(f(10.0, t=2 * HALF_DT), 7.5)

    def test_reduces_jitter_of_a_still_hand(self):
        f = OneEuroFilter(min_cutoff=1.0, beta=0.0)
        raw = [100.0 + (1.0 if i % 2 else -1.0) for i in range(120)]  # +-1 mm shake at 30 Hz
        smooth = [f(x, t=i / 30) for i, x in enumerate(raw)]
        self.assertLess(statistics.pstdev(smooth[30:]), 0.2 * statistics.pstdev(raw))

    def test_beta_reduces_lag_on_fast_motion(self):
        def final_lag(beta):
            f = OneEuroFilter(min_cutoff=1.0, beta=beta)
            for i in range(60):  # hand moving at 600 mm/s
                out = f(20.0 * i, t=i / 30)
            return 20.0 * 59 - out

        self.assertLess(final_lag(beta=0.05), 0.5 * final_lag(beta=0.0))

    def test_repeated_timestamp_does_not_divide_by_zero(self):
        f = OneEuroFilter()
        f(1.0, t=0.0)
        self.assertEqual(f(5.0, t=0.0), 1.0)


if __name__ == '__main__':
    unittest.main()
