// The landing page's language for the other pages: the soft glows the glass blurs, the page title with its card
// number, and a field of dots for a camera picture that is not there (the pointer lights the dots it passes).
import { useRef, type CSSProperties, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

export type Glow = { at: string; colour: string; drift?: number } // drift: seconds per sway; none stays still

export function Backdrop({ glows }: { glows: Glow[] }) {
  return (
    <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden>
      {glows.map((g, i) => (
        <div key={i} style={g.drift ? { animationDuration: `${g.drift}s`, animationDelay: `${-i * 9}s` } : undefined}
          className={cn('absolute rounded-full blur-[120px] transition-colors duration-1000', g.at, g.colour, g.drift && 'motion-safe:animate-drift')} />
      ))}
    </div>
  )
}

export function PageTitle({ n, title, lead, children }: { n: number; title: string; lead?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-6 pt-2">
      <div className="flex max-w-3xl flex-col gap-3">
        <span className="font-mono text-sm text-muted-foreground">0{n}</span>
        <h1 className="text-5xl font-semibold tracking-tight sm:text-6xl">{title}</h1>
        {lead && <p className="text-lg text-muted-foreground">{lead}</p>}
      </div>
      {children}
    </div>
  )
}

/** A grid of faint dots standing in for a camera picture; under the pointer they light up blue. */
export function DotField({ children, className }: { children?: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const follow = (e: React.PointerEvent) => {
    const box = ref.current!.getBoundingClientRect()
    ref.current!.style.setProperty('--x', `${e.clientX - box.left}px`)
    ref.current!.style.setProperty('--y', `${e.clientY - box.top}px`)
  }
  const grid: CSSProperties = { backgroundSize: '14px 14px', backgroundPosition: 'center' }
  return (
    <div ref={ref} onPointerMove={follow} className={cn('group/field relative flex items-center justify-center overflow-hidden', className)}>
      <div aria-hidden style={grid} className="absolute inset-0 bg-[radial-gradient(circle,var(--color-muted-foreground)_1px,transparent_1.6px)] opacity-30" />
      <div aria-hidden style={grid}
        className="absolute inset-0 bg-[radial-gradient(circle,var(--color-primary)_1.8px,transparent_2.4px)] opacity-0 transition-opacity duration-500 [mask-image:radial-gradient(130px_circle_at_var(--x,50%)_var(--y,50%),black,transparent)] group-hover/field:opacity-100 motion-reduce:transition-none" />
      <div className="relative px-6 text-center">{children}</div>
    </div>
  )
}
