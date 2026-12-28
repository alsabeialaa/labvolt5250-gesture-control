"""Following lag (experiment E5) from web-app session files: how far the arm's own motion trails the hand. No hardware.

    python tools/following_lag.py 20261130-165718 20261130-172949 ... [--json out.json] [--figure out.pdf]

The session rows hold the hand (board frame), each command sent (arm frame) and the pose the arm reported (Get POS,
about 2.5 times a second, joint-relative degrees). The reported pose goes through forward() to a tool point. Then:
  hand -> arm lag      time shift that best lines up the hand's motion (mapped through the session's HAND_TO_ARM)
                       with the reported tool point's motion: cross-correlation of their velocities on a 20 Hz grid
  command -> arrival   per sent command, time until the reported tool point is within ARRIVED mm of its target
  settle error         distance from the reported tool point to the last target once the arm stops (> 1 s after it)
Limits: the reported pose is sampled every ~0.4 s and stamped when its reply arrives, so the arrival times are
upper bounds rounded up to the next poll; the tool point uses OSRI_LINKS, not measured link lengths.
"""
import argparse
import json
import statistics
import sys
from math import dist
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from labvolt5250.kinematics import forward  # noqa: E402

GRID = 0.05        # s, resampling step
MAX_LAG = 4.0      # s, longest lag searched
ARRIVED = 15.0     # mm: the arm counts as arrived this close to the commanded target


def load(stem):
    s = json.loads((ROOT / 'webapp' / 'sessions' / f'{stem}.json').read_text(encoding='utf-8'))
    return [dict(zip(s['columns'], r)) for r in s['rows']], (s.get('metadata') or {})


def reported(rows):
    """[(arm_t, tool point)] once per distinct reply."""
    out, seen = [], set()
    for r in rows:
        t = r.get('arm_t')
        if t is None or t in seen or r.get('arm_shoulder') is None:
            continue
        seen.add(t)
        out.append((t, forward({j: r[f'arm_{j}'] for j in ('base', 'shoulder', 'elbow', 'wrist')})))
    return sorted(out)


def best_lag(t_a, a, t_b, b):
    """Shift (s) of b after a that maximises the correlation of their velocities, summed over the three axes."""
    start, end = max(t_a[0], t_b[0]), min(t_a[-1], t_b[-1])
    grid = np.arange(start, end, GRID)
    if len(grid) < 4 * MAX_LAG / GRID:
        return None, None
    va = np.gradient(np.column_stack([np.interp(grid, t_a, a[:, k]) for k in range(3)]), axis=0)
    vb = np.gradient(np.column_stack([np.interp(grid, t_b, b[:, k]) for k in range(3)]), axis=0)
    va -= va.mean(axis=0)
    vb -= vb.mean(axis=0)
    scores = []
    for shift in range(int(MAX_LAG / GRID) + 1):
        x, y = va[:len(va) - shift], vb[shift:]
        scores.append(float((x * y).sum() / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-12)))
    k = int(np.argmax(scores))
    return k * GRID, scores[k]


def reproduction(t_h, h, t_r, p, lag):
    """How much of the hand's motion the arm reproduced, once shifted by the lag: per axis the gain (least-squares
    slope of arm on hand displacement; 1 = full size) and over all axes the share of the arm's motion explained (R^2)."""
    grid = t_r[(t_r - lag >= t_h[0]) & (t_r - lag <= t_h[-1])]
    if len(grid) < 10:
        return {}
    hand = np.column_stack([np.interp(grid - lag, t_h, h[:, k]) for k in range(3)])
    arm = np.column_stack([np.interp(grid, t_r, p[:, k]) for k in range(3)])
    hand, arm = hand - hand.mean(axis=0), arm - arm.mean(axis=0)
    gains = [float(hand[:, k] @ arm[:, k] / (hand[:, k] @ hand[:, k] + 1e-12)) for k in range(3)]
    residual = arm - hand * gains
    return {'gain_xyz': [round(g, 2) for g in gains],
            'explained_r2': round(1 - float((residual ** 2).sum() / ((arm ** 2).sum() + 1e-12)), 2),
            'residual_mm_rms': round(float(np.sqrt((residual ** 2).sum(axis=1).mean())), 1)}


def session_lag(rows, meta):
    rep = reported(rows)
    hand = [(r['t'], (r['x'], r['y'], r['z'])) for r in rows if r['x'] is not None]
    m = np.array(meta.get('hand_to_arm_used') or [[1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float)
    out = {'reports': len(rep), 'poll_s': statistics.median(b[0] - a[0] for a, b in zip(rep, rep[1:])) if len(rep) > 1 else None}
    if len(rep) > 10 and len(hand) > 10:
        t_h = np.array([t for t, _ in hand])
        t_r = np.array([t for t, _ in rep])
        h, p = np.array([p for _, p in hand]) @ m.T, np.array([p for _, p in rep])
        out['hand_to_arm_lag_s'], out['lag_correlation'] = best_lag(t_h, h, t_r, p)
        if out['hand_to_arm_lag_s'] is not None:
            out.update(reproduction(t_h, h, t_r, p, out['hand_to_arm_lag_s']))
        # the same split in two: hand -> command sent (holds and waiting for the last move), command -> arm (the move)
        current, steps = None, []
        sent_at = iter([(r['t'], (r['cmd_x'], r['cmd_y'], r['cmd_z'])) for r in rows if r['status'] == 'sent'])
        nxt = next(sent_at, None)
        for r in rows:
            while nxt and nxt[0] <= r['t']:
                current, nxt = nxt[1], next(sent_at, None)
            if current is not None:
                steps.append((r['t'], current))
        if len(steps) > 10:
            t_c, c = np.array([t for t, _ in steps]), np.array([v for _, v in steps])
            out['hand_to_command_lag_s'], out['hand_to_command_r'] = best_lag(t_h, h, t_c, c)
            out['command_to_arm_lag_s'], out['command_to_arm_r'] = best_lag(t_c, c, t_r, p)
    arrivals, settle = [], []
    sent = [r for r in rows if r['status'] == 'sent' and r.get('cmd_x') is not None]
    for i, r in enumerate(sent):
        target = (r['cmd_x'], r['cmd_y'], r['cmd_z'])
        until = sent[i + 1]['t'] if i + 1 < len(sent) else rows[-1]['t']
        hit = next((t for t, p in rep if r['t'] < t <= until and dist(p, target) <= ARRIVED), None)
        if hit is not None:
            arrivals.append(hit - r['t'])
        late = [p for t, p in rep if r['t'] + 1.0 < t <= until]
        if late:
            settle.append(dist(late[-1], target))
    q = lambda v, p: sorted(v)[round(p / 100 * (len(v) - 1))] if v else None
    out.update({'commands': len(sent), 'arrived': len(arrivals), 'arrival_s_median': q(arrivals, 50),
                'arrival_s_p95': q(arrivals, 95), 'settle_mm_median': q(settle, 50), 'settle_mm_p95': q(settle, 95)})
    return out, arrivals


def _check():
    """A copy of a random walk delayed by 0.8 s is found 0.8 s late."""
    rng = np.random.default_rng(0)
    t = np.arange(0, 60, 0.03)
    a = np.cumsum(rng.normal(size=(len(t), 3)), axis=0)
    t_b = np.arange(0, 60, 0.4)
    b = np.column_stack([np.interp(t_b - 0.8, t, a[:, k]) for k in range(3)])
    lag, _ = best_lag(t, a, t_b, b)
    assert abs(lag - 0.8) <= 0.1, lag
    # an arm that does half of every hand motion, late by the lag, has gain 0.5 and is fully explained
    r = reproduction(t, a, t_b, 0.5 * b, 0.8)
    assert all(abs(g - 0.5) < 0.02 for g in r['gain_xyz']) and r['explained_r2'] > 0.98, r


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('sessions', nargs='+')
    parser.add_argument('--json', type=Path)
    parser.add_argument('--figure', type=Path, help='CDF of command -> arrival times, all sessions pooled')
    args = parser.parse_args()
    results, pooled = {}, []
    for stem in args.sessions:
        rows, meta = load(stem)
        results[stem], arrivals = session_lag(rows, meta)
        results[stem]['method'] = meta.get('settings', {}).get('IK_METHOD')
        pooled += arrivals
    for stem, r in results.items():
        print(stem, ' '.join(f'{k}={v:.2f}' if isinstance(v, float) else f'{k}={v}' for k, v in r.items()))
    if args.json:
        args.json.write_text(json.dumps(results, indent=1), encoding='utf-8')
    if args.figure and pooled:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        values = sorted(pooled)
        fig, ax = plt.subplots(figsize=(6, 3), constrained_layout=True)
        ax.step(values, [(i + 1) / len(values) for i in range(len(values))], where='post', lw=2, color='#0252B4')
        ax.set_xlabel('command sent to arm within 15 mm of it (s, upper bound)')
        ax.set_ylabel('fraction of commands')
        ax.grid(alpha=0.3)
        ax.spines[['top', 'right']].set_visible(False)
        fig.savefig(args.figure, dpi=200)


_check()

if __name__ == '__main__':
    main()
