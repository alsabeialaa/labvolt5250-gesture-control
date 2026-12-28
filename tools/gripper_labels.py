"""Experiment E6, gripper detection: label recorded front-camera pictures by eye, then score the pinch detector.

    python tools/gripper_labels.py make 20261130-170611 20261130-171626 [--n 200]
        writes webapp/sessions/labelling/index.html: open it, press O (open), C (closed) or U (can't tell) per
        picture, then Export. The page never shows what the detector said, so the labels are blind.
    python tools/gripper_labels.py score Downloads/gripper-labels.json
        F1 of the closed class, precision, recall and the confusion table.

The pictures show the operator's face: the page stays under webapp/sessions/ (personal data, never committed).
Detector: the hand counts as closed when its pinch ratio is below settings.CLOSED_PINCH. The session's `open` column is
the pinch mapped over PINCH_RANGE to 0..1, so the pinch is recovered from it (values clipped at 0 and 1 stay clear
of the threshold).
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import settings  # noqa: E402

SESSIONS = ROOT / 'webapp' / 'sessions'
OUT = SESSIONS / 'labelling'
MAX_AGE = 0.1  # s: a picture is used only if a row with the hand seen is this close in time


def detector_closed(opened, pinch_range=settings.PINCH_RANGE, threshold=settings.CLOSED_PINCH):
    return pinch_range[0] + opened * (pinch_range[1] - pinch_range[0]) < threshold


def candidates(stem):
    s = json.loads((SESSIONS / f'{stem}.json').read_text(encoding='utf-8'))
    rows = [dict(zip(s['columns'], r)) for r in s['rows']]
    seen = [(r['front_t'], r['open']) for r in rows if r.get('open') is not None and r.get('front_t') is not None]
    for picture in sorted((SESSIONS / stem / 'video' / 'front').glob('*.jpg')):
        t = int(picture.stem) / 1000
        near = min(seen, key=lambda s: abs(s[0] - t), default=None)
        if near and abs(near[0] - t) <= MAX_AGE:
            yield {'id': f'{stem}/{picture.stem}', 'src': f'../{stem}/video/front/{picture.name}',
                   'closed': detector_closed(near[1])}


def make(stems, n, seed=1):
    pool = [c for stem in stems for c in candidates(stem)]
    rng = random.Random(seed)
    closed = [c for c in pool if c['closed']]
    opened = [c for c in pool if not c['closed']]
    pick = rng.sample(closed, min(len(closed), n // 2)) + rng.sample(opened, min(len(opened), n - min(len(closed), n // 2)))
    rng.shuffle(pick)
    OUT.mkdir(exist_ok=True)
    (OUT / 'detector.json').write_text(json.dumps({c['id']: c['closed'] for c in pick}), encoding='utf-8')
    items = json.dumps([{'id': c['id'], 'src': c['src']} for c in pick])
    (OUT / 'index.html').write_text(PAGE.replace('__ITEMS__', items), encoding='utf-8')
    print(f'{len(pick)} pictures ({sum(c["closed"] for c in pick)} the detector called closed) -> {OUT / "index.html"}')


def score(labels_path):
    labels = json.loads(Path(labels_path).read_text(encoding='utf-8'))
    detector = json.loads((OUT / 'detector.json').read_text(encoding='utf-8'))
    tp = fp = fn = tn = 0
    for key, label in labels.items():
        if label not in ('open', 'closed') or key not in detector:
            continue
        truth, said = label == 'closed', detector[key]
        tp += truth and said
        fp += said and not truth
        fn += truth and not said
        tn += not truth and not said
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    result = {'labelled': tp + fp + fn + tn, 'unclear': sum(v == 'unclear' for v in labels.values()),
              'closed_true_pos': tp, 'false_closed': fp, 'missed_closed': fn, 'open_true': tn,
              'precision': round(precision, 3), 'recall': round(recall, 3), 'f1_closed': round(f1, 3)}
    print(json.dumps(result, indent=1))
    return result


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gripper labels</title>
<style>
:root { --bg:#f7f7f5; --ink:#1b1b1b; --muted:#666; --accent:#0252B4 }
@media (prefers-color-scheme: dark) { :root { --bg:#151515; --ink:#eee; --muted:#9a9a9a; --accent:#6aa6ff } }
body { margin:0; padding:16px; background:var(--bg); color:var(--ink); font:16px system-ui, sans-serif }
main { max-width:760px; margin:auto; display:flex; flex-direction:column; gap:12px }
img { width:100%; border-radius:12px; background:#0002 }
.row { display:flex; gap:8px; flex-wrap:wrap; align-items:center }
button { font:inherit; padding:10px 16px; border-radius:10px; border:1px solid #8884; background:transparent; color:inherit; cursor:pointer }
button:focus-visible { outline:2px solid var(--accent); outline-offset:2px }
.muted { color:var(--muted) }
</style>
<main>
  <h1>Is the hand open or closed?</h1>
  <p class="muted">Closed: thumb and index finger touching or almost (a pinch or a fist). Keys: O, C, U (can't tell), Backspace to go back.</p>
  <p id="pos" class="muted" aria-live="polite"></p>
  <img id="pic" alt="Front camera picture of the operator's hand">
  <div class="row">
    <button data-l="open">Open (O)</button><button data-l="closed">Closed (C)</button><button data-l="unclear">Can't tell (U)</button>
    <button id="back">Back</button><button id="export">Export labels</button>
  </div>
</main>
<script>
const items = __ITEMS__, KEY = 'gripperLabels'
let labels = {}; try { labels = JSON.parse(localStorage.getItem(KEY) || '{}') } catch {}
let i = Math.max(0, items.findIndex(it => !(it.id in labels))); if (i < 0) i = items.length
const pic = document.getElementById('pic'), pos = document.getElementById('pos')
function show() {
  const done = Object.keys(labels).length
  if (i >= items.length) { pos.textContent = `All ${items.length} labelled. Press Export.`; pic.hidden = true; return }
  pic.hidden = false; pic.src = items[i].src
  pos.textContent = `Picture ${i + 1} of ${items.length} (${done} labelled)` + (labels[items[i].id] ? `, labelled ${labels[items[i].id]}` : '')
}
function label(l) { if (i >= items.length) return; labels[items[i].id] = l; try { localStorage.setItem(KEY, JSON.stringify(labels)) } catch {}; i++; show() }
document.querySelectorAll('[data-l]').forEach(b => b.onclick = () => label(b.dataset.l))
document.getElementById('back').onclick = () => { i = Math.max(0, i - 1); show() }
document.getElementById('export').onclick = () => {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(labels, null, 1)], {type: 'application/json'}))
  a.download = 'gripper-labels.json'; a.click()
}
addEventListener('keydown', e => { const k = e.key.toLowerCase()
  if (k === 'o') label('open'); else if (k === 'c') label('closed'); else if (k === 'u') label('unclear')
  else if (k === 'backspace') { i = Math.max(0, i - 1); show() } })
show()
</script></html>
"""


def _check():
    # the threshold sits where the mapped value says: open 0 is the closed end of PINCH_RANGE
    assert detector_closed(0.0) and not detector_closed(1.0)


_check()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('make')
    m.add_argument('sessions', nargs='+')
    m.add_argument('--n', type=int, default=200)
    sc = sub.add_parser('score')
    sc.add_argument('labels')
    args = parser.parse_args()
    make(args.sessions, args.n) if args.cmd == 'make' else score(args.labels)
