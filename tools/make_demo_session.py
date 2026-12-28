"""Make the demo session shown under History from one recorded with the pretend arm and simulated cameras.

The demo lives in webapp/demo/ (kept in git), so it stays when webapp/sessions/ (personal data, not in git) is
emptied. It must come from a `--arm fake --cameras fake` recording: those hold no face, hand or person.

    python tools/make_demo_session.py webapp/sessions/20261127-110504.json --start 60 --seconds 60
"""
import argparse
import json
import time
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent.parent / 'webapp' / 'demo'
TIME_COLUMNS = ('t', 'arm_t', 'front_t', 'overhead_t')  # seconds since the session started


def cut(session, start, seconds):
    """The rows and events from start to start + seconds, as a session of its own that starts at 0."""
    meta = session['metadata']
    assert meta['arm'] == 'pretend' and meta['cameras'] == 'pretend', 'only a pretend-arm, simulated-camera session'
    columns, end = session['columns'], start + seconds
    t, shift = columns.index('t'), [columns.index(c) for c in TIME_COLUMNS if c in columns]
    rows = []
    for row in session['rows']:
        if start <= row[t] < end:
            row = list(row)
            for i in shift:
                row[i] = None if row[i] is None else round(row[i] - start, 3)
            rows.append(row)
    began = session['started'] + start
    return session | {
        'id': time.strftime('%Y%m%d-%H%M%S', time.localtime(began)), 'started': began, 'ended': began + seconds,
        'rows': rows,
        'events': [e | {'t': round(e['t'] - start, 3)} for e in session['events'] if start <= e['t'] < end],
        'metadata': meta | {'video': {'recorded': False, 'period_s': None},
                            'demo': f"{seconds:g} s cut from session {session['id']} at {start:g} s (tools/make_demo_session.py)"},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('source')
    parser.add_argument('--start', type=float, default=60)
    parser.add_argument('--seconds', type=float, default=60)
    args = parser.parse_args()
    session = json.loads(Path(args.source).read_text(encoding='utf-8'))
    demo = cut(session, args.start, args.seconds)
    DEMO_DIR.mkdir(exist_ok=True)
    (DEMO_DIR / f"{demo['id']}.json").write_text(json.dumps(demo), encoding='utf-8')
    (DEMO_DIR / f"{demo['id']}.labels.json").write_text(json.dumps({
        'outcome': 'good', 'task': 'Demo: follow a moving hand (pretend arm, simulated cameras)', 'tags': [],
        'notes': f"A sample for people trying the website. {demo['metadata']['demo']}; no real hand or arm.",
        'labeller': 'demo', 'labelled_at': time.strftime('%Y-%m-%dT%H:%M:%S')}, indent=2), encoding='utf-8')
    print(f"webapp/demo/{demo['id']}.json: {len(demo['rows'])} rows, {len(demo['events'])} events")


if __name__ == '__main__':
    main()
