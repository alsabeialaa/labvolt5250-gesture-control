// A live session: both camera views as large as the window allows (or the 3D arm), their readings on glass over
// the picture, and the following controls. The page's glow follows the arm (App.tsx): blue while following, amber
// while holding (hand lost), quiet otherwise.
import { lazy, Suspense, useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { DotField, PageTitle } from '@/components/Page'
import { AREA_CLEAR, cameraSrc, send, type Backend, type CameraName } from '@/lib/backend'
import { cn } from '@/lib/utils'

const Arm3D = lazy(() => import('@/components/Arm3D')) // three.js and the drawing's parts load only when asked for
const VIEW_KEY = 'sessionView' // this browser's last choice: 'cameras' or 'arm3d'

function savedView() {
  try {
    return localStorage.getItem(VIEW_KEY) === 'arm3d' ? 'arm3d' : 'cameras'
  } catch {
    return 'cameras'
  }
}

const CHECK_NAMES: Record<string, string> = {
  connected: 'controller connected', estop_clear: 'emergency stop released', homed: 'arm hard homed',
  torque: 'motors powered', cameras_on: 'cameras on', cameras_calibrated: 'cameras calibrated',
}

// each event line keeps one key for its life, so only a new line slides in (the log is newest first, capped at 100)
const ids = new WeakMap<object, number>()
let nextId = 0
const lineId = (line: object) => ids.get(line) ?? (ids.set(line, ++nextId), nextId)

function Reading({ label, value, note }: { label: string; value: string; note?: string | null }) {
  return (
    <div className="flex min-w-0 items-baseline gap-2">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-mono tabular-nums">{value}</dd>
      {note && <dd className="max-w-56 truncate text-xs text-muted-foreground" title={note}>{note}</dd>}
    </div>
  )
}

/** The picture edge to edge (the backend draws the name, fps and gripper bar on it), with a glass strip below. */
function CameraView({ name, backend }: { name: CameraName; backend: Backend }) {
  const { state, hand } = backend
  const on = !!state?.cameras[name].on
  const title = name === 'front' ? 'Front camera' : 'Overhead camera'
  return (
    <figure className="glass flex flex-col overflow-hidden rounded-2xl">
      <div className="aspect-[4/3] bg-foreground/[0.04]">
        {on ? (
          <img src={cameraSrc(name, state)} alt={`${title}, live, with the tracked hand drawn on it`} className="size-full object-contain" />
        ) : (
          <DotField className="size-full">
            <p className="text-muted-foreground">Camera off. Turn it on under Setup, step 5.</p>
          </DotField>
        )}
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-8 gap-y-2 border-t border-black/10 px-5 py-3 dark:border-white/10">
        <span className="flex items-center gap-2.5 font-medium">
          <span aria-hidden className={cn('size-2 rounded-full', on ? 'bg-primary text-primary motion-safe:animate-breathe' : 'bg-muted-foreground/40')} />
          {title}
        </span>
        {on && (
          <dl className="flex flex-wrap gap-x-8 gap-y-1">
            <Reading label="Hand" value={hand?.tracked ? 'seen' : 'not seen'} note={!hand?.tracked ? hand?.reason : null} />
            {name === 'front' ? (
              <>
                <Reading label="Open" value={hand?.open != null ? `${Math.round(hand.open * 100)} %` : '–'} />
                <Reading label="Bend" value={hand?.bend != null ? `${hand.bend > 0 ? '+' : ''}${hand.bend.toFixed(0)}°` : '–'} />
              </>
            ) : (
              <Reading label="Calibrated" value={state?.cameras.overhead.calibrated ? 'yes' : 'no'} />
            )}
          </dl>
        )}
      </figcaption>
    </figure>
  )
}

/** 30 Nov: the arm stopped answering moves and nothing said so; a hard home brought it back. */
function StuckArm({ backend, run }: { backend: Backend; run: (cmd: string, ...args: unknown[]) => Promise<void> }) {
  const { state } = backend
  const [clear, setClear] = useState(false)
  if (state?.busy === 'hard home') {
    return <p role="status" className="rounded-xl border border-primary/50 p-4 text-sm">Hard homing{state.progress ? `: step ${state.progress.step}` : '…'} (about 35 s).</p>
  }
  const home = async () => {
    if (state?.following) await run('stopFollowing') // a hard home is refused while following
    await run('hardHome', AREA_CLEAR)
  }
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-xl border border-destructive/50 p-4 text-sm">
      <p className="font-medium text-destructive">The arm isn’t responding: a move got no end-of-move reply. Hard home it.</p>
      <label htmlFor="stuck-area" className="flex cursor-pointer items-start gap-3 leading-snug">
        <Checkbox id="stuck-area" className="mt-0.5" checked={clear} onCheckedChange={(v) => setClear(v === true)} />
        <span>The area within 750 mm of the base is clear, and my hand is at the emergency stop.</span>
      </label>
      <Button className="self-start" disabled={!clear} onClick={home}>{state?.following ? 'Stop following and hard home' : 'Hard home'}</Button>
    </div>
  )
}

/** Time since following started: the backend's start time when it gives one, so a reload does not reset it. */
export function useElapsed(running: boolean, since?: number | null) {
  const [opened, setOpened] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    setOpened(running ? Date.now() : null)
    if (!running) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [running])
  if (!running || opened == null) return null
  const started = since != null ? since * 1000 : opened // the page's own clock only for a backend that gives none
  const seconds = Math.max(0, Math.floor((now - started) / 1000))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

export default function Session({ backend }: { backend: Backend }) {
  const { state, log } = backend
  const [areaClear, setAreaClear] = useState(false)
  const [task, setTask] = useState('')
  const [error, setError] = useState<string | null>(null)
  const video = !!state?.recordVideo
  const following = !!state?.following
  const holding = following && !!state?.holding
  const elapsed = useElapsed(following, state?.followingSince)
  const missing = Object.entries(state?.followChecks ?? {}).filter(([, ok]) => !ok).map(([key]) => CHECK_NAMES[key] ?? key)
  const used: CameraName[] = state?.cameraMode === 'single' ? ['front'] : ['front', 'overhead']
  const ready = !following && areaClear && missing.length === 0

  const run = async (cmd: string, ...args: unknown[]) => {
    setError(null)
    const reply = await send(cmd, ...args)
    if (!reply.ok) setError(reply.message ?? 'The command was refused.')
  }

  return (
    <div className="flex flex-col gap-8">
      {/* the title sits where 01 and 03 put theirs (their 80rem column less its 1rem padding); the cameras below stay wide */}
      <div className="mx-auto w-full max-w-[78rem]">
      <PageTitle n={2} title="New session"
        lead={following ? 'Following: the arm copies your hand’s movement, openness and bend.' : 'Hold your hand in view, then start following.'}>
        <div className={cn('glass flex items-center gap-4 rounded-2xl px-5 py-3 transition-colors duration-700',
          following && (holding ? 'border-caution/70 dark:border-caution/60' : 'border-primary/60 dark:border-primary/60'))}>
          <span aria-hidden className={cn('size-3 rounded-full transition-colors duration-700',
            following ? (holding ? 'bg-caution text-caution' : 'bg-primary text-primary') : 'bg-muted-foreground/40', following && 'motion-safe:animate-breathe')} />
          {/* only the state is announced; the timer ticking every second would be read out every second */}
          <span role="status" className="font-medium">{following ? (holding ? 'Holding: hand lost' : 'Following') : 'Not following'}</span>
          {elapsed && <span className="font-mono text-3xl font-light tabular-nums">{elapsed}</span>}
          {video && (
            <span className="flex items-center gap-1.5 text-sm font-medium text-destructive">
              <span className={cn('size-2.5 rounded-full bg-destructive', following && 'motion-safe:animate-pulse')} aria-hidden />
              {following ? 'Recording video' : 'Video on'}
            </span>
          )}
        </div>
      </PageTitle>
      </div>

      <Tabs
        defaultValue={savedView()}
        onValueChange={(v) => {
          try {
            localStorage.setItem(VIEW_KEY, v)
          } catch { /* not remembered; the view still switches */ }
        }}
        className="gap-4"
      >
        <TabsList aria-label="View" className="glass rounded-full p-1">
          <TabsTrigger value="cameras" className="rounded-full px-4">Cameras</TabsTrigger>
          <TabsTrigger value="arm3d" className="rounded-full px-4">3D arm</TabsTrigger>
        </TabsList>
        <TabsContent value="cameras">
          {/* two cameras share the width; one alone is as large as fits under the title */}
          <div className={cn('grid gap-4', used.length === 2 ? 'lg:grid-cols-2' : 'mx-auto w-full max-w-[calc((100svh-15rem)*4/3)]')}>
            {used.map((name) => <CameraView key={name} name={name} backend={backend} />)}
          </div>
        </TabsContent>
        <TabsContent value="arm3d">
          <Suspense fallback={<p className="py-12 text-center text-sm text-muted-foreground">Loading the 3D arm…</p>}>
            <Arm3D live={backend.state?.connected ? backend.pose : null} />
          </Suspense>
        </TabsContent>
      </Tabs>

      {error && (
        <Alert variant="destructive" role="alert" className="glass rounded-2xl">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-5 lg:grid-cols-[2fr_3fr]">
        <section aria-labelledby="controls" className="glass flex flex-col gap-5 rounded-2xl p-6">
          <h2 id="controls" className="text-xl font-semibold tracking-tight">Controls</h2>
          {!following && missing.length > 0 && (
            <p className="text-sm text-muted-foreground">Before following: {missing.join(', ')}.</p>
          )}
          {!following && (
            <div className="flex flex-col gap-2">
              <Label htmlFor="session-task">Task (optional, saved with the session)</Label>
              <input id="session-task" maxLength={200} value={task} onChange={(e) => setTask(e.target.value)}
                placeholder="e.g. move the block to the left square"
                className="rounded-xl border border-black/10 bg-white/50 px-3 py-2 text-sm transition-colors focus-visible:border-primary/60 focus-visible:outline-2 focus-visible:outline-ring dark:border-white/10 dark:bg-white/5" />
            </div>
          )}
          {!following && (
            <label htmlFor="session-video" className="flex cursor-pointer items-start gap-3 text-sm leading-snug">
              <Checkbox id="session-video" className="mt-0.5" checked={video} onCheckedChange={(v) => run('setRecordVideo', v === true)} />
              <span>
                Record video: save the raw camera pictures, 2 a second, with the session. They show your face; they stay
                on this computer and are left out of the dataset export.
              </span>
            </label>
          )}
          {!following && (
            <label htmlFor="session-area" className="flex cursor-pointer items-start gap-3 text-sm leading-snug">
              <Checkbox id="session-area" className="mt-0.5" checked={areaClear} onCheckedChange={(v) => setAreaClear(v === true)} />
              <span>The area within 750 mm of the base is clear.</span>
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            {/* once every check passes, the start button breathes: it is the one thing left to do */}
            <span className={cn('rounded-lg text-primary', ready && 'motion-safe:animate-breathe')}>
              <Button size="lg" disabled={!ready} className="group"
                onClick={() => run('startFollowing', { ...AREA_CLEAR, ...(task.trim() ? { task: task.trim() } : {}) })}>
                Start following
                <ArrowRight className="size-4 transition-transform duration-300 group-hover:translate-x-1 motion-reduce:transition-none" aria-hidden />
              </Button>
            </span>
            <Button size="lg" variant="outline" disabled={!following} onClick={() => run('stopFollowing')}>
              Stop following
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Stopping saves the session; its report is under History. STOP (top right) halts the arm at once.
          </p>
        </section>
        <section aria-labelledby="events" className="glass flex flex-col gap-4 rounded-2xl p-6">
          <h2 id="events" className="text-xl font-semibold tracking-tight">Events</h2>
          {(state?.armSilent || state?.busy === 'hard home') && <StuckArm backend={backend} run={run} />}
          {log.length === 0 ? (
            <p className="text-sm text-muted-foreground">Events appear here, newest first.</p>
          ) : (
            <ol className="flex max-h-64 flex-col gap-1.5 overflow-y-auto text-sm" aria-live="polite">
              {log.map((line) => (
                <li key={lineId(line)} className="flex gap-3 motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-top-1 motion-safe:duration-500">
                  <span className="shrink-0 font-mono text-xs text-muted-foreground tabular-nums">
                    {new Date(line.t).toLocaleTimeString()}
                  </span>
                  <span className={cn(line.level === 'error' && 'text-destructive')}>{line.text}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </div>
  )
}
