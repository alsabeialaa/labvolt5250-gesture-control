# Architecture

The current design (2026-11-17). The original single-camera prototype is described in `knowledge-base/03-software-architecture.md` and is kept only for reference.

## Data flow

```mermaid
flowchart LR
  F[Front camera] --> HF[HandCamera thread<br/>MediaPipe]
  O[Overhead camera] --> HO[HandCamera thread<br/>MediaPipe]
  HF -- "Sample(t, pixel, pinch)" --> L[locate<br/>pair by time, undistort,<br/>triangulate, check error]
  HO -- "Sample(t, pixel, pinch)" --> L
  C[(calibration/*.npz<br/>lens parameters)] --> L
  L -- "hand xyz, mm" --> FO[Follower<br/>One-Euro filter, offset from start,<br/>workspace clamp, deadband, rate limit]
  FO -- "tool xyz + pitch" --> IK[kinematics.inverse<br/>+ geometric_to_racu]
  IK -- "joint degrees" --> A[Arm.move_to<br/>limit check, deg to counts]
  A -- "run 50 0 ... 0 1" --> R[RACU over RS-232]
```

## Modules

| Module | Responsibility | Depends on | Tests |
|---|---|---|---|
| `labvolt5250/units.py` | Degrees ↔ RACU counts (OSRI Eqs. 1-5); gripper scale | — | `test_units.py` |
| `labvolt5250/protocol.py` | Build the `run` command; classify reply lines | units | `test_protocol.py` |
| `labvolt5250/arm.py` | `Arm`: every RACU command, with reply checking, time-outs, limits and a lock | protocol, units, kinematics | `test_arm.py` (fake serial port) |
| `labvolt5250/kinematics.py` | Forward and inverse kinematics; RACU absolute angles ↔ joint-relative angles | — | `test_kinematics.py` |
| `filters.py` | One-Euro filter | — | `test_filters.py` |
| `vision3d.py` | ChArUco detection, lens calibration, camera pose, triangulation | OpenCV | `test_vision3d.py` (rendered boards) |
| `hand_tracking.py` | One thread per camera: timestamped MediaPipe samples; time pairing | OpenCV, MediaPipe | `test_hand_tracking.py` |
| `following.py` | `Follower`: hand positions in, safe arm commands out | kinematics, filters | `test_following.py` (fake arm) |
| `follow.py` | Main program and `locate()` | all of the above | `test_follow.py` |
| `calibrate_camera.py` | Lens calibration tool | vision3d | — (needs a camera) |
| `settings.py` | Values for this setup | — | — |
| `webapp/` | Browser UI on a simulated backend | three.js (vendored) | `kinematics.check.mjs` |

The library (`labvolt5250/`) has no dependency on anything outside it except pyserial, so it can be installed and used on its own (ADR-0004).

## Threads

- One **camera thread** per camera. Each grabs a frame, timestamps it on arrival, runs MediaPipe, and keeps only the newest result. Cameras never wait for each other or for the arm.
- The **main thread** reads the newest result from each camera, combines them, and calls `Follower.update`. That sends at most one command every 0.2 s and does not wait for the move to finish.
- `Arm` holds a lock around each command-and-reply exchange, so two threads can never interleave on the serial line. `stop()` deliberately bypasses the lock so it works mid-move.

This replaces the original design's queue and worker thread, which could hang on shutdown and let two threads write to the port at once.

## Safety layers, in order

1. `Follower` clamps every target into `settings.WORKSPACE`, and holds still on tracking loss, out-of-reach targets and refused moves.
2. `kinematics.inverse` raises instead of guessing when a point cannot be reached.
3. `Arm.move_to` refuses any angle outside `settings.LIMITS` and sends nothing; with no limits configured it refuses to move at all.
4. Every RACU reply is checked: a latched e-stop, busy, error or limit-switch reply raises an exception.
5. `follow.py` sends `stop` on every exit, including after an error.
6. The physical emergency-stop button, which overrides all software.

## Decisions

See `docs/adr/`. The ones that shape this design: 0002 (two cameras), 0004 (separate library), 0005 (the wrist is driven).
