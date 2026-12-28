// The landing page's hover art as a cloud of moving dots, in the brand's dot colours. Each card's outline drawing
// (the hidden OutlineArt svgs in the same stage, found by data-art) is sampled into the same number of dots, so
// pointing at another card sends every dot to its place in the next drawing: one drawing morphs into the other.
// About half the dots sit on the drawing's lines; the rest fill its body like an X-ray, bright at the rim and
// fading towards the core. Dot sizes vary, and the bigger dots carry a soft glow. A few loose dots drift around
// whichever drawing is showing without ever joining it. The first drawing does not gather out of thin air: the moving
// arm (App's inline svg) is frozen where it is, and every dot starts on a pixel of that frozen frame.
import { useEffect, useRef } from 'react'
import { DOT_COLOURS } from '@/lib/dots'

export type DotKey = 'setup' | 'session' | 'history'
const KEYS: DotKey[] = ['setup', 'session', 'history']
const N = 6500
const FLOAT = 260 // loose dots drifting around the drawing
const EDGE_SHARE = 0.45
const MORPH_MS = 1100
const WEIGHT: Record<string, number> = { '2': 1, '1.2': 0.55, '1': 0.8 } // outline, faces, marks (by OutlineArt's line widths)
// a point and radius in each drawing (its own units) that its motion turns about: the iris, the lens
const FOCUS: Record<DotKey, [number, number, number] | null> = { setup: null, session: [500, 500, 230], history: [420, 400, 265] }
const BRIGHT = ['#F8F8F8', '#C9E0FF', '#8CC0FF', '#4D8FE6', '#FFD27A'] // dark page: glowing
const DEEP = ['#012E66', '#0252B4', '#1A4F96', '#2F6CC0', '#0B3D80', '#B5730C'] // light page: the pale blues and white vanished into it

type Cloud = { x: Float32Array; y: Float32Array; edge: Uint8Array; depth: Float32Array; cx: number; cy: number; r: number; left: number; width: number; mx: number; my: number }

const pick = (w: number[], total: number) => {
  let r = Math.random() * total
  for (let i = 0; i < w.length; i++) if ((r -= w[i]) < 0) return i
  return w.length - 1
}

/** The drawing's dots, in px from the stage's top-left corner, in shuffled order. */
function sample(svg: SVGSVGElement, key: DotKey, ox: number, oy: number): Cloud | null {
  const root = svg.getScreenCTM()
  if (!root || !svg.getBoundingClientRect().width) return null // not laid out (e.g. hidden)
  const at = (m: DOMMatrix, x: number, y: number) => [m.a * x + m.c * y + m.e - ox, m.b * x + m.d * y + m.f - oy]
  const lines = [...svg.querySelectorAll<SVGPathElement>('g[filter] path')]
  const ctm = lines.map((p) => p.getScreenCTM()!)
  const raw = lines.map((p) => p.getTotalLength())
  const len = raw.map((l, i) => l * (WEIGHT[lines[i].getAttribute('stroke-width') ?? ''] ?? 1))
  const lenTotal = len.reduce((a, b) => a + b, 0)
  const fills = lines.flatMap((p, i) => (p.getAttribute('stroke-width') === '2' ? [{ p, m: ctm[i], b: p.getBBox() }] : []))
  const area = fills.map(({ b }) => b.width * b.height)
  const areaTotal = area.reduce((a, b) => a + b, 0)
  const c: Cloud = { x: new Float32Array(N), y: new Float32Array(N), edge: new Uint8Array(N), depth: new Float32Array(N), cx: 0, cy: 0, r: 0, left: 0, width: 0, mx: 0, my: 0 }
  const order = Array.from({ length: N }, (_, i) => i).sort(() => Math.random() - 0.5)
  const edgePoint = () => {
    const j = pick(len, lenTotal)
    const q = lines[j].getPointAtLength(Math.random() * raw[j])
    return at(ctm[j], q.x, q.y)
  }
  for (let k = 0; k < N; k++) {
    const i = order[k]
    let pt: number[] | null = null
    if (k >= N * EDGE_SHARE && fills.length) {
      for (let tries = 0; tries < 30 && !pt; tries++) {
        const f = fills[pick(area, areaTotal)]
        const x = f.b.x + Math.random() * f.b.width, y = f.b.y + Math.random() * f.b.height
        if (f.p.isPointInFill(new DOMPoint(x, y))) pt = at(f.m, x, y)
      }
    }
    c.edge[i] = pt ? 0 : 1
    ;[c.x[i], c.y[i]] = pt ?? edgePoint()
  }
  // how deep each body dot sits: 0 next to a line, 1 well inside (nearest line dot, found through a coarse grid)
  const cell = 6, reach = Math.max(8, Math.min(40, c.width * 0.06)), n = Math.ceil(reach / cell)
  const cellOf = (x: number, y: number) => (Math.floor(x / cell) + 2000) * 8000 + Math.floor(y / cell) + 2000
  const grid = new Map<number, number[]>()
  for (let i = 0; i < N; i++) if (c.edge[i]) { const k = cellOf(c.x[i], c.y[i]); grid.get(k)?.push(i) ?? grid.set(k, [i]) }
  for (let i = 0; i < N; i++) {
    if (c.edge[i]) continue
    let best = reach
    const k0 = cellOf(c.x[i], c.y[i])
    for (let gx = -n; gx <= n; gx++) for (let gy = -n; gy <= n; gy++)
      for (const j of grid.get(k0 + gx * 8000 + gy) ?? []) best = Math.min(best, Math.hypot(c.x[j] - c.x[i], c.y[j] - c.y[i]))
    c.depth[i] = best / reach
  }
  let x0 = Infinity, x1 = -Infinity, sx = 0, sy = 0
  for (let i = 0; i < N; i++) { x0 = Math.min(x0, c.x[i]); x1 = Math.max(x1, c.x[i]); sx += c.x[i]; sy += c.y[i] }
  c.left = x0; c.width = x1 - x0; c.mx = sx / N; c.my = sy / N
  const f = FOCUS[key]
  if (f) { [c.cx, c.cy] = at(root, f[0], f[1]); c.r = f[2] * Math.hypot(root.a, root.b) }
  else { c.cx = sx / N; c.cy = sy / N; c.r = c.width / 2 }
  return c
}

/** The arm picture's current frame as pixel positions (px from the stage's corner), or null. A serialised svg keeps
 * only the base values of its animations, so the copy gets each animated value as it is right now. */
async function frozenFrame(svg: SVGSVGElement, ox: number, oy: number) {
  const box = svg.getBoundingClientRect()
  if (!box.width) return null
  const copy = svg.cloneNode(true) as SVGSVGElement
  const live = svg.querySelectorAll('animate'), dead = copy.querySelectorAll('animate')
  live.forEach((a, i) => {
    const el = a.parentElement as unknown as Record<string, { animVal: { value: number } }> & { animatedPoints?: ArrayLike<DOMPoint> }
    const name = a.getAttribute('attributeName') ?? '', target = dead[i].parentElement!
    if (name === 'points' && el.animatedPoints) target.setAttribute('points', Array.from(el.animatedPoints, (q: DOMPoint) => `${q.x} ${q.y}`).join(' '))
    else if (el[name]?.animVal) target.setAttribute(name, String(el[name].animVal.value))
    dead[i].remove()
  })
  const style = copy.querySelector('style')
  if (style) style.textContent = (style.textContent ?? '').replaceAll('.arm-art .cls-', '.cls-') // App scoped them to the page
  const w = Math.round(box.width), h = Math.round(box.height)
  copy.setAttribute('width', String(w)); copy.setAttribute('height', String(h))
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(copy)], { type: 'image/svg+xml' }))
  try {
    const img = new Image()
    img.src = url
    await img.decode()
    const canvas = document.createElement('canvas'); canvas.width = w; canvas.height = h
    const g = canvas.getContext('2d', { willReadFrequently: true })!
    g.drawImage(img, 0, 0, w, h)
    const px = g.getImageData(0, 0, w, h).data, xs: number[] = [], ys: number[] = []
    for (let y = 0; y < h; y += 2) for (let x = 0; x < w; x += 2) if (px[(y * w + x) * 4 + 3] > 160) { xs.push(x + box.left - ox); ys.push(y + box.top - oy) }
    return xs.length ? { xs, ys } : null
  } catch {
    return null // the dots gather from around the drawing instead
  } finally {
    URL.revokeObjectURL(url)
  }
}

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)

export default function DotArt({ shown }: { shown: DotKey | null }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const api = useRef<((key: DotKey | null) => void) | null>(null)

  useEffect(() => {
    const canvas = ref.current!
    const stage = canvas.parentElement!
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return // the outline drawings show instead (App)
    const g = canvas.getContext('2d')!
    const dark = matchMedia('(prefers-color-scheme: dark)')
    const fx = new Float32Array(N), fy = new Float32Array(N), tx = new Float32Array(N), ty = new Float32Array(N)
    const start = new Float32Array(N)
    const seed = Float32Array.from({ length: N }, Math.random)
    const curl = Float32Array.from({ length: N }, () => (Math.random() - 0.5) * 0.5)
    const hue = Uint8Array.from({ length: N }, () => Math.floor(Math.random() * 40))
    const size = Float32Array.from({ length: N }, () => 1.3 + 3.2 * Math.random() ** 4) // mostly small dots, some medium, a few big
    const halo = new Map<string, HTMLCanvasElement>() // one soft glow per colour, stamped under the big dots
    const glowOf = (colour: string) => {
      let h = halo.get(colour)
      if (!h) {
        h = document.createElement('canvas'); h.width = h.height = 32
        const hg = h.getContext('2d')!, grad = hg.createRadialGradient(16, 16, 0, 16, 16, 16)
        grad.addColorStop(0, colour); grad.addColorStop(0.25, colour + '66'); grad.addColorStop(1, colour + '00')
        hg.fillStyle = grad; hg.fillRect(0, 0, 32, 32)
        halo.set(colour, h)
      }
      return h
    }
    const disc = new Map<string, HTMLCanvasElement>() // one round dot per colour, drawn once and stamped: 6500 arcs a frame would be slow
    const dotOf = (colour: string) => {
      let d = disc.get(colour)
      if (!d) {
        d = document.createElement('canvas'); d.width = d.height = 32
        const dg = d.getContext('2d')!
        dg.fillStyle = colour; dg.beginPath(); dg.arc(16, 16, 15, 0, 2 * Math.PI); dg.fill()
        disc.set(colour, d)
      }
      return d
    }
    // the loose dots: each circles the drawing's middle at its own distance, speed and wobble
    const fa = Float32Array.from({ length: FLOAT }, () => Math.random() * 2 * Math.PI)
    const fr = Float32Array.from({ length: FLOAT }, () => 0.45 + 0.5 * Math.sqrt(Math.random()))
    const fw = Float32Array.from({ length: FLOAT }, () => (Math.random() < 0.5 ? -1 : 1) * (0.04 + 0.1 * Math.random()))
    const fs = Float32Array.from({ length: FLOAT }, () => 1.2 + 2.6 * Math.random() ** 2)
    let mx = 0, my = 0, spread = 0 // where the loose dots gather, eased towards the current drawing
    let clouds: Partial<Record<DotKey, Cloud>> | null = null
    let current: DotKey | null = null
    let on = false, vis = 0, prev = 0, running = false

    const resample = () => {
      const o = stage.getBoundingClientRect()
      clouds = {}
      for (const k of KEYS) {
        const svg = stage.querySelector<SVGSVGElement>(`svg[data-art="${k}"]`)
        const c = svg && sample(svg, k, o.left, o.top)
        if (c) clouds[k] = c
      }
    }
    const placed = (i: number, now: number) => { // where dot i is on its way, before the drawing's own motion
      const e = ease(Math.min(1, Math.max(0, (now - start[i]) / MORPH_MS)))
      const dx = tx[i] - fx[i], dy = ty[i] - fy[i], s = Math.sin(Math.PI * e) * curl[i]
      return [fx[i] + dx * e - dy * s, fy[i] + dy * e + dx * s, e]
    }

    function frame(now: number) {
      const dt = Math.min(50, now - prev)
      prev = now
      vis = Math.max(0, Math.min(1, vis + ((on ? 1 : -1) * dt) / (on ? 450 : 350)))
      const o = stage.getBoundingClientRect()
      g.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0)
      g.clearRect(0, 0, innerWidth, innerHeight)
      const c = current && clouds?.[current]
      if (c && vis > 0) {
        const T = now / 1000, night = dark.matches
        g.globalCompositeOperation = night ? 'lighter' : 'source-over' // glowing dots on the dark page
        const band = c.left + c.width * (0.5 + 0.5 * Math.sin(T * 0.7)) // the arm's scan line
        const breathe = 0.03 * Math.sin(T * 1.4)
        for (let i = 0; i < N; i++) {
          const [px, py, e] = placed(i, now)
          let x = px, y = py
          const s = seed[i], edge = c.edge[i]
          x += Math.sin(T * 1.1 + s * 6.28) * 1.1
          y += Math.cos(T * 0.9 + s * 9.1) * 1.1
          let glow = 0
          const ax = x - c.cx, ay = y - c.cy, d = Math.hypot(ax, ay)
          if (current === 'setup') { // a scan line sweeps across the arm, lifting the dots it passes
            glow = Math.exp(-(((x - band) / (c.width * 0.06)) ** 2))
            y -= glow * 2.5 * e
          } else if (current === 'session') { // the eye breathes; the iris turns back and forth
            x += ax * breathe * e; y += ay * breathe * e
            const iris = c.r * 0.85
            if (d < iris) {
              const a = 0.4 * Math.sin(T * 0.6) * (1 - d / iris) * e
              x = c.cx + ax * Math.cos(a) - ay * Math.sin(a); y = c.cy + ax * Math.sin(a) + ay * Math.cos(a)
            }
            glow = Math.max(0, 1 - Math.abs(d - c.r * 0.35) / (c.r * 0.12)) * (0.5 + 0.5 * Math.sin(T * 1.4))
          } else if (d < c.r * 1.02) { // the magnifier's lens swirls slowly; a glint runs round its rim
            const a = T * 0.35 * e * (1 - d / (c.r * 1.02)) ** 0.5
            x = c.cx + ax * Math.cos(a) - ay * Math.sin(a); y = c.cy + ax * Math.sin(a) + ay * Math.cos(a)
            glow = d > c.r * 0.8 ? Math.max(0, Math.cos(Math.atan2(ay, ax) - T * 1.2)) ** 8 : 0
          }
          const twinkle = 0.7 + 0.3 * Math.sin(T * 2.3 + s * 50)
          const rim = (1 - c.depth[i]) ** 2 // body dots: bright at the rim, faint in the core
          g.globalAlpha = Math.min(1, vis * ((edge ? 0.8 : 0.12 + 0.6 * rim) * twinkle + glow * 0.5))
          const colour = night ? (edge ? BRIGHT[hue[i] % BRIGHT.length] : DOT_COLOURS[hue[i] % DOT_COLOURS.length])
            : DEEP[hue[i] % (edge ? 4 : DEEP.length)] // lines in the darker blues; the body may carry a deep amber spark
          const r = size[i] * (edge ? 1.1 : 0.9) * (1 + glow * 0.6) * 1.15 // a disc this wide holds about the old square's ink
          x += o.left; y += o.top
          g.drawImage(dotOf(colour), x - r / 2, y - r / 2, r, r)
          if (night && size[i] > 2.6) { // only the biggest few glow, faintly (on the light page a glow is a smudge)
            const R = r * 3
            g.globalAlpha *= 0.3
            g.drawImage(glowOf(colour), x - R, y - R, 2 * R, 2 * R)
          }
        }
        const k = Math.min(1, dt / 400) // the loose dots follow a morph a little behind the drawing
        mx += (c.mx - mx) * k; my += (c.my - my) * k; spread += (c.width * 0.62 - spread) * k
        for (let i = 0; i < FLOAT; i++) {
          const a = fa[i] + T * fw[i], r = spread * (fr[i] + 0.06 * Math.sin(T * 0.5 + i))
          const x = o.left + mx + Math.cos(a) * r + Math.sin(T * 0.3 + i * 1.7) * 8
          const y = o.top + my + Math.sin(a) * r * 1.1 + Math.cos(T * 0.25 + i * 2.3) * 8
          const colour = night ? BRIGHT[i % BRIGHT.length] : DEEP[i % DEEP.length]
          g.globalAlpha = vis * (0.35 + 0.3 * Math.sin(T * 0.8 + i * 3.1))
          const w = fs[i] * 1.15
          g.drawImage(dotOf(colour), x - w / 2, y - w / 2, w, w)
        }
        g.globalAlpha = 1
        g.globalCompositeOperation = 'source-over'
      }
      if (on || vis > 0) requestAnimationFrame(frame)
      else running = false
    }
    const wake = () => { if (!running) { running = true; prev = performance.now(); requestAnimationFrame(frame) } }
    const fit = () => {
      canvas.width = innerWidth * devicePixelRatio
      canvas.height = innerHeight * devicePixelRatio
      if (!clouds) return
      resample()
      const c = current && clouds[current]
      if (c) for (let i = 0; i < N; i++) { fx[i] = tx[i] = c.x[i]; fy[i] = ty[i] = c.y[i]; start[i] = 0 }
      wake()
    }

    const arm = () => stage.querySelector<SVGSVGElement>('.arm-art svg')
    let asked = 0 // the newest hover; an older one still waiting for its frozen frame gives way
    api.current = async (key) => {
      const ask = ++asked
      if (!key) { on = false; arm()?.unpauseAnimations(); wake(); return }
      if (!clouds) resample()
      const c = clouds?.[key]
      if (!c) return
      const appearing = vis < 0.05 || !current
      let from: Awaited<ReturnType<typeof frozenFrame>> = null
      if (appearing) {
        const picture = arm(), o = stage.getBoundingClientRect()
        picture?.pauseAnimations() // the frame freeze: the arm stops where it is and turns into dots
        from = picture && (await frozenFrame(picture, o.left, o.top))
        if (ask !== asked) return
      }
      const now = performance.now()
      for (let i = 0; i < N; i++) {
        if (from) { // appearing: each dot leaves a pixel of the frozen arm
          const j = Math.floor(Math.random() * from.xs.length)
          fx[i] = from.xs[j]; fy[i] = from.ys[j]
        } else if (appearing) { // no picture to start from: the dots gather in from around the drawing
          const a = Math.random() * 2 * Math.PI, r = 40 + Math.random() * 90
          fx[i] = c.x[i] + Math.cos(a) * r; fy[i] = c.y[i] + Math.sin(a) * r
        } else [fx[i], fy[i]] = placed(i, now) // already showing: morph on from wherever each dot is
        tx[i] = c.x[i]; ty[i] = c.y[i]
        start[i] = now + Math.random() * 280
      }
      if (appearing) { mx = c.mx; my = c.my; spread = c.width * 0.62 }
      current = key
      on = true
      wake()
    }

    fit()
    const idle = setTimeout(() => { if (!clouds) resample() }, 400) // sample ahead, so the first hover is instant
    addEventListener('resize', fit)
    return () => { clearTimeout(idle); removeEventListener('resize', fit); api.current = null; on = false }
  }, [])

  useEffect(() => { api.current?.(shown) }, [shown])

  return <canvas ref={ref} aria-hidden className="pointer-events-none fixed inset-0 size-full motion-reduce:hidden" />
}
