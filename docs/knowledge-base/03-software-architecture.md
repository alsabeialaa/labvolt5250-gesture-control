# 03 — Software architecture

601 lines of Python in four files. No package, tests or config files.

Interactive diagrams (open in a browser): [architecture](diagrams/architecture.html) · [thread/queue sequence](diagrams/thread-queue-sequence.html) · [data flow](diagrams/dataflow.html). Their sources are the `.json` files next to them.

## Module map

```mermaid
flowchart LR
  subgraph main_integration.py
    MAIN["main()<br/>camera loop (main thread)"]
    WORKER["robot_worker()<br/>daemon thread"]
    Q[("data_queue<br/>Queue(maxsize=1)")]
  end
  VT["vision_tracker.py<br/>VisionTracker"]
  KB["mapping.py<br/>KinematicsBrain"]
  RA["robot_driver.py<br/>RobotArm"]
  CAM[/"USB webcam"/]
  RACU[/"RACU (RS-232, COM5)"/]

  CAM --> VT
  MAIN -- "uses .cap, .hands,<br/>.calculate_distance, home_*" --> VT
  MAIN -- "(dx, dy, z_factor, claw)" --> Q --> WORKER
  WORKER --> KB
  WORKER --> RA
  MAIN -- "connect, release_emergency,<br/>smart_home, disconnect" --> RA
  RA --> RACU
```

| Module | Public surface | External deps | Side effects |
|---|---|---|---|
| `vision_tracker.VisionTracker` | `__init__(camera_index=None)`, `calculate_distance(p1,p2)`, `run_vision_loop()`; attrs `cap, hands, mp_hands, mp_drawing, home_x, home_y, home_z_dist, is_calibrated` | cv2, mediapipe (`mp.solutions.hands`, `drawing_utils`), numpy | **Opens a camera in the constructor** (tries indices 0–3) |
| `mapping.KinematicsBrain` | `translate_pixels_to_mm(dx,dy,zf)`, `solve_ik(x,y,z)` → dict or `None` | math | none (pure) |
| `robot_driver.RobotArm` | `connect, send_command, release_emergency, free_motors, torque_motors, calibrate, smart_home, get_position_degrees, go_to_position_degrees, go_to_racu_position, disconnect` | pyserial | Serial I/O; **moves the arm** |
| `main_integration` | `robot_worker(arm, brain)`, `main()`; module-level `data_queue` | threading, queue, cv2 + the three modules | All of the above |

## Who calls what

- `main()` builds `RobotArm('COM5')`, `KinematicsBrain()` and `VisionTracker()`. The camera opens **before** the serial port.
- `main()` then runs `arm.connect()` → `arm.release_emergency()` → `arm.smart_home()`, which calls `calibrate()` (`hardhome`), then `torque_motors()`, then swings base to +150°, −150° and 0 with fixed sleeps of 4, 6 and 4 s.
- `main()` starts the `robot_worker` thread, then loops on the camera. It **re-implements** the landmark logic from `VisionTracker.run_vision_loop` instead of calling it, which duplicates about 30 lines.
- `robot_worker` takes the newest tuple from the queue, calls `brain.translate_pixels_to_mm` → `brain.solve_ik` → `arm.go_to_position_degrees` → `go_to_racu_position` → `send_command("run …")`.
- On exit, `main()` runs `data_queue.put("SHUTDOWN")` → `cap.release()` → `destroyAllWindows()` → `arm.disconnect()`, which sends `shutdown` and closes the port.

## Threads and the queue

```mermaid
sequenceDiagram
  autonumber
  participant M as Main thread (camera + UI)
  participant Q as data_queue (max 1)
  participant W as robot_worker thread
  participant R as RACU
  M->>R: connect / set estop 0 / hardhome / torque / base sweep
  M->>W: start (daemon)
  loop every frame (~camera FPS)
    M->>M: read, flip, MediaPipe process
    alt hand visible and calibrated
      M->>Q: drop old item if any, put (dx, dy, zf, claw)
    end
  end
  loop worker
    W->>Q: get(timeout=1)
    W->>W: px→mm, IK
    W->>R: run 50 0 g gr w e s b 0 0 1 \r
    R-->>W: reply line (or 2 s timeout), content ignored
  end
  M->>Q: put("SHUTDOWN")  (blocks if the queue is full)
  M->>R: shutdown (can overlap with a worker command)
```

Design intent, from the code comments: `maxsize=1` plus "drop old, put new" means the robot always gets the **latest** hand position and never a backlog. That keeps latency low. It's a sound pattern.

## Architectural observations (for the Phase 4 review, not fixed yet)

Grouped by the severity scale you asked for. Each will get a full entry and recommended fix in `docs/review-findings.md`.

**Safety**
1. **No joint-limit clamping anywhere** between IK and `run`. Any IK output inside 600 mm reach goes straight to the motors.
2. **Large first move.** At the calibrated hand pose the IK wants shoulder 77.5° and elbow 95.6°. After hard home the arm sits at shoulder 105° and elbow 0°, so tracking begins with a big, fast, full-speed jump.
3. **Software auto-releases the e-stop** (`set estop 0`) at every start-up, with no operator confirmation.
4. **`smart_home` swings the base ±150°** with blind `sleep()`s and no position check. The 150° value has no source.
5. **No `stop` command is ever used.** On tracking loss, an exception or `q`, the arm finishes whatever it was doing. There's no software stop path.
6. Worker exceptions are printed and the loop **continues**, so a broken state keeps sending commands.

**Correctness**
7. **BSY / busy rule.** `run` replies only when the move is done (OSRI), but the code times out after 2 s and sends the next `run` anyway. OSRI says that gives `BSY`/`ERR` or can **crash the RACU**. Replies are never checked for `BSY`/`ERR`.
8. `calibrate()` loops `while ">END" not in response` with no exit on timeout. If `END` never arrives it **spins forever**, and an empty read can never contain `ERR`.
9. `send_command` catches `SerialTimeoutException`, but pyserial raises that only on **write** timeouts. A read timeout returns partial data silently.
10. **Two `cv2.waitKey` calls per frame** (`main_integration.py:119` and `:146`). A key press is consumed by whichever runs first, so `q` while a hand is visible, or `c`, can be lost.
11. `solve_ik(0,0,0)` raises `ZeroDivisionError`, which isn't caught (only `ValueError` is).
12. The reach check uses L1+L2 = 600 mm, while the comment says 732 mm. There's no minimum-reach or base-offset (shoulder height) handling.
13. IK elbow is the *relative interior bend* (180° − φ3). Whether the RACU elbow angle is relative to the upper arm or absolute is unknown, and that decides whether the arm goes where you think.
14. Wrist is fixed at 0 instead of keeping the gripper level (wrist = −(shoulder+elbow) in some conventions).
15. Gripper is sent as a raw `0`/`1` (see [02](02-hardware-5250-arm.md) §5).

**Robustness**
16. `data_queue.put("SHUTDOWN")` can **block forever** if the queue is full. `put` with no timeout on a `maxsize=1` queue means the main thread hangs on exit.
17. The worker thread is never joined. `disconnect()` can write `shutdown` while the worker is mid-`run`, from two threads with no lock.
18. If `tracker.cap` is `None` (no camera), `finally` crashes on `tracker.cap.release()` with an `AttributeError`.
19. `opencv-python` and `opencv-contrib-python` are both installed and overwrite each other's `cv2`.
20. COM port and camera index are hard-coded or auto-probed. The probe may pick the wrong camera.

**Performance / quality of motion**
21. No smoothing or filtering. MediaPipe jitter becomes arm jitter, and every frame becomes a new `run` command.
22. The gripper threshold is a fixed 50 px, so it changes meaning as the hand moves nearer or farther. Should normalise by hand size (e.g. `claw / current_z_dist`).

**Maintainability**
23. The landmark-processing code is duplicated in `main()` and `VisionTracker.run_vision_loop`.
24. Magic numbers are spread over the files: 300/300 mm, 300 px, 400 mm, home (350, 0, 200), 50 px, speed 50.
25. There are no tests. Only `KinematicsBrain` and the command formatting are testable without hardware today.
