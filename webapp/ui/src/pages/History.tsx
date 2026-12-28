// History and reports: every recorded session, newest first, each with a replay, labels, an HTML and a PDF report;
// the labelled sessions export as one dataset zip (webapp/dataset.py, docs/dataset-schema.md).
// Each row's bar is its session's length against the longest one; pointing at a row fills it.
import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { ArrowRight, ChevronDown, FileArchive, FileDown, Play, Tag } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { PageTitle } from '@/components/Page'
import LabelEditor from '@/components/LabelEditor'
import { downloadHtml, downloadPdf, OUTCOMES, TAG_NAMES, TAGS, type SessionData, type SessionSummary } from '@/lib/report'
import { cn } from '@/lib/utils'

const Replay = lazy(() => import('@/components/Replay')) // three.js and the drawing's parts load only when asked for

const OUTCOME_DOT = { good: 'bg-primary', bad: 'bg-destructive', partial: 'bg-muted-foreground', unlabelled: 'border-2 border-muted-foreground/50' } as const
const outcomeName = (o: string) => (o === 'unlabelled' ? 'not labelled' : o)
const seconds = (s: SessionSummary) => Math.max(0, Math.round(s.ended - s.started))
const clock = (n: number) => `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`

export default function History() {
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [working, setWorking] = useState<string | null>(null)
  const [replay, setReplay] = useState<SessionData | null>(null)
  const [labelling, setLabelling] = useState<string | null>(null)
  const [outcome, setOutcome] = useState<string>('all')
  const [tag, setTag] = useState<string>('all')
  const [exportAll, setExportAll] = useState(false)
  // no Python server (a copy of the site shared as a preview): the demo session published beside the page
  const [preview, setPreview] = useState(false)

  const load = useCallback(() => {
    const json = (url: string) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error())))
    json('/api/sessions')
      .then(setSessions)
      .catch(() => json('demo/sessions.json').then((demo) => { setPreview(true); setSessions(demo) }))
      .catch(() => setError('Cannot list sessions: the Python backend (webapp/serve.py --arm ...) is not running.'))
  }, [])
  useEffect(load, [load])

  const shown = sessions?.filter((s) => (outcome === 'all' || s.labels.outcome === outcome) && (tag === 'all' || s.labels.tags.includes(tag as never)))
  const labelled = sessions?.filter((s) => !s.demo && s.labels.outcome !== 'unlabelled').length ?? 0 // the demo is never exported
  const longest = Math.max(1, ...(sessions ?? []).map(seconds))

  const report = async (id: string, kind: 'html' | 'pdf' | 'replay') => {
    setWorking(`${id}-${kind}`)
    setError(null)
    try {
      const response = await fetch(preview ? `demo/${id}.json` : `/api/sessions/${id}`)
      if (!response.ok) throw new Error()
      const session = (await response.json()) as SessionData
      if (kind === 'replay') {
        setReplay(session)
        window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
      } else if (kind === 'html') await downloadHtml(session)
      else await downloadPdf(session)
    } catch {
      setError(`Could not ${kind === 'replay' ? 'replay' : 'make the report for'} session ${id}. Try again; if it keeps failing, the session file may be damaged.`)
    } finally {
      setWorking(null)
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <PageTitle n={3} title="History and reports"
        lead="Every following session is recorded. Replay and the HTML report play back your hand’s trail beside the arm as it reported its joints; the PDF is a printable summary.">
        {sessions && sessions.length > 0 && (
          <Button size="lg" disabled={!!working} onClick={() => report(sessions[0].id, 'replay')}>
            <Play className="size-4" aria-hidden />
            {working === `${sessions[0].id}-replay` ? 'Loading…' : 'Replay last session'}
          </Button>
        )}
      </PageTitle>
      {preview && (
        <p className="glass rounded-2xl px-5 py-4 text-sm leading-relaxed">
          This is a preview. The arm and the cameras are on the author’s computer, so this copy shows one recorded demo
          session (a pretend arm and simulated cameras): replay it to see the hand’s trail beside the arm.
        </p>
      )}
      {error && (
        <Alert variant="destructive" role="alert" className="glass rounded-2xl">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {replay && (
        <Suspense fallback={<p className="text-sm text-muted-foreground">Loading the replay…</p>}>
          <Replay key={replay.id} session={replay} onClose={() => setReplay(null)} />
        </Suspense>
      )}
      {sessions === null && !error && <p className="text-sm text-muted-foreground">Loading sessions…</p>}
      {sessions?.length === 0 && (
        <a href="#/session" className="glass glass-hover group flex flex-wrap items-center justify-between gap-4 rounded-2xl p-8 focus-visible:outline-2 focus-visible:outline-ring">
          <p className="text-lg">No sessions yet. A session is recorded from Start following to Stop following.</p>
          <span className="flex items-center gap-2 font-medium">
            Go to a new session <ArrowRight className="size-4 transition-transform duration-300 group-hover:translate-x-1 motion-reduce:transition-none" aria-hidden />
          </span>
        </a>
      )}

      {sessions && sessions.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <div role="group" aria-label="Outcome" className="glass inline-flex flex-wrap rounded-[1.4rem] p-1">
              {['all', ...OUTCOMES].map((o) => (
                <button key={o} type="button" aria-pressed={outcome === o} onClick={() => setOutcome(o)}
                  className={cn('flex items-center gap-2 rounded-full px-3.5 py-1.5 text-sm transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-ring',
                    outcome === o ? 'bg-foreground text-background' : 'text-muted-foreground hover:text-foreground')}>
                  {o !== 'all' && <span aria-hidden className={cn('size-2 rounded-full', OUTCOME_DOT[o as keyof typeof OUTCOME_DOT])} />}
                  {o === 'all' ? 'all' : outcomeName(o)}
                </button>
              ))}
            </div>
            <Label htmlFor="filter-tag" className="sr-only">What went wrong</Label>
            {/* our own arrow, as far from the right edge as the text is from the left (the browser's sat against the edge) */}
            <span className="relative">
              <select id="filter-tag" value={tag} onChange={(e) => setTag(e.target.value)}
                className="glass cursor-pointer appearance-none rounded-full py-2 pr-10 pl-4 text-sm focus-visible:outline-2 focus-visible:outline-ring">
                <option value="all">what went wrong: any</option>
                {TAGS.map((t) => <option key={t} value={t}>what went wrong: {TAG_NAMES[t]}</option>)}
              </select>
              <ChevronDown aria-hidden className="pointer-events-none absolute top-1/2 right-4 size-4 -translate-y-1/2 text-muted-foreground" />
            </span>
            <p className="font-mono text-sm text-muted-foreground tabular-nums">{shown?.length}/{sessions.length} shown · {labelled} labelled</p>
          </div>
          {!preview && <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="export-all" className="flex cursor-pointer items-center gap-2 text-sm">
              <Checkbox id="export-all" checked={exportAll} onCheckedChange={(v) => setExportAll(v === true)} />
              include sessions not labelled
            </label>
            <Button asChild variant="outline" aria-disabled={!exportAll && labelled === 0}>
              <a href={`/api/export.zip${exportAll ? '?all=1' : ''}`} download>
                <FileArchive className="size-4" aria-hidden />Export dataset (zip)
              </a>
            </Button>
          </div>}
        </div>
      )}
      {shown && shown.length === 0 && sessions!.length > 0 && <p className="text-muted-foreground">No session matches these filters.</p>}
      {shown && shown.length > 0 && (
        <ul className="flex flex-col gap-3">
          {shown.map((s, i) => {
            const day = new Date(s.started * 1000)
            const length = seconds(s)
            return (
              <li key={s.id} style={{ animationDelay: `${Math.min(i, 12) * 45}ms` }}
                className="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-2 motion-safe:duration-500 motion-safe:fill-mode-both">
                <article className="glass glass-hover group grid items-center gap-x-8 gap-y-4 rounded-2xl p-5 sm:grid-cols-[auto_minmax(0,1fr)] xl:grid-cols-[auto_minmax(0,1fr)_minmax(10rem,16rem)_auto]">
                  <time dateTime={day.toISOString()} className="flex items-baseline gap-2 sm:w-28 sm:flex-col sm:gap-0">
                    <span className="text-4xl font-semibold tracking-tight tabular-nums">{day.getDate()}</span>
                    <span className="font-mono text-xs text-muted-foreground uppercase">
                      {day.toLocaleString(undefined, { month: 'short' })} · {day.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}
                    </span>
                  </time>
                  <div className="flex min-w-0 flex-col gap-1">
                    <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                      <span className="flex items-center gap-2 font-medium">
                        <span aria-hidden className={cn('size-2.5 rounded-full', OUTCOME_DOT[s.labels.outcome])} />
                        {outcomeName(s.labels.outcome)}
                      </span>
                      {s.demo ? <span className="font-mono text-xs text-caution" title="A sample made with the pretend arm and simulated cameras; it stays when the recordings are cleared.">demo</span>
                        : s.id === sessions![0].id && <span className="font-mono text-xs text-primary">latest</span>}
                      <span className="text-muted-foreground">{s.cameraMode === 'dual' ? 'two cameras' : 'one camera'} · <span className="font-mono tabular-nums">{s.samples}</span> samples</span>
                    </span>
                    {s.labels.task && <span className="truncate text-lg">{s.labels.task}</span>}
                    {s.labels.tags.length > 0 && (
                      <span className="text-sm text-muted-foreground">{s.labels.tags.map((t) => TAG_NAMES[t]).join(', ')}</span>
                    )}
                    <span className="font-mono text-xs text-muted-foreground/70">{s.id}</span>
                  </div>
                  <div className="flex flex-col gap-1.5 sm:col-span-2 xl:col-span-1">
                    <span className="font-mono text-sm tabular-nums">{clock(length)} <span className="text-muted-foreground">active</span></span>
                    <div aria-hidden className="h-1.5 rounded-full bg-foreground/[0.07]">
                      <div className="relative h-full overflow-hidden rounded-full bg-primary/25" style={{ width: `${Math.max(4, (100 * length) / longest)}%` }}>
                        <div className="absolute inset-0 origin-left scale-x-0 rounded-full bg-primary transition-transform duration-700 ease-out group-hover:scale-x-100 motion-reduce:transition-none" />
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2 sm:col-span-2 xl:col-span-1 xl:justify-end">
                    {!s.demo && (
                      <Button size="sm" variant="ghost" aria-expanded={labelling === s.id} onClick={() => setLabelling(labelling === s.id ? null : s.id)}
                        aria-label={`Label session ${s.id}`}>
                        <Tag className="size-4" aria-hidden />Label
                      </Button>
                    )}
                    <Button size="sm" variant="outline" disabled={!!working} onClick={() => report(s.id, 'replay')}
                      aria-label={`Replay session ${s.id}`}>
                      <Play className="size-4" aria-hidden />
                      {working === `${s.id}-replay` ? 'Loading…' : 'Replay'}
                    </Button>
                    {!preview && (['html', 'pdf'] as const).map((kind) => (
                      <Button key={kind} size="sm" variant={kind === 'html' ? 'default' : 'outline'} disabled={!!working}
                        onClick={() => report(s.id, kind)} aria-label={`Download the ${kind.toUpperCase()} report for ${s.id}`}>
                        <FileDown className="size-4" aria-hidden />
                        {working === `${s.id}-${kind}` ? 'Making…' : kind.toUpperCase()}
                      </Button>
                    ))}
                  </div>
                  {labelling === s.id && (
                    <div className="sm:col-span-2 xl:col-span-4">
                      <LabelEditor id={s.id} labels={s.labels} onCancel={() => setLabelling(null)} onSaved={() => { setLabelling(null); load() }} />
                    </div>
                  )}
                </article>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
