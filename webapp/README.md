# Web app: control and monitoring UI

The UI from ADR 0003. It runs either on its built-in simulator or on the Python backend
(`backend.py`), which drives the arm through `labvolt5250` and, with `--cameras`, runs the cameras,
camera calibration and following with the same code as `follow.py`. Only dual-camera mode exists in Python.
The hand target it sends is in the calibration-board frame, not the arm frame, until lab step C4 measures
where the board sits; the hand space view is therefore only indicative.

## Run

    python webapp/serve.py               built-in simulator, nothing real
    python webapp/serve.py --arm fake    Python backend with a pretend RACU: nothing moves
    python webapp/serve.py --arm real    Python backend on the real arm, port chosen on the Setup page: hard home MOVES THE ARM
    ... --arm COM5                       the same, starting with that port
    ... --cameras fake                   made-up hand motion (nothing opens a camera)
    ... --cameras real                   the real cameras, chosen on the Setup page (Find cameras); lens files in calibration/<name>.npz

Open http://localhost:8765/. The page asks the server (`/api/hello`) whether a backend is running and
picks it automatically; the Simulator drawer only appears with the built-in simulator. `serve.py` serves the React site in `ui/dist/` when it has been built (see `docs/setup-guide.md`, section 3), and the older classic page in this folder otherwise. `serve.py` turns browser caching off, so a
normal reload always shows the latest files. Everything, including the Outfit font
(`vendor/fonts/`, SIL Open Font Licence), is local: the page works fully offline.

Self-check of the kinematics port (needs Node): `node js/kinematics.check.mjs`

## Files

| File | What it is |
|---|---|
| `index.html`, `css/app.css` | The page and its styles (dark by default, light with the system setting). |
| `js/main.js` | UI wiring. Talks only to `api`. |
| `js/api.js` | **The one seam.** Exports `api`: the remote client when the server has a backend, else the mock. |
| `js/mock-backend.js` | Simulated backend (made-up data). |
| `js/remote-backend.js` | Client of the Python backend, same shape as the mock. |
| `backend.py`, `serve.py` | The Python backend (arm commands, state, pose) and the server that mounts it with `--arm`. Tests: `tests/test_backend.py`. |
| `js/kinematics.js` | JS port of `labvolt5250/kinematics.py`. Keep the two in step. |
| `js/kinematics.check.mjs` | Self-check: the published worked example and an inverse round trip. |
| `js/stage.js`, `js/stage.check.mjs` | Chooses which arm illustration (`img/`) and mood the stage shows for each state; self-check `node js/stage.check.mjs`. Colours and motion rules: `../docs/brand.md`. |
| `js/dots.js` | The dot field (brand motif): the pointer trail and the camera loading swarm. A real backend calls `cameraReady(name)` from `js/camera-view.js` on a camera's first frame to dissolve the swarm. |
| `img/arm-motion.webp` | The hand-drawn arm animation played when you hover over the illustration; built from `assets/arm/arm-motion-source.gif` by `tools/make_motion.py`. |
| `js/views3d.js` | The arm pose view and the hand space view (three.js). |
| `js/camera-view.js` | Placeholder camera pictures drawn on `<canvas>`. |
| `vendor/` | three.js, vendored so the app works offline in the lab. |

## Vendored library

three.js **0.160.0** (r160, MIT), downloaded unmodified from:

- https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js
- https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/controls/OrbitControls.js

`OrbitControls.js` imports the bare name `three`; the import map in `index.html` points it at `vendor/three.module.js`.

## Backend contract

The backend provides exactly what `js/mock-backend.js` provides, over plain HTTP (standard library only, no extra package):

- UI to backend: `POST /api/cmd` with `{"id": 7, "cmd": "hardHome", "args": [{"areaClear": true}]}` (positional arguments)
- Reply: `{"id": 7, "ok": true}` or `{"id": 7, "ok": false, "code": "estop", "message": "..."}`
- Backend to UI, unprompted: Server-Sent Events on `GET /api/events`, event name = type, data = JSON

`remote-backend.js` turns a reply into a resolved or rejected Promise (an `Error` with `.code`) and an event into a call of the subscribers.

Units: millimetres, degrees, milliseconds; `t` is Unix time in ms. Coordinates are the arm frame of `kinematics.py`: origin on the table under the base axis, x straight ahead, z up. Joint angles are the **geometric** angles of `kinematics.py`, not RACU angles.

### Commands

| Command | Arguments | Notes |
|---|---|---|
| `listPorts` | | Sets `state.ports` (`[{device, description}]`) from Windows' serial ports. Refused with the pretend controller (`state.portChoice` false). |
| `connect` | `port?` | Opens the serial port: the one given (remembered in `calibration/webapp_choices.json`), else `state.port`. A port that will not open is refused with `error` and what to check (adapter, PL2303 driver 3.3.11.152). |
| `releaseEstop` | | `set estop 0`. Rejects with `estop` if still latched. |
| `hardHome` | `{areaClear: true}` | Resolves when finished (about 38 s). Sends `state.progress` meanwhile. On the real arm a home that ends in under 15 s is refused with `home_failed` and not marked homed (30 Nov: motors off, `>END` after 5 s). Clears `state.armSilent`. |
| `torque` | | |
| `free` | `{areaClear: true}` | |
| `stop` | | Must never wait for another command and never reject (`Arm.stop()` skips the lock). Ends following and any hard home. |
| `setGripper` | `percentOpen` 0 to 100, `{areaClear: true}` | |
| `setSpeed` | `percent` 1 to 100 | |
| `setCameraMode` | `"single"` or `"dual"` | Rejected while following. |
| `cameraOn`, `cameraOff` | `"front"` or `"overhead"` | `cameraOn` is refused while that camera has no number chosen. |
| `scanCameras` | | Opens every camera number (0 to 5) once for one picture; sets `state.cameraScan` `{found: [{index, picture}], names, at}`; pictures at `GET /api/scan/<index>.jpg`. Refused while a camera is on. |
| `setCameraIndex` | `"front"` or `"overhead"`, `index` or `null` | Which camera number is which; a number taken by the other role frees it. Remembered. Undoes the lock. |
| `setBoard` | `squareMm, markerMm` | The printed board's measured sizes, used from the next lock without a restart (`vision3d.set_board`). Remembered. Undoes the lock. |
| `calibrateCameras` | `{fresh?}` | Calibrates the cameras the current mode uses. Sends `state.calibration` meanwhile. Uses the saved lock (`settings.CAMERA_LOCK_FILE`) if there is one; with `{fresh: true}` finds the board again and saves the new lock. |
| `checkLenses` | | Sets `state.lenses`: per camera `null` (fine) or `{code, message, blocking}`. |
| `startDirectionCheck` | | The guided moves of `tools/two_cam_directions.py`; prompts and the result arrive as `state.directionCheck` (`calibration_check.py`). |
| `cancelDirectionCheck` | | |
| `saveDirections` | `{forwardGain}` | Saves the last check without problems as HAND_TO_ARM in `calibration/hand_to_arm.json` (pretend cameras: `pretend_hand_to_arm.json`). Following uses it in place of `settings.HAND_TO_ARM` while the camera lock it was measured with is unchanged. |
| `startFollowing` | `{areaClear: true, task?}` | Rejects with `not_ready` unless every `followChecks` entry is true. `task` (optional text) starts the session's labels. |
| `stopFollowing` | | |
| `setRecordVideo` | `on` | Saves raw camera pictures (2 a second) with the next session, in `sessions/<id>/video/`. Refused while following. Never exported. |
| `labelSession` | `id, {outcome, task, tags, notes, labeller}` | Writes `sessions/<id>.labels.json`; `bad_request` for an unknown outcome or tag. |

Recorded sessions: `GET /api/sessions` (list with labels), `GET /api/sessions/<id>` (one file), `GET /api/export.zip` (labelled sessions as a dataset; `?all=1` adds unlabelled ones). Fields and units: [docs/dataset-schema.md](../docs/dataset-schema.md).

Every command that moves the arm must be refused with `area_not_confirmed` unless `areaClear` is exactly `true`. The UI only sends it after the person confirms.

An unexpected server error (a missing package, say) comes back as `{ok: false, code: "error", message}` in plain words, with how to fix it.

Error codes: `home_failed`, `not_connected`, `estop` (EStopError), `busy` (BusyError), `timeout` (ArmTimeout), `limit` (LimitError), `not_homed`, `not_ready`, `area_not_confirmed`, `stopped` (interrupted by STOP or e-stop), `bad_request`, `error` (any other ArmError).

### Events

`state`: sent on every change, and once to each new subscriber.

    {
      "armState": "disconnected" | "estop_latched" | "not_homed" | "ready" | "busy" | "following",
      "connected": true, "estop": false, "homed": true, "torque": true,
      "busy": null | "hard home",
      "progress": null | {"step": 3, "total": 7, "label": "Wrist to its limit switch"},
      "following": false,
      "holding": false,              // following, but tracking is lost: the arm holds position
      "speed": 50,
      "cameraMode": "single" | "dual",
      "calibration": null | {"step": 1, "total": 3, "label": "..."},
      "cameras": {
        "front":    {"on": true, "calibrated": true, "pose": null | {"position": [x, y, z], "lookAt": [x, y, z]}},
        "overhead": {"on": true, "calibrated": true, "pose": null | {...}}
      },
      "workspace": {"min": [x, y, z], "max": [x, y, z]},
      "followChecks": {"connected": true, "estop_clear": true, "homed": true, "torque": true,
                       "cameras_on": true, "cameras_calibrated": true}
    }

`followChecks` is computed by the backend so the checklist in the UI and the backend's own refusal can never disagree.

`pose`: about 20 Hz while connected.

    {"t": 0, "commanded": {"base": 0, "shoulder": 0, "elbow": 0, "wrist": 0, "gripper_rotate": 0, "gripper": 0},
             "reported":  {...same keys...}}

`gripper` is percent open (0 closed, 100 open).

`hand`: about 20 Hz.

    {"t": 0, "tracked": true, "confidence": 0.93, "target": {"x": 450, "y": 0, "z": 500} | null,
     "open": 1.0 | null,                    // 0 closed hand, 1 open hand
     "depth": "measured" | "estimated",
     "stopped": false}                      // true after a RACU power cycle, until the next hard home:
                                            // no hand target is produced, so the arm cannot be driven

`stats`: about 2 Hz.

    {"t": 0, "fps": {"front": 30.1 | null, "overhead": 28.4 | null},
     "latencyMs": 84 | null,                // camera frame captured to RACU acknowledgement
     "jitterMm": 2.4 | null}                // last value measured while the hand was still; null before the first

The mock computes jitter as the square root of the summed x, y and z variances over a 3 s still period.

`log`: `{"t": 0, "level": "info" | "warn" | "error", "text": "..."}`

### Not in the contract yet

- **Video.** The camera pictures are synthetic drawings. The simplest real version is an MJPEG URL per camera in an `<img>` replacing each `<canvas>`.
- **Test results** (accuracy, repeatability, following lag, gripper F1). The panel is static and says "no test run yet"; add an event when the test scripts exist.
- `api.sim` (the Simulator drawer) is mock only. A real backend omits it and the drawer disappears.

## Invented by the mock (replace with measurements)

The home pose, the order of the hard home steps, the camera positions, the workspace box, the speed scale and every statistic are placeholders. The mock applies no joint limits.
