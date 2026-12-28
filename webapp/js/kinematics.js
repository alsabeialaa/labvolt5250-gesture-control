// JS port of labvolt5250/kinematics.py. Keep the two in step: same link lengths,
// same geometric angle convention (tool pitch = shoulder + elbow + wrist), mm and degrees.
// Links: [base height, upper arm, forearm, gripper, radial offset], as in the Python library.
export const OSRI_LINKS = [384.0, 360.4, 228.5, 165.4, 3.0];       // OSRI Matlab library: the default
export const PAPER_2014_LINKS = [380.0, 380.0, 230.0, 150.0, 0.0]; // Al-Tameemi & Hadi 2014, Table 1
export const [BASE_HEIGHT, UPPER_ARM, FOREARM, GRIPPER, OFFSET] = OSRI_LINKS;

const rad = (d) => (d * Math.PI) / 180;
const deg = (r) => (r * 180) / Math.PI;

/** Tool point [x, y, z] in mm for {base, shoulder, elbow, wrist} in degrees. */
export function forward(a, links = OSRI_LINKS) {
  const [h, a2, a3, d5, c] = links;
  const s = rad(a.shoulder);
  const se = s + rad(a.elbow);
  const sew = se + rad(a.wrist);
  const r = c + a2 * Math.cos(s) + a3 * Math.cos(se) + d5 * Math.cos(sew);
  const z = h + a2 * Math.sin(s) + a3 * Math.sin(se) + d5 * Math.sin(sew);
  const b = rad(a.base);
  return [r * Math.cos(b), r * Math.sin(b), z];
}

/** Joint angles that put the tool point at (x, y, z) mm with the tool `pitch` degrees
 *  above horizontal. Throws RangeError if the point cannot be reached at that pitch. */
export function inverse(x, y, z, pitch, elbowUp = true, links = OSRI_LINKS) {
  const [h, a2, a3, d5, c] = links;
  const p = rad(pitch);
  const rw = Math.hypot(x, y) - c - d5 * Math.cos(p);
  const zw = z - h - d5 * Math.sin(p);
  const cosElbow = (rw * rw + zw * zw - a2 ** 2 - a3 ** 2) / (2 * a2 * a3);
  if (!(cosElbow >= -1 && cosElbow <= 1)) { // also catches NaN
    throw new RangeError(`(${x}, ${y}, ${z}) mm is out of reach at pitch ${pitch} deg`);
  }
  const e = elbowUp ? -Math.acos(cosElbow) : Math.acos(cosElbow);
  const s = Math.atan2(zw, rw) - Math.atan2(a3 * Math.sin(e), a2 + a3 * Math.cos(e));
  return { base: deg(Math.atan2(y, x)), shoulder: deg(s), elbow: deg(e), wrist: deg(p - s - e) };
}
