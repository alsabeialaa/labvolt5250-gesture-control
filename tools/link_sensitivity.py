"""How much the tool point moves if the real link lengths differ from OSRI_LINKS, over the poses actually sent. No hardware.

    python tools/link_sensitivity.py [SESSION_ID ...]      (default: the seven T1-T4 sessions of 2026-11-30)

The link lengths were never measured on this arm (lab check 6), so every position in mm rests on published values.
For each sent pose (joint-relative angles recorded in the session) this compares forward() with OSRI_LINKS against
  - PAPER_2014_LINKS, the other published set, and
  - OSRI_LINKS with one link 10 mm longer at a time,
and prints the median, p95 and largest tool-point difference in mm.
"""
import json
import sys
from math import dist
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from labvolt5250.kinematics import OSRI_LINKS, PAPER_2014_LINKS, forward  # noqa: E402

DEFAULT = ['20261130-164724', '20261130-165718', '20261130-170004', '20261130-170611',
           '20261130-171626', '20261130-172548', '20261130-172949']
NAMES = ('base height', 'upper arm', 'forearm', 'gripper', 'shoulder offset')


def poses(stems):
    for stem in stems:
        s = json.loads((ROOT / 'webapp' / 'sessions' / f'{stem}.json').read_text(encoding='utf-8'))
        for row in s['rows']:
            r = dict(zip(s['columns'], row))
            if r['status'] == 'sent' and r.get('cmd_geo_shoulder') is not None:
                yield {'base': r['cmd_base'], 'shoulder': r['cmd_geo_shoulder'], 'elbow': r['cmd_geo_elbow'],
                       'wrist': r['cmd_geo_wrist']}


def spread(angles, links):
    d = sorted(dist(forward(a), forward(a, links)) for a in angles)
    return d[len(d) // 2], d[round(0.95 * (len(d) - 1))], d[-1]


def main():
    angles = list(poses(sys.argv[1:] or DEFAULT))
    print(f'{len(angles)} sent poses; tool-point difference from OSRI_LINKS, mm (median / p95 / max)')
    print('PAPER_2014_LINKS        %6.1f %6.1f %6.1f' % spread(angles, PAPER_2014_LINKS))
    for i, name in enumerate(NAMES):
        links = tuple(v + 10 if k == i else v for k, v in enumerate(OSRI_LINKS))
        print(f'{name:16s}+10 mm  %6.1f %6.1f %6.1f' % spread(angles, links))


# self-check: a longer base raises every tool point by exactly that much
assert abs(dist(forward({'base': 0, 'shoulder': 30, 'elbow': -40, 'wrist': 10}),
                forward({'base': 0, 'shoulder': 30, 'elbow': -40, 'wrist': 10},
                        (OSRI_LINKS[0] + 10, *OSRI_LINKS[1:]))) - 10) < 1e-9

if __name__ == '__main__':
    main()
