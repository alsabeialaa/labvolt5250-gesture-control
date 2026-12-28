# 05 — Open questions

Phase 2 will work through these one at a time. When an item is answered, it moves to `CONTEXT.md` (terms) or `docs/adr/` (decisions) and is deleted here. **Goal: this file becomes empty.**

## Settled so far
- G-1 demo → [ADR-0001](../adr/0001-demo-is-recorded-task-videos-plus-optional-live-pick.md). Depth method (C-3) → [ADR-0002](../adr/0002-two-orthogonal-cameras-for-real-depth.md). Web UI → [ADR-0003](../adr/0003-web-app-control-and-monitoring-ui.md) (proposed). Python library + publishing approved → [ADR-0004](../adr/0004-separate-reusable-labvolt-5250-python-library.md). Pouring dropped, pick-and-place added → ADR-0001 rev. Wrist in IK (G-5, D-1) → [ADR-0005](../adr/0005-full-5-dof-following-including-wrist.md). Deadlines and tiers (G-6) → [ADR-0006](../adr/0006-schedule-and-scope-tiers.md). Metrics (G-2) → `CONTEXT.md` § Metrics; numeric targets get set after the first measurements.

## G — Goal, demo, grading
- **G-3** What do the examiners grade (report, demo, code, viva), and with what weights?
- **G-4** Scope: keep Hands-only or add MediaPipe Pose (shoulder/elbow), as the proposal promises? ([01](01-requirements-from-proposal.md) scope gap 1)
- **G-7** What does Dr. Drawil expect beyond the proposal (e.g. reuse or comparison with OSRI's Matlab library)?

## H — Hardware
- **H-1** Arm condition: all six motors work? Any known mechanical faults? (The driver notes `free` "may not physically release the motors".)
- **H-2** Serial: is the PC connected through a PL2303 USB-serial adapter? Is it always COM5? Does the PL2303 legacy driver work on Windows 11?
- **H-3** Joint angle limits per joint (degrees). Where did `base 150, shoulder 30–140, elbow 100, wrist 90, gripper_rot 180` in `smart_home` come from? Measured, or guessed?
- **H-4** Link lengths now come from a published paper (380 / 380 / 230 / 150 mm, see [06](06-research.md) ref. 2). Still open: a tape-measure check, and how the RACU's joint angles relate to the geometric angles in `labvolt5250/kinematics.py` (zero positions and directions for shoulder, elbow and wrist).
- **H-5** Gripper: what RACU integer means fully open and fully closed? (OSRI gives no equation.)
- **H-6** Camera model, resolution, FPS, and mounting (facing the operator? distance? fixed tripod?).
- **H-7** Where do the operator, camera and arm stand relative to each other? Is the 750 mm clearance around the base satisfied?
- **H-8** Is the e-stop module connected, and is its key available during demos?
- **H-9** Does the RACU have a floppy/firmware version you know? Have you ever seen `*SYSTEM ERROR*` or a crash needing a reboot?

## C — Calibration and mapping
- **C-1** Is the pixel→mm ratio (400 mm / 300 px) arbitrary, or was it chosen from a measurement?
- **C-2** Is the robot home target (350, 0, 200) mm measured or arbitrary? From what origin, and is z above the shoulder pivot or above the table?
- **C-4** Should `c` calibration also move the arm to a matching "robot home" first, so the first tracking move is small? (Currently a 27° shoulder and 96° elbow jump.)
- **C-5** Desired feel: mirror (your right → arm's left as seen facing it) or copy? Has the direction been checked on the real arm?
- **C-6** RACU elbow angle convention: relative to the upper arm, or absolute to horizontal? (Decides whether the IK's elbow output is correct.)

## K — Control
- **K-1** Is the `50` in `run 50 0 …` a speed? Have you tried other values?
- **K-2** Do you know how long a typical `run` takes before the RACU replies? Have you seen `BSY` replies?
- **K-3** Target command rate to the arm (e.g. 5 Hz, 10 Hz)? Should a new command be sent only when the target moved more than a deadband (a small zone where changes are ignored)?
- **K-4** Filtering preference: moving average, One-Euro, or Kalman? (Defined in Phase 3. One-Euro is the usual choice for hand tracking.)
- **K-5** Wrist: hold the gripper level, follow hand pitch, or stay fixed?
- **K-6** Gripper-rotate: follow hand roll, or stay fixed?
- **K-7** Tracking lost (no hand): hold position, go home, or stop? After how long?

## S — Safety
- **S-1** Should the software ever auto-release the e-stop (`set estop 0`), or must the operator confirm?
- **S-2** Do you want a software stop key (send `stop`) and a workspace "fence" (clamp targets to a box)?
- **S-3** On serial error or `ERR`/`BSY`: retry, skip, or stop and freeze?
- **S-4** Is a slow, verified move to a start pose acceptable before tracking begins?
- **S-5** Who else is in the lab during tests? Is an instructor required to be present (the manual requires instructor checks)?

## T — Threading and runtime
- **T-1** Keep `queue(maxsize=1)` latest-only semantics? (Recommended.)
- **T-2** Shutdown order: stop the worker, then send `stop`, then `shutdown`? Is `shutdown` desired on every exit, given it powers down the RACU?
- **T-3** Should the standalone `VisionTracker.run_vision_loop` be kept as a camera-only test mode?

## X — Testing, bugs, history
- **X-1** What has been tested on the real arm so far, and what happened? (e.g. the `smart_home` base sweep, `run` moves, tracking end-to-end.)
- **X-2** Known bugs you've already seen?
- **X-3** What is "TestStage3 draft" (referenced in `mapping.py`)? Do you have older stage files or logs?
- **X-4** Is a camera available on this PC now, and may I run camera-only code later (with your OK each time)?
## D — Task demos (from ADR-0001)
- **D-2** Writing: is the whiteboard vertical (on a wall or stand) or flat on the table? How is the marker held: in the gripper fingers, or a spring-loaded holder so the pen can't be crushed into the board?
- **D-4** Live pick: what object (size, weight under the 1.4 kg limit)?

## V — Dual cameras (from ADR-0002)
- **V-1** Overhead camera: which model and resolution, and how is it mounted?
- **V-2** Can both cameras run on one laptop at the same time (USB bandwidth, CPU for two MediaPipe instances)?
- **V-3** Camera calibration target: do you have, or can you print, a checkerboard?

## U — Web app (from ADR-0003)
- **U-1** Explore first, or commit: is the web app a must-have for the defence, or a stretch goal after following works?
- **U-2** Which statistics to show (my proposal is given alongside Q2 in the chat), and should F1 be dropped as a live number?
- **U-3** Browser on the same laptop only, or also from a phone or another PC?

## L — Library (from ADR-0004)
- **L-1** Licence (MIT recommended: short, permissive, and common for teaching code).
- **L-2** Library name (e.g. `labvolt5250`)?

- **X-5** Do you want the `.gitignore` to exclude the PDFs and the `.exe`? (They're in the first commit already. Excluding stops future tracking but keeps that commit.)
