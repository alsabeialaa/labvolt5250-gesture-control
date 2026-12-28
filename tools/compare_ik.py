"""Offline comparison of the ways following handles a pitch that cannot reach the hand's target.

Replays the hand positions recorded in web-app session files through the real Follower once per method:
  hold       method A, ik_method='hold'
  search     method B, ik_method='search' (OIKS Algorithm 1)
  sqp        method C, ik_method='sqp', started from the angles last sent (what following uses)
  sqp-zero   method C started from 0, 0, 0 every time (the paper's plain SQP)
  sqp-fuzzy  method C started from the paper's fuzzy system (needs --fis, the paper's fis_3angle.fis; read as data)
against a pretend arm that refuses moves outside settings.LIMITS exactly as Arm.move_to does. Same input, same
settings, only the method differs. No hardware.

    python tools/compare_ik.py [SESSION.json ...]      (default: every session in webapp/sessions)
    python tools/compare_ik.py --figure docs/knowledge-base/diagrams/ik-compare-replay.png
    python tools/compare_ik.py --fis path/to/fis_3angle.fis --starts-figure docs/knowledge-base/diagrams/ik-compare-sqp-start.png

Per loop with the hand seen: the following error (mm from the hand's target to the tool point of the last pose sent)
and whether the arm is stuck (the latest solve was refused). Per solve attempt (the hand moved enough and the arm could
take a command): sent or held, and why; the pitch asked for and the pitch sent; the largest joint change from the
previous command (deg); the solve time. Method A retries a refused target every loop, so loop-based numbers, not
attempt-based ones, compare the two fairly.
"""
import argparse
import json
import sys
from math import dist
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import settings  # noqa: E402
from following import Follower  # noqa: E402
from labvolt5250.arm import LimitError, limit_problem  # noqa: E402
from labvolt5250.kinematics import OSRI_LINKS, forward, racu_to_geometric  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent / 'oiks_study'))  # oiks_port: the paper's fuzzy systems

HOME = (303.62, 0.0, 732.12)  # tool point after a hard home (tests/test_following.py)
JOINTS = ('base', 'shoulder', 'elbow', 'wrist')
METHODS = ('hold', 'search', 'sqp', 'sqp-zero', 'sqp-fuzzy')
HOME_POSE = {'base': 0.0, 'shoulder': 105.0, 'elbow': 0.0, 'wrist': 0.0, 'gripper_rotate': 0.0}  # RACU degrees at HOME
KEYS = ('loops', 'stuck_%', 'error_mm_median', 'error_mm_p95', 'attempts', 'held_joint_limit', 'held_out_of_reach',
        'pitch_change_median', 'pitch_change_p95', 'step_deg_median', 'step_deg_p95', 'solve_us_median', 'solve_us_p95')


class ReplayArm:
    """Takes every move at once (shortcut: no move time, so more commands are sent than on the real arm, which holds
    'arm still moving' in between; the IK outcome of each attempt is what is compared, not the command rate)."""

    def __init__(self, limits):
        self.limits, self.moves = limits, []

    def get_cartesian(self):
        return HOME

    def get_position(self):
        return {**HOME_POSE, 'gripper': 0.0}

    def move_to(self, angles, gripper=0.0, wait=True):
        problem = limit_problem(angles, self.limits)
        if problem:
            raise LimitError(problem)
        self.moves.append(angles)


class Recording(Follower):
    """Notes each solve: the target, the pitch asked for and the time taken. sqp_from: method C's first guess,
    None (the angles last sent, as following does), 'zero' or 'fuzzy' (with fis, a readfis result)."""
    sqp_from, fis = None, None

    def _sqp_start(self, target, pitch):
        if self.sqp_from == 'zero':
            return 0.0, 0.0, 0.0
        if self.sqp_from == 'fuzzy':  # inputs: distance and direction of the target from the shoulder axis, as the paper
            from math import atan, degrees, hypot
            from oiks_port import evalfis
            base_height, _, _, _, offset = OSRI_LINKS
            r, h = hypot(target[0], target[1]) - offset, target[2] - base_height
            return tuple(float(v) for v in evalfis([hypot(r, h), degrees(atan(h / r))], self.fis)[::-1])
        return super()._sqp_start(target, pitch)

    def _solve(self, target, pitch):
        self.attempt = {'target': target, 'asked': pitch}
        start = perf_counter()
        try:
            return super()._solve(target, pitch)
        finally:
            self.attempt['solve_us'] = (perf_counter() - start) * 1e6


def source(session):
    cameras = (session.get('metadata') or {}).get('cameras')
    return {'pretend': 'pretend cameras (made-up motion)', None: 'camera not recorded'}.get(cameras, 'real camera')


def replay(session, method, follow_tilt, fis=None):
    """(solve attempts, loops with the hand seen) of one replay, in order. method: one of METHODS."""
    columns = session['columns']
    rows = [r for r in (dict(zip(columns, row)) for row in session['rows']) if r['t'] is not None]
    meta = session.get('metadata') or {}
    hand_to_arm = (settings.SINGLE_HAND_TO_ARM if session['cameraMode'] == 'single'
                   else meta.get('hand_to_arm_used', settings.HAND_TO_ARM))
    arm = ReplayArm(settings.LIMITS)
    f = Recording(arm, settings.WORKSPACE, hand_to_arm, settings.PITCH,
                  wrist_range=settings.LIMITS.get('wrist_vs_forearm'), ik_method=method.split('-')[0])
    f.sqp_from, f.fis = (method.split('-') + [None])[1], fis
    tilt = (lambda r: r['bend']) if follow_tilt else (lambda r: None)
    hand = lambda r: None if r['x'] is None else (r['x'], r['y'], r['z'])
    first = next((i for i, r in enumerate(rows) if hand(r) and (not follow_tilt or r['bend'] is not None)), None)
    if first is None:
        return [], []
    f.start(hand(rows[first]), rows[first]['t'], tilt=tilt(rows[first]))
    out, loops, previous, target, stuck = [], [], None, HOME, False
    for r in rows[first + 1:]:
        f.attempt = None
        status = f.update(hand(r), r['t'], tilt=tilt(r))
        last = arm.moves[-1] if arm.moves else None
        if f.attempt is not None:
            a, sent = f.attempt, status == 'sent'
            a.update(status=status, t=r['t'], pitch_sent=f._pitch_sent if sent else None,
                     step_deg=max(abs(last[j] - previous[j]) for j in JOINTS) if sent and previous else None)
            target, stuck = a['target'], not sent
            if sent:
                previous = last
            out.append(a)
        if hand(r) is not None:
            # shortcut: between solves the target is taken as the last one solved (it moved under min_step, or the
            # loop came too soon); read the Follower's own target if this ever needs to be exact
            loops.append({'t': r['t'], 'stuck': stuck,
                          'error_mm': dist(target, forward(racu_to_geometric(last)) if last else HOME)})
    return out, loops


def percentile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q / 100 * len(values)))] if values else float('nan')


def summary(attempts, loops):
    sent = [a for a in attempts if a['status'] == 'sent']
    change = [abs(a['pitch_sent'] - a['asked']) for a in sent]
    steps = [a['step_deg'] for a in sent if a['step_deg'] is not None]
    err = [lp['error_mm'] for lp in loops]
    held = lambda why: sum(a['status'] == why for a in attempts)
    us = [a['solve_us'] for a in attempts]
    return {'loops': len(loops), 'stuck_%': 100 * sum(lp['stuck'] for lp in loops) / (len(loops) or float('nan')),
            'error_mm_median': percentile(err, 50), 'error_mm_p95': percentile(err, 95), 'attempts': len(attempts),
            'held_joint_limit': held('held: joint limit'), 'held_out_of_reach': held('held: target out of reach'),
            'pitch_change_median': percentile(change, 50), 'pitch_change_p95': percentile(change, 95),
            'step_deg_median': percentile(steps, 50), 'step_deg_p95': percentile(steps, 95),
            'solve_us_median': percentile(us, 50), 'solve_us_p95': percentile(us, 95)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('sessions', nargs='*', type=Path)
    parser.add_argument('--figure', type=Path, help='save the comparison figure here (PNG or PDF)')
    parser.add_argument('--json', type=Path, help='save every summary here')
    parser.add_argument('--fis', type=Path, help="the paper's fis_3angle.fis, for sqp-fuzzy (left out without it)")
    parser.add_argument('--starts-figure', type=Path, help="save the figure comparing method C's starting guesses here")
    parser.add_argument('--methods', nargs='+', choices=METHODS, help='only these methods (default: all)')
    args = parser.parse_args()
    fis = None
    if args.fis:
        from oiks_port import readfis
        fis = readfis(str(args.fis))
    methods = [m for m in (args.methods or METHODS) if m != 'sqp-fuzzy' or fis]
    folder = Path(__file__).resolve().parent.parent / 'webapp' / 'sessions'
    files = args.sessions or sorted(p for p in folder.glob('*.json') if not p.name.endswith('.labels.json'))
    results = {}
    for path in files:
        session = json.loads(path.read_text(encoding='utf-8'))
        for follow_tilt in (True, False):
            for method in methods:
                results[(path.stem, source(session), follow_tilt, method)] = replay(session, method, follow_tilt, fis)
    pooled = {}
    for follow_tilt in (True, False):
        for label, keep in (('real or unrecorded camera', lambda src: not src.startswith('pretend')), ('all', lambda src: True)):
            for method in methods:
                chosen = [v for (stem, src, ft, m), v in results.items() if ft == follow_tilt and m == method and keep(src)]
                pooled[('POOLED', label, follow_tilt, method)] = ([a for att, _ in chosen for a in att],
                                                                  [lp for _, loops in chosen for lp in loops])
    print(f'{"session":16s} {"source":33s} {"pitch":6s} {"method":9s} ' + ' '.join(f'{k[:10]:>10s}' for k in KEYS))
    table = {}
    for (stem, src, follow_tilt, method), (attempts, loops) in {**results, **pooled}.items():
        s = summary(attempts, loops)
        pitch = 'tilt' if follow_tilt else 'fixed'
        table['|'.join((stem, src, pitch, method))] = s
        print(f'{stem:16s} {src:33s} {pitch:6s} {method:9s} ' + ' '.join(f'{s[k]:10.1f}' for k in KEYS), flush=True)
    if args.json:
        args.json.write_text(json.dumps(table, indent=1), encoding='utf-8')
    if args.figure:
        figure(pooled, args.figure)
    if args.starts_figure:
        starts_figure(pooled, args.starts_figure)


# thesis palette: signal blue, caution amber darkened for print, and a purple (checked for colour-blind separation)
COLOURS = {'hold': '#0252B4', 'search': '#B26A00', 'sqp': '#7A3E9D'}
NAMES = {'hold': 'A: hold', 'search': 'B: pitch search', 'sqp': 'C: SQP'}


def starts_figure(pooled, path):
    """Method C's starting guess (the paper's question), on the real or unrecorded camera data, pitch following the hand:
    how often the arm is stuck, and how long a solve takes."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    starts = [('sqp', 'last angles sent', '-'), ('sqp-fuzzy', "the paper's fuzzy system", '--'), ('sqp-zero', 'zeros', ':')]
    starts = [s for s in starts if ('POOLED', 'real or unrecorded camera', True, s[0]) in pooled]
    fig, (bars, times) = plt.subplots(1, 2, figsize=(9, 3.4), constrained_layout=True)
    for i, (method, name, style) in enumerate(starts):
        att, loops = pooled[('POOLED', 'real or unrecorded camera', True, method)]
        s = summary(att, loops)
        bars.barh(i, s['stuck_%'], color=COLOURS['sqp'], hatch=('', '//', '..')[i], edgecolor='white', height=0.6)
        bars.text(s['stuck_%'] + 0.5, i, f"{s['stuck_%']:.1f} %", va='center', fontsize=9)
        ms = sorted(a['solve_us'] / 1000 for a in att)
        times.step(ms, [(k + 1) / len(ms) for k in range(len(ms))], style, color=COLOURS['sqp'], where='post', label=f'start: {name}')
    bars.set_yticks(range(len(starts)), [f'start: {name}' for _, name, _ in starts])
    bars.invert_yaxis()
    bars.set_xlabel('loops with the arm stuck (%)')
    times.set_xlabel('time per solve (ms)')
    times.set_ylabel('fraction (CDF)')
    times.set_ylim(0, 1.01)
    times.legend(frameon=False, fontsize=8, loc='lower right')
    for ax in (bars, times):
        ax.grid(alpha=0.3, axis='x')
        ax.spines[['top', 'right']].set_visible(False)
    fig.savefig(path, dpi=200)
    print('saved', path)


def figure(pooled, path):
    """CDFs in the style of Elsharif, Drawil & Elbuni (2017) and Drawil's thesis: both methods on one plot."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6), constrained_layout=True)
    for (_, label, follow_tilt, method), (att, loops) in pooled.items():
        if label == 'all' or method not in NAMES:  # made-up motion stays out of the figure; it is in the printed table
            continue
        sent = [a for a in att if a['status'] == 'sent']
        series = ([lp['error_mm'] for lp in loops], [abs(a['pitch_sent'] - a['asked']) for a in sent],
                  [a['step_deg'] for a in sent if a['step_deg'] is not None])
        for ax, values in zip(axes, series):
            values = sorted(values)
            if values:
                ax.step(values, [(i + 1) / len(values) for i in range(len(values))], '-' if follow_tilt else '--',
                        color=COLOURS[method], where='post',
                        label=f'{NAMES[method]}, pitch {"follows the hand" if follow_tilt else "fixed"}')
    for ax, xlabel in zip(axes, ('following error, every loop with the hand seen (mm)', 'pitch sent minus pitch asked (deg)',
                                 'largest joint change between commands (deg)')):
        ax.set_xlabel(xlabel)
        ax.set_ylim(0, 1.01)
        ax.grid(alpha=0.3)
        ax.spines[['top', 'right']].set_visible(False)
    axes[0].set_xscale('symlog', linthresh=1)
    axes[0].set_xlim(left=0)
    axes[0].annotate('B and C: 0 mm in almost every loop' + chr(10) + '(their lines run up the y-axis)', xy=(0, 0.45), xytext=(0.4, 0.45), fontsize=8,
                     va='center', arrowprops={'arrowstyle': '->', 'color': '#555555'})
    axes[0].set_ylabel('fraction (CDF)')
    axes[0].legend(frameon=False, fontsize=7, loc='lower right')
    fig.savefig(path, dpi=200)
    print('saved', path)


if __name__ == '__main__':
    main()
