// Setup and calibration: every step before a session, in order. Each step opens when the one before is done.
// A rail on the left fills as steps are done; the step being worked on breathes (amber for the safety checks,
// the only amber on the page); a finished step's tick draws itself.
import { useEffect, useState, type ReactNode } from 'react'
import { ArrowRight, Lock } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Checkbox } from '@/components/ui/checkbox'
import { Button } from '@/components/ui/button'
import { DotField, PageTitle } from '@/components/Page'
import Swarm from '@/components/Swarm'
import TwoCameraCheck from '@/components/TwoCameraCheck'
import { AREA_CLEAR, cameraSrc, markSetupDone, send, type ArmState, type Backend, type CameraName } from '@/lib/backend'
import { cn } from '@/lib/utils'

const SAFETY = [
  'The serial cable runs from the controller (RACU) to the laptop, and its USB adapter is plugged in. Plug cables only with the controller off.',
  'The controller is switched on, the MOTORS switch is enabled and the red “Disabled” light is off.',
  'Since the controller was switched on, the hand-held terminal has been set to remote host control (it resets at every power cycle), and it is now on its main menu.',
  'The gripper is set up as a servo gripper on the hand-held terminal. This page cannot do it for you: the controller’s serial commands (OSRI, Table III, p. 3) have no gripper setting.',
  'Nothing and nobody is within 750 mm of the arm’s base.',
  'The emergency-stop button is within your reach.',
  'Safety glasses on; long hair tied back; no loose sleeves, ties or jewellery (user guide p. 5-1).',
]
const TITLES = ['Cables and safety', 'Connect to the controller', 'Emergency stop released', 'Hard home', 'Cameras', 'Camera calibration']
const HOME_STEPS = 18 // >STEP lines in a hard home

const scrollTo = (n: number) =>
  document.getElementById(`step-${n}`)?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })

function Tick() {
  return (
    <svg viewBox="0 0 16 16" className="size-4" aria-label="done">
      <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
        strokeDasharray="24" className="motion-safe:animate-draw" />
    </svg>
  )
}

/** The step's number: filled with a tick when done; breathing while it is the one to do; a lock until it opens. */
function Mark({ n, done, current, open, safety }: { n: number; done: boolean; current: boolean; open: boolean; safety: boolean }) {
  if (done) return <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground"><Tick /></span>
  if (!open) return <span className="flex size-9 shrink-0 items-center justify-center rounded-full border text-muted-foreground"><Lock className="size-3.5" aria-label="locked" /></span>
  return (
    <span className={cn('flex size-9 shrink-0 items-center justify-center rounded-full border-2', current && 'motion-safe:animate-breathe',
      safety ? 'border-caution text-caution' : 'border-primary text-primary')}>
      <span className="font-mono text-sm text-foreground">{n}</span>
    </span>
  )
}

function Step({ n, text, done, open, current, children }: {
  n: number; text: string; done: boolean; open: boolean; current: boolean; children?: ReactNode
}) {
  const safety = n === 1
  return (
    <section id={`step-${n}`} aria-disabled={!open} aria-current={current ? 'step' : undefined}
      className={cn('glass scroll-mt-24 rounded-2xl p-6 transition-[border-color,opacity] duration-500 sm:p-7',
        !open && 'opacity-45', current && (safety ? 'border-caution/70 dark:border-caution/60' : 'border-primary/50 dark:border-primary/50'))}>
      <div className="flex items-start gap-5">
        <Mark n={n} done={done} current={current} open={open} safety={safety} />
        <div className="flex min-w-0 flex-col gap-1.5 pt-1">
          <h2 className="text-xl font-semibold tracking-tight sm:text-2xl">{TITLES[n - 1]}</h2>
          <p className={cn('max-w-prose', done ? 'text-sm text-muted-foreground' : 'text-muted-foreground')}>{text}</p>
        </div>
      </div>
      {open && children && <div className="mt-6 flex flex-col gap-4 sm:pl-14">{children}</div>}
    </section>
  )
}

/** Left of the steps on wide screens: how many are done, large, and the steps as a line that fills blue. */
function Rail({ done, open }: { done: boolean[]; open: boolean[] }) {
  const count = done.filter(Boolean).length
  const current = done.findIndex((d, i) => !d && open[i])
  const run = done.indexOf(false) === -1 ? done.length : done.indexOf(false) // the line fills only through unbroken done steps
  return (
    <nav aria-label="Setup steps" className="hidden lg:block">
      <div className="sticky top-24 flex flex-col gap-8">
        <p className="font-mono text-7xl font-light tracking-tighter tabular-nums">
          {count}<span className="text-muted-foreground/60">/{done.length}</span>
        </p>
        <ol className="relative flex flex-col gap-5">
          <span aria-hidden className="absolute top-2 bottom-2 left-[5px] w-0.5 rounded-full bg-foreground/10" />
          <span aria-hidden style={{ transform: `scaleY(${Math.min(1, Math.max(0, run - 1) / (done.length - 1) + (run === done.length ? 1 : 0))})` }}
            className="absolute top-2 bottom-2 left-[5px] w-0.5 origin-top rounded-full bg-primary transition-transform duration-700 ease-out motion-reduce:transition-none" />
          {TITLES.map((title, i) => (
            <li key={title}>
              <button type="button" onClick={() => scrollTo(i + 1)}
                className={cn('group relative flex items-center gap-4 rounded text-left text-sm transition-colors focus-visible:outline-2 focus-visible:outline-ring',
                  done[i] || i === current ? 'text-foreground' : 'text-muted-foreground', i === current && 'font-medium')}>
                <span aria-hidden className={cn('relative size-3 shrink-0 rounded-full border-2 bg-background transition-colors duration-500',
                  done[i] ? 'border-primary bg-primary' : i === current ? (i === 0 ? 'border-caution text-caution motion-safe:animate-breathe' : 'border-primary text-primary motion-safe:animate-breathe') : 'border-foreground/20')} />
                <span className="transition-transform duration-300 group-hover:translate-x-1">{title}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>
    </nav>
  )
}

/** The hard home's progress as a row of dots, one per >STEP line: passed ones blue, the current one breathing. */
function DotMeter({ step }: { step: number }) {
  return (
    <div className="flex flex-wrap gap-2.5" role="progressbar" aria-label="Hard home progress" aria-valuemin={0} aria-valuemax={HOME_STEPS} aria-valuenow={step}>
      {Array.from({ length: HOME_STEPS }, (_, i) => (
        <span key={i} className={cn('size-3 rounded-full transition-colors duration-500',
          i < step ? 'bg-primary' : i === step ? 'bg-primary/40 text-primary motion-safe:animate-breathe' : 'bg-foreground/10')} />
      ))}
    </div>
  )
}

const FIELD = 'rounded-xl border border-black/10 bg-white/50 px-3 py-2 text-sm transition-colors focus-visible:border-primary/60 focus-visible:outline-2 focus-visible:outline-ring dark:border-white/10 dark:bg-white/5'
const isAdapter = (description: string) => /prolific|pl2303/i.test(description)

/** The controller's serial port, chosen from what Windows lists now (no --arm COM6 any more); remembered by the server. */
function PortPicker({ state, busy, run }: { state: ArmState; busy: string | null; run: Run }) {
  const ports = state.ports ?? []
  const [port, setPort] = useState('')
  useEffect(() => {
    if (state.ports === null) run('ports', 'listPorts')
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- once, when the step opens; "Look again" refreshes
  const chosen = port || state.port || ports.find((p) => isAdapter(p.description))?.device || ports[0]?.device || ''
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="port" className="text-sm font-medium">Controller’s port</label>
          <select id="port" value={chosen} onChange={(e) => setPort(e.target.value)} className={FIELD} disabled={!ports.length && !state.port}>
            {!ports.length && <option value={state.port ?? ''}>{state.port ?? 'No serial port found'}</option>}
            {ports.map((p) => (
              <option key={p.device} value={p.device}>{p.device}: {p.description}{isAdapter(p.description) ? ' (the arm’s adapter)' : ''}</option>
            ))}
          </select>
        </div>
        <Button variant="outline" disabled={!!busy} onClick={() => run('ports', 'listPorts')}>{busy === 'ports' ? 'Looking…' : 'Look again'}</Button>
        <Button disabled={!!busy || !chosen} onClick={() => run('connect', 'connect', chosen)}>{busy === 'connect' ? 'Connecting…' : 'Connect'}</Button>
      </div>
      <details className="text-sm text-muted-foreground">
        <summary className="cursor-pointer">The adapter is not listed, or will not open?</summary>
        <p className="mt-2 max-w-prose">
          The USB serial adapter (Prolific PL2303) works with driver version 3.3.11.152; Windows Update sometimes replaces it with a
          newer one that gives no port. In Device Manager, under Ports (COM &amp; LPT) or Other devices, right-click the adapter,
          choose Update driver, then Browse my computer, then Let me pick, and choose 3.3.11.152. Then press Look again. If the
          adapter is still missing, try another USB port on the laptop.
        </p>
      </details>
    </div>
  )
}

/** Every camera number that opens, with one picture each: say which is front, which overhead, and which not used. */
function CameraFinder({ state, busy, run }: { state: ArmState; busy: string | null; run: Run }) {
  const indices = state.cameraIndices
  if (!indices) return null
  const scan = state.cameraScan
  const anyOn = state.cameras.front.on || state.cameras.overhead.on
  const role = (index: number) => (indices.front === index ? 'front' : indices.overhead === index ? 'overhead' : null)
  const choose = (index: number, to: CameraName | null) => {
    const was = role(index)
    if (to) run('assign', 'setCameraIndex', to, index)
    else if (was) run('assign', 'setCameraIndex', was, null)
  }
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-black/10 p-4 dark:border-white/10">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="outline" disabled={!!busy || anyOn || !!scan?.running} onClick={() => run('scan', 'scanCameras')}>
          {scan?.running || busy === 'scan' ? 'Looking for cameras…' : 'Find cameras'}
        </Button>
        <p className="text-sm text-muted-foreground">
          Front: {indices.front ?? 'not chosen'} · Overhead: {indices.overhead ?? 'not chosen'}
          {anyOn && ' · turn the cameras off to change them'}
        </p>
      </div>
      {scan && !scan.running && (
        <>
          <ul className="grid gap-3 sm:grid-cols-3">
            {scan.found.map(({ index, picture }) => (
              <li key={index} className="flex flex-col gap-2">
                <div className="aspect-[4/3] overflow-hidden rounded-lg border border-black/10 bg-foreground/[0.04] dark:border-white/10">
                  {picture ? <img src={`/api/scan/${index}.jpg?t=${scan.at}`} alt={`Camera ${index}`} className="size-full object-cover" />
                    : <p className="p-3 text-xs text-muted-foreground">Camera {index} opened but sent no picture.</p>}
                </div>
                <span className="text-sm font-medium">Camera {index}</span>
                <div role="group" aria-label={`Camera ${index} is`} className="flex flex-wrap gap-1">
                  {([['front', 'Front'], ['overhead', 'Overhead'], [null, 'Not used']] as const).map(([to, label]) => (
                    <Button key={label} size="sm" variant={role(index) === to ? 'default' : 'outline'} aria-pressed={role(index) === to}
                      disabled={!!busy || anyOn} onClick={() => choose(index, to)}>{label}</Button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
          {scan.found.length === 0 && <p className="text-sm">No camera opened. Check the USB cables, then look again.</p>}
          {scan.names.length > 0 && (
            <p className="text-xs text-muted-foreground">Windows lists these cameras, usually in the same order as the numbers: {scan.names.join(', ')}.</p>
          )}
        </>
      )}
    </div>
  )
}

type Run = (label: string, cmd: string, ...args: unknown[]) => Promise<void>

/** Runs a backend command, shows "busy" on its button meanwhile, and keeps the refusal message to show. */
function useCommand() {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const run = async (label: string, cmd: string, ...args: unknown[]) => {
    setBusy(label)
    setError(null)
    const reply = await send(cmd, ...args)
    setBusy(null)
    if (!reply.ok) setError(reply.message ?? 'The command was refused.')
  }
  return { busy, error, run }
}

export default function Setup({ backend }: { backend: Backend }) {
  const { state, live } = backend
  const { busy, error, run } = useCommand()
  const [ticked, setTicked] = useState<boolean[]>(SAFETY.map(() => false))
  const [areaClear, setAreaClear] = useState(false)

  const checks = state?.followChecks
  const done = [
    ticked.every(Boolean),
    !!checks?.connected,
    !!checks?.estop_clear,
    !!checks?.homed,
    !!checks?.cameras_on,
    !!checks?.cameras_on && !!checks?.cameras_calibrated,
  ]
  const open = done.map((_, i) => i === 0 || done.slice(0, i).every(Boolean))
  const current = done.findIndex((d, i) => !d && open[i])
  const complete = done.every(Boolean)
  useEffect(() => {
    if (complete) markSetupDone()
  }, [complete])

  const used: CameraName[] = state?.cameraMode === 'single' ? ['front'] : ['front', 'overhead']
  const step = (n: number) => ({ n, done: done[n - 1], open: open[n - 1], current: current === n - 1 })

  return (
    <div className="flex flex-col gap-10">
      <PageTitle n={1} title="Setup and calibration" lead="Work down the list. Each step opens when the one before it is done.">
        <p className="font-mono text-3xl font-light tabular-nums lg:hidden">{done.filter(Boolean).length}<span className="text-muted-foreground/60">/6</span></p>
      </PageTitle>

      <div className="grid gap-10 lg:grid-cols-[13rem_minmax(0,1fr)]">
        <Rail done={done} open={open} />
        <div className="flex flex-col gap-5">
          {!live && !state && (
            <Alert className="glass rounded-2xl">
              <AlertDescription>
                The Python backend is not running. Start it with <code>python webapp/serve.py --arm real --cameras real</code> (the
                port and the cameras are then chosen on this page), or <code>--arm fake --cameras fake</code> to practise without the
                arm. Full steps: <code>docs/setup-guide.md</code>.
              </AlertDescription>
            </Alert>
          )}
          {!!state?.problems.length && (
            <Alert variant="destructive" role="alert" className="glass rounded-2xl">
              <AlertDescription>
                <p className="font-medium">The server found problems when it started:</p>
                <ul className="mt-1 list-disc pl-5">{state.problems.map((p) => <li key={p}>{p}</li>)}</ul>
              </AlertDescription>
            </Alert>
          )}
          {error && (
            <Alert variant="destructive" role="alert" className="glass rounded-2xl">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <Step {...step(1)} text="Check each of these by hand, then tick it.">
            <div className="grid gap-3 xl:grid-cols-2">
              {SAFETY.map((item, i) => (
                <label key={item} htmlFor={`safety-${i}`}
                  className={cn('flex cursor-pointer items-start gap-3 rounded-xl border p-4 leading-snug transition-colors duration-300',
                    ticked[i] ? 'border-caution/70 bg-caution/10' : 'border-black/10 hover:border-caution/50 dark:border-white/10')}>
                  <Checkbox id={`safety-${i}`} checked={ticked[i]} className="mt-0.5 data-[state=checked]:border-caution data-[state=checked]:bg-caution data-[state=checked]:text-caution-foreground"
                    onCheckedChange={(v) => setTicked((t) => t.map((x, j) => (j === i ? v === true : x)))} />
                  <span>{item}</span>
                </label>
              ))}
            </div>
          </Step>

          <Step {...step(2)} text="Opens the serial port and puts the controller in remote mode. Nothing moves.">
            {!done[1] && (state?.portChoice ? <PortPicker state={state} busy={busy} run={run} /> : (
              <Button className="self-start" disabled={!!busy} onClick={() => run('connect', 'connect')}>
                {busy === 'connect' ? 'Connecting…' : 'Connect'}
              </Button>
            ))}
            {done[1] && state?.port && <p className="text-sm text-muted-foreground">Connected on {state.port}.</p>}
          </Step>

          <Step {...step(3)} text="If the controller reports the emergency stop, twist the red button to release it, then clear it here. If it stays latched, switch the controller off and on, set the terminal to remote host control again, and connect again.">
            {!done[2] && (
              <Button className="self-start" disabled={!!busy} onClick={() => run('estop', 'releaseEstop')}>
                {busy === 'estop' ? 'Clearing…' : 'Clear emergency stop'}
              </Button>
            )}
          </Step>

          <Step {...step(4)} text="Every joint drives to its limit switch and back, about 35 seconds. The whole arm moves. If it stops at step 1, a joint may be resting on its limit switch: switch the controller off and on, jog every joint away from its ends with the terminal, return to the main menu, then try again.">
            {state?.busy === 'hard home' ? (
              <div className="flex flex-col gap-3">
                <p className="text-sm">{state.progress ? `Step ${state.progress.step}: ${state.progress.label}` : 'Starting…'}</p>
                <DotMeter step={state.progress ? Math.min(HOME_STEPS, state.progress.step) : 0} />
              </div>
            ) : (
              <>
                {done[3] && <p className="text-sm text-muted-foreground">Homed. Hard home again after a joint hits a limit switch or the arm stops answering.</p>}
                <label htmlFor="area-clear" className="flex cursor-pointer items-start gap-3 leading-snug">
                  <Checkbox id="area-clear" checked={areaClear} className="mt-0.5" onCheckedChange={(v) => setAreaClear(v === true)} />
                  <span>The area within 750 mm of the base is clear, and my hand is at the emergency stop.</span>
                </label>
                <Button className="self-start" variant={done[3] ? 'outline' : 'default'} disabled={!areaClear || !!busy || !!state?.following}
                  onClick={() => { setAreaClear(false); run('home', 'hardHome', AREA_CLEAR) }}>
                  {done[3] ? 'Hard home again' : 'Hard home'}
                </Button>
              </>
            )}
          </Step>

          <Step {...step(5)} text="Choose one camera (the laptop’s, depth from the hand’s size) or two (triangulated, needs step 6), and turn them on.">
            <div role="group" aria-label="Camera mode" className="glass inline-flex self-start rounded-full p-1">
              {(['single', 'dual'] as const).map((mode) => {
                const pressed = state?.cameraMode === mode
                return (
                  <button key={mode} type="button" disabled={!!busy} aria-pressed={pressed} onClick={() => run('mode', 'setCameraMode', mode)}
                    className={cn('rounded-full px-4 py-1.5 text-sm font-medium transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50',
                      pressed ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground')}>
                    {mode === 'single' ? 'One camera' : 'Two cameras'}
                  </button>
                )
              })}
            </div>
            {state && <CameraFinder state={state} busy={busy} run={run} />}
            <div className="grid gap-4 sm:grid-cols-2">
              {used.map((name) => {
                const on = !!state?.cameras[name].on
                const starting = (busy === name && !on) || (on && !backend.stats?.fps[name]) // until frames arrive
                return (
                  <div key={name} className="flex flex-col gap-2">
                    <div className="relative aspect-[4/3] overflow-hidden rounded-xl border border-black/10 dark:border-white/10">
                      {/* the swarm flows until the first picture covers it (docs/brand.md) */}
                      {starting ? <Swarm>Turning on…</Swarm> : on ? null
                        : <DotField className="size-full"><span className="text-sm text-muted-foreground">{name === 'front' ? 'Front' : 'Overhead'} camera off</span></DotField>}
                      {on && <img src={cameraSrc(name, state)} alt={`${name} camera, live`} className="absolute inset-0 size-full object-contain" />}
                    </div>
                    <Button size="sm" variant={on ? 'outline' : 'default'} disabled={!!busy}
                      onClick={() => run(name, on ? 'cameraOff' : 'cameraOn', name)}>
                      {busy === name ? (on ? 'Turning off…' : 'Turning on…') : `${name === 'front' ? 'Front' : 'Overhead'} camera: turn ${on ? 'off' : 'on'}`}
                    </Button>
                  </div>
                )
              })}
            </div>
          </Step>

          <Step {...step(6)}
            text={state?.cameraMode === 'single' ? 'Not needed with one camera.'
              : 'Where the two cameras are, and which way your hand moves for each of the arm’s directions. Work through a to d; with cameras that have not moved, the saved lock and directions are enough.'}>
            {state?.cameraMode === 'dual' && <TwoCameraCheck state={state} busy={busy} run={run} />}
          </Step>

          {complete && (
            <a href="#/session" className="glass glass-hover group flex flex-wrap items-center justify-between gap-6 rounded-2xl border-primary/50 p-8 focus-visible:outline-2 focus-visible:outline-ring dark:border-primary/50">
              <div className="flex flex-col gap-2">
                <span className="font-mono text-sm text-primary">6/6</span>
                <h2 className="text-3xl font-semibold tracking-tight">Setup complete</h2>
                <p className="text-muted-foreground">The arm is homed and the cameras are ready.</p>
              </div>
              <span className="flex items-center gap-2 text-lg font-medium">
                Go to a new session
                <ArrowRight className="size-5 transition-transform duration-300 group-hover:translate-x-1.5 motion-reduce:transition-none" aria-hidden />
              </span>
            </a>
          )}
        </div>
      </div>
    </div>
  )
}
