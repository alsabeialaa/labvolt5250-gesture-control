// Session reports: a self-contained HTML dashboard with a time-lapse of the hand's trail and of the 3D arm, and a PDF
// summary. Both are built in the browser from a recorded session (webapp/backend.py writes them to webapp/sessions/).
import OUTFIT_REGULAR from '@/assets/fonts/Outfit-Regular.ttf?url' // fetched only when a PDF is made
import OUTFIT_SEMIBOLD from '@/assets/fonts/Outfit-SemiBold.ttf?url'

export const OUTCOMES = ['unlabelled', 'good', 'bad', 'partial'] as const
export const TAGS = ['tracking_lost', 'wrong_direction', 'joint_limit', 'jitter', 'gripper_missed', 'collision_estop', 'other'] as const
export const TAG_NAMES: Record<(typeof TAGS)[number], string> = {
  tracking_lost: 'tracking lost', wrong_direction: 'wrong direction', joint_limit: 'joint limit', jitter: 'jitter',
  gripper_missed: 'gripper missed', collision_estop: 'collision or e-stop', other: 'other',
}

/** A session's labels (webapp/dataset.py; docs/dataset-schema.md). */
export type Labels = {
  outcome: (typeof OUTCOMES)[number]
  task: string
  tags: (typeof TAGS)[number][]
  notes: string
  labeller: string
  labelled_at: string | null
}

export type SessionData = {
  schema?: number // 2 from 2026-11-26; older files have none
  labels?: Labels
  metadata?: Record<string, unknown>
  events?: { t: number; kind: string; level: string; text: string }[]
  id: string
  started: number // Unix seconds
  ended: number
  cameraMode: 'single' | 'dual'
  frameSize: Record<string, [number, number]>
  columns: string[]
  rows: (number | string | null)[][]
}

export type SessionSummary = { id: string; started: number; ended: number; cameraMode: string; samples: number; schema: number; labels: Labels; demo?: boolean } // demo: webapp/demo/, kept in git

/** The cameras whose trail can be drawn: those with a frame size and at least one recorded point. */
export function camerasIn(session: SessionData): string[] {
  return ['front', 'overhead'].filter((name) => {
    const u = session.columns.indexOf(`${name}_u`)
    return session.frameSize[name] && session.rows.some((row) => row[u] != null)
  })
}

/** Whether the session recorded the pose the arm reported (files from before 2026-11-26 did not). */
export const hasArm = (session: SessionData) => {
  const i = session.columns.indexOf('arm_base')
  return i >= 0 && session.rows.some((row) => row[i] != null)
}

const METHOD_NAMES: Record<string, string> = { hold: 'Method A · hold', search: 'Method B · pitch search', sqp: 'Method C · SQP' }
/** The IK method following used (settings.IK_METHOD). Files from before 27 Nov 2026 do not say: only method A existed then. */
export const methodOf = (session: SessionData) =>
  METHOD_NAMES[String((session.metadata?.settings as Record<string, unknown> | undefined)?.IK_METHOD)] ?? METHOD_NAMES.hold

export type ArmPose = { base: number; shoulder: number; elbow: number; wrist: number; gripper_rotate: number | null; gripper: number | null }

/**
 * The newest pose the arm had reported by row `upto` (joint-relative degrees, gripper in OSRI units), or null if none yet.
 * Self-contained on purpose: the HTML report embeds this function's source text.
 */
export function armAt(session: SessionData, upto: number): ArmPose | null {
  const at = (name: string) => session.columns.indexOf('arm_' + name)
  const base = at('base')
  if (base < 0) return null
  for (let i = Math.min(upto, session.rows.length - 1); i >= 0; i--) {
    const row = session.rows[i]
    if (row[base] == null) continue
    const value = (name: string) => (row[at(name)] ?? null) as number | null
    return { base: row[base] as number, shoulder: value('shoulder')!, elbow: value('elbow')!, wrist: value('wrist')!,
             gripper_rotate: value('roll'), gripper: value('gripper') }
  }
  return null
}

/** Rows per frame so the whole session plays in about 15 s at 30 frames a second. */
export const rowsPerFrame = (session: SessionData) => Math.max(1, Math.round(session.rows.length / (15 * 30)))

export type Kind = 'sent' | 'wait' | 'stuck' | 'lost'
/** The four kinds of loop, in the order the reports show them. */
export const KINDS: { kind: Kind; name: string; about: string }[] = [
  { kind: 'sent', name: 'Sent to the arm', about: 'a move was sent' },
  { kind: 'wait', name: 'Waiting', about: 'the hand had not moved enough, or it was too soon after the last move' },
  { kind: 'stuck', name: 'Stuck at a limit', about: 'held at a joint limit or out of reach' },
  { kind: 'lost', name: 'Hand not seen', about: 'the cameras lost the hand' },
]

/**
 * The kind of a recorded status (following.py, Follower.update). 'stuck' (joint limit or out of reach) is what the
 * comparison of methods A, B and C counts. Self-contained on purpose: the HTML report embeds this function's source text.
 */
export function statusKind(status: unknown): Kind | null {
  if (status === 'sent') return 'sent'
  if (status === 'held: joint limit' || status === 'held: target out of reach') return 'stuck'
  if (status === 'held: tracking lost') return 'lost'
  return typeof status === 'string' && status.startsWith('held:') ? 'wait' : null
}

/** How many loops of each kind up to row `upto`. Self-contained on purpose: the HTML report embeds it. */
export function loopCounts(kinds: (Kind | null)[], upto: number): Record<Kind, number> {
  const n = { sent: 0, wait: 0, stuck: 0, lost: 0 }
  for (let i = 0; i <= Math.min(upto, kinds.length - 1); i++) {
    const k = kinds[i]
    if (k) n[k]++
  }
  return n
}

export function summarize(session: SessionData) {
  const col = (name: string) => session.columns.indexOf(name)
  const [x, y, z, open, bend, status] = ['x', 'y', 'z', 'open', 'bend', 'status'].map(col)
  const rows = session.rows
  const tracked = rows.filter((r) => r[x] != null)
  let travelled = 0
  for (let i = 1; i < tracked.length; i++) {
    const a = tracked[i - 1], b = tracked[i]
    travelled += Math.hypot((b[x] as number) - (a[x] as number), (b[y] as number) - (a[y] as number), (b[z] as number) - (a[z] as number))
  }
  const range = (i: number) => {
    const values = rows.map((r) => r[i]).filter((v): v is number => typeof v === 'number')
    return values.length ? [Math.min(...values), Math.max(...values)] as const : null
  }
  const loops = loopCounts(rows.map((r) => statusKind(r[status])), rows.length - 1)
  const seen = loops.sent + loops.wait + loops.stuck
  return {
    durationS: session.ended - session.started,
    samples: rows.length,
    trackedPercent: rows.length ? (100 * tracked.length) / rows.length : 0,
    commandsSent: rows.filter((r) => r[status] === 'sent').length,
    travelledMm: travelled,
    open: range(open),
    bend: range(bend),
    loops,
    stuckPercent: seen ? (100 * loops.stuck) / seen : 0, // of loops with the hand seen, as tools/compare_ik.py counts it
  }
}

/**
 * Draws one camera's hand trail up to row `upto` on a canvas, in the camera's picture frame, with amber dots where the
 * arm was stuck at a limit. The front view is mirrored like the live view. Self-contained on purpose: the HTML report
 * embeds this function's source text.
 */
export function drawTrail(canvas: HTMLCanvasElement, session: SessionData, camera: string, upto: number, light = false) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const [fw, fh] = session.frameSize[camera]
  const ui = session.columns.indexOf(camera + '_u'), vi = session.columns.indexOf(camera + '_v')
  const si = session.columns.indexOf('status')
  const sx = canvas.width / fw, sy = canvas.height / fh
  ctx.fillStyle = light ? '#E3E6EB' : '#161415' // light: the dark-mode report, so the view's edges show on the dark page
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.strokeStyle = light ? 'rgba(12,3,6,0.08)' : 'rgba(248,248,248,0.10)' // the same 20-column guide grid as the live overlay
  ctx.lineWidth = 1
  const step = canvas.width / 20
  for (let gx = step; gx < canvas.width; gx += step) { ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, canvas.height); ctx.stroke() }
  for (let gy = step; gy < canvas.height; gy += step) { ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(canvas.width, gy); ctx.stroke() }
  const last = Math.min(upto, session.rows.length - 1)
  const width = Math.max(2, canvas.width / 320)
  let previous: [number, number] | null = null
  let current: [number, number] | null = null
  const stuck: [number, number][] = []
  ctx.lineWidth = width
  ctx.lineCap = 'round'
  for (let i = 0; i <= last; i++) {
    const row = session.rows[i]
    const u = row[ui] as number | null, v = row[vi] as number | null
    if (u == null || v == null) { previous = null; continue } // a gap where the hand was not seen
    const point: [number, number] = [(camera === 'front' ? fw - u : u) * sx, v * sy]
    if (row[si] === 'held: joint limit' || row[si] === 'held: target out of reach') stuck.push(point)
    if (previous) {
      const f = i / Math.max(1, last) // older is fainter: brand blue #2F7AD8 to #8CC0FF, or on light #8CC0FF to #0252B4
      ctx.strokeStyle = light
        ? `rgba(${Math.round(140 - 138 * f)},${Math.round(192 - 110 * f)},${Math.round(255 - 75 * f)},${(0.35 + 0.65 * f).toFixed(3)})`
        : `rgba(${Math.round(47 + 93 * f)},${Math.round(122 + 70 * f)},${Math.round(216 + 39 * f)},${(0.3 + 0.7 * f).toFixed(3)})`
      ctx.beginPath(); ctx.moveTo(previous[0], previous[1]); ctx.lineTo(point[0], point[1]); ctx.stroke()
    }
    previous = current = point
  }
  ctx.fillStyle = light ? 'rgba(178,106,0,0.75)' : 'rgba(248,173,43,0.6)' // brand amber: for safety only, and these are the limit stops
  for (const [px, py] of stuck) { ctx.beginPath(); ctx.arc(px, py, width * 0.9, 0, Math.PI * 2); ctx.fill() }
  if (current) {
    ctx.fillStyle = light ? '#0252B4' : '#8CC0FF'
    ctx.beginPath(); ctx.arc(current[0], current[1], width * 3, 0, Math.PI * 2); ctx.fill()
    ctx.strokeStyle = '#F8F8F8'
    ctx.lineWidth = Math.max(1.5, width / 2)
    ctx.stroke()
  }
}

/**
 * The kind of every loop as one coloured strip, later than row `upto` faded. colours: a colour per Kind and 'line'.
 * Self-contained on purpose: the HTML report embeds this function's source text.
 */
export function drawTimeline(canvas: HTMLCanvasElement, kinds: (Kind | null)[], upto: number, colours: Record<string, string>) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const w = canvas.width, h = canvas.height, n = Math.max(1, kinds.length)
  ctx.clearRect(0, 0, w, h)
  ctx.save()
  ctx.beginPath()
  ctx.roundRect(0, 0, w, h, h / 3)
  ctx.clip()
  ctx.fillStyle = colours.line
  ctx.fillRect(0, 0, w, h)
  for (let i = 0; i < kinds.length; i++) {
    const k = kinds[i]
    if (!k) continue
    const x0 = Math.floor((i * w) / n)
    ctx.globalAlpha = i <= upto ? 1 : 0.28
    ctx.fillStyle = colours[k]
    ctx.fillRect(x0, 0, Math.max(1, Math.ceil(((i + 1) * w) / n) - x0), h)
  }
  ctx.restore()
}

/**
 * The tool pitch sent to the arm over the session (cmd_pitch), up to row `upto`, with amber ticks where the arm was
 * stuck. scale: canvas pixels per CSS pixel. Margins, in CSS pixels: 34 left, 8 right, 8 top, 22 bottom.
 * Self-contained on purpose: the HTML report embeds this function's source text.
 */
export function drawPitch(canvas: HTMLCanvasElement, session: SessionData, upto: number, colours: Record<string, string>, scale: number) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const w = canvas.width, h = canvas.height
  ctx.clearRect(0, 0, w, h)
  const ti = session.columns.indexOf('t'), pi = session.columns.indexOf('cmd_pitch'), si = session.columns.indexOf('status')
  const rows = session.rows
  const font = (px: number, weight = 400) => `${weight} ${px * scale}px Outfit, "Segoe UI", system-ui, sans-serif`
  const clock = (t: number) => Math.floor(t / 60) + ':' + String(Math.floor(t % 60)).padStart(2, '0')
  const points: [number, number, number][] = []
  if (pi >= 0) rows.forEach((row, i) => { if (row[pi] != null) points.push([row[ti] as number, row[pi] as number, i]) })
  ctx.fillStyle = colours.muted
  if (!points.length) {
    ctx.font = font(12)
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText('This session did not record the commands sent (files before 26 Nov 2026).', w / 2, h / 2)
    return
  }
  const tEnd = Math.max(1, rows[rows.length - 1][ti] as number)
  let lo = Math.min(...points.map((p) => p[1])), hi = Math.max(...points.map((p) => p[1]))
  lo = Math.floor((lo - 3) / 5) * 5
  hi = Math.ceil((hi + 3) / 5) * 5
  const left = 34 * scale, right = w - 8 * scale, top = 8 * scale, bottom = h - 22 * scale
  const X = (t: number) => left + (t / tEnd) * (right - left)
  const Y = (p: number) => bottom - ((p - lo) / (hi - lo)) * (bottom - top)
  ctx.font = font(10.5)
  ctx.textAlign = 'right'
  ctx.textBaseline = 'middle'
  ctx.lineWidth = Math.max(1, scale)
  for (let k = 0; k <= 2; k++) {
    const v = lo + ((hi - lo) * k) / 2
    ctx.strokeStyle = colours.line
    ctx.beginPath(); ctx.moveTo(left, Y(v)); ctx.lineTo(right, Y(v)); ctx.stroke()
    ctx.fillText(Math.round(v) + '°', left - 6 * scale, Y(v))
  }
  ctx.textBaseline = 'alphabetic'
  ctx.textAlign = 'left'
  ctx.fillText('0:00', left, h - 6 * scale)
  ctx.textAlign = 'right'
  ctx.fillText(clock(tEnd), right, h - 6 * scale)
  ctx.fillStyle = colours.stuck
  for (let i = 0; i <= Math.min(upto, rows.length - 1); i++) {
    const s = rows[i][si]
    if (s === 'held: joint limit' || s === 'held: target out of reach') ctx.fillRect(X(rows[i][ti] as number) - scale, bottom - 6 * scale, 2 * scale, 6 * scale)
  }
  ctx.strokeStyle = colours.sent
  ctx.lineWidth = 2 * scale
  ctx.lineJoin = 'round'
  ctx.beginPath()
  let last: number | null = null
  for (const [t, p, i] of points) {
    if (i > upto) break
    if (last == null) ctx.moveTo(X(t), Y(p))
    else { ctx.lineTo(X(t), Y(last)); ctx.lineTo(X(t), Y(p)) } // a step: the pitch holds until the next move
    last = p
  }
  if (last != null) {
    const now = X(rows[Math.min(upto, rows.length - 1)][ti] as number)
    ctx.lineTo(now, Y(last))
    ctx.stroke()
    ctx.fillStyle = colours.sent
    ctx.beginPath(); ctx.arc(now, Y(last), 4 * scale, 0, Math.PI * 2); ctx.fill()
  }
}

const when = (seconds: number) => new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`
const rangeText = (r: readonly [number, number] | null, scale: number, unit: string) =>
  r ? `${(r[0] * scale).toFixed(0)}${unit} to ${(r[1] * scale).toFixed(0)}${unit}` : 'not recorded'
const camerasText = (session: SessionData) => session.cameraMode === 'dual' ? 'Two cameras, triangulated' : 'One camera, depth from hand size'

/** The session card: the facts that are not in the tiles or charts. */
function detailRows(session: SessionData): [string, string][] {
  const s = summarize(session)
  const l = session.labels
  const rows: [string, string][] = [
    ['Outcome', !l || l.outcome === 'unlabelled' ? 'not labelled yet' : l.outcome],
  ]
  if (l?.task) rows.push(['Task', l.task])
  if (l?.tags.length) rows.push(['Problems', l.tags.map((t) => TAG_NAMES[t]).join(', ')])
  rows.push(['Hand openness', rangeText(s.open, 100, ' %')], ['Hand bend', rangeText(s.bend, 1, '°')], ['Samples', String(s.samples)])
  if (l?.notes) rows.push(['Notes', l.notes])
  return rows
}

// The columns the reports draw from: the landmarks and other actions would only make the HTML file bigger
const REPORT_COLUMNS = ['t', 'front_u', 'front_v', 'overhead_u', 'overhead_v', 'x', 'y', 'z', 'open', 'bend', 'status',
  'arm_base', 'arm_shoulder', 'arm_elbow', 'arm_wrist', 'arm_roll', 'arm_gripper', 'cmd_pitch']

function slim(session: SessionData): SessionData {
  const keep = REPORT_COLUMNS.map((c) => session.columns.indexOf(c)).filter((i) => i >= 0)
  return { ...session, metadata: undefined, events: undefined, columns: keep.map((i) => session.columns[i]),
    rows: session.rows.map((row) => keep.map((i) => row[i])) }
}

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const escapeHtml = (text: string) => text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

const AUTHOR = 'Alaa A. Alsabei'
const LINKEDIN = 'https://www.linkedin.com/in/alaaalsabei'

// The 3D arm's sources, rewritten to bare names an import map in the report resolves to data: URLs (no files needed).
async function armModules() {
  const [three, orbit, parts, watson] = (await Promise.all([
    import('../../../vendor/three.module.js?raw'), import('../../../vendor/OrbitControls.js?raw'),
    import('../../../../models/arm3d/arm-parts.js?raw'), import('../../../../models/arm3d/watson.js?raw'),
  ])).map((m) => m.default as string)
  const rename = (text: string, from: string, to: string) => {
    if (!text.includes(from)) throw new Error(`watson.js no longer imports ${from}`) // fail loudly, not a broken report
    return text.replace(from, to)
  }
  const arm = rename(rename(watson, `'../../webapp/vendor/OrbitControls.js'`, `'watson-orbit'`), `'./arm-parts.js'`, `'watson-parts'`)
  const url = (code: string) => 'data:text/javascript;charset=utf-8,' + encodeURIComponent(code)
  return JSON.stringify({ imports: { three: url(three), 'watson-orbit': url(orbit), 'watson-parts': url(parts), watson: url(arm) } })
}

export async function downloadHtml(session: SessionData) {
  download(new Blob([await buildHtml(session)], { type: 'text/html' }), `session-${session.id}.html`)
}

/** The HTML report: one screen on a laptop or larger (it scrolls on a phone), everything driven by the play control. */
export async function buildHtml(session: SessionData) {
  const cameras = camerasIn(session)
  const withArm = hasArm(session)
  const s = summarize(session)
  const importMap = withArm ? `<script type="importmap">${await armModules()}</script>` : ''
  const data = JSON.stringify(slim(session)).replace(/</g, '\\u003c') // cannot close the <script> early
  const views = cameras.map((name) => {
    const [w, h] = session.frameSize[name]
    return `<figure><figcaption>${name === 'front' ? 'Front camera, mirrored as seen live' : 'Overhead camera'}</figcaption>` +
      `<div class="view"><canvas data-camera="${name}" width="${Math.min(960, w)}" height="${Math.round((Math.min(960, w) * h) / w)}"></canvas></div></figure>`
  }).join('') + (withArm
    ? '<figure><figcaption>The arm, as it reported its joints</figcaption><span class="hint" aria-hidden="true">Drag to turn</span>' +
      '<div class="view" id="arm3d"><p>Building the arm…</p></div></figure>'
    : '')
  const nViews = cameras.length + (withArm ? 1 : 0)
  const tile = (label: string, value: number, digits: number, suffix: string, note: string, cls = '', id = '') =>
    `<div class="tile ${cls}"${id ? ` id="${id}"` : ''}><span class="k">${label}</span><span class="v" data-to="${value}" data-dp="${digits}" data-suffix="${escapeHtml(suffix)}">` +
    `${value.toFixed(digits)}${escapeHtml(suffix)}</span><span class="n">${escapeHtml(note)}</span></div>`
  const rate = s.durationS > 0 ? s.commandsSent / s.durationS : 0
  const legend = KINDS.map(({ kind, name, about }) =>
    `<div title="${escapeHtml(about)}"><i style="background:var(--k-${kind})"></i>${name}<small id="c-${kind}"></small><b id="p-${kind}"></b></div>`).join('')
  // Short facts two to a line; the task, problems and notes get a whole line, the problems as chips that wrap.
  const wide = ['Problems', 'Notes']
  const rows = detailRows(session).filter(([k]) => k !== 'Task') // the task is in the header
  const details = [...rows.filter(([k]) => !wide.includes(k)), ...rows.filter(([k]) => wide.includes(k))].map(([k, v]) => {
    const value = k === 'Problems'
      ? `<span class="chips">${(session.labels?.tags ?? []).map((t) => `<span class="chip">${escapeHtml(TAG_NAMES[t])}</span>`).join('')}</span>`
      : escapeHtml(v)
    return wide.includes(k) ? `<dt class="wide">${escapeHtml(k)}</dt><dd class="wide ${k.toLowerCase()}" title="${escapeHtml(v)}">${value}</dd>`
      : `<dt>${escapeHtml(k)}</dt><dd title="${escapeHtml(v)}">${value}</dd>`
  }).join('')
  const outcome = session.labels && session.labels.outcome !== 'unlabelled' ? session.labels.outcome : null
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Session ${escapeHtml(session.id)}</title>${importMap}
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700&display=swap">
<style>
:root { --bg:#ECEDEE; --panel:#F8F8F8; --fg:#0C0306; --muted:#5C5A5B; --line:#D0D0D0; --blue:#0252B4;
  --glass:rgba(248,248,248,.62); --edge:rgba(255,255,255,.75); --shade:0 1px 2px rgba(12,3,6,.05), 0 8px 24px rgba(2,82,180,.06);
  --glow:rgba(47,122,216,.20); --glow2:rgba(140,192,255,.30); --view:#161415; --view-ink:#A3A0A1;
  --k-sent:#0252B4; --k-wait:#6FA8F5; --k-stuck:#B26A00; --k-lost:#B8B8B8; color-scheme:light; }
@media (prefers-color-scheme: dark) { :root { --bg:#0C0A0B; --panel:#161415; --fg:#F0F0F0; --muted:#A3A0A1; --line:#2C292A; --blue:#4D8FE6;
  --glass:rgba(30,28,29,.58); --edge:rgba(255,255,255,.09); --shade:0 8px 24px rgba(0,0,0,.35);
  --glow:rgba(2,82,180,.30); --glow2:rgba(77,143,230,.14); --view:#E3E6EB; --view-ink:#5C5A5B; /* light views: their edges show on the dark page */
  --k-sent:#4D8FE6; --k-wait:#3060AE; --k-stuck:#C88414; --k-lost:#5C5A5B; color-scheme:dark; } }
* { box-sizing:border-box; }
body { margin:0; color:var(--fg); font:14px/1.45 Outfit, "Segoe UI", system-ui, sans-serif; background:
  radial-gradient(48% 55% at 8% 0%, var(--glow), transparent 70%), radial-gradient(45% 50% at 100% 100%, var(--glow2), transparent 70%),
  radial-gradient(30% 35% at 70% 8%, rgba(248,173,43,.09), transparent 70%), var(--bg); background-attachment:fixed; }
.tile, .panel, .pill { background:var(--glass); border:1px solid var(--edge); box-shadow:var(--shade);
  -webkit-backdrop-filter:blur(18px) saturate(1.4); backdrop-filter:blur(18px) saturate(1.4); } /* frosted glass over the glows */
html { overflow:hidden; } /* the page fits the window; with display scaling it can round a fraction of a pixel over */
.page { height:calc(100vh - 4px); height:calc(100dvh - 4px); display:grid; grid-template-rows:auto auto minmax(0,1fr) auto; gap:12px; padding:14px 18px 10px; max-width:1720px; margin:0 auto; }
header { display:flex; align-items:center; gap:12px; flex-wrap:wrap; min-width:0; }
.mark { width:40px; height:40px; border-radius:12px; flex:none; display:grid; place-items:center; color:#F8F8F8; font-weight:700; font-size:19px;
  background:linear-gradient(135deg,#0252B4,#4D8FE6); }
h1 { margin:0; font-size:21px; font-weight:600; line-height:1.2; }
.sub { margin:0; color:var(--muted); font-size:13px; }
.pills { margin-left:auto; flex:1 1 300px; display:flex; gap:8px; justify-content:flex-end; align-items:center; }
.pill { padding:5px 12px; border-radius:999px; font-size:12.5px; font-weight:500; white-space:nowrap; }
.pill.task { white-space:normal; max-width:62ch; min-width:0; border-radius:14px; } /* a long task wraps rather than being cut */
.pill.method { background:var(--blue); color:#F8F8F8; border-color:transparent; }
.kpis { display:grid; grid-template-columns:1.3fr repeat(4,minmax(0,1fr)); gap:12px; }
.tile { border-radius:16px; padding:12px 16px; display:grid; align-content:start; gap:1px; position:relative; overflow:hidden; min-width:0; }
.tile .k { color:var(--muted); font-size:12.5px; font-weight:500; }
.tile .v { font-size:28px; font-weight:600; line-height:1.15; font-variant-numeric:tabular-nums; letter-spacing:-0.01em; }
.tile .n { color:var(--muted); font-size:12px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.tile.hero { border-color:rgba(255,255,255,.22); box-shadow:inset 0 1px 0 rgba(255,255,255,.3), 0 10px 28px rgba(2,82,180,.28); color:#F8F8F8; background:radial-gradient(circle at 88% 12%, rgba(140,192,255,.55), transparent 58%), linear-gradient(135deg,#0252B4,#2F7AD8); }
.tile.hero .k, .tile.hero .n { color:rgba(248,248,248,.85); }
.tile.hero svg { position:absolute; right:14px; bottom:10px; width:92px; height:auto; }
.tile.hero path { fill:none; stroke-width:9; stroke-linecap:round; }
.tile.warn { border-color:rgba(255,255,255,.35); box-shadow:inset 0 1px 0 rgba(255,255,255,.4), 0 10px 28px rgba(178,106,0,.22); background:#F8AD2B; color:#0C0306; } .tile.warn .k, .tile.warn .n { color:rgba(12,3,6,.75); }
main { display:grid; grid-template-columns:minmax(0,1.6fr) minmax(340px,1fr); gap:12px; min-height:0; }
.panel { border-radius:16px; padding:14px 16px; min-height:0; min-width:0; display:flex; flex-direction:column; gap:10px; }
.panel h2 { margin:0; font-size:15px; font-weight:600; }
.panel h2 + .sub { margin-top:-8px; font-size:12.5px; }
.views { flex:1; min-height:0; display:grid; gap:10px; grid-template-columns:repeat(${Math.max(1, nViews)},minmax(0,1fr)); }
figure { margin:0; min-height:0; display:grid; grid-template-rows:minmax(0,1fr); position:relative; }
figcaption { position:absolute; top:10px; left:10px; max-width:calc(100% - 20px); z-index:1; pointer-events:none; font-size:13px; font-weight:600; color:#F8AD2B;
  padding:4px 11px; border-radius:999px; background:rgba(12,10,11,.55); border:1px solid rgba(248,248,248,.14);
  -webkit-backdrop-filter:blur(10px); backdrop-filter:blur(10px); } /* a dark glass chip: amber reads on a dark or a light view */
.hint { position:absolute; right:10px; bottom:10px; z-index:1; pointer-events:none; font-size:11.5px; color:#F8F8F8; padding:2px 9px; border-radius:999px;
  background:rgba(12,10,11,.45); -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px); }
.view { min-height:0; border-radius:12px; background:var(--view); overflow:hidden; position:relative; box-shadow:inset 0 0 0 1px var(--edge); }
.view canvas { width:100%; height:100%; object-fit:contain; display:block; }
.view p { position:absolute; inset:0; margin:0; display:grid; place-items:center; color:var(--view-ink); }
.player { display:flex; gap:12px; align-items:center; }
button { font:inherit; font-weight:500; min-width:92px; min-height:36px; padding:6px 18px; border-radius:999px; border:0; background:var(--blue); color:#F8F8F8; cursor:pointer; }
button:focus-visible, input:focus-visible, a:focus-visible { outline:2px solid var(--blue); outline-offset:2px; }
input[type=range] { flex:1; min-width:120px; accent-color:var(--blue); }
output { min-width:130px; text-align:right; color:var(--muted); font-size:13px; font-variant-numeric:tabular-nums; }
.left { display:grid; grid-template-rows:minmax(0,1fr) auto; gap:12px; min-height:0; min-width:0; }
.side { display:grid; grid-template-rows:auto minmax(80px,1fr); gap:12px; min-height:0; }
.left > .panel:last-child, .side > .panel:first-child { min-height:auto; } /* only the views and the chart give up height */
.bar { display:flex; gap:2px; height:14px; }
.bar span { min-width:0; border-radius:4px; transition:flex-grow .15s; }
.legend { display:grid; grid-template-columns:1fr 1fr; gap:5px 16px; font-size:12.5px; }
.legend div { display:flex; align-items:center; gap:8px; min-width:0; white-space:nowrap; }
.legend i { width:10px; height:10px; border-radius:3px; flex:none; }
.legend small { margin-left:auto; color:var(--muted); font-variant-numeric:tabular-nums; }
.legend b { min-width:40px; text-align:right; font-weight:600; font-variant-numeric:tabular-nums; }
.hover { position:relative; }
.strip canvas { width:100%; height:12px; display:block; cursor:pointer; }
.chart { flex:1; min-height:0; } .chart canvas { position:absolute; inset:0; width:100%; height:100%; cursor:pointer; }
.tip { position:absolute; top:0; z-index:1; pointer-events:none; background:rgba(12,10,11,.78); color:#F8F8F8; -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px); font-size:12px; padding:4px 8px; border-radius:6px; white-space:nowrap; transform:translate(-50%,-115%); opacity:0; transition:opacity .1s; }
dl { margin:0; display:grid; grid-template-columns:auto minmax(0,1fr) auto minmax(0,1fr) auto minmax(0,1fr); gap:3px 14px; font-size:13px; }
dt { color:var(--muted); } dd { margin:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-variant-numeric:tabular-nums; }
dt.wide { grid-column:1; } dd.wide { grid-column:2 / -1; white-space:normal; }
dd.notes { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; } /* the whole text is in the tooltip */
.chips { display:flex; flex-wrap:wrap; gap:4px; padding:1px 0; }
.chip { padding:1px 9px; border-radius:999px; font-size:12px; font-weight:500; background:rgba(178,106,0,.12); color:var(--fg); border:1px solid rgba(178,106,0,.35); }
footer { display:flex; justify-content:space-between; gap:8px 16px; flex-wrap:wrap; color:var(--muted); font-size:12.5px; }
footer a { color:var(--blue); text-decoration:none; display:inline-flex; gap:6px; align-items:center; } footer a:hover { text-decoration:underline; }
@media (max-height: 780px) {
  .page { gap:10px; padding-top:10px; } .tile { padding:9px 14px; } .tile .v { font-size:23px; } .tile.hero svg { width:76px; }
  .panel { padding:10px 14px; gap:7px; } .panel h2 + .sub { margin-top:-6px; } dl { gap:1px 14px; } }
@media (max-width: 960px), (max-height: 560px) {
  html { overflow:auto; } .page { height:auto; } .pills { flex-wrap:wrap; justify-content:flex-start; margin-left:0; } .kpis { grid-template-columns:repeat(2,minmax(0,1fr)); } main, .left, .side { grid-template-columns:minmax(0,1fr); grid-template-rows:none; }
  dl { grid-template-columns:auto minmax(0,1fr); } dd { white-space:normal; } dd.notes { display:block; } /* one fact a line, nothing cut */
  .legend { grid-template-columns:minmax(0,1fr); } output { min-width:0; } input[type=range] { min-width:0; }
  .views { grid-template-columns:minmax(0,1fr); } .view { aspect-ratio:4/3; } .chart { min-height:200px; }
  .tile.hero { grid-column:1 / -1; min-height:136px; } .tile.hero svg { width:112px; right:20px; bottom:16px; } .tile .n { white-space:normal; } }
@media (prefers-reduced-motion: reduce) { * { transition:none !important; } }
</style></head>
<body><div class="page">
<header><div class="mark" aria-hidden="true">W</div>
<div><h1>Session ${escapeHtml(session.id)}</h1><p class="sub">Watson, the Lab-Volt 5250 arm following a hand · ${escapeHtml(when(session.started))} · ${escapeHtml(camerasText(session))}</p></div>
<div class="pills"><span class="pill method" title="What following did when the pitch asked for could not reach the hand">${escapeHtml(methodOf(session))}</span>${
    outcome ? `<span class="pill">Outcome: ${escapeHtml(outcome)}</span>` : ''}${session.labels?.task ? `<span class="pill task">${escapeHtml(session.labels.task)}</span>` : ''}</div></header>
<section class="kpis" aria-label="Key figures">
<div class="tile hero"><span class="k">Hand tracked</span><span class="v" data-to="${s.trackedPercent}" data-dp="0" data-suffix=" %">${s.trackedPercent.toFixed(0)} %</span>
<span class="n">of ${s.samples} samples</span>
<svg viewBox="0 0 100 56" aria-hidden="true"><path d="M8 50 A42 42 0 0 1 92 50" stroke="rgba(248,248,248,.25)"/><path id="gauge" d="M8 50 A42 42 0 0 1 92 50" stroke="#F8F8F8" pathLength="100" stroke-dasharray="0 100" style="transition:stroke-dasharray .9s ease-out"/></svg></div>
${tile('Arm stuck at a limit', s.stuckPercent, 1, ' %', 'of loops with the hand seen', s.loops.stuck ? 'warn' : '', 'stuck')}
${tile('Active for', s.durationS / 60, 1, ' min', clock(s.durationS) + ' in all')}
${tile('Commands sent', s.commandsSent, 0, '', `${rate.toFixed(1)} a second on average`)}
${tile('Hand travelled', s.travelledMm / 1000, 2, ' m', session.cameraMode === 'single' ? 'approximate, one camera' : 'measured in 3D')}
</section>
<main>
<div class="left">
<section class="panel" aria-labelledby="lapse-title"><h2 id="lapse-title">Time-lapse</h2>
<p class="sub">The whole session in about 15 seconds. Blue: the hand's path, fainter is earlier. Amber: where the arm was stuck.</p>
<div class="views">${views || '<p class="sub">No hand positions were recorded.</p>'}</div>
<div class="player"><button id="play" type="button">Play</button>
<input id="scrub" type="range" min="0" max="${Math.max(0, session.rows.length - 1)}" value="${Math.max(0, session.rows.length - 1)}" aria-label="Point in the session">
<output id="time" for="scrub"></output></div></section>
<section class="panel" aria-labelledby="details-title"><h2 id="details-title">Session</h2><dl>${details}</dl></section>
</div>
<div class="side">
<section class="panel" aria-labelledby="loops-title"><h2 id="loops-title">Where every loop went</h2>
<p class="sub">Stuck is what the comparison of methods A, B and C counts.</p>
<div class="bar" aria-hidden="true">${KINDS.map(({ kind }) => `<span id="b-${kind}" style="background:var(--k-${kind})"></span>`).join('')}</div>
<div class="legend">${legend}</div>
<div class="hover strip"><canvas id="strip" aria-label="The kind of every loop over the session"></canvas><span class="tip"></span></div></section>
<section class="panel" aria-labelledby="pitch-title"><h2 id="pitch-title">Tool pitch sent to the arm</h2>
<p class="sub">${escapeHtml(methodOf(session).startsWith('Method A') ? 'Method A changes it only when the hand tilts.' : 'Methods B and C also change it to reach targets method A would hold at.')} Amber ticks: stuck.</p>
<div class="hover chart"><canvas id="pitch" aria-label="Tool pitch sent over the session"></canvas><span class="tip"></span></div></section>
</div></main>
<footer><span>© ${new Date().getFullYear()} ${AUTHOR} · Watson, a graduation project at the University of Tripoli</span>
<a href="${LINKEDIN}" target="_blank" rel="noopener noreferrer"><svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20.45 20.45h-3.55v-5.57c0-1.33-.02-3.04-1.85-3.04-1.85 0-2.14 1.45-2.14 2.94v5.67H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 1 1 0-4.12 2.06 2.06 0 0 1 0 4.12zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77C.79 0 0 .77 0 1.73v20.54C0 23.23.79 24 1.77 24h20.45c.98 0 1.78-.77 1.78-1.73V1.73C24 .77 23.2 0 22.22 0z"/></svg>linkedin.com/in/alaaalsabei</a></footer>
</div>
<script type="module">
const session = ${data};
const drawTrail = (${drawTrail.toString()});
const armAt = (${armAt.toString()});
const statusKind = (${statusKind.toString()});
const loopCounts = (${loopCounts.toString()});
const drawTimeline = (${drawTimeline.toString()});
const drawPitch = (${drawPitch.toString()});
const KINDS = ${JSON.stringify(KINDS)};
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const rows = session.rows, tIndex = session.columns.indexOf('t'), sIndex = session.columns.indexOf('status'), pIndex = session.columns.indexOf('cmd_pitch');
const kinds = rows.map((r) => statusKind(r[sIndex]));
const clock = (t) => Math.floor(t / 60) + ':' + String(Math.floor(t % 60)).padStart(2, '0');
const tAt = (i) => rows.length ? rows[Math.max(0, Math.min(i, rows.length - 1))][tIndex] : 0;
let colours = {};
const readColours = () => {
  const css = getComputedStyle(document.documentElement), v = (name) => css.getPropertyValue(name).trim();
  colours = { sent: v('--k-sent'), wait: v('--k-wait'), stuck: v('--k-stuck'), lost: v('--k-lost'), fg: v('--fg'), muted: v('--muted'), line: v('--line') };
};
readColours();
let view = null, modelPose = null, at = 0, counted = reduced;
const stuckTile = document.getElementById('stuck');
const canvases = [...document.querySelectorAll('canvas[data-camera]')];
const scrub = document.getElementById('scrub'), play = document.getElementById('play'), time = document.getElementById('time');
const strip = document.getElementById('strip'), pitch = document.getElementById('pitch');
function fit(canvas) {
  const box = canvas.getBoundingClientRect(), d = devicePixelRatio || 1;
  const w = Math.max(1, Math.round(box.width * d)), h = Math.max(1, Math.round(box.height * d));
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  return d;
}
function show(i) {
  at = i;
  const light = matchMedia('(prefers-color-scheme: dark)').matches; // dark page, light views
  canvases.forEach((c) => drawTrail(c, session, c.dataset.camera, i, light));
  const arm = view && armAt(session, i);
  if (arm) Object.assign(view.pose, modelPose(arm));
  fit(strip);
  drawTimeline(strip, kinds, i, colours);
  drawPitch(pitch, session, i, colours, fit(pitch));
  const n = loopCounts(kinds, i), all = n.sent + n.wait + n.stuck + n.lost, seen = n.sent + n.wait + n.stuck;
  for (const { kind } of KINDS) {
    document.getElementById('b-' + kind).style.flexGrow = n[kind];
    document.getElementById('c-' + kind).textContent = n[kind];
    document.getElementById('p-' + kind).textContent = all ? Math.round((100 * n[kind]) / all) + ' %' : '–';
  }
  if (counted) { // the stuck tile follows the time-lapse once its count-up is done
    stuckTile.querySelector('.v').textContent = (seen ? ((100 * n.stuck) / seen).toFixed(1) : '0.0') + ' %';
    stuckTile.querySelector('.n').textContent = 'of ' + seen + ' loops with the hand seen' + (i < rows.length - 1 ? ', up to ' + clock(tAt(i)) : '');
  }
  time.textContent = clock(tAt(i)) + ' of ' + clock(tAt(rows.length - 1));
}
let timer = null;
const stop = () => { clearInterval(timer); timer = null; play.textContent = 'Play'; };
play.onclick = () => {
  if (timer) return stop();
  if (+scrub.value >= +scrub.max) scrub.value = 0;
  const perTick = ${rowsPerFrame(session)};
  play.textContent = 'Pause';
  timer = setInterval(() => {
    scrub.value = Math.min(+scrub.max, +scrub.value + perTick);
    show(+scrub.value);
    if (+scrub.value >= +scrub.max) stop();
  }, 1000 / 30);
};
scrub.oninput = () => show(+scrub.value);
// Hover shows the moment under the pointer; a click jumps the time-lapse there.
function hover(canvas, indexAt) {
  const tip = canvas.nextElementSibling;
  const pick = (e) => { const box = canvas.getBoundingClientRect(); return { x: e.clientX - box.left, i: indexAt(e.clientX - box.left, box.width) }; };
  canvas.addEventListener('pointermove', (e) => {
    const { x, i } = pick(e);
    if (i < 0) { tip.style.opacity = 0; return; }
    const kind = KINDS.find((k) => k.kind === kinds[i]);
    let p = null;
    for (let j = i; j >= 0 && pIndex >= 0; j--) if (rows[j][pIndex] != null) { p = rows[j][pIndex]; break; }
    tip.textContent = clock(tAt(i)) + ' · ' + (kind ? kind.name.toLowerCase() : 'not following') + (p == null ? '' : ' · pitch ' + Math.round(p) + '°');
    tip.style.left = x + 'px';
    tip.style.opacity = 1;
  });
  canvas.addEventListener('pointerleave', () => { tip.style.opacity = 0; });
  canvas.addEventListener('click', (e) => { const { i } = pick(e); if (i >= 0) { stop(); scrub.value = i; show(i); } });
}
const nearest = (t) => { let lo = 0, hi = rows.length - 1; while (lo < hi) { const mid = (lo + hi) >> 1; if (tAt(mid) < t) lo = mid + 1; else hi = mid; } return lo; };
hover(strip, (x, w) => rows.length ? Math.min(rows.length - 1, Math.max(0, Math.floor((x / w) * rows.length))) : -1);
hover(pitch, (x, w) => {
  if (!rows.length || x < 34 || x > w - 8) return -1;
  return nearest(((x - 34) / (w - 42)) * tAt(rows.length - 1));
});
new ResizeObserver(() => show(at)).observe(pitch.parentElement);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { readColours(); show(at); });
show(+scrub.value);
// Figures count up once on load; the gauge fills to the share of samples with the hand tracked.
requestAnimationFrame(() => { document.getElementById('gauge').style.strokeDasharray = ${s.trackedPercent.toFixed(1)} + ' 100'; });
if (!reduced) {
  for (const el of document.querySelectorAll('[data-to]')) {
    const to = +el.dataset.to, dp = +el.dataset.dp, suffix = el.dataset.suffix, start = performance.now();
    const tick = (now) => {
      const f = Math.min(1, (now - start) / 800), e = 1 - Math.pow(1 - f, 3);
      el.textContent = (to * e).toFixed(dp) + suffix;
      if (f < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
  setTimeout(() => { counted = true; }, 850); // a timer, not the last frame: frames pause in a background tab
}
const box = document.getElementById('arm3d');
if (box) {
  try {
    const watson = await import('watson');
    modelPose = watson.modelPose;
    view = await watson.createWatson(box);
    box.querySelector('p').remove();
    show(at);
  } catch {
    box.querySelector('p').textContent = 'The 3D arm could not be built in this browser.';
  }
}
</script>
</body></html>`
  return html
}

export async function downloadPdf(session: SessionData) {
  (await buildPdf(session)).save(`session-${session.id}.pdf`)
}

/** The PDF report: one A4 page of figures and charts (no 3D arm), the author and LinkedIn address on every page. */
export async function buildPdf(session: SessionData) {
  const { jsPDF } = await import('jspdf') // loaded only when a PDF is asked for: it is most of the site's size
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  // The site's font, Outfit, embedded (static TTFs: jsPDF cannot use the site's variable woff2). SemiBold serves as bold.
  const base64 = async (url: string) => {
    const bytes = new Uint8Array(await (await fetch(url)).arrayBuffer())
    let text = ''
    for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
    return btoa(text)
  }
  const [regular, semibold] = await Promise.all([base64(OUTFIT_REGULAR), base64(OUTFIT_SEMIBOLD)])
  doc.addFileToVFS('Outfit-Regular.ttf', regular)
  doc.addFont('Outfit-Regular.ttf', 'Outfit', 'normal')
  doc.addFileToVFS('Outfit-SemiBold.ttf', semibold)
  doc.addFont('Outfit-SemiBold.ttf', 'Outfit', 'bold')
  await document.fonts.load('400 12px Outfit') // the charts drawn on canvas label in Outfit too
  const W = 210, H = 297, M = 14, CW = W - 2 * M
  const s = summarize(session)
  const kinds = session.rows.map((r) => statusKind(r[session.columns.indexOf('status')]))
  const loops = s.loops
  const all = loops.sent + loops.wait + loops.stuck + loops.lost
  const COLOURS: Record<string, string> = { sent: '#0252B4', wait: '#6FA8F5', stuck: '#B26A00', lost: '#B8B8B8', fg: '#0C0306', muted: '#5C5A5B', line: '#E3E6EA' }
  const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number]
  const fill = (hex: string) => doc.setFillColor(...rgb(hex))
  const ink = (hex: string) => doc.setTextColor(...rgb(hex))
  const font = (size: number, style: 'normal' | 'bold' = 'normal') => { doc.setFont('Outfit', style); doc.setFontSize(size) }
  // A canvas drawing placed as an image, at 12 pixels per mm; scale turns the drawing's CSS pixels into canvas pixels.
  const PX = 12
  const picture = (wMm: number, hMm: number, draw: (canvas: HTMLCanvasElement, scale: number) => void, type: 'PNG' | 'JPEG' = 'PNG') => {
    const canvas = Object.assign(document.createElement('canvas'), { width: Math.round(wMm * PX), height: Math.round(hMm * PX) })
    draw(canvas, (PX * 25.4) / 96)
    return canvas.toDataURL(type === 'PNG' ? 'image/png' : 'image/jpeg', 0.9)
  }
  const pill = (text: string, x: number, y: number, bg: string, fg: string) => {
    font(8, 'bold')
    const w = doc.getTextWidth(text) + 6
    fill(bg)
    doc.roundedRect(x, y, w, 6, 3, 3, 'F')
    ink(fg)
    doc.text(text, x + 3, y + 4.1)
    return x + w + 2
  }

  // Header band: the brand blues, with scattered dots like the site's landing art (a fixed seed, so every PDF matches).
  doc.addImage(picture(W, 52, (c) => {
    const ctx = c.getContext('2d')!
    const g = ctx.createLinearGradient(0, 0, c.width, c.height)
    g.addColorStop(0, '#0252B4')
    g.addColorStop(1, '#2F7AD8')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, c.width, c.height)
    let seed = 7
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
    const dots = ['#4D8FE6', '#8CC0FF', '#C9E0FF', '#F8AD2B']
    for (let i = 0; i < 260; i++) {
      const x = c.width * (0.45 + 0.55 * Math.sqrt(random())), y = c.height * random()
      ctx.globalAlpha = 0.15 + 0.45 * random()
      ctx.fillStyle = dots[random() < 0.06 ? 3 : Math.floor(random() * 3)]
      ctx.beginPath(); ctx.arc(x, y, PX * (0.3 + 1.1 * random()), 0, Math.PI * 2); ctx.fill()
    }
  }, 'JPEG'), 'JPEG', 0, 0, W, 52)
  font(8, 'bold')
  ink('#C9E0FF')
  doc.text('WATSON  ·  SESSION REPORT', M, 12, { charSpace: 0.5 })
  font(22, 'bold')
  ink('#FFFFFF')
  doc.text(`Session ${session.id}`, M, 23)
  font(9.5)
  ink('#E4EEFB')
  doc.text(`${when(session.started)}  ·  ${camerasText(session)}  ·  ${clock(s.durationS)} active`, M, 30)
  let px = pill(methodOf(session), M, 34, '#FFFFFF', '#0252B4')
  const outcome = session.labels && session.labels.outcome !== 'unlabelled' ? session.labels.outcome : null
  if (outcome) px = pill(`Outcome: ${outcome}`, px, 34, '#C9E0FF', '#0252B4')
  const task = session.labels?.task ?? ''
  // The task pill takes the rest of the band's width; a longer task is cut here and given in full in the Session card.
  font(8, 'bold')
  let shown = task, pillCut = false
  while (shown && doc.getTextWidth(shown + (pillCut ? '…' : '')) + 6 > W - M - px) { shown = shown.slice(0, -1); pillCut = true }
  if (task) pill(shown.trimEnd() + (pillCut ? '…' : ''), px, 34, '#C9E0FF', '#0252B4')

  // Figures: four tiles across, overlapping the band.
  const tileW = (CW - 3 * 4) / 4, tileY = 45, tileH = 30
  const tiles: [string, string, string, 'plain' | 'warn' | 'gauge'][] = [
    ['Hand tracked', `${s.trackedPercent.toFixed(0)} %`, `of ${s.samples} samples`, 'gauge'],
    ['Arm stuck at a limit', `${s.stuckPercent.toFixed(1)} %`, 'of loops with the hand seen', loops.stuck ? 'warn' : 'plain'],
    ['Commands sent', String(s.commandsSent), `${(s.durationS > 0 ? s.commandsSent / s.durationS : 0).toFixed(1)} a second on average`, 'plain'],
    ['Hand travelled', `${(s.travelledMm / 1000).toFixed(2)} m`, session.cameraMode === 'single' ? 'approximate, one camera' : 'measured in 3D', 'plain'],
  ]
  tiles.forEach(([label, value, note, style], i) => {
    const x = M + i * (tileW + 4)
    fill(style === 'warn' ? '#F8AD2B' : '#FFFFFF')
    doc.setDrawColor(...rgb(style === 'warn' ? '#F8AD2B' : '#E0E3E8'))
    doc.setLineWidth(0.3)
    doc.roundedRect(x, tileY, tileW, tileH, 4, 4, 'FD')
    font(8)
    ink(style === 'warn' ? '#4A3A1A' : COLOURS.muted)
    doc.text(label, x + 4, tileY + 7)
    font(19, 'bold')
    ink(style === 'gauge' ? '#0252B4' : COLOURS.fg)
    doc.text(value, x + 4, tileY + 18.5)
    font(7)
    ink(style === 'warn' ? '#4A3A1A' : COLOURS.muted)
    doc.text(note, x + 4, tileY + 25.5)
    if (style === 'gauge') {
      doc.addImage(picture(14, 8, (c) => {
        const ctx = c.getContext('2d')!
        const r = c.width / 2 - PX, cy = c.height - PX * 0.6
        ctx.lineWidth = PX * 1.6
        ctx.lineCap = 'round'
        ctx.strokeStyle = '#DCE8F8'
        ctx.beginPath(); ctx.arc(c.width / 2, cy, r, Math.PI, 2 * Math.PI); ctx.stroke()
        ctx.strokeStyle = '#0252B4'
        ctx.beginPath(); ctx.arc(c.width / 2, cy, r, Math.PI, Math.PI * (1 + s.trackedPercent / 100)); ctx.stroke()
      }), 'PNG', x + tileW - 17, tileY + 11, 14, 8)
    }
  })

  // Where every loop went: one bar split by kind, a legend with shares and counts, and the strip over time.
  const panel = (x: number, y: number, w: number, h: number, title: string, sub?: string) => {
    fill('#F3F5F8')
    doc.roundedRect(x, y, w, h, 4, 4, 'F')
    font(11, 'bold')
    ink(COLOURS.fg)
    doc.text(title, x + 5, y + 8)
    if (sub) {
      font(7.5)
      ink(COLOURS.muted)
      doc.text(sub, x + 5, y + 13)
    }
  }
  let y = 82
  panel(M, y, CW, 46, 'Where every loop went',
    'Each loop is one look at the hand. Stuck (held at a joint limit or out of reach) is what the comparison of methods A, B and C counts.')
  const barX = M + 5, barW = CW - 10, gap = 0.8
  const present = KINDS.filter(({ kind }) => loops[kind] > 0)
  let bx = barX
  const usable = barW - gap * Math.max(0, present.length - 1)
  for (const { kind } of present) {
    const w = (usable * loops[kind]) / Math.max(1, all)
    fill(COLOURS[kind])
    doc.roundedRect(bx, y + 17, Math.max(w, 1.2), 7, 1.4, 1.4, 'F')
    bx += w + gap
  }
  KINDS.forEach(({ kind, name }, i) => {
    const lx = barX + (i * barW) / 4
    fill(COLOURS[kind])
    doc.roundedRect(lx, y + 28.2, 3, 3, 0.8, 0.8, 'F')
    font(8)
    ink(COLOURS.fg)
    doc.text(name, lx + 4.5, y + 30.6)
    font(10, 'bold')
    doc.text(`${all ? Math.round((100 * loops[kind]) / all) : 0} %`, lx + 4.5, y + 35.6)
    font(7.5)
    ink(COLOURS.muted)
    doc.text(`${loops[kind]} loops`, lx + 17, y + 35.6)
  })
  doc.addImage(picture(barW, 3, (c) => drawTimeline(c, kinds, kinds.length, COLOURS)), 'PNG', barX, y + 38.5, barW, 3)
  font(6.5)
  ink(COLOURS.muted)
  doc.text('0:00', barX, y + 44.3)
  doc.text(clock(s.durationS), barX + barW, y + 44.3, { align: 'right' })

  // Pitch chart beside the session card.
  y = 133
  const chartW = 108, cardX = M + chartW + 4, cardW = CW - chartW - 4
  panel(M, y, chartW, 62, 'Tool pitch sent to the arm',
    methodOf(session).startsWith('Method A') ? 'Method A changes it only when the hand tilts. Amber: stuck.' : 'B and C also change it to reach targets A would hold at. Amber: stuck.')
  doc.addImage(picture(chartW - 6, 44, (c, scale) => drawPitch(c, session, session.rows.length, COLOURS, scale)), 'PNG', M + 3, y + 16, chartW - 6, 44)
  panel(cardX, y, cardW, 62, 'Session')
  // Short facts two to a line; then the task (only if the header pill cut it), the problems as chips, the notes.
  const facts = new Map(detailRows(session))
  const innerW = cardW - 10, bottom = y + 59
  let ry = y + 14
  const key = (text: string, x: number, at: number) => { font(7); ink(COLOURS.muted); doc.text(text, x, at) }
  ;['Outcome', 'Samples', 'Hand openness', 'Hand bend'].forEach((name, i) => {
    const x = cardX + 5 + (i % 2) * (innerW / 2), at = ry + Math.floor(i / 2) * 8.6
    key(name, x, at)
    font(8.5)
    ink(COLOURS.fg)
    doc.text(facts.get(name) ?? '', x, at + 3.9)
  })
  ry += 18.4
  const paragraph = (name: string, text: string, maxLines: number) => {
    if (ry + 7 > bottom) return
    key(name, cardX + 5, ry)
    font(8)
    ink(COLOURS.fg)
    let lines = doc.splitTextToSize(text, innerW) as string[]
    const fit = Math.max(1, Math.min(maxLines, Math.floor((bottom - ry - 3.6) / 3.5) + 1))
    if (lines.length > fit) lines = [...lines.slice(0, fit - 1), lines[fit - 1].replace(/\s*\S*$/, '') + '…'] // the page is fixed: cut, and say so
    doc.text(lines, cardX + 5, ry + 3.8, { lineHeightFactor: 1.2 })
    ry += 3.8 + 3.5 * lines.length + 1.6
  }
  if (task && pillCut) paragraph('Task', task, 2)
  const tags = session.labels?.tags ?? []
  if (tags.length) {
    key('Problems', cardX + 5, ry)
    let cx = cardX + 5, cy = ry + 1.4
    font(7, 'bold')
    for (const tag of tags) {
      const text = TAG_NAMES[tag], w = doc.getTextWidth(text) + 4
      if (cx + w > cardX + 5 + innerW) { cx = cardX + 5; cy += 5 }
      fill('#F5E7CF')
      doc.roundedRect(cx, cy, w, 4.2, 2.1, 2.1, 'F')
      ink('#4A3A1A')
      doc.text(text, cx + 2, cy + 2.95)
      cx += w + 1.3
    }
    ry = cy + 4.2 + 3.8
  }
  if (session.labels?.notes) paragraph('Notes', session.labels.notes, 6)

  // The hand's whole trail in each camera.
  y = 201
  const cams = camerasIn(session)
  font(11, 'bold')
  ink(COLOURS.fg)
  doc.text('Hand trail over the whole session', M, y + 4)
  font(7.5)
  ink(COLOURS.muted)
  doc.text(cams.length ? "Blue: the hand's path, brighter is later. Amber: where the arm was stuck. The front view is mirrored, as seen live."
    : 'No hand positions were recorded.', M, y + 9)
  const imageW = (CW - 6) / 2
  cams.forEach((name, i) => {
    const [fw, fh] = session.frameSize[name]
    const ih = Math.min(60, (imageW * fh) / fw), iw = (ih * fw) / fh // ends above the footer line
    const x = M + i * (imageW + 6)
    font(8, 'bold')
    ink(COLOURS.fg)
    doc.text(name === 'front' ? 'Front camera' : 'Overhead camera', x, y + 15)
    const canvas = Object.assign(document.createElement('canvas'), { width: 1280, height: Math.round((1280 * fh) / fw) })
    drawTrail(canvas, session, name, session.rows.length - 1)
    doc.addImage(canvas.toDataURL('image/jpeg', 0.88), 'JPEG', x, y + 17, iw, ih)
  })

  // Footer on every page: the author, and the LinkedIn address typed out (also a link).
  for (let page = 1; page <= doc.getNumberOfPages(); page++) {
    doc.setPage(page)
    doc.setDrawColor(...rgb('#E0E3E8'))
    doc.setLineWidth(0.3)
    doc.line(M, H - 13, W - M, H - 13)
    font(8, 'bold')
    ink(COLOURS.fg)
    doc.text(AUTHOR, M, H - 8)
    const after = M + doc.getTextWidth(AUTHOR) + 2
    font(8)
    ink('#0252B4')
    doc.textWithLink('linkedin.com/in/alaaalsabei', after, H - 8, { url: LINKEDIN })
    ink(COLOURS.muted)
    doc.text('Watson · Lab-Volt 5250 gesture arm · University of Tripoli', W - M, H - 8, { align: 'right' })
  }
  return doc
}
