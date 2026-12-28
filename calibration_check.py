"""The two-camera calibration checks in plain words, for the web app's Setup page.

Same measurement as tools/two_cam_directions.py: after the cameras are locked on the board, the person holds still,
moves the hand forward, back, to the arm's left, back, up; the last second of each phase gives the hand's position.
The three moves give HAND_TO_ARM (rows: arm forward, left, up, in the board frame). Every check below says what went
wrong and what to do, with the limits learned at the lab on 2026-11-26. Needs numpy only, so it is easy to test.
"""
import hashlib
import json
import re
import statistics
import time
from pathlib import Path

import numpy as np

# (name, prompt, seconds): the same timing as tools/two_cam_directions.py
PHASES = (('hold', 'Hold your hand still', 3),
          ('forward', 'Move your hand FORWARD (away from the arm’s base) about 15 cm, and hold', 4),
          ('back1', 'Move back to the start, and hold', 3),
          ('left', 'Move your hand to the ARM’S LEFT about 15 cm, and hold', 4),
          ('back2', 'Move back to the start, and hold', 3),
          ('up', 'Move your hand UP about 15 cm, and hold', 4))
SETTLED = 1.0          # s: only the last second of each phase is used, once the hand has stopped
GET_READY = 3.0        # s before the first phase
FRESH = 0.3            # s: a camera "sees the hand" when its newest sample is this recent
MIN_MOVE_MM = 50       # a move shorter than this was not registered
TARGET_MM = 150        # the prompts ask for about 15 cm: the page's live bar is full here
MIN_ROW_ANGLE = 60     # degrees: the three directions should be near perpendicular (90)
MAX_DISAGREE = 0.20    # fraction of loops where the two views disagree before the lock is called poor
MIN_SEEN = 0.80        # fraction of loops each camera must see the hand
MAX_JITTER_MM = 5.0    # spread of the hand's position while held still
FORWARD_GAIN = 1.5     # as in settings.HAND_TO_ARM: the forward row is scaled so the hand need not reach as far


def problem(code, message, blocking=True):
    """blocking: the result should not be saved. A warning (not blocking) says what makes following worse."""
    return {'code': code, 'message': message, 'blocking': blocking}


def lens_problem(lens_file, size=(640, 480), name='front'):
    """None if the lens calibration file exists and matches the picture size, else a problem saying how to fix it."""
    redo = f'Run  python calibrate_camera.py --camera <index> --name {name}  with this camera giving {size[0]} x {size[1]}.'
    path = Path(lens_file)
    if not path.exists():
        return problem('lens_missing', f'The {name} camera has no lens calibration ({path.name}). {redo}')
    data = np.load(path)
    measured = tuple(int(v) for v in data['size'])
    if measured != tuple(size):
        return problem('lens_size', f'The {name} camera’s lens was calibrated at {measured[0]} x {measured[1]} but the camera now '
                                    f'gives {size[0]} x {size[1]}. {redo}')
    if 'rms' in data.files and float(data['rms']) >= 1.0:
        return problem('lens_rough', f'The {name} camera’s lens calibration is rough ({float(data["rms"]):.2f} px; under 1 px is good). '
                                     f'{redo} Show the board in about 20 places all over the picture.', blocking=False)
    return None


def lock_advice(message):
    """follow.lock_cameras' refusal -> what went wrong and what to do about it."""
    missing = re.search(r'board not visible to: (.+)', message)
    if missing:
        return (f'The board is not seen by the {missing.group(1)} camera. Tilt the board toward that camera and bring it '
                'closer, so it fills more of the picture, with both cameras seeing the whole board.')
    corners = re.search(r'the (\w+) camera sees only (\d+)', message)
    if corners:
        return (f'The {corners.group(1)} camera sees only {corners.group(2)} of the board’s 24 corners (12 are needed). '
                'Tilt the board toward that camera and bring it closer, so it fills more of the picture.')
    if 'fits poorly' in message:
        return f'{message[0].upper()}{message[1:]}. Hold the board still and flat, facing both cameras.'
    return message[0].upper() + message[1:] + '.'


class DirectionCheck:
    """Times the phases and gathers samples. Call feed() once per vision loop; it returns where the check is."""

    def __init__(self, start):
        self.start = start + GET_READY
        self.samples = {name: [] for name, _, _ in PHASES}
        self.loops, self.disagree, self.disagree_px = 0, 0, []
        self.seen = {'front': 0, 'overhead': 0}
        self.first = None  # the hand's first position while held still
        self.moved_mm = None  # how far the hand is from where it was held at the start, live, for the page's bar

    def phase(self, now):
        """(index, name, prompt, seconds left): index -1 while getting ready, len(PHASES) once done."""
        if now < self.start:
            return -1, 'ready', f'Get ready: {PHASES[0][1].lower()}', self.start - now
        t = now - self.start
        for i, (name, prompt, seconds) in enumerate(PHASES):
            if t < seconds:
                return i, name, prompt, seconds - t
            t -= seconds
        return len(PHASES), 'done', 'Done', 0.0

    def feed(self, now, xyz, reason, front_t=None, overhead_t=None):
        """One vision loop: the hand's position (or None and the reason) and when each camera last saw the hand."""
        i, name, prompt, left = self.phase(now)
        if 0 <= i < len(PHASES):
            self.loops += 1
            self.seen['front'] += front_t is not None and front_t > now - FRESH
            self.seen['overhead'] += overhead_t is not None and overhead_t > now - FRESH
            px = re.search(r'views disagree \((\d+)', reason or '')
            if px:
                self.disagree += 1
                self.disagree_px.append(int(px.group(1)))
            if xyz is not None and left <= SETTLED:
                self.samples[name].append(tuple(float(v) for v in xyz))
            if name == 'hold' and xyz is not None and self.first is None:
                self.first = tuple(float(v) for v in xyz)
            start = self.samples['hold'] or ([self.first] if self.first else [])  # the settled hold's mean once there is one
            if xyz is not None and start:
                self.moved_mm = float(np.linalg.norm(np.asarray(xyz, float) - np.mean(np.asarray(start, float), axis=0)))
        return i, name, prompt, left

    def finish(self):
        return directions(self.samples, self.loops, self.seen, self.disagree, self.disagree_px)


def directions(samples, loops, seen, disagree, disagree_px):
    """Samples per phase -> {'rotation', 'rows', 'moves_mm', 'jitter_mm', 'stats', 'problems'}.
    rotation: the exact rotation nearest the measured rows (no forward gain), or None while a blocking problem remains."""
    problems = []
    stats = {'loops': loops, 'seen': {k: (v / loops if loops else 0.0) for k, v in seen.items()},
             'disagree': disagree / loops if loops else 0.0,
             'disagree_median_px': statistics.median(disagree_px) if disagree_px else None}
    result = {'rotation': None, 'rows': None, 'moves_mm': None, 'jitter_mm': None, 'stats': stats, 'problems': problems}
    # shortcut: views that disagree are already over settings.MAX_VIEW_ERROR (20 px), so only their share is judged
    if stats['disagree'] > MAX_DISAGREE:
        problems.append(problem('views_disagree', f'The two views disagreed about the hand in {100 * stats["disagree"]:.0f} % of the check '
                                f'(by {stats["disagree_median_px"]:.0f} px in the middle case). The camera lock is poor: lock the cameras '
                                'again with the board large and still in both pictures, then repeat this check.'))
    for name, fraction in stats['seen'].items():
        if loops and fraction < MIN_SEEN:
            problems.append(problem('hand_out_of_view', f'The {name} camera saw the hand only {100 * fraction:.0f} % of the time: the hand '
                                    'leaves its picture. Aim that camera at where the hand moves, or raise it so it sees more.'))
    empty = [name for name, _, _ in PHASES if not samples.get(name)]
    if empty:
        problems.append(problem('no_position', 'There was no 3D hand position at the end of: ' + ', '.join(empty) + '. Keep the hand '
                                'in both pictures and hold it still at the end of each move, then repeat the check.'))
        return result

    mean = {name: np.mean(np.asarray(values, float), axis=0) for name, values in samples.items()}
    result['jitter_mm'] = jitter = float(np.linalg.norm(np.std(np.asarray(samples['hold'], float), axis=0)))
    if jitter > MAX_JITTER_MM:
        problems.append(problem('jitter', f'While the hand was still, its position wandered by {jitter:.1f} mm (under {MAX_JITTER_MM:.0f} mm '
                                'is good). Add light on the hand and check that both cameras are in focus.', blocking=False))
    moves = {'forward': mean['forward'] - mean['hold'], 'left': mean['left'] - mean['back1'], 'up': mean['up'] - mean['back2']}
    result['moves_mm'] = lengths = {axis: round(float(np.linalg.norm(d)), 1) for axis, d in moves.items()}
    short = [axis for axis, mm in lengths.items() if mm < MIN_MOVE_MM]
    for axis in short:
        problems.append(problem('short_move', f'The {axis} move measured only {lengths[axis]:.0f} mm (at least {MIN_MOVE_MM} mm is needed), '
                                'so it was not registered. Repeat the check, moving about 15 cm and then holding still.'))
    if short:
        return result
    rows = np.array([d / np.linalg.norm(d) for d in moves.values()])
    result['rows'] = rows.round(3).tolist()
    rotation, angles, det = orthonormal(rows)
    if min(angles) < MIN_ROW_ANGLE or det < 0:
        why = (f'two of them are only {min(angles):.0f}° apart (they should be near 90°)' if min(angles) < MIN_ROW_ANGLE
               else 'they make a mirror image, as if left and right were swapped')
        problems.append(problem('inconsistent', f'The three directions do not fit together: {why}. Repeat the check, moving straight in '
                                'each direction; if it happens again, lock the cameras again.'))
        return result
    if not any(p['blocking'] for p in problems):
        result['rotation'] = rotation.round(4).tolist()
    return result


def orthonormal(rows):
    """The exact rotation nearest the measured rows (SVD), the smallest-first angles between the rows (deg), det(rows)."""
    rows = np.asarray(rows, float)
    u, _, vt = np.linalg.svd(rows)
    angles = [float(np.degrees(np.arccos(min(1.0, abs(rows[i] @ rows[j]) / (np.linalg.norm(rows[i]) * np.linalg.norm(rows[j]))))))
              for i, j in ((0, 1), (0, 2), (1, 2))]
    return u @ vt, sorted(angles), float(np.linalg.det(rows))


def with_gain(rotation, forward_gain):
    """HAND_TO_ARM: the rotation with its forward row scaled."""
    return (np.asarray(rotation, float) * np.array([[forward_gain], [1.0], [1.0]])).round(4).tolist()


def file_hash(path):
    """The file's SHA-256, or None if there is no such file (or no file is used, as with the pretend cameras)."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if path and Path(path).exists() else None


def save_directions(path, result, lock_file, forward_gain=FORWARD_GAIN):
    """Writes HAND_TO_ARM with the camera lock it was measured with. Refuses a result with blocking problems."""
    if result.get('rotation') is None:
        raise ValueError('the direction check has problems to fix first')
    data = {'hand_to_arm': with_gain(result['rotation'], forward_gain), 'forward_gain': forward_gain,
            'measured_rows': result['rows'], 'measured': time.strftime('%Y-%m-%dT%H:%M'),
            'camera_lock_sha256': file_hash(lock_file),
            'note': "Rows: arm forward, left, up, in the calibration-board frame. Saved by the web app's Setup page."}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2), encoding='utf-8')
    return data


def load_hand_to_arm(path, lock_file, default):
    """(rows, where they came from): the saved check if it was made with the current camera lock, else `default`."""
    path = Path(path)
    if not path.exists():
        return default, 'settings.HAND_TO_ARM'
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('camera_lock_sha256') != file_hash(lock_file):
        return default, f'settings.HAND_TO_ARM ({path.name} was measured with another camera lock: run the direction check again)'
    return tuple(tuple(row) for row in data['hand_to_arm']), path.name
