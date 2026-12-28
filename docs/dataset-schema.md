# Following sessions as a dataset (schema 2)

Every following session the web app records (from Start following to Stop following) is one episode: what the
cameras saw of the operator's hand, what the arm was told to do, and what the arm reported doing. Sessions can be
labelled afterwards on the History page and exported as one zip (History → Export). This file is that zip's README.

Files written by `webapp/serve.py --arm ...` in `webapp/sessions/`:

| File | What it is |
|---|---|
| `<id>.json` | The session: `schema`, `id`, `started`, `ended`, `cameraMode`, `frameSize`, `metadata`, `events`, `columns`, `rows`. `id` is the local start time, `YYYYMMDD-HHMMSS`. |
| `<id>.labels.json` | The labels, written by the History page (absent until labelled). |
| `<id>/video/<camera>/<ms>.jpg` | Only if "Record video" was on: raw camera pictures, 2 a second, named by session time in milliseconds. They show the operator's face, so they are off by default and never put in the export. |

Files from before 2026-11-26 have no `schema` (read it as 1): no metadata, events, action or landmark columns,
and the oldest have no `arm_*` columns either. Every reader looks columns up by name, so they still open.

## Units and frames

- **Time:** `t` is seconds since the session started (monotonic clock, not the wall clock). Every other `*_t` column
  and each event's `t` are on the same clock, so a negative event time happened before the start.
  `started` / `ended` are Unix wall-clock seconds.
- **Pixels:** raw camera pixels, (0, 0) top left, as the camera delivers them. The web page shows the front view
  (and, with `OVERHEAD_VIEW_FLIP`, the overhead view) mirrored, but nothing stored is mirrored.
- **Board frame (mm):** the hand's 3D position, in the frame of the ChArUco board used to lock the cameras
  (`metadata.calibration`). Two cameras: triangulated. One camera: estimated from the hand's size (rough).
- **Arm frame (mm):** x forward from the base, y to the arm's left, z up (`labvolt5250.kinematics`, OSRI link
  lengths). The Follower maps hand moves into it with `HAND_TO_ARM`.
- **Angles (degrees):** two conventions:
  - *RACU*: what the controller uses. Shoulder, elbow and wrist are each link's own angle above horizontal.
  - *geometric* (joint-relative): elbow relative to the upper arm, wrist relative to the forearm
    (`kinematics.racu_to_geometric`). Base is the same in both: 0 = straight ahead.
- **Gripper:** OSRI gripper units (about 0.4 = jaws just closed, 5.5 = widest, `settings.GRIPPER_RANGE`).
  `open` is the hand's openness, 0 (pinched) to 1 (open), from `settings.PINCH_RANGE`.

## Columns (one row per vision loop, about 20 a second)

| Column | Unit | Meaning |
|---|---|---|
| `t` | s | When the row was recorded. |
| `front_u`, `front_v`, `overhead_u`, `overhead_v` | px | The hand point (palm centre) in each camera, raw. Empty when that camera saw no hand. |
| `x`, `y`, `z` | mm, board frame | The hand's 3D position. Empty when it could not be measured. |
| `open` | 0–1 | Hand openness, mapped by `PINCH_RANGE`. Empty if not measured. |
| `bend` | deg | Hand tilt from the front camera. |
| `status` | text | What the Follower did: `sent`, or `held: <reason>` (tracking lost, target has not moved enough, too soon after the last command, arm still moving, target out of reach, joint limit), or `stopped: <error>`. |
| `arm_base`, `arm_shoulder`, `arm_elbow`, `arm_wrist` | deg, geometric | The newest pose the arm reported (Get POS, polled about 4 times a second). |
| `arm_roll` | deg | Gripper rotate, as reported. |
| `arm_gripper` | OSRI units | Gripper opening, as reported. |
| `arm_t` | s | When that pose was read: `t - arm_t` is how stale it is. |
| `front_t`, `overhead_t` | s | When the camera captured the frame the hand sample came from. |
| `front_landmarks`, `overhead_landmarks` | px | The 21 MediaPipe hand landmarks from that frame, flattened `[u0, v0, … u20, v20]`, raw. Empty when not available. Order: MediaPipe Hands (0 wrist, 4 thumb tip, 8 index tip, …). |
| `front_handedness`, `overhead_handedness` | text | MediaPipe's `Left` / `Right`, as the hand appears in the raw picture. |
| `front_hand_score`, `overhead_hand_score` | 0–1 | MediaPipe's confidence in that handedness. |
| `sent` | 0/1 | 1 when a move was sent to the arm in this loop. |
| `cmd_x`, `cmd_y`, `cmd_z` | mm, arm frame | The tool-point target sent (only on `sent` rows; between them the last one stands). |
| `cmd_pitch` | deg | The tool pitch sent, above horizontal. |
| `cmd_base`, `cmd_shoulder`, `cmd_elbow`, `cmd_wrist` | deg, RACU | The joint angles sent (gripper rotate is always 0). |
| `cmd_geo_shoulder`, `cmd_geo_elbow`, `cmd_geo_wrist` | deg, geometric | The same angles, joint-relative. |
| `cmd_gripper` | OSRI units | The gripper opening sent. |

For imitation learning, the observation is the hand (pixels, landmarks, `x y z`, `open`, `bend`) and the arm's
reported pose; the action is the `cmd_*` of the `sent` rows.

## `metadata`

| Key | Meaning |
|---|---|
| `git_commit`, `git_dirty` | The code that recorded the session (dirty: there were uncommitted changes). |
| `arm`, `arm_port` | `real` or `pretend` (the pretend arm moves nothing and reports where it was sent), and its port. |
| `cameras`, `camera_indices` | `real` or `pretend`, and the OpenCV indices. Picture sizes are in `frameSize`. |
| `settings` | Snapshot of `settings.py`: `HAND_TO_ARM`, `SINGLE_HAND_TO_ARM`, `WORKSPACE`, `LIMITS`, `PINCH_RANGE`, `GRIPPER_RANGE`, `MAX_VIEW_ERROR`, `MAX_PAIR_GAP`, `PITCH`. |
| `hand_to_arm_used`, `hand_to_arm_source` | The HAND_TO_ARM following used (from the Setup page's direction check, or `settings.HAND_TO_ARM`). |
| `follower` | The Follower's `min_step` (mm), `min_interval` (s), `smoothing` (One-Euro min cutoff, beta), `min_grip_step`, `min_tilt_step`. |
| `calibration` | `lenses`: per camera `K`, `dist`, `rms` (px); `lock`: per camera `P` (3x4 projection into the board frame) when two cameras were locked; `lock_sha256` of the saved lock file. |
| `display` | "front and overhead are mirrored on screen only; stored pixels are raw". |
| `video` | Whether raw video was recorded, and at what rate. |
| `task` | The task typed before Start following, if any. |

## `events`

A list of `{t, kind, level, text}`. Kinds: `connect`, `estop`, `estop_released`, `hardhome_start`, `hardhome_end`,
`stop`, `torque`, `free`, `arm_error`, `limit`, `camera_on`, `camera_off`, `calibration`, `direction_check`,
`following_start`, `following_stop`, `hold`, `resume`, `joint_limit`, `log` (anything else). Everything the server
logged since it started is kept, up to the last 2000.

## Labels (`<id>.labels.json`)

| Key | Values |
|---|---|
| `outcome` | `unlabelled`, `good`, `bad`, `partial` |
| `task` | Free text: what the operator was trying to do. |
| `tags` | Any of `tracking_lost`, `wrong_direction`, `joint_limit`, `jitter`, `gripper_missed`, `collision_estop`, `other`. |
| `notes` | Free text. |
| `labeller`, `labelled_at` | Who labelled it, and when (local time, ISO 8601; null while the outcome is `unlabelled`). |

## The export zip

`README.md` (this file) and, per session, `sessions/<id>/meta.json` (everything but the rows),
`sessions/<id>/rows.jsonl` (one JSON object per row, keyed by column name) and `sessions/<id>/labels.json`.
By default only labelled sessions are exported. Video is never exported.
