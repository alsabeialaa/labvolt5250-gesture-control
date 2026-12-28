// The site: a landing page with three tabs (setup, session, history), chosen by the address hash.
import { useEffect, useState } from 'react'
import { ArrowRight, ClipboardCheck, History as HistoryIcon, Lock, Radio } from 'lucide-react'
import watsonMovingSvg from '@/assets/watson-arm-moving.svg?raw'
import watsonStill from '@/assets/watson-arm-still.svg'
import DotArt from '@/components/DotArt'
import OutlineArt from '@/components/OutlineArt'
import { Backdrop, type Glow } from '@/components/Page'
import { ARM_ART, EYE_ART, GLASS_ART } from '@/lib/art'
import { dotCursor } from '@/lib/dots'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { send, setupDoneAt, useBackend, type Backend } from '@/lib/backend'
import { cn } from '@/lib/utils'
import History from '@/pages/History'
import Session, { useElapsed } from '@/pages/Session'
import Setup from '@/pages/Setup'

type Route = '' | 'setup' | 'session' | 'history'

const TABS = [
  { route: 'setup', title: 'Setup and calibration', icon: ClipboardCheck,
    text: 'Cables and emergency stop, connecting to the controller, hard home, cameras and their calibration.' },
  { route: 'session', title: 'New session', icon: Radio,
    text: 'Both camera views side by side. Start following and the arm copies your hand.' },
  { route: 'history', title: 'History and reports', icon: HistoryIcon,
    text: 'Every recorded session, with a report to download as HTML or PDF.' },
] as const

function useRoute(): Route {
  const read = () => (window.location.hash.replace(/^#\/?/, '') as Route) || ''
  const [route, setRoute] = useState<Route>(read)
  useEffect(() => {
    const onHash = () => setRoute(read())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return route
}

function Connection({ backend }: { backend: Backend }) {
  const { live, state } = backend
  const elapsed = useElapsed(!!state?.following, state?.followingSince) // in the sticky header: visible while scrolled to the cameras
  if (!live) return <Badge variant="outline">Backend offline</Badge>
  if (!state?.connected) return <Badge variant="secondary">Controller not connected</Badge>
  return <Badge>{state.following ? <>Following <span className="font-mono tabular-nums">{elapsed}</span></> : state.armState === 'ready' ? 'Ready' : state.armState.replace('_', ' ')}</Badge>
}

/** After a server restart an open page used to keep the old state and no pictures (30 Nov): now it says what is happening. */
function Reconnecting({ backend }: { backend: Backend }) {
  const { live, restarted, state } = backend
  const text = !live && state ? 'The server stopped. Reconnecting… (start it again if this stays)'
    : restarted ? 'The server restarted: reconnected. Its state starts afresh, so check the steps below again.' : null
  return (
    <p role="status" aria-live="polite" className={cn('glass mb-6 rounded-2xl px-5 py-3 text-sm', !text && 'sr-only',
      !live ? 'border-caution/70' : 'border-primary/50')}>
      {text}
    </p>
  )
}

const ART = { setup: ARM_ART, session: EYE_ART, history: GLASS_ART } as const
// our own drawing, set inline: placed like object-contain object-left-bottom, its style rules kept to it
const ARM_SVG = watsonMovingSvg.replace(/<\?xml[^>]*>/, '').replace('<svg ', '<svg preserveAspectRatio="xMinYMax meet" ').replace(/\.cls-/g, '.arm-art .cls-')
// where each drawing sits in the stage: the arm is pulled left so its gripper clears the cards;
// the eye and the magnifier sit in the space above the footer
const PLACE = { setup: 'origin-bottom-left translate-y-[4%]', session: 'scale-[1.2] translate-x-[14%] -translate-y-[5%]', history: 'scale-[1.25] translate-x-[20%] -translate-y-[9%]' } as const

function LinkedInIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
      <rect x="1.5" y="1.5" width="21" height="21" rx="4" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <circle cx="7.4" cy="7.4" r="1.5" fill="currentColor" />
      <rect x="6.1" y="10" width="2.6" height="8" fill="currentColor" />
      <path d="M11 18v-8h2.5v1.2c.6-.9 1.5-1.4 2.7-1.4 2 0 2.8 1.3 2.8 3.4V18h-2.6v-4.4c0-1-.3-1.7-1.3-1.7s-1.5.7-1.5 1.7V18z" fill="currentColor" />
    </svg>
  )
}

function Landing({ setupDone }: { setupDone: string | null }) {
  const [shown, setShown] = useState<keyof typeof ART | null>(null)
  return (
    <div className="relative flex flex-1 flex-col pb-16">
      {/* the stage, bottom left: the moving arm, or the outline art of the card being pointed at. On wide
          screens it sits on the page's bottom edge, so the arm's base runs under the glass footer. */}
      <div className="relative order-last mt-8 aspect-[1602/2071] w-full max-w-xs lg:absolute lg:bottom-0 lg:left-0 lg:mt-0 lg:overflow-y-clip lg:h-[56svh] lg:w-auto lg:max-w-none">
        {/* inline, not an <img>: DotArt freezes this very frame and starts its dots on the picture's pixels */}
        <div role="img" aria-label="Watson, the Lab-Volt 5250 robot arm, opening and closing its gripper"
          className={cn('arm-art absolute inset-0 transition-opacity duration-500 motion-reduce:hidden [&>svg]:size-full', PLACE.setup, shown && 'opacity-0')}
          dangerouslySetInnerHTML={{ __html: ARM_SVG }} />
        <img src={watsonStill} alt="Watson, the Lab-Volt 5250 robot arm" className={cn('absolute inset-0 hidden size-full object-contain object-left-bottom motion-reduce:block', PLACE.setup, shown && 'opacity-0')} />
        {(Object.keys(ART) as (keyof typeof ART)[]).map((key) => (
          <OutlineArt key={key} name={key} art={ART[key]} align={key === 'setup' ? 'xMinYMax' : 'xMidYMid'}
            className={cn('absolute inset-0 size-full opacity-0', PLACE[key], 'text-foreground/85 motion-reduce:transition-opacity motion-reduce:duration-500',
              shown === key && 'motion-reduce:opacity-100')} />
        ))}
        {/* the drawings above are the dots' shapes; they show themselves only when motion is reduced */}
        <DotArt shown={shown} />
      </div>

      <div className="relative z-10 grid flex-1 items-center gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <section className="flex flex-col gap-4 self-start pt-6">
        <h1 className="text-7xl font-semibold tracking-tight sm:text-8xl lg:text-9xl">Watson</h1>
        <p className="text-xl text-muted-foreground sm:text-2xl">A Lab-Volt, real-time gesture control project.</p>
        <p className="text-lg font-medium text-primary">Together, you can detect everything.</p>
      </section>

      <div className="grid gap-4 sm:grid-cols-3">
        {TABS.map(({ route, title, text, icon: Icon }, i) => {
          const locked = route === 'session' && !setupDone
          const card = (
            <div className={cn(
              'flex h-full min-h-[18rem] flex-col gap-10 rounded-2xl border p-6 sm:min-h-[28rem] backdrop-blur-xl transition-[border-color,background-color] duration-300',
              'border-black/10 bg-white/45 dark:border-white/10 dark:bg-white/[0.04]',
              locked ? 'opacity-70' : 'hover:border-primary/60 hover:bg-white/60 dark:hover:bg-white/[0.07]',
            )}>
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm text-muted-foreground">0{i + 1}</span>
                {locked ? <Lock className="size-5 text-muted-foreground" aria-hidden /> : <Icon className="size-5 text-primary" aria-hidden />}
              </div>
              <div className="flex flex-col gap-3">
                <h2 className="text-xl font-semibold xl:text-2xl">{title}</h2>
                <p className="text-muted-foreground">{text}</p>
                {route === 'setup' && (
                  <p className="text-sm">{setupDone ? `Last completed ${new Date(setupDone).toLocaleString()}` : 'Not done yet: start here.'}</p>
                )}
                {locked && <p className="text-sm">Opens after setup has been completed once.</p>}
              </div>
              {!locked && (
                <span className="mt-auto flex items-center gap-2 text-sm font-medium">Open <ArrowRight className="size-4" aria-hidden /></span>
              )}
            </div>
          )
          const show = { onMouseEnter: () => setShown(route), onMouseLeave: () => setShown(null), onFocus: () => setShown(route), onBlur: () => setShown(null) }
          return locked ? (
            <div key={route} aria-disabled="true" {...show}>{card}</div>
          ) : (
            <a key={route} href={`#/${route}`} className="rounded-2xl focus-visible:outline-2 focus-visible:outline-ring" {...show}>{card}</a>
          )
        })}
      </div>
      </div>
    </div>
  )
}

// Two soft glows behind every page for the glass to blur, placed differently on each page. The landing page's stay
// still; the others sway slowly. On the session page they take the arm's state: blue following, amber holding.
const GLOWS: Record<string, Glow[]> = {
  '': [
    { at: '-top-40 left-[10%] size-[36rem]', colour: 'bg-primary/25 dark:bg-primary/20' },
    { at: 'right-[5%] bottom-[-12rem] size-[30rem]', colour: 'bg-caution/20 dark:bg-caution/10' },
  ],
  setup: [
    { at: '-top-32 right-[8%] size-[34rem]', colour: 'bg-primary/20 dark:bg-primary/15', drift: 31 },
    { at: 'top-[45%] -left-40 size-[26rem]', colour: 'bg-caution/15 dark:bg-caution/[0.08]', drift: 37 },
  ],
  history: [
    { at: '-bottom-40 -left-24 size-[36rem]', colour: 'bg-primary/20 dark:bg-primary/15', drift: 35 },
    { at: '-top-24 right-[12%] size-[22rem]', colour: 'bg-caution/10 dark:bg-caution/[0.06]', drift: 43 },
  ],
}
const SESSION_AT = ['top-[10%] left-[2%] size-[40rem]', 'top-[30%] right-0 size-[34rem]']
const SESSION_COLOURS = {
  calm: ['bg-primary/10', 'bg-primary/[0.07]'],
  live: ['bg-primary/30 dark:bg-primary/25', 'bg-primary/20 dark:bg-primary/15'],
  hold: ['bg-caution/25 dark:bg-caution/15', 'bg-caution/20 dark:bg-caution/10'],
}

/** Glass strip along the bottom of every page; on the landing page the arm's base shows through it. */
function Footer({ overlap }: { overlap: boolean }) {
  return (
    <footer className="relative z-20 flex h-10 items-center justify-center gap-2.5 border-t border-black/10 bg-white/30 text-xs text-muted-foreground backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03]" style={{ marginTop: overlap ? '-2.5rem' : '4rem' }}>
      <span>© 2026 Alaa Alsabei. All rights reserved.</span>
      <a href="https://www.linkedin.com/in/alaaalsabei" target="_blank" rel="noopener noreferrer" aria-label="Alaa Alsabei on LinkedIn"
        className="rounded transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
        <LinkedInIcon />
      </a>
    </footer>
  )
}

export default function App() {
  const backend = useBackend()
  const route = useRoute()
  const setupDone = setupDoneAt() // read on every render, so finishing setup unlocks the session tab at once
  const page = route === 'session' && !setupDone ? '' : route
  useEffect(dotCursor, [])
  const mood = backend.state?.following ? (backend.state.holding ? 'hold' : 'live') : 'calm'
  const glows = page === 'session' ? SESSION_AT.map((at, i) => ({ at, colour: SESSION_COLOURS[mood][i], drift: 29 + 12 * i })) : GLOWS[page]
  const width = page === 'session' ? 'max-w-[110rem]' : 'max-w-7xl' // the cameras take all the room they can

  return (
    <div className="flex min-h-svh flex-col">
      <Backdrop glows={glows} />
      <header className={cn('sticky top-0 z-30 border-b', page === ''
        ? 'border-transparent bg-transparent backdrop-blur'
        : 'border-black/10 bg-white/40 backdrop-blur-xl dark:border-white/10 dark:bg-white/[0.03]')}>
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">{/* the bar stays put on every page */}
          <a href="#/" className="font-semibold">Watson</a>
          <nav aria-label="Pages" className="flex flex-wrap gap-1">
            {TABS.map(({ route: r, title }) => {
              const locked = r === 'session' && !setupDone
              return locked ? (
                <Button key={r} size="sm" variant="ghost" disabled title="Complete setup first">{title}</Button>
              ) : (
                <Button key={r} asChild size="sm" variant={page === r ? 'secondary' : 'ghost'}>
                  <a href={`#/${r}`} aria-current={page === r ? 'page' : undefined}>{title}</a>
                </Button>
              )
            })}
          </nav>
          {/* the landing page stays clean; STOP still shows there whenever the arm could be moving */}
          {(page !== '' || backend.state?.following || backend.state?.busy) && <div className="ml-auto flex items-center gap-3">
            <Connection backend={backend} />
            <Button className="bg-caution font-semibold text-caution-foreground hover:bg-caution/90" onClick={() => send('stop')}>
              STOP
            </Button>
          </div>}
        </div>
      </header>
      <main className={cn('mx-auto w-full px-4', width, page === '' ? 'flex flex-1 flex-col pt-2' : 'flex-1 py-10')}>
        {page === '' && <Landing setupDone={setupDone} />}
        {page !== '' && page !== 'history' && <Reconnecting backend={backend} />}
        {page === 'setup' && <Setup backend={backend} />}
        {page === 'session' && <Session backend={backend} />}
        {page === 'history' && <History />}
      </main>
      <Footer overlap={page === ''} />
    </div>
  )
}
