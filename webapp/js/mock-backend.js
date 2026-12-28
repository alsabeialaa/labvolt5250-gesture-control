// Simulated backend. Implements the contract in ../README.md with made-up data so the
// UI can be built before the real Python backend exists. Nothing here talks to hardware.
import { inverse } from './kinematics.js';

const TICK_MS = 50;       // 20 Hz hand and pose events
const HOME_MS = 4800;     // the real hard home takes about 38 s; shortened 8x here
const ESTOP_MSG = 'RACU is latched in emergency stop. Release the button; '
  + 'if it stays latched, power-cycle the RACU and hard home.'; // same text as labvolt5250/arm.py

// Placeholder poses in kinematics.py's geometric angles. The real home pose and the
// order in which hard home drives the joints still have to be observed on the arm.
const PARKED = { base: 0, shoulder: 60, elbow: -100, wrist: -20, gripper_rotate: 0, gripper: 0 };
const HOME_STEPS = [
  ['Gripper to its limit switch', { gripper: 0 }],
  ['Gripper rotate to its limit switch', { gripper_rotate: 0 }],
  ['Wrist to its limit switch', { wrist: 0 }],
  ['Elbow to its limit switch', { elbow: -90 }],
  ['Shoulder to its limit switch', { shoulder: 90 }],
  ['Base to its limit switch', { base: 0 }],
  ['Moving to the home position', {}],
];
const CAMERA_POSES = {
  front: { position: [1250, 0, 500], lookAt: [450, 0, 500] },
  overhead: { position: [450, 0, 1450], lookAt: [450, 0, 500] },
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const gauss = () => (Math.random() + Math.random() + Math.random() - 1.5) * 2; // std-dev 1
const err = (code, message) => Object.assign(new Error(message), { code });

export function createMockBackend() {
  const listeners = { state: [], pose: [], hand: [], stats: [], log: [] };
  const emit = (type, data) => listeners[type].forEach((cb) => cb(data));
  const log = (level, text) => emit('log', { t: Date.now(), level, text });

  const s = {
    connected: false, estop: false, homed: false, torque: false,
    busy: null, progress: null, following: false, holding: false,
    speed: 50, cameraMode: 'dual', calibration: null,
    cameras: {
      front: { on: false, calibrated: false, pose: null },
      overhead: { on: false, calibrated: false, pose: null },
    },
    workspace: { min: [300, -250, 330], max: [600, 250, 670] },
  };
  const sim = { buttonDown: false, sticky: false, forceLost: false };
  let trackingStopped = false; // set by a RACU power cycle, cleared by the next hard home
  const commanded = { ...PARKED };
  const reported = { ...PARKED };
  let runId = 0;        // bumped to interrupt a hard home in progress
  let ticks = 0, phase = 0, open = 1, lastJitter = null, stillSamples = [];

  const usedCameras = () => (s.cameraMode === 'dual' ? ['front', 'overhead'] : ['front']);
  const followChecks = () => ({
    connected: s.connected,
    estop_clear: s.connected && !s.estop, // unknown until connected
    homed: s.homed,
    torque: s.torque,
    cameras_on: usedCameras().every((name) => s.cameras[name].on),
    cameras_calibrated: usedCameras().every((name) => s.cameras[name].calibrated),
  });
  const armState = () => (!s.connected ? 'disconnected' : s.estop ? 'estop_latched' : s.busy ? 'busy'
    : s.following ? 'following' : !s.homed ? 'not_homed' : 'ready');
  // JSON round trip: listeners get a copy, exactly as they would from a WebSocket.
  const emitState = () => emit('state', JSON.parse(JSON.stringify({ ...s, armState: armState(), followChecks: followChecks() })));
  const set = (patch) => { Object.assign(s, patch); emitState(); };

  function guard({ idle = true } = {}) {
    if (!s.connected) throw err('not_connected', 'Not connected to the RACU.');
    if (s.estop) throw err('estop', ESTOP_MSG);
    if (idle && s.busy) throw err('busy', `RACU is busy (${s.busy}).`);
  }
  function needClear(opts) {
    if (!opts || opts.areaClear !== true) throw err('area_not_confirmed', 'This command moves the arm and needs the "area is clear" confirmation.');
  }
  function haltMotion() { // the arm stops where it is
    runId++;
    Object.assign(commanded, reported);
    Object.assign(s, { busy: null, progress: null, following: false, holding: false });
  }

  const api = {
    on(type, cb) {
      if (!listeners[type]) throw new Error(`unknown event type ${type}`);
      listeners[type].push(cb);
      if (type === 'state') cb(JSON.parse(JSON.stringify({ ...s, armState: armState(), followChecks: followChecks() })));
      return () => listeners[type].splice(listeners[type].indexOf(cb), 1);
    },

    async connect() {
      if (s.connected) return;
      await sleep(400);
      Object.assign(commanded, reported);
      set({ connected: true, estop: sim.buttonDown, homed: false, torque: false });
      log('info', 'Connected to the RACU (simulated). Hard home is required before moving.');
    },

    async releaseEstop() {
      if (!s.connected) throw err('not_connected', 'Not connected to the RACU.');
      if (sim.buttonDown || sim.sticky) {
        throw err('estop', ESTOP_MSG);
      }
      set({ estop: false });
      log('info', 'E-stop released.');
    },

    async hardHome(opts) {
      guard(); needClear(opts);
      if (s.following) throw err('busy', 'Stop following before hard home.');
      const run = ++runId;
      set({ busy: 'hard home', homed: false, following: false, holding: false, torque: true });
      log('info', 'Hard home started (about 38 s on the real arm, shortened in the simulator).');
      for (let i = 0; i < HOME_STEPS.length; i++) {
        Object.assign(commanded, HOME_STEPS[i][1]);
        set({ progress: { step: i + 1, total: HOME_STEPS.length, label: HOME_STEPS[i][0] } });
        await sleep(HOME_MS / HOME_STEPS.length);
        if (run !== runId) throw err('stopped', 'Hard home was interrupted. The arm is not homed.');
      }
      trackingStopped = false;
      set({ busy: null, progress: null, homed: true });
      log('info', 'Hard home finished.');
    },

    async torque() {
      guard();
      set({ torque: true });
      log('info', 'Motors torqued: joints hold position.');
    },

    async free(opts) {
      guard(); needClear(opts);
      haltMotion();
      set({ torque: false });
      log('warn', 'Motors freed: joints no longer hold position.');
    },

    // Never rejects and never waits, like Arm.stop() which skips the command lock.
    async stop() {
      const wasBusy = s.busy;
      haltMotion();
      emitState();
      log('warn', s.connected ? `STOP sent${wasBusy ? ` (interrupted ${wasBusy})` : ''}.` : 'STOP pressed while disconnected: nothing was sent.');
    },

    async setGripper(percentOpen, opts) {
      guard(); needClear(opts);
      if (!s.homed) throw err('not_homed', 'Hard home first.');
      if (!s.torque) throw err('not_ready', 'Motors are free. Torque the motors first.');
      if (s.following) throw err('busy', 'The gripper is driven by the hand while following.');
      if (!(percentOpen >= 0 && percentOpen <= 100)) throw err('limit', 'Gripper opening must be 0 to 100 percent.');
      commanded.gripper = percentOpen;
      log('info', `Gripper commanded to ${percentOpen}% open.`);
    },

    async setSpeed(percent) {
      if (!(percent >= 1 && percent <= 100)) throw err('limit', 'Speed must be 1 to 100 percent.');
      set({ speed: Math.round(percent) });
    },

    async setCameraMode(mode) {
      if (mode !== 'single' && mode !== 'dual') throw err('bad_request', `Unknown camera mode ${mode}.`);
      if (s.following) throw err('busy', 'Stop following before changing the camera mode.');
      set({ cameraMode: mode });
      log('info', mode === 'dual' ? 'Dual-camera mode: depth is measured.' : 'Single-camera mode: depth is estimated.');
    },

    async cameraOn(name) {
      if (!s.cameras[name]) throw err('bad_request', `Unknown camera ${name}.`);
      await sleep(300);
      s.cameras[name].on = true;
      emitState();
      log('info', `${name === 'front' ? 'Front' : 'Overhead'} camera on.`);
    },

    async cameraOff(name) {
      if (s.following) throw err('busy', 'Stop following before turning a camera off.');
      if (!s.cameras[name]) throw err('bad_request', `Unknown camera ${name}.`);
      s.cameras[name].on = false;
      emitState();
      log('info', `${name === 'front' ? 'Front' : 'Overhead'} camera off.`);
    },

    async calibrateCameras() {
      if (s.following) throw err('busy', 'Stop following before camera calibration.');
      if (s.calibration) throw err('busy', 'Camera calibration is already running.');
      const names = usedCameras();
      const steps = names.map((name) => `${name === 'front' ? 'Front' : 'Overhead'} camera lens and pixel-to-millimetre scale`);
      if (names.length === 2) steps.push('Shared frame between the two cameras');
      try {
        for (let i = 0; i < steps.length; i++) {
          if (!names.every((name) => s.cameras[name].on)) throw err('not_ready', 'Camera calibration needs the camera(s) on.');
          set({ calibration: { step: i + 1, total: steps.length, label: steps[i] } });
          await sleep(1000);
        }
      } finally {
        s.calibration = null;
        emitState();
      }
      for (const name of names) Object.assign(s.cameras[name], { calibrated: true, pose: CAMERA_POSES[name] });
      emitState();
      log('info', `Camera calibration finished (${names.join(' and ')}).`);
    },

    async startFollowing(opts) {
      guard(); needClear(opts);
      const missing = Object.entries(followChecks()).filter(([, ok]) => !ok).map(([key]) => key);
      if (missing.length) throw err('not_ready', `Cannot start following. Missing: ${missing.join(', ')}.`);
      set({ following: true, holding: false });
      log('info', 'Following started.');
    },

    async stopFollowing() {
      if (!s.following) return;
      Object.assign(commanded, reported);
      set({ following: false, holding: false });
      log('info', 'Following stopped.');
    },

    // Stand-ins for things a person does to the real hardware. Not part of the contract.
    sim: {
      pressEstop() {
        sim.buttonDown = true;
        haltMotion();
        set({ estop: true });
        log('error', 'E-stop button pressed (simulated).');
      },
      releaseButton() {
        sim.buttonDown = false;
        log('info', 'E-stop button physically released (simulated). The RACU stays latched until "Release e-stop" is sent.');
      },
      setSticky(on) { sim.sticky = !!on; },
      powerCycle() {
        sim.sticky = false;
        haltMotion();
        trackingStopped = true; // the hand must not drive an arm that lost its position
        set({ estop: sim.buttonDown, homed: false, torque: false });
        log('warn', 'RACU power-cycled (simulated). Following and hand tracking stopped; hard home to resume.');
      },
      setForceTrackingLost(on) { sim.forceLost = !!on; },
    },
  };

  function tick() {
    ticks++;
    const time = ticks * TICK_MS / 1000;

    // --- hand: a smooth path that pauses for 3 s in every 14 s so jitter can be measured
    const still = time % 14 > 11;
    if (!still) phase += TICK_MS / 1000;
    const camerasOk = usedCameras().every((name) => s.cameras[name].on);
    const tracked = camerasOk && !trackingStopped && !sim.forceLost && !(time % 27 > 24.5); // an occasional 2.5 s loss
    open += clamp((phase % 9 > 7 ? 0 : 1) - open, -0.1, 0.1);
    const dual = s.cameraMode === 'dual';
    const target = tracked ? {
      x: 450 + 100 * Math.sin(0.37 * phase) + gauss() * (dual ? 1.5 : 6), // depth: worse when estimated
      y: 200 * Math.sin(0.61 * phase + 1) + gauss() * 1.2,
      z: 500 + 120 * Math.sin(0.47 * phase + 2) + gauss() * 1.2,
    } : null;
    emit('hand', {
      t: Date.now(), tracked, stopped: trackingStopped, target, open: tracked ? open : null,
      confidence: tracked ? clamp(0.92 + gauss() * 0.02, 0, 1) : 0,
      depth: dual ? 'measured' : 'estimated',
    });

    if (still && tracked) stillSamples.push(target);
    else if (!still && stillSamples.length) {
      if (stillSamples.length > 20) {
        const variance = (key) => {
          const mean = stillSamples.reduce((sum, p) => sum + p[key], 0) / stillSamples.length;
          return stillSamples.reduce((sum, p) => sum + (p[key] - mean) ** 2, 0) / stillSamples.length;
        };
        lastJitter = Math.sqrt(variance('x') + variance('y') + variance('z'));
      }
      stillSamples = [];
    }

    // --- following: the commanded pose comes from the hand target; tracking lost = hold
    if (s.following) {
      let holding = !tracked;
      if (tracked) {
        try {
          Object.assign(commanded, inverse(target.x, target.y, target.z, 0), { gripper_rotate: 0, gripper: open * 100 });
        } catch { holding = true; } // hand target out of reach: hold as well
      }
      if (holding) Object.assign(commanded, reported);
      if (holding !== s.holding) {
        set({ holding });
        log(holding ? 'warn' : 'info', holding ? 'Tracking lost: arm holding position.' : 'Hand tracked again: following resumed.');
      }
    }

    // --- the arm: reported angles trail the commanded ones, rate-limited by speed
    if (s.connected) {
      if (s.torque && !s.estop) {
        const maxStep = (s.busy ? 150 : 30 + s.speed * 1.5) * TICK_MS / 1000;
        for (const joint of Object.keys(reported)) {
          const limit = joint === 'gripper' ? maxStep * 3 : maxStep;
          reported[joint] += clamp((commanded[joint] - reported[joint]) * 0.25, -limit, limit);
        }
      }
      emit('pose', { t: Date.now(), commanded: { ...commanded }, reported: { ...reported } });
    }

    if (ticks % 10 === 0) {
      const fps = (name, nominal) => (s.cameras[name].on ? nominal + gauss() * 0.4 : null);
      emit('stats', {
        t: Date.now(),
        fps: { front: fps('front', 30), overhead: dual ? fps('overhead', 28.5) : null },
        latencyMs: tracked ? (dual ? 84 : 71) + gauss() * 4 : null,
        jitterMm: lastJitter,
      });
    }
  }
  setInterval(tick, TICK_MS);

  return api;
}
