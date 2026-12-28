---
status: accepted
date: 2026-11-10
---

# Two orthogonal cameras for real depth, with single-camera mode kept

Depth is measured, not guessed. A **front camera** (the laptop's built-in webcam) faces the operator and gives the hand's left/right and up/down. An **overhead camera** above the operator's head looks down and gives the hand's distance from the front camera. This replaces the current method, which infers depth from how big the hand looks (`z_factor`). That method is relative, drifts when the hand tilts, and has no millimetre scale. **Single-camera mode** stays as a selectable mode, for setups with one camera.

## Considered options

- Hand-size depth from one camera (current code): no extra hardware, but not a real measurement.
- MediaPipe's per-landmark `z` or world landmarks from one camera: these are model estimates, still relative to the hand.
- A stereo pair (two cameras side by side) or a depth camera: true 3D, but needs hardware the project doesn't have.

## Consequences

- Each camera needs its own calibration (lens and pixel-to-mm), plus a shared frame between them.
- The two cameras must be time-aligned. Their frames are captured at slightly different moments.
- Both cameras see the left/right axis, which gives a built-in cross-check.
- A prototype already exists (`legacy/2026-old-folder/two camera test 014062026.py`, June 2026). It locates both cameras from one shared ChArUco board, then **triangulates** the wrist in 3D with `cv2.triangulatePoints`. This uses both views for every axis instead of a fixed axis split. Its lens parameters are assumed values, not calibrated ones.
