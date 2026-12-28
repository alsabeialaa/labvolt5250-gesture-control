# Runtime walkthrough: threads, calls and timing

> **Update 2026-11-27 (commits f76a72c, 879b075):** fixed since this was written: an `>ESTOP`/`>LIMIT`/`>ERR` while streaming is now raised by `idle()` or the next `move_to` (`_raise_fault`); `stop()` clears the pending move; `move_to` checks the gripper (`LIMITS["gripper"]`); an `>END` during a pose poll now counts; web app R1 (`_t0` KeyError) and R2 (a move after STOP) are fixed. Line numbers in `labvolt5250/arm.py` and `webapp/backend.py` below have moved by a few lines.

What runs at the same time while the arm follows a hand, how one loop turns a camera frame into a serial
command, and where the concurrency risks are. Written 2026-11-27 from the code at commit 173be45 (plus the
working tree). It is for the committee presentation on 12 Dec 2026.

Rules used here: every claim points at `path:line`. Anything not proven by the code or the lab notes is
marked [TO VERIFY]. Nothing in this walkthrough was run on the arm or a camera. Only the unit tests were run.

## 1. The entry points in one table

| File | What it is | Threads it starts |
|---|---|---|
| `follow.py` | Two-camera follow program with an OpenCV window. Dry run by default, `--arm` for the real arm. | 4 camera threads (2 per `HandCamera`) |
| `tools/two_cam_run.py` | The demo launcher. Overrides settings, patches `Follower.update` and `follow.lock_cameras`, then calls `follow.main()` (`tools/two_cam_run.py:75`). | Same as `follow.py` |
| `follow_single.py` | One-camera follow. Depth comes from the hand's apparent size. | 2 camera threads |
| `hand_tracking.py` | `HandCamera` class (the threads) plus pure helpers `hand_features`, `hand_tilt`, `paired`, `at_same_time`. Run alone it prints camera statistics. | 2 per camera |
| `vision3d.py` | Pure maths: board detection, lens calibration, camera pose, `undistort`, `triangulate`. | None |
| `following.py` | `Follower`: filter, hand-to-arm mapping, workspace clamp, gates, IK, send. | None |
| `legacy/prototype/mapping.py` | `KinematicsBrain`, the old pixel-to-mm mapping and a 2-link IK. Legacy (see section 7). | None |
| `webapp/serve.py` | HTTP server for the web app. With `--arm` it builds a `Backend` (`webapp/serve.py:128`). | 1 per HTTP connection |
| `webapp/backend.py` | `Backend`: commands, state, Server-Sent Events, session recording, the vision loop and the pose poll. | Pose poll, vision loop, camera threads |

The arm driver behind all of them is `labvolt5250/arm.py` (`Arm`). Its lock is the main guard on the serial port.

## 2. Every thread

### 2.1 Camera threads (all programs that open a camera)

Each `HandCamera` starts two daemon threads in its constructor.

**Grabber thread**
- Starts: `hand_tracking.py:90-91`.
- Loop: `_grab`, `hand_tracking.py:96-104`. Calls `cap.read()` as fast as the camera delivers. Stores
  `(frame, time.monotonic())` in `self._newest`. The time stamp is taken on arrival, before detection.
- Shares: `self._newest` with the detector thread. **No lock** guards it (see risk R8).
- Stops: `close()` sets `_running = False` (`hand_tracking.py:157`), then `join(timeout=2)` (`:159`).

**Detector thread**
- Starts: `hand_tracking.py:93-94`.
- Loop: `_run`, `hand_tracking.py:106-129`. Takes the newest frame and sets `_newest` to None (`:108`).
  If there is none, sleeps 3 ms (`:110`). Otherwise runs MediaPipe Hands (`:113`), computes the palm point,
  pinch, size and tilt (`:118-121`), and stores the result.
- Shares: `_sample`, `_previous`, `_frame`, `_points`, `_hand`, `frames`. Writes them under `self._lock`
  (`:126-129`). Readers use the same lock: `latest()` `:131`, `previous()` `:136`, `frame()` `:141`,
  `view()` `:146`, `handedness()` `:151`. The `frames` counter is also read without the lock by
  `webapp/backend.py:610`. Reading an int is safe under the GIL.
- Stops: same as the grabber, `join(timeout=2)` at `:158`. Then `cap.release()` and `hands.close()` run
  even if a join timed out (`:160-161`, risk R5).

Why two threads per camera: detection is slower than the camera. If one thread read and detected in turn,
frames would queue in the driver and every result would be late (`hand_tracking.py:97-98`). With the split,
detection always works on the newest frame and older frames are dropped.

Two cameras therefore mean four threads. They never wait for each other (`hand_tracking.py:3-5`).

### 2.2 `follow.py` and `tools/two_cam_run.py`

| Thread | Starts | Loop | Stops |
|---|---|---|---|
| Main | process start; `follow.main()` (`follow.py:119`) | `while True` at `follow.py:150`: read both frames, `cv2.waitKey(1)`, locate, follow, draw, `imshow` | `q` key (`:156`), then `finally` sends `arm.stop()` and closes the port, the log and the cameras (`:188-195`) |
| Front grabber + detector | `follow.py:138` (`HandCamera(settings.FRONT_CAMERA)`) | section 2.1 | `camera.close()` at `follow.py:194` |
| Overhead grabber + detector | `follow.py:138` | section 2.1 | `follow.py:194` |

Total: 5 Python threads. MediaPipe and OpenCV may start their own native worker threads [TO VERIFY].

Everything from pairing to the serial write runs on the main thread. There is no queue between vision and
the arm. The main thread reads the newest sample from each camera through the lock and calls
`Follower.update` directly (`follow.py:174`).

`tools/two_cam_run.py` adds no threads. It only patches functions before `follow.main()` runs:
`Follower.update` becomes `logged` (`tools/two_cam_run.py:50-60`), `follow.lock_cameras` becomes
`saved_lock` (`:72`), and `np.load` is wrapped (`:30`). All of these run on the main thread.

### 2.3 `follow_single.py`

| Thread | Starts | Loop | Stops |
|---|---|---|---|
| Main | `follow_single.py:45` | `while True` at `:66`: `camera.view()`, `waitKey(1)`, hand position, follow, draw | `q` (`:72`), then `finally` stops the arm and closes the camera (`:103-107`) |
| Grabber + detector | `follow_single.py:63` (`HandCamera(..., 1280, 720)`) | section 2.1 | `camera.close()` in `finally` |

Total: 3 Python threads. Unlike `follow.py`, this loop only calls `follower.update` when a new sample
arrives (`follow_single.py:90-92`, it compares `sample.t`).

### 2.4 `hand_tracking.py` run alone

The main thread polls `camera.latest()` every 5 ms for the given seconds (`hand_tracking.py:176-183`),
then closes the camera. Total: 3 threads. Opens a camera, so it was not run for this document.

### 2.5 Web app: `webapp/serve.py --arm PORT --cameras real`

| Thread | Starts | Loop | Shares | Guards | Stops |
|---|---|---|---|---|---|
| Main (HTTP accept) | `webapp/serve.py:204-207` `ThreadingHTTPServer(...).serve_forever()` | accepts connections | nothing directly | none | Ctrl+C. No `arm.stop()`, no camera close (risk R6) |
| One HTTP thread per connection | stdlib `ThreadingHTTPServer` (daemon threads) | `do_GET` / `do_POST` (`webapp/serve.py:35`, `:82`) | `Backend` object | see rows below | when the request or stream ends |
| SSE stream (one per open tab) | `GET /api/events` → `_events` `webapp/serve.py:105` | `q.get(timeout=15)` then write (`:111-117`) | its own `queue.Queue` from `Backend.subscribe` (`webapp/backend.py:104-110`) | `Backend.lock` guards the subscriber list (`:108`, `:113`, `:117`) | browser closes the tab (write error), then `unsubscribe` (`:121`) |
| MJPEG stream (one per camera picture shown) | `GET /api/camera/<name>.mjpg` → `_camera` `webapp/serve.py:65` | `backend.snapshot()` then sleep 1/15 s (`:73-78`) | `HandCamera.view()` (locked), `backend.fps` | camera lock | camera off (`snapshot` returns None) or tab closed |
| Command request | `POST /api/cmd` → `backend.handle` (`webapp/serve.py:92`) | none; runs one command and returns. `hardHome` blocks this thread about 38 s (`webapp/backend.py:179`) | `Backend.s`, `Backend.follower`, `Backend.session`, `Backend.cams`, `Arm` | `Arm._lock` for serial commands; nothing for `Backend` fields | when the command returns |
| Pose poll | `cmd_connect`, `webapp/backend.py:163` | `_poll_pose` `:626-637`: `arm.get_position()` (`Get POS`) every 0.25 s unless busy or e-stop | `self.reported`, `self.reported_t`, the serial port | `Arm._lock` (`labvolt5250/arm.py:100`) | `while self.s['connected']` (`:627`). Nothing ever sets `connected` back to False, so it runs until the process exits |
| Vision loop | first `cmd_cameraOn`, `webapp/backend.py:240-242` | `_vision_loop` `:558-618`: read samples, locate, emit `hand`, call `follower.update`, record, emit `stats`, sleep 50 ms | `self.xyz`, `self.pinch`, `self.tilt`, `self.follower`, `self.session`, `self.s`, `self.check`, `self.fps` | none for these fields; `Arm._lock` inside `follower.update` | `while self.cams` (`:561`): ends when every camera is off, or dies on any uncaught exception (risks R1, R7) |
| Camera threads | `cmd_cameraOn` → `CameraVision.open` → `HandCamera` (`webapp/backend.py:234`, `:710-712`) | section 2.1 | section 2.1 | section 2.1 | `cmd_cameraOff` → `camera.close()` (`:249`) |

Typical count during a two-camera demo with one browser tab on the Session page: main, 1 SSE, 2 MJPEG,
pose poll, vision loop, 4 camera threads = 10 threads, plus a short-lived thread per button press.

With `--cameras fake`, `FakeCamera` (`webapp/backend.py:745`) starts no threads. With `--arm fake`,
`FakeRacu` (`:640`) answers instantly from memory.

### 2.6 The serial port and its lock

`Arm._lock` (`labvolt5250/arm.py:47`) makes one command at a time. It is held for the whole
send-and-wait of a command (`_command`, `:99-102`), for `status()` (`:106-111`), for `idle()`'s drain
(`:132-133`) and for the `run` send in `move_to` (`:229-231`).

`move_to(..., wait=False)` sends the `run` and returns at once (`labvolt5250/arm.py:229-231`). It records
`_moving_since`. It does not wait for `>END`. The `>END` is read later by `_drain` (`:138-149`), which
`idle()` calls (`:124-136`) and which also runs first inside every `_send` (`:71`).

`stop()` deliberately skips the lock (`labvolt5250/arm.py:151-154`) so it works during a move or during
a 38 s hard home.

## 3. One follow loop with two cameras

This is `follow.py` (the demo path through `tools/two_cam_run.py`). The web app's `_vision_loop` does the
same steps with a 50 ms sleep per loop (`webapp/backend.py:616`) instead of the OpenCV window.

Important: the code never blocks waiting for `>END`. It sends a `run` and moves on. The next `run` is held
back until `idle()` has seen the previous move's `>END` (`following.py:137`). So "wait for >END" is a gate
at the start of the next send, not a wait after this one.

```mermaid
sequenceDiagram
    autonumber
    participant G as Grabber thread (x2)
    participant D as Detector thread (x2)
    participant M as Main thread (follow.py)
    participant F as Follower (following.py)
    participant A as Arm (labvolt5250/arm.py)
    participant R as RACU (9600 baud)

    G->>G: cap.read(), stamp t = monotonic() (hand_tracking.py:100-102)
    G->>D: self._newest = (frame, t)  [no lock]
    D->>D: MediaPipe Hands process (hand_tracking.py:113)
    D->>D: palm point, pinch, size, tilt (hand_tracking.py:118-121)
    D->>D: under _lock: _previous, _sample, _frame (hand_tracking.py:126-129)
    M->>D: frame() x2, waitKey(1) (follow.py:151-155)
    M->>D: latest() and previous() x2, under _lock (follow.py:167-168)
    M->>M: locate(): at_same_time pairs the two cameras at one moment (follow.py:21, hand_tracking.py:49-69)
    M->>M: undistort each pixel (follow.py:28, vision3d.py:89)
    M->>M: triangulate, drop if views disagree > MAX_VIEW_ERROR (follow.py:30-32, vision3d.py:94)
    M->>F: update(xyz, now, pinch) (follow.py:174)
    F->>F: One-Euro filter per axis (following.py:121-122, filters.py:22)
    F->>F: displacement since start x HAND_TO_ARM (following.py:123-126)
    F->>F: clamp into WORKSPACE (following.py:124-127)
    F->>F: gripper and pitch targets (following.py:128-129)
    F->>F: gates: moved >= 5 mm? >= 0.2 s since last send? (following.py:130-136)
    F->>A: idle()? (following.py:137)
    A->>R: _drain under _lock: read waiting lines, >END clears _moving_since (arm.py:132-149)
    F->>F: IK: inverse() then geometric_to_racu() (following.py:142, :87)
    F->>A: move_to(angles, gripper, wait=False) (following.py:146)
    A->>A: joint limit check, raise LimitError if out (arm.py:212-227)
    A->>R: under _lock: drain, reset_input_buffer, write "run 50 0 ...\r", flush (arm.py:229-231, :70-74)
    A->>A: _moving_since = now (arm.py:231)
    R-->>A: >END some time later, read by the next idle() or _send
    M->>M: CSV row if --record, putText, imshow (follow.py:179-187)
```

If any gate fails, `update` returns a `held: ...` status and nothing is sent. The statuses are listed in
`following.py:115-150`. In the 2026-11-24 real one-camera run, 76 moves were sent in 104 s with a mean gap
of 1.39 s and 768 loops held because the arm was still moving (the lab notebook). So the arm, not
the software, sets the pace.

Rough time budget per step. Only the arm figures are measured:
- Camera frame interval: about 33 ms at 30 fps (`settings.py:53` comment).
- MediaPipe per frame: [TO VERIFY] (not measured in the notes).
- Pairing, undistort, triangulate, filter, map, clamp, IK, limit check: pure Python and NumPy on a few
  numbers, well under a millisecond each [TO VERIFY with a profiler].
- Sending a `run` line: about 40 characters at 9600 baud is about 42 ms. `flush()` (`arm.py:74`) may block
  until it is sent [TO VERIFY on Windows].
- One small move until `>END`: 1.7 s measured for a 5 degree base move (the lab notebook).

## 4. Concurrency risks, most likely to bite in a live demo first

**R1. Stopping a session can kill the web app's vision thread. Proven: the unit tests trigger it.**
`_end_session` removes `_t0` from the session dict (`webapp/backend.py:491`). It runs on the HTTP thread
for Stop and Stop following (`:204`, `:394`). At the same moment the vision thread may be inside `_record`
with the same session (`:423`). It reads `session['_t0']` again at `:441` and gets `KeyError`. Running
`python -m unittest discover -s tests` on 2026-11-27 printed exactly this traceback from
`Thread-16 (_vision_loop)` (all 152 tests still passed, because the thread dies quietly). After this the
vision thread is dead: live hand data and frame rates stop, and the next Start following shows
"following" while nothing is ever sent. The only recovery is turning a camera off and on
(`webapp/backend.py:240`). The fix is small: do not remove `_t0` from the shared dict (copy it instead), or
take a lock around `_record` and `_end_session`.

**R2. One more move can be sent after STOP in the web app.**
The vision loop copies `follower = self.follower` (`webapp/backend.py:586`) and checks
`self.s['following']` (`:587`). `cmd_stop` runs on an HTTP thread: it writes `stop` to the serial port,
then sets `self.follower = None` and `following=False` (`:197-202`). If the vision thread passed `:587`
just before, it still calls `follower.update` (`:589`), which can send a `run` after the `stop`. The
window is short (one loop, a few milliseconds) and most loops are held anyway, so it is unlikely. But the
result is the arm moving after STOP, in front of the committee. The hardware e-stop stays the real
safety stop. A fix: hold one lock in `cmd_stop` and around the `update` call, or have `cmd_stop` clear
`self.follower` before writing `stop`, and have the vision loop check `self.follower is follower` right
before sending.

**R3. The pose poll shares the serial line with following (web app only).**
Every 0.25 s the poll thread sends `Get POS` under `Arm._lock` (`webapp/backend.py:630`,
`labvolt5250/arm.py:177-179`). While it waits for the reply, the vision loop's `idle()` and `move_to`
wait for the lock. A normal reply costs about 40-50 ms at 9600 baud. If the RACU stays silent, the lock is
held for the full 3 s timeout (`arm.py:99`) and the vision loop freezes for 3 s [TO VERIFY: does the RACU
answer `Get POS` during a move with `P`, with `>BUSY`, or not at all?]. There is a second effect: `_wait`
skips any line it was not asked for (`arm.py:95-96`). If a move's `>END` arrives while `Get POS` waits for
its `P` line, that `>END` is thrown away, `idle()` stays False, and following holds "arm still moving"
until the 15 s fallback (`arm.py:122`, `:134`). The lab runs on 2026-11-24 never hit the 15 s fallback
(the lab notebook), so in practice this seems rare. A fix that adds no thread: skip the poll while a
move is pending (`arm._moving_since` set), or let `_wait` clear `_moving_since` when it sees `end`.

**R4. Any other uncaught exception also kills the vision thread silently.**
Only `ArmError` is caught around `follower.update` (`webapp/backend.py:590`). A `serial.SerialException`
(USB adapter pulled, or the PL2303 driver issue in the lab notebook), or a `KeyError` when a camera is
turned off between `:563` and `:569` or `:574`, ends `_vision_loop` with a traceback in the console. The
state still says `following: True`. The pose poll has the same weakness (`:629-632`). Wrap the loop body
in `try/except Exception`, log it, and set `following=False`.

**R5. Closing a camera can free OpenCV and MediaPipe objects that a thread is still using.**
`close()` waits at most 2 s per thread (`hand_tracking.py:158-159`), then calls `cap.release()` and
`hands.close()` anyway (`:160-161`). If the grabber is stuck in `cap.read()` (camera unplugged, DirectShow
stall) or the detector is inside `process()`, the native object is destroyed under it. That can crash the
whole process. `webapp/serve.py:200` notes one native crash seen on 2026-11-19; whether it was this is
[TO VERIFY]. It bites only when a camera is turned off or the program quits.

**R6. Ctrl+C on the web server does not stop the arm.**
`serve_forever()` (`webapp/serve.py:207`) has no `finally` that calls `arm.stop()` or closes the cameras.
Daemon threads are killed at exit. A move already started finishes, then the arm holds with torque.
`follow.py` and `follow_single.py` do send `stop` in `finally` (`follow.py:188-190`,
`follow_single.py:103-105`).

**R7. `follow.py` spins without a sleep and re-feeds the same sample.**
The main loop has no sleep once calibrated. It runs as fast as `waitKey(1)` and `imshow` allow and calls
`follower.update` with the same camera sample many times, each with a new `now` (`follow.py:166-174`). The
One-Euro filter then sees the hand "standing still" between frames, which adds lag [TO VERIFY how much].
With `--record` it writes one CSV row per loop, not per frame (`follow.py:179-181`). `follow_single.py`
avoids this by checking `sample.t` (`follow_single.py:90-92`). The web app's vision loop does the same
re-feeding at 20 Hz (`webapp/backend.py:589`), which is milder. Not a crash risk; a smoothness and CPU
point.

**R8. The grabber-to-detector hand-off has no lock.**
`newest, self._newest = self._newest, None` (`hand_tracking.py:108`) is two steps. If the grabber stores a
frame between them, that frame is overwritten with None and skipped. The next frame comes 33 ms later. It
loses a frame now and then. It can never corrupt data, because a whole tuple is swapped at once.

**R9. Web app state is shared without a lock.**
`Backend.s` is changed by HTTP threads, the vision thread and the pose poll (`webapp/backend.py:121-123`).
`state()` copies it with `json.dumps` (`:99`). Under the GIL each single update is safe, and no keys are
added after start, so a "dict changed size" error should not happen. The worst case is a state event that
mixes two moments. Low.

**R10. Hard home is not refused while following (backend only).**
`cmd_hardHome` checks `_ready()` but not `_not_following` (`webapp/backend.py:174-176`). The Setup page
hides the button once homed (`webapp/ui/src/pages/Setup.tsx:127-144`), so the UI prevents it. If it did
happen, the vision loop would block on `Arm._lock` for the whole hard home, then follow from the old
start position. Low.

**R11. Two vision loops if two `cameraOn` requests overlap.**
The "is the thread alive" check and the start are not atomic (`webapp/backend.py:240-242`). Two tabs
pressing camera buttons at once could start two vision loops that both drive the same `Follower`. The UI
disables buttons while a command runs (`Setup.tsx:43-52`), so one tab cannot do it. Low.

**R12. Unbounded event queues.**
Each browser tab gets a `queue.Queue()` with no size limit (`webapp/backend.py:106`). About 25 events a
second go in (hand 20 Hz, pose 4 Hz, stats 2 Hz). If a tab stops reading but the socket stays open (laptop
lid closed), the queue grows until the next write fails. Memory growth is slow. `self.events` is bounded
(`deque(maxlen=2000)`, `:73`). `session['rows']` grows with the session length, about 20 rows a second,
which is fine for a demo.

**R13. `stop()` writes without the lock.**
`stop()` can write at the same time as another thread writes a command (`labvolt5250/arm.py:151-154`).
Whether pyserial on Windows can interleave the bytes of two writes is [TO VERIFY]. Low.

## 5. What runs in parallel, and would more threads help?

Already in parallel:
- Each camera's frame grabbing and its detection, on separate threads (section 2.1). Two cameras means
  four threads that never wait for each other.
- OpenCV calls release Python's GIL, so `cap.read()` and the colour conversion truly overlap.
  Whether MediaPipe's `process()` releases the GIL is [TO VERIFY]. If it does not, the two detectors take
  turns and two cameras give fewer detections per second than one.
- In the web app: the HTTP threads (including JPEG encoding for each live picture), the pose poll and the
  vision loop.

In sequence, on one thread:
- `follow.py` main thread and the web app's vision loop: pair, undistort, triangulate, filter, map, clamp,
  gates, IK, limit check, send. These steps depend on each other in order. Each one is cheap (section 3).
  Splitting them across threads would add hand-off delay and locking and save nothing.
- The serial line. The RACU takes one move at a time and silently drops a `run` sent while it is still
  moving (`labvolt5250/arm.py:127-129`, the lab notebook). So the arm cannot be fed faster by more
  threads. The measured pace is one move every 1.39 s on average (the lab notebook).

Where parallel work would help, honestly:
- Not for the arm. The bottleneck is the RACU's one-move-at-a-time rule and its move time. A thread that
  "sends ahead" would only get its moves dropped.
- Not for the maths. It is far below one camera frame.
- A little for the web app's serial line: make the pose poll pause while a move is pending (R3). That is
  removing contention, not adding a thread.
- Possibly for detection, if MediaPipe holds the GIL [TO VERIFY]. Then running each camera's detection in
  its own process would let two cameras run at full rate. That is a large change for a small gain, since
  the arm is the slow part.
- The OpenCV window (`imshow`, `waitKey`) must stay on the main thread [TO VERIFY on Windows; it is a known
  OpenCV rule on some systems], so the display cannot be moved off it.

A one-line summary for the committee: the cameras run in parallel because vision is the expensive part;
the decision and command path runs in sequence because each step needs the one before, and the RACU only
accepts one move at a time, so more threads would not make the arm faster.

## 6. Who guards what (quick reference)

| Shared thing | Writers | Readers | Guard |
|---|---|---|---|
| `HandCamera._newest` | grabber | detector | none (R8) |
| `HandCamera._sample`, `_previous`, `_frame`, `_points`, `_hand` | detector | main / vision loop / MJPEG threads | `HandCamera._lock` |
| Serial port | follower (`run`), pose poll (`Get POS`), command threads | same | `Arm._lock`; `stop()` bypasses it on purpose |
| `Arm._moving_since` | `move_to`, `_drain`, `idle` | `idle`, `_drain` | set under `Arm._lock`, cleared in `move_to(wait=True)` outside it (`arm.py:235`) |
| `Backend.subscribers` | SSE threads | `emit` from any thread | `Backend.lock` |
| Each subscriber queue | `emit` | its SSE thread | `queue.Queue` (thread-safe, unbounded) |
| `Backend.s`, `follower`, `session`, `xyz`, `pinch`, `tilt`, `check`, `cams` | HTTP threads, vision loop, pose poll | all | none (R1, R2, R9) |

## 7. Is `main_integration.py` still used?

No. It is the original single-camera prototype and is legacy. On 29 Nov 2026 it moved, with `vision_tracker.py`, `mapping.py` and `robot_driver.py`, to `legacy/prototype/`.
- It imports `robot_driver.RobotArm`, `vision_tracker.VisionTracker` and `mapping.KinematicsBrain`
  (`main_integration.py:7-9`). No current program imports any of these. A search of all `.py` files
  outside `legacy/` found them only in `main_integration.py` itself, `mapping.py`
  and a comment in `tests/test_protocol.py:46`.
- None of these files has changed since the first commit `cfb294f` ("Initial snapshot").
- `README.md:31` already calls them "the original single-camera prototype. Being replaced; kept for
  reference."
- Its design differs from the current one: a camera loop on the main thread and a `robot_worker` thread
  fed by `queue.Queue(maxsize=1)` (`main_integration.py:13`, `:78`), with blocking moves. The current code
  has no vision-to-arm queue; it reads the newest sample and gates each move on `>END`.
- `docs/knowledge-base/00-overview.md:16` and `03-software-architecture.md` still describe it as the entry
  point. That text is out of date.

`mapping.py` is in the same position: only `main_integration.py` uses it. The live IK is
`labvolt5250/kinematics.py:39` (`inverse`).

## 8. How this was checked

- Read every file listed in section 1, plus `labvolt5250/arm.py`, `labvolt5250/protocol.py`, `filters.py`,
  `settings.py` and the camera and hard-home parts of `webapp/ui/src/pages/Setup.tsx`.
- Ran `python -m unittest discover -s tests`: 152 tests, OK, with the R1 traceback printed from the vision
  thread.
- Nothing opened a serial port, a camera or moved the arm.
