// A recorded session played back as a time-lapse: the hand's trail in each camera beside the 3D arm, posed as the
// arm reported its joints at the same moment. Loaded lazily: three.js and the drawing's parts are large.
import { useEffect, useRef, useState } from 'react'
import { Pause, Play, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { armAt, camerasIn, drawTrail, hasArm, rowsPerFrame, type SessionData } from '@/lib/report'
import { createWatson, modelPose, type Pose } from '../../../../models/arm3d/watson.js'

const clock = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`

export default function Replay({ session, onClose }: { session: SessionData; onClose: () => void }) {
  const last = Math.max(0, session.rows.length - 1)
  const [at, setAt] = useState(0)
  const [playing, setPlaying] = useState(() => !matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [arm3d, setArm3d] = useState<'building' | 'ready' | 'failed'>('building')
  const canvases = useRef<Record<string, HTMLCanvasElement | null>>({})
  const box = useRef<HTMLDivElement>(null)
  const view = useRef<{ pose: Pose } | null>(null)
  const cameras = camerasIn(session)
  const withArm = hasArm(session)

  useEffect(() => {
    if (!withArm) return
    let gone = false
    let dispose: (() => void) | undefined
    createWatson(box.current!).then(
      (v) => {
        if (gone) return v.dispose()
        view.current = v
        dispose = v.dispose
        setArm3d('ready')
      },
      () => !gone && setArm3d('failed'),
    )
    return () => {
      gone = true
      dispose?.()
    }
  }, [withArm])

  useEffect(() => {
    for (const name of cameras) {
      const canvas = canvases.current[name]
      if (canvas) drawTrail(canvas, session, name, at)
    }
    const pose = armAt(session, at)
    if (pose && view.current) Object.assign(view.current.pose, modelPose(pose))
  }, [at, arm3d, session, cameras])

  useEffect(() => {
    if (!playing) return
    const step = rowsPerFrame(session)
    const timer = setInterval(() => {
      setAt((i) => {
        const next = Math.min(last, i + step)
        if (next >= last) setPlaying(false)
        return next
      })
    }, 1000 / 30)
    return () => clearInterval(timer)
  }, [playing, last, session])

  const t = (session.rows[at]?.[session.columns.indexOf('t')] as number | undefined) ?? 0
  const toggle = () => {
    if (!playing && at >= last) setAt(0)
    setPlaying(!playing)
  }

  return (
    <Card aria-label={`Replay of session ${session.id}`}>
      <CardHeader className="flex flex-row items-center justify-between gap-4">
        <CardTitle>Replay of {new Date(session.started * 1000).toLocaleString()}</CardTitle>
        <Button size="icon" variant="ghost" onClick={onClose} aria-label="Close the replay"><X className="size-4" aria-hidden /></Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className={cn('grid gap-4', cameras.length > 1 ? 'lg:grid-cols-3' : 'lg:grid-cols-2')}>
          {cameras.map((name) => {
            const [w, h] = session.frameSize[name]
            return (
              <figure key={name} className="flex flex-col gap-2">
                <figcaption className="text-sm font-medium">{name === 'front' ? 'Front camera (mirrored, as seen live)' : 'Overhead camera'}</figcaption>
                <canvas ref={(c) => { canvases.current[name] = c }} width={Math.min(960, w)} height={Math.round((Math.min(960, w) * h) / w)}
                  className="block h-auto w-full rounded-lg" />
              </figure>
            )
          })}
          {cameras.length === 0 && <p className="text-sm text-muted-foreground">No hand positions were recorded.</p>}
          <figure className="flex flex-col gap-2">
            <figcaption className="text-sm font-medium">The arm, as it reported its joints (drag to turn)</figcaption>
            {withArm ? (
              <div ref={box} className="relative aspect-[4/3] overflow-hidden rounded-lg bg-[#161415]">
                {arm3d !== 'ready' && (
                  <p className="absolute inset-0 grid place-items-center px-6 text-center text-sm text-muted-foreground">
                    {arm3d === 'failed' ? 'The 3D arm could not be built in this browser.' : 'Building the arm…'}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                This session was recorded before the arm’s reported joint angles were saved, so it has no 3D arm.
              </p>
            )}
          </figure>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={toggle} aria-pressed={playing}>
            {playing ? <Pause className="size-4" aria-hidden /> : <Play className="size-4" aria-hidden />}
            {playing ? 'Pause' : 'Play'}
          </Button>
          <input type="range" min={0} max={last} value={at} aria-label="Point in the session"
            onChange={(e) => { setPlaying(false); setAt(+e.target.value) }} className="min-w-40 flex-1 accent-primary" />
          <output className="min-w-28 font-mono text-sm tabular-nums">{clock(t)} of {clock(session.ended - session.started)}</output>
        </div>
        <p className="text-xs text-muted-foreground">
          The whole session plays in about 15 seconds. Older parts of the trail are fainter; gaps are moments the hand was not seen.
          {withArm && ' The arm’s joints were read about four times a second, so it moves in small steps.'}
        </p>
      </CardContent>
    </Card>
  )
}
