// The dot field: the project's particle motif (docs/brand.md). Brand hues, brightened,
// with a little hue jitter so the field shimmers like a point cloud.
// Used by the cursor trail (below) and the camera loading swarm (camera-view.js).
export const DOT_COLOURS = ['#0252B4', '#2F7AD8', '#4D8FE6', '#8CC0FF', '#C9E0FF', '#F8AD2B', '#FFD27A', '#F8F8F8'];
// Mostly blues; amber and white are sparks.
const WEIGHTS = [3, 4, 4, 3, 1, 1.2, 0.8, 0.6];
const TOTAL = WEIGHTS.reduce((a, b) => a + b);
export function dotColour(r = Math.random()) {
  let x = r * TOTAL;
  for (let i = 0; i < WEIGHTS.length; i++) if ((x -= WEIGHTS[i]) < 0) return DOT_COLOURS[i];
  return DOT_COLOURS[0];
}

const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Dots that spill from the mouse pointer and fade. One fixed canvas over the page; clicks pass through. */
export function cursorTrail() {
  if (calm() || matchMedia('(pointer: coarse)').matches) return;
  const c = Object.assign(document.createElement('canvas'), { className: 'trail' });
  c.setAttribute('aria-hidden', 'true');
  document.body.append(c);
  const g = c.getContext('2d');
  const dots = [];
  let last = null;
  const fit = () => { c.width = innerWidth * devicePixelRatio; c.height = innerHeight * devicePixelRatio; };
  fit();
  addEventListener('resize', fit);
  addEventListener('pointermove', (e) => {
    const p = { x: e.clientX, y: e.clientY };
    const steps = last ? Math.min(6, Math.ceil(Math.hypot(p.x - last.x, p.y - last.y) / 6)) : 1;
    for (let i = 0; i < steps; i++) {
      const t = (i + 1) / steps;
      const x = last ? last.x + (p.x - last.x) * t : p.x;
      const y = last ? last.y + (p.y - last.y) * t : p.y;
      for (let k = 0; k < 2; k++) {
        dots.push({ x: x + (Math.random() - 0.5) * 8, y: y + (Math.random() - 0.5) * 8,
          vx: (Math.random() - 0.5) * 0.5, vy: (Math.random() - 0.5) * 0.5 + 0.15,
          r: 0.8 + Math.random() * 1.7, life: 0, max: 420 + Math.random() * 500, colour: dotColour() });
      }
    }
    last = p;
    if (dots.length > 600) dots.splice(0, dots.length - 600);
    if (!running) { running = true; prev = performance.now(); requestAnimationFrame(frame); }
  }, { passive: true });
  let prev = performance.now();
  let running = false; // the loop sleeps while no dots are left, and wakes on the next pointer move
  function frame(now) {
    const dt = Math.min(50, now - prev);
    prev = now;
    g.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    g.clearRect(0, 0, innerWidth, innerHeight);
    for (let i = dots.length - 1; i >= 0; i--) {
      const d = dots[i];
      d.life += dt;
      if (d.life > d.max) { dots.splice(i, 1); continue; }
      d.x += d.vx * dt * 0.06; d.y += d.vy * dt * 0.06;
      const fade = 1 - d.life / d.max;
      g.globalAlpha = fade * 0.9;
      g.fillStyle = d.colour;
      g.beginPath(); g.arc(d.x, d.y, d.r * (0.4 + 0.6 * fade), 0, 2 * Math.PI); g.fill();
    }
    g.globalAlpha = 1;
    if (dots.length) requestAnimationFrame(frame);
    else { running = false; g.clearRect(0, 0, innerWidth, innerHeight); }
  }
}

// --- the swarm: a field of dots flowing in waves, like a flock of drones ------------------
const SWARM = Array.from({ length: 520 }, () => ({
  u: Math.random(), v: (Math.random() - 0.5) * 2, phase: Math.random() * Math.PI * 2,
  speed: 0.6 + Math.random() * 0.8, r: 0.6 + Math.random() * 1.6, colour: dotColour(),
}));

/**
 * Draw the swarm on a 2D context. t: seconds since it started. strength 0..1 fades it in or out.
 * The dots ride two travelling waves; their spread breathes so the flock folds and opens.
 */
export function drawSwarm(g, W, H, t, strength = 1) {
  const time = calm() ? 0 : t;
  for (const d of SWARM) {
    const u = (d.u + time * 0.045 * d.speed) % 1;
    const x = u * W * 1.1 - W * 0.05;
    const wave = Math.sin(u * 6.5 + time * 1.6 + d.phase * 0.15) * 0.22 + Math.sin(u * 2.2 - time * 0.9) * 0.12;
    const spread = 0.1 + 0.08 * Math.sin(time * 0.8 + u * 4);
    const y = H * (0.5 + wave + d.v * spread + 0.015 * Math.sin(time * 3 + d.phase));
    g.globalAlpha = strength * (0.35 + 0.65 * Math.abs(Math.sin(d.phase + time * 2 * d.speed)));
    g.fillStyle = d.colour;
    g.beginPath(); g.arc(x, y, d.r * (W / 640) * 1.6, 0, 2 * Math.PI); g.fill();
  }
  g.globalAlpha = 1;
}
