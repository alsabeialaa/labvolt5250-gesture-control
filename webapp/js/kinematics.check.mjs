// Self-check for the kinematics port. Run: node js/kinematics.check.mjs
import assert from 'node:assert/strict';
import { forward, inverse, PAPER_2014_LINKS } from './kinematics.js';

const near = (a, b, tol, what) => assert.ok(Math.abs(a - b) <= tol, `${what}: ${a} vs ${b}`);

// The published worked example the Python tests use (it is for the 2014 paper's link lengths).
const example = { base: 45, shoulder: 30, elbow: 30, wrist: -45 };
const tool = forward(example, PAPER_2014_LINKS);
[416.5, 416.5, 808.0].forEach((want, i) => near(tool[i], want, 0.1, `forward xyz[${i}]`));

// inverse() must undo forward() (elbow 30 is the elbow-down branch; pitch = 30 + 30 - 45).
const back = inverse(...tool, 15, false, PAPER_2014_LINKS);
for (const joint of Object.keys(example)) near(back[joint], example[joint], 1e-6, `inverse ${joint}`);

assert.throws(() => inverse(2000, 0, 380, 0), RangeError);

// The default (OSRI) links, with the 3 mm radial offset, must round-trip too.
const osri = forward(example);
const back2 = inverse(...osri, 15, false);
for (const joint of Object.keys(example)) near(back2[joint], example[joint], 1e-6, `inverse (OSRI) ${joint}`);

console.log(`kinematics ok: forward(45, 30, 30, -45) = (${tool.map((v) => v.toFixed(1)).join(', ')}) mm`);
