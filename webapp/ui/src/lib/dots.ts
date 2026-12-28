// The pointer as a dot with a trail of dots that spill from it and fade: the brand's dot field, as in the
// classic page (webapp/js/dots.js). One fixed canvas over the page; clicks pass through.
export const DOT_COLOURS = ['#0252B4', '#2F7AD8', '#4D8FE6', '#8CC0FF', '#C9E0FF', '#F8AD2B', '#FFD27A', '#F8F8F8']
const WEIGHTS = [3, 4, 4, 3, 1, 1.2, 0.8, 0.6] // mostly blues; amber and white are sparks
const TOTAL = WEIGHTS.reduce((a, b) => a + b)

export function dotColour() {
  let x = Math.random() * TOTAL
  for (let i = 0; i < WEIGHTS.length; i++) if ((x -= WEIGHTS[i]) < 0) return DOT_COLOURS[i]
  return DOT_COLOURS[0]
}

type Dot = { x: number; y: number; vx: number; vy: number; r: number; life: number; max: number; colour: string }

/** Starts the dot pointer; returns a function that removes it. Off for touch screens and reduced motion. */
export function dotCursor(): () => void {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || !matchMedia('(pointer: fine)').matches) return () => {}
  const c = document.createElement('canvas')
  c.setAttribute('aria-hidden', 'true')
  c.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:60'
  document.body.append(c)
  document.documentElement.classList.add('dot-cursor') // hides the system pointer (index.css)
  const g = c.getContext('2d')!
  const dots: Dot[] = []
  let last: { x: number; y: number } | null = null
  let head: { x: number; y: number } | null = null
  let prev = performance.now()
  let running = false // the loop sleeps when nothing moves and wakes on the next pointer move

  const wake = () => { if (!running) { running = true; prev = performance.now(); requestAnimationFrame(frame) } }
  const fit = () => { c.width = innerWidth * devicePixelRatio; c.height = innerHeight * devicePixelRatio; wake() }
  const move = (e: PointerEvent) => {
    const p = { x: e.clientX, y: e.clientY }
    const steps = last ? Math.min(6, Math.ceil(Math.hypot(p.x - last.x, p.y - last.y) / 6)) : 1
    for (let i = 0; i < steps; i++) {
      const t = (i + 1) / steps
      const x = last ? last.x + (p.x - last.x) * t : p.x
      const y = last ? last.y + (p.y - last.y) * t : p.y
      for (let k = 0; k < 2; k++) {
        dots.push({ x: x + (Math.random() - 0.5) * 8, y: y + (Math.random() - 0.5) * 8,
          vx: (Math.random() - 0.5) * 0.5, vy: (Math.random() - 0.5) * 0.5 + 0.15,
          r: 0.8 + Math.random() * 1.7, life: 0, max: 420 + Math.random() * 500, colour: dotColour() })
      }
    }
    last = head = p
    if (dots.length > 600) dots.splice(0, dots.length - 600)
    wake()
  }
  const leave = () => { head = last = null; wake() }

  function frame(now: number) {
    const dt = Math.min(50, now - prev)
    prev = now
    g.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0)
    g.clearRect(0, 0, innerWidth, innerHeight)
    for (let i = dots.length - 1; i >= 0; i--) {
      const d = dots[i]
      d.life += dt
      if (d.life > d.max) { dots.splice(i, 1); continue }
      d.x += d.vx * dt * 0.06
      d.y += d.vy * dt * 0.06
      const fade = 1 - d.life / d.max
      g.globalAlpha = fade * 0.9
      g.fillStyle = d.colour
      g.beginPath(); g.arc(d.x, d.y, d.r * (0.4 + 0.6 * fade), 0, 2 * Math.PI); g.fill()
    }
    g.globalAlpha = 1
    if (head) { // the pointer itself: a blue dot with a light ring, so it reads on dark and light pages
      g.fillStyle = '#4D8FE6'; g.strokeStyle = 'rgba(248,248,248,.9)'; g.lineWidth = 1.5
      g.beginPath(); g.arc(head.x, head.y, 5, 0, 2 * Math.PI); g.fill(); g.stroke()
    }
    if (dots.length) requestAnimationFrame(frame)
    else running = false // the head stays drawn until the pointer moves again
  }

  fit()
  addEventListener('resize', fit)
  addEventListener('pointermove', move, { passive: true })
  document.documentElement.addEventListener('pointerleave', leave)
  return () => {
    removeEventListener('resize', fit)
    removeEventListener('pointermove', move)
    document.documentElement.removeEventListener('pointerleave', leave)
    document.documentElement.classList.remove('dot-cursor')
    c.remove()
  }
}
