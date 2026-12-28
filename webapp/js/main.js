// UI wiring. All data and commands go through api.js; nothing here knows about the mock.
import { api } from './api.js';
import { forward } from './kinematics.js';
import { createArmView, createSpaceView } from './views3d.js';
import { drawCamera } from './camera-view.js';
import { stageFor } from './stage.js';
import { cursorTrail } from './dots.js';

const $ = (id) => document.getElementById(id);
let state = null;
let hand = null;
let grip = null; // reported gripper opening, percent

// The illustration follows the arm: pose and mood come from stage.js, CSS does the motion.
function renderStage() {
  const { pose, mood, caption } = stageFor(state, grip);
  $('stage').dataset.mood = mood;
  setText('stage-caption', caption);
  for (const img of $('stage').querySelectorAll('img')) img.dataset.on = String(img.dataset.pose === pose);
}

// --- log and notices ------------------------------------------------------------
function setNotice(text) {
  $('notice').textContent = text;
  $('notice').title = text; // the line is cut to fit the header; the full text is here and in the log
}
function addLog({ t, level, text }) {
  const li = document.createElement('li');
  li.dataset.level = level;
  li.textContent = `${new Date(t).toLocaleTimeString()}  ${level === 'info' ? '' : `${level.toUpperCase()}: `}${text}`;
  $('log').prepend(li);
  while ($('log').children.length > 60) $('log').lastChild.remove();
}
const busyButtons = new Set(); // clicked and still waiting for the backend; renderState keeps them that way
/** Send a command; a rejection is shown, never swallowed. With a button: it shows the wait (no double clicks). */
function run(label, promise, button, busyText) {
  setNotice('');
  if (button) {
    busyButtons.add(button);
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    const slow = setTimeout(() => { button.dataset.busyText = button.textContent = busyText; }, 100); // a fast reply never flickers
    promise.finally(() => {
      clearTimeout(slow);
      busyButtons.delete(button);
      button.removeAttribute('aria-busy');
      delete button.dataset.busyText;
      if (state) renderState(state); // puts the label and the disabled state back
    }).catch(() => {}); // the rejection itself is handled below
  }
  promise.catch((e) => {
    setNotice(`${label} failed: ${e.message}`);
    // a refusal with a code is the system working as designed (warn); anything else is a fault
    addLog({ t: Date.now(), level: e.code ? 'warn' : 'error', text: `${label} failed: ${e.message}` });
    if (state) renderState(state); // put controls back (for example the mode radio)
  });
}

// --- "area is clear" confirmation: inline, never a dialog, so STOP stays reachable ---
const CONFIRM_S = 15; // a stale confirmation must not linger
let pending = null;
let pendingTimer = 0;
let opener = null; // the button that asked, so focus can go back to it
function cancelConfirm() {
  clearInterval(pendingTimer);
  pending = null;
  if ($('confirm').hidden) return;
  $('confirm').hidden = true;
  if (opener && !opener.disabled && opener.isConnected) opener.focus();
  opener = null;
}
function askAreaClear(action, detail, send) {
  cancelConfirm();
  opener = document.activeElement;
  pending = send;
  let left = CONFIRM_S;
  $('confirm-text').textContent = `${detail} Check that nobody is within reach of the arm.`;
  $('confirm-yes').textContent = `The area is clear: ${action}`;
  setText('confirm-timer', `Expires in ${left} s`);
  $('confirm').hidden = false;
  $('confirm-no').focus(); // not the confirm button: a stray Enter must not move the arm
  pendingTimer = setInterval(() => {
    left -= 1;
    if (left > 0) { setText('confirm-timer', `Expires in ${left} s`); return; }
    cancelConfirm();
    const text = `Confirmation expired: press the button again to ${action}.`;
    setNotice(text);
    addLog({ t: Date.now(), level: 'warn', text });
  }, 1000);
}
$('confirm-no').onclick = cancelConfirm;
// Escape cancels a pending confirmation first; otherwise it closes the Simulator drawer.
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!$('confirm').hidden) { cancelConfirm(); return; }
  if (!$('sim').hidden) { $('sim-toggle').click(); $('sim-toggle').focus(); }
});
$('confirm-yes').onclick = () => {
  const send = pending;
  cancelConfirm();
  if (send) send({ areaClear: true });
};

// Hovering the arm plays the hand-drawn motion loop; it restarts from frame one each time.
const poses = $('stage').querySelector('.poses');
const motion = poses.querySelector('.motion');
const calm = matchMedia('(prefers-reduced-motion: reduce)');
poses.addEventListener('pointerenter', () => {
  if (calm.matches) return;
  motion.removeAttribute('src'); // an empty src would request the page itself
  motion.src = 'img/arm-motion.webp';
  poses.classList.add('playing');
});
poses.addEventListener('pointerleave', () => poses.classList.remove('playing'));

cursorTrail(); // the brand's dot field follows the pointer

// --- controls ---------------------------------------------------------------------
$('stop').onclick = () => { cancelConfirm(); run('STOP', api.stop()); };
$('connect').onclick = () => run('Connect', api.connect(), $('connect'), 'Connecting…');
$('release-estop').onclick = () => run('Release e-stop', api.releaseEstop());
$('hard-home').onclick = () => askAreaClear('run hard home',
  'Hard home moves the whole arm for about 38 seconds.', (ok) => run('Hard home', api.hardHome(ok)));
$('torque').onclick = () => run('Torque motors', api.torque());
$('free').onclick = () => askAreaClear('free the motors',
  'With the motors free the joints stop holding and the arm may sag.', (ok) => run('Free motors', api.free(ok)));
$('grip-open').onclick = () => askAreaClear('open the gripper',
  'The gripper will open.', (ok) => run('Open gripper', api.setGripper(100, ok)));
$('grip-close').onclick = () => askAreaClear('close the gripper',
  'The gripper will close.', (ok) => run('Close gripper', api.setGripper(0, ok)));
$('speed').oninput = () => { $('speed-out').textContent = `${$('speed').value} %`; };
$('speed').onchange = () => run('Set speed', api.setSpeed(Number($('speed').value)));
for (const radio of document.getElementsByName('mode')) {
  radio.onchange = () => run('Camera mode', api.setCameraMode(radio.value));
}
for (const name of ['front', 'overhead']) {
  $(`cam-${name}`).onclick = () => {
    const on = state.cameras[name].on;
    run(`${name} camera`, on ? api.cameraOff(name) : api.cameraOn(name), $(`cam-${name}`), on ? 'Turning off…' : 'Turning on…');
  };
}
$('calibrate').onclick = () => run('Camera calibration', api.calibrateCameras());
$('follow-start').onclick = () => askAreaClear('start following',
  'The arm will start moving to follow the operator\'s hand.', (ok) => run('Start following', api.startFollowing(ok)));
$('follow-stop').onclick = () => run('Stop following', api.stopFollowing());

if (api.sim) { // the mock's stand-ins for physical actions; a real backend has no api.sim
  $('sim-tag').hidden = $('sim-toggle').hidden = false;
  $('sim-toggle').onclick = () => {
    $('sim').hidden = !$('sim').hidden;
    $('sim-toggle').setAttribute('aria-expanded', String(!$('sim').hidden));
  };
  $('sim-estop').onclick = () => { cancelConfirm(); api.sim.pressEstop(); };
  $('sim-unpress').onclick = () => api.sim.releaseButton();
  $('sim-sticky').onchange = () => api.sim.setSticky($('sim-sticky').checked);
  $('sim-power').onclick = () => { api.sim.powerCycle(); $('sim-sticky').checked = false; };
  $('sim-lost').onchange = () => api.sim.setForceTrackingLost($('sim-lost').checked);
}

// --- state ------------------------------------------------------------------------
const STATE_LABEL = {
  disconnected: 'Disconnected', estop_latched: 'E-stop latched', not_homed: 'Not homed',
  ready: 'Ready', busy: 'Busy', following: 'Following',
};
const CHECK_LABEL = {
  connected: 'Connected to the RACU',
  estop_clear: 'E-stop released',
  homed: 'Hard home done',
  torque: 'Motors torqued',
  cameras_on: 'Camera(s) on',
  cameras_calibrated: 'Camera calibration done',
};
const progressText = (p, what) => `${what}: step ${p.step}${p.total ? ` of ${p.total}` : ''}. ${p.label}`; // the RACU gives no total
const setText = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; }; // no repeat announcements

let lastArmState = null;
function renderState(s) {
  if (lastArmState !== null && s.armState !== lastArmState) setNotice(''); // an old error no longer applies
  lastArmState = s.armState;
  state = s;
  const live = s.connected && !s.estop;
  let label = STATE_LABEL[s.armState];
  if (s.armState === 'busy') label += ` (${s.busy})`;
  if (s.following && s.holding) label = 'Following: tracking lost, arm holding position';
  setText('arm-state', `Arm state: ${label}`);
  $('arm-state').dataset.state = s.following && s.holding ? 'holding' : s.armState;

  $('estop-banner').hidden = !(s.connected && s.estop);
  $('connect').disabled = s.connected;
  $('connect').textContent = s.connected ? 'Connected to the RACU' : 'Connect to the RACU';
  $('hard-home').disabled = !live || !!s.busy || s.following;
  $('torque').disabled = !live || !!s.busy || s.torque;
  $('free').disabled = !live || !!s.busy || !s.torque || s.following;
  $('speed').disabled = !live;
  $('grip-open').disabled = $('grip-close').disabled = !live || !!s.busy || !s.homed || !s.torque || s.following;
  setText('arm-hint', !s.connected ? 'Connect to the RACU (the arm\'s control unit, on the serial cable) to use these.'
    : s.estop ? 'E-stop is latched: the RACU ignores commands.'
    : s.busy ? `Busy: ${s.busy}. STOP interrupts it.`
    : !s.homed ? 'Not homed: hard home before using the gripper or following.'
    : !s.torque ? 'Motors are free: torque them before using the gripper or following.'
    : s.following ? 'While following, the gripper is driven by the hand. Stop following to home, free the motors or change cameras.' : '');
  $('home-progress').hidden = !s.progress;
  if (s.progress) setText('home-progress', progressText(s.progress, 'Hard home'));
  if ($('speed') !== document.activeElement) {
    $('speed').value = s.speed;
    $('speed-out').textContent = `${s.speed} %`;
  }

  const dual = s.cameraMode === 'dual';
  for (const radio of document.getElementsByName('mode')) {
    radio.checked = radio.value === s.cameraMode;
    radio.disabled = s.following;
  }
  for (const name of ['front', 'overhead']) {
    const cam = s.cameras[name];
    $(`cam-${name}`).textContent = `${name === 'front' ? 'Front' : 'Overhead'}: turn ${cam.on ? 'off' : 'on'}`;
    $(`cam-${name}`).dataset.on = String(cam.on); // visual "on" marker only; the label already says the state
    $(`cam-${name}`).disabled = s.following; // a camera going off mid-follow would take away the hand target
    $(`cs-${name}`).dataset.on = String(cam.on);
    $(`cs-${name}`).dataset.cal = cam.calibrated ? 'calibrated' : 'not calibrated';
    if (!cam.on) $(`cs-${name}`).textContent = 'off'; // do not wait for the next stats event, which may never come
  }
  if (!dual) $('cam-overhead').disabled = true;
  $('fig-overhead').hidden = !dual;
  $('single-note').hidden = dual;
  $('calibrate').disabled = s.following || !!s.calibration || !s.followChecks.cameras_on;
  $('cal-progress').hidden = !s.calibration;
  if (s.calibration) setText('cal-progress', progressText(s.calibration, 'Camera calibration'));

  const missing = Object.values(s.followChecks).filter((ok) => !ok).length;
  const next = Object.entries(s.followChecks).find(([, ok]) => !ok)?.[0];
  $('checklist').replaceChildren(...Object.entries(s.followChecks).map(([key, ok], i) => {
    const li = document.createElement('li');
    li.dataset.ok = String(ok);
    li.dataset.next = String(key === next); // the rail pulses on the step to do next
    const n = Object.assign(document.createElement('span'), { className: 'n', textContent: String(i + 1).padStart(2, '0') });
    const status = Object.assign(document.createElement('span'), { className: 'vh', textContent: ok ? 'Done: ' : 'Missing: ' }); // words, not colour alone
    li.append(n, status, CHECK_LABEL[key] ?? key);
    return li;
  }));
  setText('stage-speed', String(s.speed));
  renderStage();
  $('follow-start').disabled = missing > 0 || s.following || !!s.busy;
  $('follow-stop').disabled = !s.following;
  setText('follow-status', s.following
    ? (s.holding ? 'Tracking lost: the arm is holding position until the hand is seen again.' : 'Following the hand target.')
    : missing ? `Needs ${missing} more step${missing > 1 ? 's' : ''} from the rail above.` : 'Ready to start.');

  setText('pose-note', !s.connected ? 'No pose: not connected.'
    : !s.homed ? 'Not homed: reported angles may not match the real arm.' : '');
  setText('arm-caption', !s.connected ? 'no pose yet' : !s.homed ? 'not homed, may be wrong' : '');
  setText('space-caption', s.followChecks.cameras_calibrated ? '' : 'camera positions unknown until camera calibration');
  spaceView?.setScene(s);
  for (const b of busyButtons) { b.disabled = true; if (b.dataset.busyText) b.textContent = b.dataset.busyText; }
}

// --- live data ----------------------------------------------------------------------
const JOINT_ROWS = [['base', 'Base'], ['shoulder', 'Shoulder'], ['elbow', 'Elbow'], ['wrist', 'Wrist pitch'],
  ['gripper_rotate', 'Gripper rotate'], ['gripper', 'Gripper (% open)']];
$('joints').innerHTML = JOINT_ROWS.map(([key, name]) =>
  `<tr><th scope="row">${name}</th><td id="jc-${key}">–</td><td id="jr-${key}">–</td></tr>`).join('');
const num = (value, digits = 1) => (value == null ? '–' : value.toFixed(digits).replace(/^-(0\.?0*)$/, '$1')); // no "-0.0"

function renderPose(pose) {
  for (const [key] of JOINT_ROWS) {
    $(`jc-${key}`).textContent = num(pose.commanded[key]);
    $(`jr-${key}`).textContent = num(pose.reported[key]);
  }
  armView?.set(pose.commanded, pose.reported);
  grip = pose.reported.gripper;
  setText('stage-grip', num(grip, 0));
  setText('stage-tool', pose.reported.shoulder == null ? '–' : forward(pose.reported).map((v) => v.toFixed(0)).join(' · '));
  renderStage();
}
function renderHand(h) {
  hand = h;
  $('st-x').textContent = num(h.target?.x, 0);
  $('st-y').textContent = num(h.target?.y, 0);
  $('st-z').textContent = num(h.target?.z, 0);
  // Amber only when it matters: tracking lost while the cameras are running or the arm is following.
  const running = !!state && (state.following || state.followChecks.cameras_on);
  const status = h.tracked ? 'tracked' : h.stopped ? 'stopped' : running ? 'lost' : 'idle';
  $('st-conf').textContent = status === 'idle' ? 'confidence –' : `confidence ${num(h.confidence, 2)}`;
  setText('st-track', { tracked: 'tracked', stopped: 'TRACKING STOPPED (power cycle: hard home to resume)',
    lost: 'TRACKING LOST', idle: 'no data' }[status]);
  $('st-track').dataset.ok = { tracked: 'true', idle: 'idle' }[status] ?? 'false';
  spaceView?.setHand(h);
}
function renderStats(st) {
  $('st-latency').textContent = num(st.latencyMs, 0);
  $('st-jitter').textContent = num(st.jitterMm, 2);
  for (const name of ['front', 'overhead']) {
    const el = $(`cs-${name}`);
    el.textContent = el.dataset.on === 'true' ? `${num(st.fps[name])} FPS, ${el.dataset.cal}` : 'off';
  }
}

// --- 3D views (the rest of the app must work without WebGL) ---------------------------
let armView = null;
let spaceView = null;
try {
  armView = createArmView($('arm-view'));
  spaceView = createSpaceView($('space-view'));
  // The 3D model must agree with the kinematics the backend uses.
  const example = { base: 45, shoulder: 30, elbow: 30, wrist: -45 };
  const off = Math.max(...armView.toolPoint(example).map((v, i) => Math.abs(v - forward(example)[i])));
  if (off > 0.1) console.error(`3D arm model disagrees with forward kinematics by ${off.toFixed(2)} mm`);
  armView.toolPoint({ base: 0, shoulder: 60, elbow: -100, wrist: -20 }); // a resting pose until the first pose event
} catch (e) {
  console.error(e);
  for (const id of ['arm-view', 'space-view']) $(id).textContent = '3D view unavailable (WebGL could not start). The joint table still shows the pose.';
}

api.on('log', addLog);
api.on('state', renderState);
api.on('pose', renderPose);
api.on('hand', renderHand);
api.on('stats', renderStats);

(function frame() {
  armView?.render();
  spaceView?.render();
  drawCamera($('cv-front'), 'front', state, hand);
  drawCamera($('cv-overhead'), 'overhead', state, hand);
  requestAnimationFrame(frame);
})();
