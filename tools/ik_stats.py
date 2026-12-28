"""How sure are the IK comparisons? Confidence intervals and exact tests for methods A, B and C. No hardware.

    python tools/ik_stats.py 20261130-164724 20261130-165718 ... [--json out.json]

1. Replay (same hand motion through every method, so the loops are paired): difference in stuck % between two
   methods, with a 95 % interval from a moving-block bootstrap. Loops a few seconds apart are not independent (a
   stuck arm stays stuck), so whole blocks of BLOCK_S seconds are resampled, within each session, and the sessions
   pooled. Block length guided by Romano and Wolf (2006) on block bootstraps for dependent data.
2. Per session, the sign of the difference: if one method is worse in every session, an exact sign test gives
   p = 0.5^n (n sessions), with no assumption about how loops depend on each other.
3. On the arm (docs/arm-tests-2026-11-30.json): an exact one-sided rank test (Mann-Whitney, by enumeration) of
   stuck % per session, A against B. Few sessions, so it can only say "every B session beat every A session".
"""
import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
from compare_ik import replay  # noqa: E402

BLOCK_S = 5.0     # s per resampled block; the replay's stuck runs mostly last under this
DRAWS = 2000
PAIRS = (('hold', 'search'), ('sqp', 'search'), ('hold', 'sqp'))


def paired_loops(stem, methods):
    """{method: bool array} on the loop times every method shares, and the times."""
    session = json.loads((ROOT / 'webapp' / 'sessions' / f'{stem}.json').read_text(encoding='utf-8'))
    per = {m: {lp['t']: lp['stuck'] for lp in replay(session, m, True)[1]} for m in methods}
    times = sorted(set.intersection(*(set(v) for v in per.values())))
    return np.array(times), {m: np.array([per[m][t] for t in times]) for m in methods}


def blocks(times, block_s=BLOCK_S):
    """Start index of each BLOCK_S-long run of loops."""
    edges = np.searchsorted(times, np.arange(times[0], times[-1] + block_s, block_s))
    return [(a, b) for a, b in zip(edges, edges[1:]) if b > a]


def block_bootstrap(sessions, a, b, draws=DRAWS, seed=0):
    """95 % interval of pooled stuck %(a) - stuck %(b), resampling whole blocks within each session."""
    rng = np.random.default_rng(seed)
    per = [(blocks(t), loops[a].astype(float) - loops[b].astype(float)) for t, loops in sessions]
    stats = []
    for _ in range(draws):
        total = count = 0.0
        for bl, diff in per:
            for k in rng.integers(0, len(bl), len(bl)):
                s, e = bl[k]
                total += diff[s:e].sum()
                count += e - s
        stats.append(100 * total / count)
    point = 100 * sum(d.sum() for _, d in per) / sum(len(d) for _, d in per)
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return point, lo, hi


def exact_rank_p(worse, better):
    """One-sided exact Mann-Whitney p that `worse` values are larger, by enumerating every split of the pool."""
    pool, n = list(worse) + list(better), len(worse)
    u = lambda xs, ys: sum((x > y) + 0.5 * (x == y) for x in xs for y in ys)
    observed = u(worse, better)
    splits = list(combinations(range(len(pool)), n))
    hits = sum(u([pool[i] for i in c], [pool[i] for i in range(len(pool)) if i not in c]) >= observed for c in splits)
    return hits / len(splits)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('sessions', nargs='+')
    ap.add_argument('--arm-tests', type=Path, default=ROOT / 'docs' / 'arm-tests-2026-11-30.json')
    ap.add_argument('--json', type=Path)
    args = ap.parse_args()
    methods = sorted({m for p in PAIRS for m in p})
    sessions = [paired_loops(s, methods) for s in args.sessions]
    out = {'replay': {}, 'arm': None}
    for a, b in PAIRS:
        point, lo, hi = block_bootstrap(sessions, a, b)
        per_session = [100 * (loops[a].mean() - loops[b].mean()) for _, loops in sessions]
        worse = sum(d > 0 for d in per_session)
        n = sum(d != 0 for d in per_session)
        sign_p = sum(__import__('math').comb(n, k) for k in range(worse, n + 1)) / 2 ** n if n else None
        out['replay'][f'{a}-{b}'] = {'stuck_pp': round(point, 1), 'ci95': [round(lo, 1), round(hi, 1)],
                                     'sessions_worse': f'{worse} of {n}', 'sign_test_p': sign_p,
                                     'per_session_pp': [round(d, 1) for d in per_session]}
    if args.arm_tests.exists():
        arm = json.loads(args.arm_tests.read_text(encoding='utf-8'))
        a = [v['stuck_%'] for v in arm.values() if v.get('method') == 'hold']
        b = [v['stuck_%'] for v in arm.values() if v.get('method') == 'search']
        out['arm'] = {'A_stuck_%': [round(x, 1) for x in a], 'B_stuck_%': [round(x, 1) for x in b],
                      'exact_rank_p_A_worse': round(exact_rank_p(a, b), 4)}
    print(json.dumps(out, indent=1))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1), encoding='utf-8')


def _check():
    # every A above every B, 4 against 3 sessions: only 1 of C(7,4) = 35 splits is as extreme
    assert abs(exact_rank_p([10, 11, 12, 13], [0, 1, 2]) - 1 / 35) < 1e-12
    # a constant 10-point difference gives a zero-width interval at 10
    t = np.arange(0, 60, 0.1)
    loops = {'x': (np.arange(len(t)) % 10 == 0), 'y': np.zeros(len(t), bool)}
    point, lo, hi = block_bootstrap([(t, loops)], 'x', 'y', draws=50)
    assert abs(point - 10) < 1e-9 and 8 < lo <= hi < 12, (point, lo, hi)


_check()

if __name__ == '__main__':
    main()
