// Self-check for the stage logic. Run: node js/stage.check.mjs
import assert from 'node:assert/strict';
import { stageFor, POSES } from './stage.js';

const base = { connected: true, estop: false, busy: null, following: false, holding: false, homed: true, torque: true };
const cases = [
  [null, 0, 'upright-closed', 'off'],
  [{ ...base, connected: false }, 100, 'upright-closed', 'off'],
  [{ ...base, estop: true, following: true }, 100, 'upright-closed', 'estop'], // e-stop wins over following
  [{ ...base, busy: 'hard home' }, 0, 'upright-closed', 'busy'],
  [{ ...base, homed: false }, 100, 'upright-closed', 'idle'],
  [base, 100, 'high-open', 'idle'],
  [base, null, 'high-closed', 'idle'],
  [{ ...base, following: true }, 80, 'forward-open', 'live'],
  [{ ...base, following: true, holding: true }, 10, 'forward-closed', 'hold'],
];
for (const [s, grip, pose, mood] of cases) {
  const got = stageFor(s, grip);
  assert.equal(got.pose, pose, JSON.stringify(s));
  assert.equal(got.mood, mood, JSON.stringify(s));
  assert.ok(POSES.includes(got.pose));
}
console.log(`stage ok: ${cases.length} cases`);
