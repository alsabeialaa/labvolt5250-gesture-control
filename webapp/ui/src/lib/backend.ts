// The Python backend (webapp/serve.py --arm ...): commands go out as POST /api/cmd, state comes back as
// server-sent events on /api/events. The contract is in webapp/README.md.
import { useEffect, useState } from 'react'

export type CameraName = 'front' | 'overhead'

export type ArmState = {
  connected: boolean
  estop: boolean
  homed: boolean
  torque: boolean
  busy: string | null
  progress: { step: number; total: number | null; label: string } | null
  following: boolean
  holding: boolean
  cameraMode: 'single' | 'dual'
  calibration: { label: string } | null
  cameras: Record<CameraName, { on: boolean; calibrated: boolean }>
  // the two-camera checks on the Setup page (calibration_check.py)
  lenses: Record<CameraName, CheckProblem | null> | null
  lockedFresh: boolean
  recordVideo: boolean // raw camera pictures saved with the next session
  directionCheck: DirectionCheck | null
  directionsSaved: { file: string; handToArm: number[][]; forwardGain: number } | null
  armState: 'disconnected' | 'estop_latched' | 'busy' | 'following' | 'not_homed' | 'ready'
  followChecks: Record<'connected' | 'estop_clear' | 'homed' | 'torque' | 'cameras_on' | 'cameras_calibrated', boolean>
  followingSince?: number | null // Unix seconds the session started (the Python backend); null when not following
  serverId: number // when the server started: a change means it restarted
  problems: string[] // the startup check's findings, in plain words
  port: string | null // the controller's serial port, chosen on the Setup page
  ports: { device: string; description: string }[] | null // from listPorts; null with the pretend controller
  portChoice: boolean // whether this server lets the page choose the port (not with the pretend controller)
  armSilent: boolean // a move got no end-of-move reply: the arm needs a hard home
  board: { squareMm: number; markerMm: number } | null
  cameraIndices: Record<CameraName, number | null> | null // which camera number is which; null: nothing to choose
  cameraScan: { running: boolean; at?: number; found: { index: number; picture: boolean }[]; names: string[] } | null
}

/** blocking: must be fixed before the result is used; otherwise a warning about what makes following worse. */
export type CheckProblem = { code: string; message: string; blocking: boolean }

export type DirectionCheck = {
  running: boolean
  index: number // -1 while getting ready; equals total once done
  total: number
  phase: string
  prompt: string
  secondsLeft: number
  movedMm?: number | null // live: how far the hand is from where it was held at the start
  targetMm?: number
  result: {
    rotation: number[][] | null // rows: arm forward, left, up in the board frame; null while a blocking problem remains
    rows: number[][] | null
    moves_mm: Record<'forward' | 'left' | 'up', number> | null
    jitter_mm: number | null
    stats: { loops: number; seen: Record<CameraName, number>; disagree: number }
    problems: CheckProblem[]
  } | null
}

export type Hand ={ tracked: boolean; reason?: string | null; open: number | null; bend: number | null } // reason: why no 3D position
export type Stats = { fps: Record<CameraName, number | null>; latencyMs: number | null }
export type LogLine = { t: number; level: 'info' | 'warn' | 'error'; text: string }
export type Reply = { ok: boolean; code?: string; message?: string }
/** The pose the arm last reported (Get POS, about 4 times a second): joint-relative degrees; gripper in percent open, or null. */
export type ArmPose = { base: number; shoulder: number; elbow: number; wrist: number; gripper_rotate: number | null; gripper: number | null }

export async function send(cmd: string, ...args: unknown[]): Promise<Reply> {
  try {
    const response = await fetch('/api/cmd', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: Date.now(), cmd, args }),
    })
    const text = await response.text()
    try {
      return JSON.parse(text) as Reply // refusals and unexpected server errors both come back as JSON with a message
    } catch {
      const said = text.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 200)
      return { ok: false, code: `http_${response.status}`, message: response.status === 404
        ? 'This server has no Python backend. Start it with: python webapp/serve.py --arm real --cameras real'
        : `The server answered ${response.status}: ${said || response.statusText}` }
    }
  } catch {
    return { ok: false, code: 'no_backend', message: 'Cannot reach the server: it has stopped or is restarting. Start it again (docs/setup-guide.md); this page reconnects by itself.' }
  }
}

/** A live camera picture; the server's start time in the address makes a restarted server's stream load afresh. */
export const cameraSrc = (name: CameraName, state: ArmState | null) => `/api/camera/${name}.mjpg?s=${state?.serverId ?? 0}`

/** Moving commands carry this; the backend refuses them without it. */
export const AREA_CLEAR = { areaClear: true }

export function useBackend() {
  const [state, setState] = useState<ArmState | null>(null)
  const [live, setLive] = useState(false)
  const [hand, setHand] = useState<Hand | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [log, setLog] = useState<LogLine[]>([])
  const [pose, setPose] = useState<ArmPose | null>(null)
  const [restarted, setRestarted] = useState(false) // the server came back as a new process: say so for a moment

  useEffect(() => {
    const events = new EventSource('/api/events')
    events.onopen = () => setLive(true)
    events.onerror = () => setLive(false) // EventSource reconnects by itself
    let serverId: number | null = null
    let quiet: ReturnType<typeof setTimeout> | undefined
    events.addEventListener('state', (e) => {
      const next = JSON.parse((e as MessageEvent).data) as ArmState
      if (serverId !== null && next.serverId !== serverId) {
        setLog([]) // the old server's log and readings belong to it
        setHand(null)
        setStats(null)
        setPose(null)
        setRestarted(true)
        clearTimeout(quiet)
        quiet = setTimeout(() => setRestarted(false), 6000)
      }
      serverId = next.serverId
      setState(next)
    })
    events.addEventListener('hand', (e) => setHand(JSON.parse((e as MessageEvent).data)))
    events.addEventListener('stats', (e) => setStats(JSON.parse((e as MessageEvent).data)))
    events.addEventListener('pose', (e) => setPose(JSON.parse((e as MessageEvent).data).reported as ArmPose))
    events.addEventListener('log', (e) =>
      setLog((lines) => [JSON.parse((e as MessageEvent).data) as LogLine, ...lines].slice(0, 100)),
    )
    return () => events.close()
  }, [])

  return { state, live, hand, stats, log, pose, restarted }
}

export type Backend = ReturnType<typeof useBackend>

const SETUP_KEY = 'setupDoneAt'

export function setupDoneAt(): string | null {
  try {
    return localStorage.getItem(SETUP_KEY)
  } catch {
    return null // private window or blocked storage: setup must simply be done again
  }
}

export function markSetupDone() {
  try {
    localStorage.setItem(SETUP_KEY, new Date().toISOString())
  } catch {
    // ignored: see setupDoneAt
  }
}
