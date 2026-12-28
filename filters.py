"""Smoothing for hand-tracking signals."""
from math import pi


class OneEuroFilter:
    """Low-pass filter whose cutoff rises with speed: smooth when slow, responsive when fast.

    G. Casiez, N. Roussel, D. Vogel, "1 Euro Filter", CHI 2012. One instance per signal (x, y, z ...).
    Tuning (from the paper): set beta = 0 and lower min_cutoff until a still hand stops
    shaking, then raise beta until fast motion no longer lags.
    """

    def __init__(self, min_cutoff=1.0, beta=0.0, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self._t = self._x = None
        self._dx = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        return 1 / (1 + 1 / (2 * pi * cutoff * dt))

    def __call__(self, x, t):
        """x: new sample. t: its timestamp in seconds. Returns the smoothed value."""
        if self._t is None:
            self._t, self._x = t, x
            return x
        dt = t - self._t
        if dt <= 0:
            return self._x
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx += a_d * ((x - self._x) / dt - self._dx)
        a = self._alpha(self.min_cutoff + self.beta * abs(self._dx), dt)
        self._x += a * (x - self._x)
        self._t = t
        return self._x
