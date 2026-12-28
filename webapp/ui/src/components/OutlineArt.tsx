// Draws an Art in the one outline style used on the landing page: glowing lines over a fine mesh.
import { useId } from 'react'
import type { Art } from '@/lib/art'

export default function OutlineArt({ art, className, align = 'xMidYMid', name }: { art: Art; className?: string; align?: string; name?: string }) {
  const id = useId().replace(/:/g, '')
  const width = Number(art.viewBox.split(' ')[2])
  const cell = width / 60 // same mesh density on screen whatever the viewBox
  const line = { vectorEffect: 'non-scaling-stroke' as const }
  const parts = [art, ...(art.parts ?? [])] // each extra part is drawn turned by its transform
  return (
    <svg data-art={name} viewBox={art.viewBox} preserveAspectRatio={`${align} meet`} className={className} fill="none" stroke="currentColor" aria-hidden>
      <defs>
        <pattern id={`${id}-mesh`} width={cell} height={cell} patternUnits="userSpaceOnUse" patternTransform="rotate(-28)">
          <path d={`M${cell} 0H0V${cell}`} strokeWidth={width / 1400} opacity={0.4} />
        </pattern>
        <clipPath id={`${id}-clip`}>
          {parts.flatMap((p) => p.outline.map((d) => <path key={d} d={d} transform={'transform' in p ? p.transform : undefined} />))}
        </clipPath>
        <filter id={`${id}-glow`} x="-10%" y="-10%" width="120%" height="120%">
          <feGaussianBlur stdDeviation={width / 250} result="blur" />
          <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
        </filter>
      </defs>
      <rect width="100%" height="100%" fill={`url(#${id}-mesh)`} stroke="none" clipPath={`url(#${id}-clip)`} />
      <g filter={`url(#${id}-glow)`} strokeLinejoin="round" strokeLinecap="round">
        {parts.map((p, k) => (
          <g key={k} transform={'transform' in p ? p.transform : undefined}>
            {p.outline.map((d) => <path key={d} d={d} strokeWidth={2} {...line} />)}
            {p.faces.map((d) => <path key={d} d={d} strokeWidth={1.2} opacity={0.75} {...line} />)}
            {p.marks.map((d, i) => <path key={i} d={d} strokeWidth={1} opacity={0.85} {...line} />)}
          </g>
        ))}
        {art.texts?.map((t) => (
          <text key={t.text} x={t.x} y={t.y} fontSize={t.size} fontWeight={700} fontFamily="Outfit, sans-serif" strokeWidth={1} {...line}>{t.text}</text>
        ))}
      </g>
    </svg>
  )
}
