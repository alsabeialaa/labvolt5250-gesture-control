// Outline artwork for the landing page, all drawn the same way by OutlineArt: a mesh inside `outline`,
// then the outline, face and mark lines on top. The arm is traced from the Watson illustration (tools/trace_outline.py).
import { ARM } from './armOutline'

export type Art = {
  viewBox: string
  outline: string[] // closed shapes: drawn thick and filled with the mesh
  faces: string[] // panel lines
  marks: string[] // small details
  parts?: { transform: string; outline: string[]; faces: string[]; marks: string[] }[] // parts drawn turned (the upper arm, the forearm)
  texts?: { x: number; y: number; size: number; text: string }[] // lettering, drawn as outlined text
}

const circle = (cx: number, cy: number, r: number) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`
const spokes = (cx: number, cy: number, r1: number, r2: number, n: number, jitter = 0) =>
  Array.from({ length: n }, (_, i) => {
    const a = (i / n) * 2 * Math.PI
    const r = r2 - (i % 3) * jitter
    return `M${(cx + r1 * Math.cos(a)).toFixed(1)} ${(cy + r1 * Math.sin(a)).toFixed(1)}L${(cx + r * Math.cos(a)).toFixed(1)} ${(cy + r * Math.sin(a)).toFixed(1)}`
  })

export const ARM_ART: Art = ARM

export const EYE_ART: Art = {
  viewBox: '0 0 1000 1000',
  outline: ['M90 500Q500 150 910 500Q500 850 90 500Z'],
  faces: [circle(500, 500, 185), circle(500, 500, 82), 'M150 445Q500 110 850 445', 'M190 585Q500 800 810 585'],
  marks: [...spokes(500, 500, 92, 178, 72, 14), circle(455, 450, 22), circle(500, 500, 230)],
}

export const GLASS_ART: Art = {
  viewBox: '0 0 1000 1000',
  outline: [
    circle(420, 400, 265),
    'M575.7 612.3L632.3 555.7L678.3 601.7L621.7 658.3Z', // collar
    'M627.4 652.6L672.6 607.4L902.6 837.4A32 32 0 0 1 857.4 882.6Z', // handle
  ],
  faces: [circle(420, 400, 228), circle(420, 400, 246)],
  marks: [
    'M265 300A190 190 0 0 1 380 215', 'M250 345A200 200 0 0 1 262 318',
    ...[700, 740, 780, 820].map((t) => `M${t - 22.6} ${t + 22.6 - 25}L${t + 22.6} ${t - 22.6 - 25}`), // grip rings
  ],
}
