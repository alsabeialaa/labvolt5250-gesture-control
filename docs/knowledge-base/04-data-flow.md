# 04 — Data flow: camera frame → motor command

Interactive version: [diagrams/dataflow.html](diagrams/dataflow.html).

```mermaid
flowchart TD
  A["Camera frame<br/>BGR, W×H px"] -->|"cv2.flip(·,1) mirror"| B["Mirrored frame"]
  B -->|"cvtColor BGR→RGB"| C["hands.process(rgb)"]
  C --> D["21 landmarks<br/>normalised x,y ∈ [0,1]"]
  D -->|"× (W,H), int()"| E["Pixels: wrist(0), thumb tip(4),<br/>index tip(8), middle MCP(9)"]
  E --> F["claw = |thumb − index| px<br/>size = |wrist − MCP9| px"]
  E --> G["dx = wrist.x − home_x<br/>dy = wrist.y − home_y"]
  F --> H["z_factor = home_size / size"]
  G & H & F --> Q[("queue: (dx, dy, z_factor, claw)")]
  Q --> I["translate_pixels_to_mm<br/>y = −dx·k, z = 200 − dy·k, x = 350·z_factor<br/>k = 400/300 mm/px"]
  I --> J["solve_ik(x,y,z)<br/>base, shoulder, elbow; wrist=0, grip_rot=0"]
  F -->|"claw > 50 px ?"| K["gripper_open 1 / 0"]
  J & K --> L["degrees → RACU ints (OSRI Eqs 1–5)"]
  L --> M["'run 50 0 G GR W E S B 0 0 1\\r'<br/>9600 8N1 → RACU"]
  M --> N["RACU PID → servo motors"]
```

## Stage by stage

**Term:** a *landmark* is one of the 21 keypoints MediaPipe puts on a hand (wrist = 0, thumb tip = 4, index tip = 8, middle-finger knuckle "MCP" = 9). MediaPipe returns `x, y` as fractions of image width and height, plus a relative `z`.

| # | Stage | Code | Input → output | Units |
|---|---|---|---|---|
| 1 | Capture | `tracker.cap.read()` `main_integration.py:89` | → BGR frame | px |
| 2 | Mirror | `cv2.flip(frame, 1)` `:93` | so the screen behaves like a mirror | — |
| 3 | Detect | `tracker.hands.process(rgb)` `:96` | max 1 hand, detection/tracking confidence 0.7 (`vision_tracker.py:13-17`) | normalised |
| 4 | To pixels | `:110-113` | `int(lm.x*w), int(lm.y*h)` | px |
| 5 | Features | `:115-116` | `claw_dist` = thumb–index distance; `current_z_dist` = wrist–MCP9 distance (hand size) | px |
| 6 | Calibrate (key `c`) | `:119-124` | stores `home_x, home_y` = wrist px and `home_z_dist` = hand size | px |
| 7 | Relative motion | `:127-129` | `dx, dy` px from home; `z_factor = home_size / size` (> 1 means the hand moved away) | px, ratio |
| 8 | Hand-off | `:134-139` | drop stale item, `put` newest | — |
| 9 | Pixels → mm | `mapping.py:23-39` | `y = 0 − dx·1.333`; `z = 200 − dy·1.333`; `x = 350·z_factor` | mm |
| 10 | IK | `mapping.py:41-76` | base = atan2(y,x); planar 2-link law of cosines, L1 = L2 = 300 | deg |
| 11 | Gripper | `main_integration.py:40` | `1 if claw > 50 else 0` | flag |
| 12 | Deg → RACU | `robot_driver.py:166-174` | OSRI linear maps ([02](02-hardware-5250-arm.md) §5) | counts |
| 13 | Serial | `robot_driver.py:178-180` | `run 50 0 {grip} {grip_rot} {wrist} {elbow} {shoulder} {base} 0 0 1` + CR | ASCII |

### Axis conventions as coded

| Camera (mirrored image) | Robot | Sign |
|---|---|---|
| hand right on screen (+dx) | robot −Y | inverted ("mirror you naturally") |
| hand up on screen (−dy) | robot +Z | inverted (pixel y points down) |
| hand farther away (z_factor ↑) | robot +X (reach) | scales home x = 350 mm |

The image is already flipped at stage 2 and then Y is inverted again at stage 9. Whether the result feels like a mirror or a copy has to be checked with the arm [05 C-5].

### The depth model

`z_factor` uses the wrist-to-MCP9 length as a ruler. Apparent size ∝ 1/distance under a pinhole camera model, so `home_size/size ≈ distance/home_distance`. Limits:
- Tilting or rotating the hand changes the ruler length with no change in distance.
- `x = 350 · z_factor` is **multiplicative**: a 10 % size change moves reach by 35 mm. That's not tied to any physical calibration.

## Measured outputs of the pure maths (run 2026-11-10, no hardware)

| Hand input (dx, dy, z_factor) | Target mm (x, y, z) | IK degrees (base, shoulder, elbow) |
|---|---|---|
| home (0, 0, 1.0) | (350, 0, 200) | (0.0, 77.5, 95.6) |
| 150 px right (150, 0, 1.0) | (350, −200, 200) | (−29.7, 67.8, 82.8) |
| 150 px up (0, −150, 1.0) | (350, 0, 400) | (0.0, 76.5, 55.3) |
| 150 px down (0, 150, 1.0) | (350, 0, 0) | (0.0, 54.3, 108.6) |
| farther (0, 0, 1.3) | (455, 0, 200) | (0.0, 57.8, 68.1) |
| nearer (0, 0, 0.7) | (245, 0, 200) | (0.0, 97.4, 116.4) |
| `solve_ik(0,0,0)` | — | **raises ZeroDivisionError** |

What this shows: the hard-home pose (shoulder 105°, elbow 0°) is far from the IK pose for the calibrated hand. The z = 200 mm "home height" is measured from the shoulder pivot, because the IK has no base-height offset. Whether that matches the real arm is unknown.

## Timing (not measured yet)

The whole path is unmeasured: camera FPS, MediaPipe time per frame, queue wait, serial write (≈ 40 chars at 9600 baud ≈ 42 ms), and RACU move time until its reply. The proposal asks for response-time measurement, so this needs instrumentation (Phase 4).
