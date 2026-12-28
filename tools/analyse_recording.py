"""Latency and jitter from a follow.py --record file.

    python tools/analyse_recording.py run.csv                     latency of every sent command
    python tools/analyse_recording.py run.csv --still 12.0 22.0   also jitter while the hand was held still
                                                                  between those loop times (column t)
"""
import argparse
import csv
import statistics


def latencies(rows):
    """Seconds from the newer of the two camera frames to the command leaving, for each sent command."""
    out = []
    for r in rows:
        if r['sent_t'] and r['front_t'] and r['overhead_t']:
            out.append(float(r['sent_t']) - max(float(r['front_t']), float(r['overhead_t'])))
    return out


def jitter(rows, start, end):
    """Standard deviation (mm) of x, y and z over rows with a hand position and start <= t <= end."""
    pts = [tuple(float(r[k]) for k in 'xyz') for r in rows if r['x'] and start <= float(r['t']) <= end]
    if len(pts) < 2:
        raise ValueError(f'only {len(pts)} hand positions between t = {start} and {end}')
    return tuple(statistics.stdev(axis) for axis in zip(*pts)), len(pts)


def _check():
    rows = [
        {'t': '1.0', 'front_t': '0.95', 'overhead_t': '0.97', 'x': '10', 'y': '0', 'z': '5', 'sent_t': '1.02'},
        {'t': '1.1', 'front_t': '1.05', 'overhead_t': '1.04', 'x': '12', 'y': '0', 'z': '5', 'sent_t': ''},
        {'t': '1.2', 'front_t': '', 'overhead_t': '', 'x': '', 'y': '', 'z': '', 'sent_t': ''},
    ]
    assert [round(v, 6) for v in latencies(rows)] == [0.05]
    (sx, sy, sz), n = jitter(rows, 0, 2)
    assert n == 2 and abs(sx - 2 ** 0.5) < 1e-9 and sy == sz == 0


if __name__ == '__main__':
    _check()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('file')
    parser.add_argument('--still', nargs=2, type=float, metavar=('START', 'END'))
    args = parser.parse_args()
    with open(args.file, newline='') as f:
        rows = list(csv.DictReader(f))
    lat = sorted(latencies(rows))
    if lat:
        ms = [v * 1000 for v in lat]
        print(f'{len(ms)} commands: latency median {statistics.median(ms):.0f} ms, '
              f'95th percentile {ms[int(0.95 * (len(ms) - 1))]:.0f} ms, max {ms[-1]:.0f} ms')
    else:
        print('no sent commands in this recording')
    if args.still:
        (sx, sy, sz), n = jitter(rows, *args.still)
        print(f'jitter over {n} samples: x {sx:.1f} mm, y {sy:.1f} mm, z {sz:.1f} mm')
