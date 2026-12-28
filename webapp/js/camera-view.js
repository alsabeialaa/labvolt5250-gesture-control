// Placeholder camera picture: a synthetic hand skeleton drawn where the hand target is.
// The real app replaces each <canvas> with the backend's video stream (see ../README.md).
import { drawSwarm } from './dots.js';

const FINGER_LENGTH = [0.7, 1, 1.1, 1, 0.8];
// Until a camera's first picture arrives, its box shows the dot swarm, which then dissolves into
// the picture. The mock has no real frames, so it stands in a fixed wait; a real backend should
// call cameraReady(name) on the first frame instead.
const MOCK_FIRST_FRAME_S = 2.2;
const REVEAL_S = 0.6;
const onSince = {};
const readyAt = {};
export function cameraReady(name) { readyAt[name] ??= performance.now(); }

const drawnOff = {};
// Drawing is done in a fixed 640x360 frame, scaled to the box's real pixels so text stays sharp.
const W = 640, H = 360;
const FONT = 'Outfit, Segoe UI, sans-serif';
function fit(canvas, name) {
  const w = Math.round(canvas.clientWidth * devicePixelRatio);
  if (!w || canvas.width === w) return;
  canvas.width = w;
  canvas.height = Math.round((w * H) / W);
  drawnOff[name] = false; // resizing cleared it
}
// Text keeps the same size on screen whatever the box size: `size` is in CSS pixels.
const font = (canvas, size, weight = 400) => `${weight} ${(size * W) / (canvas.clientWidth || W)}px ${FONT}`;
const context = (canvas) => {
  const g = canvas.getContext('2d');
  g.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
  return g;
};

export function drawCamera(canvas, name, state, hand) {
  fit(canvas, name);
  const on = !!state?.cameras[name].on;
  if (!on && drawnOff[name]) return; // an off camera looks the same every frame: draw it once
  drawnOff[name] = !on;
  if (!on) { delete onSince[name]; delete readyAt[name]; }
  drawPicture(canvas, name, state, hand);
  if (!on) return;
  const now = performance.now();
  onSince[name] ??= now;
  if (now - onSince[name] > MOCK_FIRST_FRAME_S * 1000) cameraReady(name);
  const reveal = readyAt[name] ? Math.min(1, (now - readyAt[name]) / (REVEAL_S * 1000)) : 0;
  if (reveal >= 1) return;
  const g = context(canvas);
  g.fillStyle = `rgba(12, 3, 6, ${1 - reveal})`; // the picture fades in as the swarm dissolves
  g.fillRect(0, 0, W, H);
  drawSwarm(g, W, H, (now - onSince[name]) / 1000, 1 - reveal);
  if (!reveal) {
    g.font = font(canvas, 13, 600);
    g.textAlign = 'center';
    g.fillStyle = 'rgba(201, 224, 255, 0.85)';
    g.fillText('Waiting for the first picture', W / 2, H - 18);
  }
}

function drawPicture(canvas, name, state, hand) {
  const g = context(canvas);
  g.fillStyle = '#0C0306';
  g.fillRect(0, 0, W, H);
  g.font = font(canvas, 13);
  g.textAlign = 'center';
  g.fillStyle = '#8F8C8D';
  if (!state || !state.cameras[name].on) { g.fillText('Camera off: turn it on under Cameras', W / 2, H / 2); return; }

  g.strokeStyle = '#1E1B1C';
  g.lineWidth = 1;
  g.beginPath();
  for (let x = 80; x < W; x += 80) { g.moveTo(x, 0); g.lineTo(x, H); }
  for (let y = 60; y < H; y += 60) { g.moveTo(0, y); g.lineTo(W, y); }
  g.stroke();
  g.textAlign = 'left';
  g.fillText('Simulated picture', 12, H - 12);
  g.textAlign = 'center';
  if (!hand || !hand.tracked) { g.fillText('No hand detected', W / 2, H / 2); return; }

  // Front camera sees left/right and up/down; overhead camera sees left/right and depth.
  const ws = state.workspace;
  const unit = (value, i) => (value - ws.min[i]) / (ws.max[i] - ws.min[i]);
  const u = 1 - unit(hand.target.y, 1);
  const v = name === 'front' ? 1 - unit(hand.target.z, 2) : unit(hand.target.x, 0);
  const size = 44;
  const wrist = [W * (0.2 + 0.6 * u), H * (0.25 + 0.5 * v) + size];
  g.strokeStyle = g.fillStyle = '#4D8FE6'; // live data is signal blue
  g.lineWidth = 2;
  FINGER_LENGTH.forEach((length, i) => {
    const angle = ((-50 + i * 25) * Math.PI) / 180; // fan of five fingers, measured from straight up
    const dir = [Math.sin(angle), -Math.cos(angle)];
    const segment = (size * length * (0.3 + 0.7 * hand.open)) / 3; // fingers shorten as the hand closes
    const joints = [wrist];
    for (let k = 0; k < 4; k++) {
      const reach = k === 0 ? size * 0.9 : segment;
      const from = joints[joints.length - 1];
      joints.push([from[0] + dir[0] * reach, from[1] + dir[1] * reach]);
    }
    g.beginPath();
    joints.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y)));
    g.stroke();
    joints.forEach(([x, y]) => { g.beginPath(); g.arc(x, y, 3.5, 0, 2 * Math.PI); g.fill(); });
  });
}
