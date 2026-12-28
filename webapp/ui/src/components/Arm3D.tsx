// The Watson arm in 3D for the Session tab, built by models/arm3d/watson.js. Loaded lazily: three.js and the
// drawing's parts are large. While the controller is connected it shows the pose the arm reports; otherwise the sliders or the demo.
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Slider } from '@/components/ui/slider'
import type { ArmPose } from '@/lib/backend'
import { createWatson, demoPose, JOINTS, modelPose, POSES, type Pose } from '../../../../models/arm3d/watson.js'

export default function Arm3D({ live = null }: { live?: ArmPose | null }) {
  const box = useRef<HTMLDivElement>(null)
  const view = useRef<{ pose: Pose } | null>(null)
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState(false)
  const [moving, setMoving] = useState(() => !matchMedia('(prefers-reduced-motion: reduce)').matches)
  const movingRef = useRef(moving)
  movingRef.current = moving
  const [pose, setPose] = useState<Pose>({ ...POSES.drawing })

  useEffect(() => {
    let gone = false
    let dispose: (() => void) | undefined
    createWatson(box.current!, {
      onFrame(t, p) {
        if (!movingRef.current) return
        Object.assign(p, demoPose(t))
        setPose({ ...p })
      },
    }).then(
      (v) => {
        if (gone) return v.dispose()
        view.current = v
        dispose = v.dispose
        setReady(true)
      },
      () => !gone && setFailed(true),
    )
    return () => {
      gone = true
      dispose?.()
    }
  }, [])

  useEffect(() => {
    if (!live) return
    setMoving(false)
    setPose((before) => {
      const next = { ...modelPose({ ...live, gripper: null }), grip: live.gripper ?? before.grip } // gripper arrives in percent open
      if (view.current) Object.assign(view.current.pose, next)
      return next
    })
  }, [live])

  const set = (next: Pose) => {
    setMoving(false)
    setPose(next)
    if (view.current) Object.assign(view.current.pose, next)
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
      <Card className="gap-0 overflow-hidden py-0">
        <div ref={box} className="relative aspect-video bg-muted">
          {!ready && (
            <p className="absolute inset-0 grid place-items-center px-6 text-center text-sm text-muted-foreground">
              {failed ? 'The 3D arm could not be built in this browser.' : 'Building the arm…'}
            </p>
          )}
        </div>
        <p className="px-6 py-3 text-xs text-muted-foreground">Drag to turn the view, scroll or pinch to zoom.</p>
      </Card>
      <Card>
        <CardHeader><CardTitle>Joints</CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-4">
          <p className="text-xs text-muted-foreground">
            {live ? 'Live: the pose the arm last reported, about four times a second.' : 'Shows a pose you set. Connect the controller to see the live arm.'}
          </p>
          {JOINTS.map(({ key, label, min, max }) => (
            <div key={key} className="flex flex-col gap-2">
              <div className="flex justify-between text-sm">
                <span id={`joint-${key}`}>{label}</span>
                <span className="font-mono text-xs text-muted-foreground tabular-nums">
                  {Math.round(pose[key])}{key === 'grip' ? ' %' : '°'}
                </span>
              </div>
              <Slider aria-labelledby={`joint-${key}`} min={min} max={max} step={1} value={[pose[key]]}
                disabled={!!live} onValueChange={([v]) => set({ ...pose, [key]: v })} />
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            <Button variant={moving ? 'default' : 'outline'} aria-pressed={moving} disabled={!!live} onClick={() => setMoving(!moving)}>
              {moving ? 'Moving' : 'Move'}
            </Button>
            <Button variant="outline" disabled={!!live} onClick={() => set({ ...POSES.drawing })}>Drawing pose</Button>
            <Button variant="outline" disabled={!!live} onClick={() => set({ ...POSES.landing })}>Landing pose</Button>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
