"""Recorded sessions as a labelled dataset: labels beside each session file, and an export zip.
The fields and units are described in docs/dataset-schema.md, which goes into the zip as its README."""
import io
import json
import re
import time
import zipfile
from pathlib import Path

SESSION_ID = re.compile(r'^\d{8}-\d{6}$')  # e.g. 20261122-153000: also guards file paths
OUTCOMES = ('unlabelled', 'good', 'bad', 'partial')
TAGS = ('tracking_lost', 'wrong_direction', 'joint_limit', 'jitter', 'gripper_missed', 'collision_estop', 'other')
EMPTY_LABELS = {'outcome': 'unlabelled', 'task': '', 'tags': [], 'notes': '', 'labeller': '', 'labelled_at': None}
SCHEMA_DOC = Path(__file__).resolve().parent.parent / 'docs' / 'dataset-schema.md'
README_FOOTER = '\n\n<p align="center"><sub>© 2026 Alaa Alsabei</sub></p>\n'  # the author, small and centred at the end


def session_files(folder):
    """The session files in folder, newest first (labels files and video folders are not sessions)."""
    return sorted((p for p in Path(folder).glob('*.json') if SESSION_ID.match(p.stem)), reverse=True) if folder else []


def labels_path(folder, session_id):
    return Path(folder) / f'{session_id}.labels.json'


def read_labels(folder, session_id):
    try:
        return EMPTY_LABELS | json.loads(labels_path(folder, session_id).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(EMPTY_LABELS)


def clean_labels(labels):
    """The labels a person sent, checked; raises ValueError with a plain message."""
    if not isinstance(labels, dict):
        raise ValueError('Labels must be an object.')
    outcome = labels.get('outcome', 'unlabelled')
    if outcome not in OUTCOMES:
        raise ValueError(f'The outcome must be one of: {", ".join(OUTCOMES)}.')
    tags = labels.get('tags', [])
    if not isinstance(tags, list) or any(tag not in TAGS for tag in tags):
        raise ValueError(f'Tags must be among: {", ".join(TAGS)}.')
    text = {}
    for key, limit in (('task', 200), ('notes', 2000), ('labeller', 80)):
        value = labels.get(key, '')
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f'"{key}" must be text of at most {limit} characters.')
        text[key] = value.strip()
    return {'outcome': outcome, 'tags': sorted(set(tags), key=TAGS.index), **text,
            'labelled_at': None if outcome == 'unlabelled' else time.strftime('%Y-%m-%dT%H:%M:%S')}  # a task alone is not a label


def write_labels(folder, session_id, labels):
    labels = clean_labels(labels)
    labels_path(folder, session_id).write_text(json.dumps(labels, indent=2), encoding='utf-8')
    return labels


def export_zip(folder, labelled_only=True):
    """(zip bytes, number of sessions): README, and per session meta.json, rows.jsonl and labels.json."""
    buffer, count = io.BytesIO(), 0
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        readme = SCHEMA_DOC.read_text(encoding='utf-8') if SCHEMA_DOC.exists() else 'See docs/dataset-schema.md.'
        z.writestr('README.md', readme.rstrip() + README_FOOTER)
        for path in session_files(folder):
            labels = read_labels(folder, path.stem)
            if labelled_only and labels['outcome'] == 'unlabelled':
                continue
            try:
                session = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue  # a damaged file must not stop the export
            columns, rows = session.pop('columns', []), session.pop('rows', [])
            session.setdefault('schema', 1)
            base = f'sessions/{path.stem}/'
            z.writestr(base + 'meta.json', json.dumps(session | {'columns': columns}, indent=2))
            z.writestr(base + 'rows.jsonl', ''.join(json.dumps(dict(zip(columns, row))) + '\n' for row in rows))
            z.writestr(base + 'labels.json', json.dumps(labels, indent=2))
            count += 1
    return buffer.getvalue(), count
