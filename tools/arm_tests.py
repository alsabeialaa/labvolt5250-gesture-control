"""T1-T4 on the real arm (docs/ik-comparison-tests.md): numbers per session, from the web app's session files.

    python tools/arm_tests.py "T1 A=20261130-165718" "T1 B=20261130-172949" ... [--json out.json] [--figure out.pdf]

Per session, from the rows the backend recorded while following (webapp/backend.py _record):
  stuck %       loops with the hand seen in which the latest solve was refused (joint limit or out of reach)
  waiting %     loops held because the arm was still finishing the previous move (the controller takes one at a time)
  lost %        loops held because the hand was not seen by both cameras
  latency       newer camera frame to the command leaving, per sent command (row t is taken after the send), ms
  pitch sent    the tool pitch of each sent command, deg
  joint step    largest joint change between two sent commands, deg
  jitter        median over 2 s windows of the hand position's spread (mm, root of the summed axis variances);
                meaningful for T2 (still hand) only
"""
import argparse
import json
import statistics
import sys
from math import sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOINTS = ('cmd_base', 'cmd_shoulder', 'cmd_elbow', 'cmd_wrist')
REFUSED = ('held: joint limit', 'held: target out of reach')
ATTEMPTS = ('sent', *REFUSED)  # statuses that come from a solve; the others hold before solving


def percentile(values, q):
    values = sorted(values)
    return values[round(q / 100 * (len(values) - 1))] if values else float('nan')


def rows_of(stem):
    s = json.loads((ROOT / 'webapp' / 'sessions' / f'{stem}.json').read_text(encoding='utf-8'))
    return [dict(zip(s['columns'], r)) for r in s['rows']], (s.get('metadata') or {})


def jitter(rows, window=2.0):
    """Median spread of the hand position over consecutive windows with at least 10 positions (still-hand test)."""
    spreads, chunk, start = [], [], None
    for r in rows:
        if r['x'] is None:
            continue
        if start is None or r['t'] - start > window:
            if len(chunk) >= 10:
                spreads.append(sqrt(sum(statistics.pvariance(axis) for axis in zip(*chunk))))
            chunk, start = [], r['t']
        chunk.append((r['x'], r['y'], r['z']))
    return statistics.median(spreads) if spreads else float('nan')


def summary(rows):
    stuck = None
    seen = stuck_loops = 0
    for r in rows:
        if r['status'] in ATTEMPTS:
            stuck = r['status'] in REFUSED
        if r['x'] is not None:
            seen += 1
            stuck_loops += bool(stuck)
    sent = [r for r in rows if r['status'] == 'sent']
    lat = [1000 * (r['t'] - max(r['front_t'], r['overhead_t'])) for r in sent
           if r['front_t'] is not None and r['overhead_t'] is not None]
    steps = [max(abs(b[j] - a[j]) for j in JOINTS) for a, b in zip(sent, sent[1:])]
    span = max(rows[-1]['t'] - rows[0]['t'], 1e-9)
    share = lambda status: 100 * sum(r['status'] == status for r in rows) / len(rows)
    return {'seconds': round(span), 'loops': len(rows), 'hand_seen_loops': seen,
            'stuck_%': 100 * stuck_loops / seen if seen else float('nan'),
            'held_joint_limit': sum(r['status'] == 'held: joint limit' for r in rows),
            'held_out_of_reach': sum(r['status'] == 'held: target out of reach' for r in rows),
            'waiting_%': share('held: arm still moving'), 'lost_%': share('held: tracking lost'),
            'sent': len(sent), 'sent_per_min': 60 * len(sent) / span,
            'latency_ms_median': percentile(lat, 50), 'latency_ms_p95': percentile(lat, 95),
            'pitch_min': min((r['cmd_pitch'] for r in sent), default=float('nan')),
            'pitch_max': max((r['cmd_pitch'] for r in sent), default=float('nan')),
            'step_deg_median': percentile(steps, 50), 'step_deg_p95': percentile(steps, 95),
            'jitter_mm': jitter(rows), 'latencies_ms': lat}


def figure(results, path):
    """Latency CDF, every command of every test pooled per method, the methods on one plot (the form Chapter 5 uses)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from compare_ik import COLOURS, NAMES
    pooled = {}
    for s in results.values():
        pooled.setdefault(s['method'], []).extend(s['latencies_ms'])
    fig, ax = plt.subplots(figsize=(6, 3.2), constrained_layout=True)
    for method, values in pooled.items():
        values = sorted(values)
        if values:
            ax.step(values, [(k + 1) / len(values) for k in range(len(values))], where='post', lw=2,
                    color=COLOURS.get(method, 'grey'), label=f'{NAMES.get(method, method)} ({len(values)} commands)')
    ax.set_xlabel('camera frame to command sent (ms)')
    ax.set_ylabel('fraction of commands')
    ax.set_ylim(0, 1.01)
    ax.grid(alpha=0.3)
    ax.spines[['top', 'right']].set_visible(False)
    ax.legend(frameon=False, fontsize=7, loc='lower right')
    fig.savefig(path, dpi=200)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('pairs', nargs='+', help='"LABEL=SESSION_ID", for example "T1 A=20261130-165718"')
    parser.add_argument('--json', type=Path)
    parser.add_argument('--figure', type=Path)
    args = parser.parse_args()
    results = {}
    for pair in args.pairs:
        label, stem = pair.split('=')
        rows, meta = rows_of(stem)
        results[label] = {'session': stem, 'method': meta.get('settings', {}).get('IK_METHOD'), **summary(rows)}
    keys = ('seconds', 'stuck_%', 'held_joint_limit', 'held_out_of_reach', 'waiting_%', 'lost_%', 'sent',
            'sent_per_min', 'latency_ms_median', 'latency_ms_p95', 'pitch_min', 'pitch_max', 'step_deg_p95', 'jitter_mm')
    print(f'{"test":8s} {"method":7s} ' + ' '.join(f'{k[:11]:>11s}' for k in keys))
    for label, s in results.items():
        print(f'{label:8s} {str(s["method"]):7s} ' + ' '.join(f'{s[k]:11.1f}' for k in keys))
    if args.json:
        args.json.write_text(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != 'latencies_ms'}
                                         for k, v in results.items()}, indent=1), encoding='utf-8')
    if args.figure:
        sys.path.insert(0, str(ROOT / 'tools'))
        figure(results, args.figure)


def _check():
    """Self-check on made-up rows: a refused solve makes the loops after it stuck until a send."""
    base = {'x': 1.0, 'y': 0.0, 'z': 0.0, 'front_t': 0.0, 'overhead_t': 0.0, 'cmd_pitch': 0.0, **{j: 0.0 for j in JOINTS}}
    rows = [{**base, 't': 0.1, 'status': 'sent'}, {**base, 't': 0.2, 'status': 'held: joint limit'},
            {**base, 't': 0.3, 'status': 'held: arm still moving'}, {**base, 't': 0.4, 'status': 'sent', 'cmd_base': 5.0}]
    s = summary(rows)
    assert s['stuck_%'] == 50 and s['sent'] == 2 and s['step_deg_p95'] == 5 and round(s['latency_ms_median']) == 100, s


_check()

if __name__ == '__main__':
    main()
