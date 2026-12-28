// The two-camera calibration on the Setup page, as guided steps: print the board, check the lenses, lock the cameras
// on the board, then measure which way the hand moves for each of the arm's directions (calibration_check.py, the same
// check as tools/two_cam_directions.py). Each problem is said in plain words with what to do about it.
import { useState, type ReactNode } from 'react'
import { AlertTriangle, Check, FileDown } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { cameraSrc, type ArmState, type CameraName, type CheckProblem, type DirectionCheck } from '@/lib/backend'
import { cn } from '@/lib/utils'

type Run = (label: string, cmd: string, ...args: unknown[]) => Promise<void>

function Part({ n, title, children }: { n: string; title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3 border-t pt-4 first:border-t-0 first:pt-0" aria-labelledby={`part-${n}`}>
      <h3 id={`part-${n}`} className="font-medium">{n}. {title}</h3>
      {children}
    </section>
  )
}

function Problem({ problem }: { problem: CheckProblem }) {
  return (
    <li className={cn('flex gap-2 rounded-lg border p-3 text-sm',
      problem.blocking ? 'border-destructive/40 text-destructive' : 'border-caution/60')}>
      <AlertTriangle className={cn('mt-0.5 size-4 shrink-0', !problem.blocking && 'text-caution')} aria-hidden />
      <span><span className="sr-only">{problem.blocking ? 'To fix: ' : 'Warning: '}</span>{problem.message}</span>
    </li>
  )
}

const Good = ({ children }: { children: ReactNode }) => (
  <p className="flex items-center gap-2 text-sm"><Check className="size-4 shrink-0 text-primary" aria-hidden />{children}</p>
)

const percent = (v: number) => `${Math.round(100 * v)} %`
const FIELD = 'w-24 rounded-xl border border-black/10 bg-white/50 px-3 py-2 text-sm font-mono tabular-nums transition-colors focus-visible:border-primary/60 focus-visible:outline-2 focus-visible:outline-ring dark:border-white/10 dark:bg-white/5'

/** The printed board's sizes as measured with a ruler: a print can come out squeezed (30 Nov: 36 mm, not 38). */
function BoardSize({ state, busy, run }: { state: ArmState; busy: string | null; run: Run }) {
  const [square, setSquare] = useState(String(state.board?.squareMm ?? 36))
  const [marker, setMarker] = useState(String(state.board?.markerMm ?? 18))
  const changed = Number(square) !== state.board?.squareMm || Number(marker) !== state.board?.markerMm
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1.5 text-sm font-medium">One square, mm
          <input type="number" inputMode="decimal" step="0.1" min={10} max={100} value={square} onChange={(e) => setSquare(e.target.value)} className={FIELD} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium">One black marker, mm
          <input type="number" inputMode="decimal" step="0.1" min={3} max={100} value={marker} onChange={(e) => setMarker(e.target.value)} className={FIELD} />
        </label>
        <Button variant="outline" disabled={!!busy || !changed || !square || !marker} onClick={() => run('board', 'setBoard', Number(square), Number(marker))}>
          {busy === 'board' ? 'Saving…' : 'Use these sizes'}
        </Button>
      </div>
      {state.board && <p className="text-xs text-muted-foreground">In use: {state.board.squareMm} mm squares, {state.board.markerMm} mm markers. A change undoes the camera lock: lock again (c).</p>}
    </div>
  )
}

/** While the check runs: both live pictures, so the hand can be seen, and how far it has moved for this prompt. */
function CheckLive({ check, state }: { check: DirectionCheck; state: ArmState }) {
  const moved = check.movedMm
  const target = check.targetMm ?? 150
  const away = ['forward', 'left', 'up'].includes(check.phase)
  const label = moved == null ? 'Hand not located yet: keep it in both pictures'
    : away ? `Moved ${moved} of ${target} mm` : check.phase.startsWith('back') ? `${moved} mm from the start (aim for 0)` : `Holding still: ${moved} mm`
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {(['front', 'overhead'] as const).map((name) => (
          <img key={name} src={cameraSrc(name, state)} alt={`${name} camera, live, with the tracked hand`}
            className="aspect-[4/3] w-full rounded-lg border border-black/10 bg-foreground/[0.04] object-contain dark:border-white/10" />
        ))}
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="font-mono text-sm tabular-nums">{label}</span>
        <Progress value={moved == null ? 0 : Math.min(100, (100 * moved) / target)} aria-label={label} />
      </div>
    </div>
  )
}

export default function TwoCameraCheck({ state, busy, run }: { state: ArmState; busy: string | null; run: Run }) {
  const [gain, setGain] = useState(1.5)
  const check = state.directionCheck
  const result = check?.result
  const calibrated = state.cameras.front.calibrated && state.cameras.overhead.calibrated

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        If a camera shows no picture, or one stops when the other starts, the two cameras may be sharing one USB 2.0 hub, which
        cannot carry both pictures: plug one straight into the laptop. The overhead picture is shown mirrored so it matches
        your movements (OVERHEAD_VIEW_FLIP in settings.py); that changes only what you see, not the measurement.
      </p>

      <Part n="a" title="Print the calibration board">
        <p className="text-sm text-muted-foreground">
          Print it on A4 at actual size (100 %, not “fit to page”). Keep it flat, glued to card if you can: a bent board gives
          wrong camera positions. Then measure one square and one black marker with a ruler and enter them here: the file says
          38 and 19 mm, but a print can come out smaller (ours measured 36 mm), and every distance is off by as much.
        </p>
        <Button asChild variant="outline" className="self-start">
          <a href="/charuco-board-A4.pdf" download><FileDown className="size-4" aria-hidden />Download the board (PDF)</a>
        </Button>
        <BoardSize state={state} busy={busy} run={run} />
      </Part>

      <Part n="b" title="Check the lenses">
        <p className="text-sm text-muted-foreground">Each camera needs its lens measured once, at the picture size it uses (640 x 480).</p>
        <Button variant="outline" className="self-start" disabled={!!busy} onClick={() => run('lenses', 'checkLenses')}>
          {busy === 'lenses' ? 'Checking…' : 'Check the lenses'}
        </Button>
        {state.lenses && (
          <ul className="flex flex-col gap-2">
            {(Object.entries(state.lenses) as [CameraName, CheckProblem | null][]).map(([name, problem]) =>
              problem ? <Problem key={name} problem={problem} /> : <li key={name}><Good>The {name} camera’s lens calibration is fine.</Good></li>)}
          </ul>
        )}
      </Part>

      <Part n="c" title="Lock the cameras on the board">
        <p className="text-sm text-muted-foreground">
          Hold the board still where both cameras see all of it, large in both pictures and tilted a little toward each camera,
          then lock. The lock is saved, and the direction check (d) only holds with it: lock again whenever a camera moves.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button disabled={!!busy || !!state.calibration || !!check?.running} onClick={() => run('lock', 'calibrateCameras', { fresh: true })}>
            {state.calibration ? state.calibration.label : 'Lock and save'}
          </Button>
          {!calibrated && (
            <Button variant="outline" disabled={!!busy || !!state.calibration} onClick={() => run('lock', 'calibrateCameras')}>
              Use the saved lock
            </Button>
          )}
        </div>
        {calibrated && <Good>{state.lockedFresh ? 'Locked and saved. Take the board away.' : 'Using the saved lock. If a camera has moved, lock again.'}</Good>}
      </Part>

      <Part n="d" title="Check the hand’s directions">
        <p className="text-sm text-muted-foreground">
          Takes about 25 seconds. Stand where you will work, show your hand to both cameras and follow the prompts: hold still,
          then about 15 cm forward, back, to the arm’s left, back, and up, holding still at the end of each move. Keep your other
          hand out of both pictures (on 30 Nov the overhead camera followed the hand on the keyboard).
        </p>
        {check?.running ? (
          <div className="flex flex-col gap-3" aria-live="polite">
            <p className="text-2xl font-semibold tracking-tight">{check.prompt}</p>
            <p className="font-mono text-sm tabular-nums text-muted-foreground">
              {check.index < 0 ? 'starting' : `step ${check.index + 1} of ${check.total}`}, {Math.ceil(check.secondsLeft)} s
            </p>
            <Progress value={(100 * Math.max(0, check.index)) / check.total} aria-label="Direction check progress" />
            <CheckLive check={check} state={state} />
            <Button variant="outline" className="self-start" onClick={() => run('cancel', 'cancelDirectionCheck')}>Cancel</Button>
          </div>
        ) : (
          <Button className="self-start" disabled={!!busy || !calibrated} onClick={() => run('check', 'startDirectionCheck')}>
            {result ? 'Run the check again' : 'Start the direction check'}
          </Button>
        )}
        {!calibrated && <p className="text-sm text-muted-foreground">Lock the cameras first (c).</p>}

        {result && !check?.running && (
          <div className="flex flex-col gap-3">
            {result.problems.length > 0
              ? <ul className="flex flex-col gap-2">{result.problems.map((p) => <Problem key={p.code + p.message} problem={p} />)}</ul>
              : <Good>No problems found.</Good>}
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
              <div><dt className="text-xs text-muted-foreground">Front saw the hand</dt><dd className="font-mono tabular-nums">{percent(result.stats.seen.front)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Overhead saw the hand</dt><dd className="font-mono tabular-nums">{percent(result.stats.seen.overhead)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Views disagreed</dt><dd className="font-mono tabular-nums">{percent(result.stats.disagree)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Still hand wandered</dt><dd className="font-mono tabular-nums">{result.jitter_mm == null ? 'not measured' : `${result.jitter_mm.toFixed(1)} mm`}</dd></div>
              {result.moves_mm && (['forward', 'left', 'up'] as const).map((axis) => (
                <div key={axis}><dt className="text-xs text-muted-foreground">Moved {axis}</dt><dd className="font-mono tabular-nums">{result.moves_mm![axis].toFixed(0)} mm</dd></div>
              ))}
            </dl>
            {result.rotation && (
              <div className="flex flex-col gap-3">
                <div className="flex flex-col gap-2">
                  <span className="text-sm font-medium" id="gain-label">For a forward hand move, the arm moves forward</span>
                  <div className="flex flex-wrap gap-2" role="group" aria-labelledby="gain-label">
                    {[1, 1.5].map((g) => (
                      <Button key={g} size="sm" variant={gain === g ? 'default' : 'outline'} aria-pressed={gain === g} onClick={() => setGain(g)}>
                        {g === 1 ? 'the same distance' : '1.5 times as far (less reaching)'}
                      </Button>
                    ))}
                  </div>
                </div>
                <Button className="self-start" disabled={!!busy} onClick={() => run('save', 'saveDirections', { forwardGain: gain })}>
                  {busy === 'save' ? 'Saving…' : 'Save these directions'}
                </Button>
                {state.directionsSaved && (
                  <Good>Saved to calibration/{state.directionsSaved.file} (forward x{state.directionsSaved.forwardGain}). Following uses it while this camera lock stays.</Good>
                )}
              </div>
            )}
          </div>
        )}
      </Part>
    </div>
  )
}
