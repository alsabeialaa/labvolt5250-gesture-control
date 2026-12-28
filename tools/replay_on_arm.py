"""Replay a recorded hand motion through the web application's own backend, on the real arm or the pretend one.

    python tools/replay_on_arm.py fake 20261130-165718 --ik hold          (pretend arm: nothing moves)
    python tools/replay_on_arm.py COM5 20261130-165718 --ik search        (MOVES THE ARM: area must be clear)

No cameras: a stand-in vision source plays back the session's hand rows (position, openness, bend, and the loops where
the hand was lost) in real time, through the same Backend, Follower, serial lock and pose polling as a live session.
Each run hard homes first, so every method starts from the same pose, and is recorded as a new session whose task is
"replay <session> <method>". Same input for every method: the arm's differences are the methods', not the operator's.
Limit: open loop. On the day the operator saw the arm and reacted to it; a replay does not.
"""
import argparse
import bisect
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'webapp')]
import settings  # noqa: E402
from hand_tracking import Sample  # noqa: E402


class Playback:
    """The recorded hand, played from go(). Before go() it holds the first seen position."""

    def __init__(self, rows, pinch_range):
        self.rows = [r for r in rows if r.get('t') is not None]
        self.times = [r['t'] - self.rows[0]['t'] for r in self.rows]
        self.first = next(r for r in self.rows if r.get('x') is not None)
        self.pinch_range, self.t0 = pinch_range, None
        self.duration = self.times[-1]

    def go(self):
        self.t0 = time.monotonic()

    def done(self):
        return self.t0 is not None and time.monotonic() - self.t0 > self.duration

    def row(self):
        if self.t0 is None:
            return self.first
        return self.rows[max(0, bisect.bisect_right(self.times, time.monotonic() - self.t0) - 1)]

    def pinch(self, r):
        o = r.get('open')
        return None if o is None or self.pinch_range is None else self.pinch_range[0] + o * (self.pinch_range[1] - self.pinch_range[0])


class PlaybackCamera:
    def __init__(self, playback):
        self.p, self.start = playback, time.monotonic()

    @property
    def frames(self):
        return int((time.monotonic() - self.start) * 30)

    def latest(self):
        r = self.p.row()
        if r.get('x') is None:
            return None
        return Sample(round(time.monotonic() * 30) / 30, (320.0, 240.0), self.p.pinch(r), 100.0, r.get('bend'))

    def frame(self):
        return None

    def previous(self):
        return None

    def handedness(self):
        return 'Right', 1.0

    def view(self):
        return None, None, None

    def close(self):
        pass


class PlaybackVision:
    """Stands in for CameraVision/FakeVision in the Backend."""

    def __init__(self, playback):
        self.p, self.phase = playback, None

    def open(self, name):
        return PlaybackCamera(self.p)

    def lens_problem(self, name, size):
        return None

    def lock(self, cameras, fresh=False):
        return 'playback', None

    def act(self, phase):
        self.phase = phase

    def locate(self, front, overhead, calibration, front_prev=None, overhead_prev=None):
        r = self.p.row()
        if r.get('x') is None or front is None or overhead is None:
            return None, 'hand not seen (recorded)'
        return (r['x'], r['y'], r['z']), None


def run(port, stem, method):
    import serve
    from following import Follower
    session = json.loads((ROOT / 'webapp' / 'sessions' / f'{stem}.json').read_text(encoding='utf-8'))
    rows = [dict(zip(session['columns'], r)) for r in session['rows']]
    meta = session.get('metadata') or {}
    hand_to_arm = meta.get('hand_to_arm_used') or settings.HAND_TO_ARM
    playback = Playback(rows, settings.PINCH_RANGE)
    backend = serve.make_backend(port, 'fake')
    backend.vision = PlaybackVision(playback)
    backend.make_follower = lambda arm, mode: Follower(
        arm, settings.WORKSPACE, hand_to_arm, settings.PITCH, pinch_range=settings.PINCH_RANGE,
        gripper_range=settings.GRIPPER_RANGE, wrist_range=(settings.LIMITS or {}).get('wrist_vs_forearm'), ik_method=method)
    describe = backend.describe

    def described():
        d = describe()
        return {**d, 'cameras': 'replay', 'replay_of': stem, 'hand_to_arm_used': hand_to_arm,
                'settings': {**d['settings'], 'IK_METHOD': method}}
    backend.describe = described
    clear = {'areaClear': True}
    print(f'{stem} {method}: {playback.duration:.0f} s of hand motion on {port}', flush=True)
    stopped_early = True
    try:
        backend.handle('connect', [])
        backend.handle('hardHome', [clear])
        for name in ('front', 'overhead'):
            backend.handle('cameraOn', [name])
        backend.handle('calibrateCameras', [])
        deadline = time.monotonic() + 5
        while backend.xyz is None and time.monotonic() < deadline:
            time.sleep(0.05)
        backend.handle('startFollowing', [{**clear, 'task': f'replay {stem} {method}'}])
        playback.go()
        while not playback.done() and backend.s['following']:
            time.sleep(0.1)
        stopped_early = not backend.s['following']
    finally:
        try:
            backend.handle('stopFollowing', [])
        finally:
            for name in list(backend.cams):
                backend.cams.pop(name).close()  # ends the vision loop
            if backend.arm:
                backend.arm.stop()
                backend.s['connected'] = False  # ends the pose poll
                time.sleep(0.5)
                backend.arm.close()
    newest = max((p for p in (ROOT / 'webapp' / 'sessions').glob('*.json') if not p.name.endswith('.labels.json')),
                 key=lambda p: p.stat().st_mtime)
    print(f'  -> {newest.stem}' + ('  (following stopped early: see the session events)' if stopped_early else ''), flush=True)
    return newest.stem


def _check():
    rows = [{'t': 10.0, 'x': None}, {'t': 10.5, 'x': 1, 'y': 2, 'z': 3, 'open': 0.5, 'bend': 0}, {'t': 11.0, 'x': None}]
    p = Playback(rows, (0.2, 1.2))
    assert p.row() is rows[1] and p.duration == 1.0 and abs(p.pinch(rows[1]) - 0.7) < 1e-12
    p.t0 = time.monotonic() - 0.7  # 0.7 s in: the row recorded at 0.5 s
    assert p.row() is rows[1]
    p.t0 = time.monotonic() - 1.2
    assert p.row() is rows[2] and p.done()


_check()

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('port', help="'fake' or a serial port such as COM5")
    ap.add_argument('sessions', nargs='+')
    ap.add_argument('--ik', nargs='+', default=['hold', 'search', 'sqp'], choices=('hold', 'search', 'sqp'))
    args = ap.parse_args()
    for stem in args.sessions:
        for method in args.ik:
            run(args.port, stem, method)
