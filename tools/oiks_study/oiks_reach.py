"""Share of the WORKSPACE fence reachable with the limits in force: pitch 0 elbow-up (now), + elbow-down, + pitch search. No hardware."""
import itertools, sys
sys.path.insert(0, '.')
import settings
from labvolt5250.kinematics import inverse, geometric_to_racu
lim = settings.LIMITS
def ok(a):
    for j in ('base', 'shoulder', 'elbow', 'wrist'):
        lo, hi = lim[j]
        if not lo <= a[j] <= hi: return False
    for key, j, b in (('elbow_vs_upper_arm', 'elbow', 'shoulder'), ('wrist_vs_forearm', 'wrist', 'elbow')):
        lo, hi = lim[key]
        if not lo <= a[j] - a[b] <= hi: return False
    return True
def solve(p, pitch, ups):
    for up in ups:
        try:
            a = geometric_to_racu(inverse(*p, pitch=pitch, elbow_up=up))
            if ok(a): return a
        except ValueError: pass
(x0, x1), (y0, y1), (z0, z1) = settings.WORKSPACE
pts = [(x0 + (x1 - x0) * i / 20, y0 + (y1 - y0) * j / 20, z0 + (z1 - z0) * k / 20) for i, j, k in itertools.product(range(21), repeat=3)]
search = [0] + [s * d for d in range(1, 91) for s in (1, -1)]  # outward from the requested pitch, 1 deg steps, like OIKS Algorithm 1
cases = {'now: pitch 0, elbow up': lambda p: solve(p, 0, (True,)),
         '+ elbow down': lambda p: solve(p, 0, (True, False)),
         '+ pitch search, elbow up': lambda p: next((a for d in search if (a := solve(p, d, (True,)))), None),
         '+ pitch search, both elbows': lambda p: next((a for d in search if (a := solve(p, d, (True, False)))), None)}
for name, f in cases.items():
    n = sum(f(p) is not None for p in pts); print(f'{name:30s} {n}/{len(pts)} = {100*n/len(pts):.1f}%')
dev = [min(abs(d) for d in search if solve(p, d, (True,))) for p in pts if solve(p, 0, (True,)) is None and any(solve(p, d, (True,)) for d in search)]
dev.sort(); print('pitch change needed where pitch 0 fails: median', dev[len(dev)//2], 'max', dev[-1], 'n', len(dev))
