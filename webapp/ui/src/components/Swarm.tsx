// The camera loading swarm (docs/brand.md): dots riding two travelling waves while a camera turns on, as in the
// classic page (webapp/js/dots.js drawSwarm). Still under reduced motion.
import { useEffect, useRef, type ReactNode } from 'react'
import { dotColour } from '@/lib/dots'

const SWARM = Array.from({ length: 520 }, () => ({
  u: Math.random(), v: (Math.random() - 0.5) * 2, phase: Math.random() * Math.PI * 2,
  speed: 0.6 + Math.random() * 0.8, r: 0.6 + Math.random() * 1.6, colour: dotColour(),
}))

export default function Swarm({ children }: { children?: ReactNode }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current!
    const g = canvas.getContext('2d')!
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
    const start = performance.now()
    let frame = 0
    const draw = () => {
      const W = (canvas.width = canvas.clientWidth * devicePixelRatio)
      const H = (canvas.height = canvas.clientHeight * devicePixelRatio)
      const time = calm ? 0 : (performance.now() - start) / 1000
      for (const d of SWARM) {
        const u = (d.u + time * 0.045 * d.speed) % 1
        const wave = Math.sin(u * 6.5 + time * 1.6 + d.phase * 0.15) * 0.22 + Math.sin(u * 2.2 - time * 0.9) * 0.12
        const spread = 0.1 + 0.08 * Math.sin(time * 0.8 + u * 4)
        g.globalAlpha = 0.35 + 0.65 * Math.abs(Math.sin(d.phase + time * 2 * d.speed))
        g.fillStyle = d.colour
        g.beginPath()
        g.arc(u * W * 1.1 - W * 0.05, H * (0.5 + wave + d.v * spread + 0.015 * Math.sin(time * 3 + d.phase)), d.r * (W / 640) * 1.6, 0, 2 * Math.PI)
        g.fill()
      }
      if (!calm) frame = requestAnimationFrame(draw)
    }
    draw()
    return () => cancelAnimationFrame(frame)
  }, [])
  return (
    <div className="relative flex size-full items-center justify-center bg-[#0c0306]">
      <canvas ref={ref} aria-hidden className="absolute inset-0 size-full" />
      {children && <span className="relative rounded-full bg-black/50 px-3 py-1 text-sm text-white">{children}</span>}
    </div>
  )
}
