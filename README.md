# Real-Time Gesture Control of a 5-DOF Robotic Arm

A Lab-Volt Servo Robot System, Model 5250, follows the operator's hand. Two webcams track the hand with MediaPipe. The hand's position becomes a target point, inverse kinematics turns the target into joint angles, and an open Python library sends the angles to the arm's controller (the RACU) over RS-232. The gripper opens and closes with the hand.

Graduation project, Department of Computer Engineering, Faculty of Engineering, University of Tripoli, Fall 2026.
Author: Alaa A. Alsabei. Supervisor: Dr. Nabil Mohamed Drawil.

![The arm, open and closed](assets/arm/arm-forward-open.png)

## Who this is for

| You are | Start here |
|---|---|
| A student in the department, using the lab's arm | [Quick start: the web app](#quick-start-the-web-app), then [docs/setup-guide.md](docs/setup-guide.md) |
| Anyone with a Lab-Volt 5250, anywhere | [The `labvolt5250` library](#the-labvolt5250-library). It needs only Python and pyserial. |
| A researcher | [What this work adds](#what-this-work-adds) and [Measured results and data](#measured-results-and-data) |

## Safety first

The arm weighs about 20 kg and moves fast enough to hurt someone.

- Keep people and objects more than 750 mm from the arm's base (Lab-Volt user guide, p. 5-1).
- Keep the emergency-stop button within reach whenever the controller is on.
- Wear safety glasses. Tie back hair and loose clothing.
- **Hard home moves every joint to its end and back. Clear the area first.**
- If the controller answers `>ESTOP` to everything, release the button. If it stays latched, switch the controller off and on, then hard home.
- The joint limits in `settings.py` were measured on one arm (University of Tripoli). **Measure your own before moving yours.** The steps are in [docs/lab-checklist.md](docs/lab-checklist.md).

## Quick start: the web app

You need Windows with Python 3.11. Everything below runs in PowerShell from the project folder.

1. Install:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Check the install. Nothing opens a port or a camera:

   ```powershell
   python -m unittest discover -s tests
   ```

3. Practise with a pretend arm and pretend cameras. Nothing moves:

   ```powershell
   python webapp/serve.py --arm fake --cameras fake
   ```

   Open http://localhost:8765 and work down the **Setup** page. Then use the **Session** page to start following, and **History** to replay and label recorded sessions.

4. On the real arm, with two USB webcams. **The arm moves.**

   ```powershell
   python webapp/serve.py --arm real --cameras real
   ```

   The Setup page walks you through each step:
   - pick the serial port;
   - release the e-stop and hard home;
   - find the cameras and mark which is front and which is overhead;
   - enter the printed board's measured size;
   - lock the two cameras together;
   - check the directions.

   It remembers your choices. If a package is missing, the page says which one at the top.

The built site is in `webapp/ui/dist/`, so you don't need Node. To change the pages, see [docs/setup-guide.md](docs/setup-guide.md), section 3.

**More help:**
- the full setup from a new laptop, including the PL2303 serial adapter, the cameras, lens calibration and troubleshooting: [docs/setup-guide.md](docs/setup-guide.md);
- the bring-up and emergency procedures: [docs/runbook.md](docs/runbook.md);
- the server's commands and events: [webapp/README.md](webapp/README.md).

### Without the web app

```powershell
python calibrate_camera.py --camera 0 --name front
python calibrate_camera.py --camera 1 --name overhead
python follow.py          # dry run: real cameras and maths, arm commands only printed
python follow.py --arm    # moves the arm
```

`follow_single.py` follows with one webcam. It needs no lens calibration and no board, so it suits a quick demonstration. Its depth comes from the hand's apparent size, so it is coarser than two cameras.

## The `labvolt5250` library

The library lets Python talk to the 5250's controller. It has no dependency except pyserial and works without the rest of this project:

```powershell
pip install .
```

```python
from labvolt5250.arm import Arm
from labvolt5250.kinematics import inverse, geometric_to_racu

LIMITS = {...}  # {joint: (min_deg, max_deg)} measured on YOUR arm; the library ships none

with Arm.open('COM5', limits=LIMITS) as arm:
    print(arm.status())
    arm.release_estop()
    arm.hard_home()                       # about 38 s; moves every joint: clear the area first
    print(arm.get_position())             # RACU degrees and gripper opening
    angles = geometric_to_racu(inverse(450, 0, 500, pitch=-30))
    arm.move_to({**angles, 'gripper_rotate': 0}, gripper=3)
```

`move_to` sends nothing unless every angle is inside the limits you supplied.

### Functions

**`labvolt5250.arm`**

| Name | What it does |
|---|---|
| `Arm.open(port, limits=None, on_line=None)` | Opens the port at 9600 baud, 8N1. `limits` is `{joint: (min, max)}` in degrees. `on_line` is called with every reply. Use it in a `with` block. |
| `status()` | Sends `remote` and returns the fields of the `?` status line. |
| `release_estop()` | Releases a latched emergency stop. |
| `hard_home(timeout=120)` | Drives every joint to its limit switch and back. Waits for `>END`, and sends `stop` if it times out. |
| `move_to(angles, gripper=0.0, wait=True)` | Moves all five joints together. Refuses angles outside the limits. With `wait=False` it returns at once, for streaming. |
| `idle()` / `moving` | Whether the last move has reported its end. The controller silently ignores a move that arrives while it is moving, so a stream of moves must wait for this. |
| `get_position()` | Joint angles in RACU degrees, and the gripper opening. |
| `get_cartesian()` | Tool point (x, y, z) in mm, from the forward model. |
| `wait_until_still(timeout=30)` | Blocks until two position reads in a row are equal. |
| `stop()` | Interrupts any motion. It doesn't wait for other commands to finish. |
| `torque()`, `free()`, `shutdown()` | The controller's commands of the same names. |
| `limit_problem(angles, limits)` | Why a set of angles is outside the limits, or `None`. Also checks the elbow and wrist bends relative to the link before them. |
| `ArmError`, `EStopError`, `BusyError`, `ArmTimeout`, `LimitError` | Every reply is checked: a latched e-stop, a busy controller, an error reply or silence raises one of these. Nothing is silently ignored. |

**`labvolt5250.kinematics`** (millimetres and degrees)

| Name | What it does |
|---|---|
| `forward(angles, links=OSRI_LINKS)` | Tool point (x, y, z) from joint-relative angles. |
| `inverse(x, y, z, pitch, elbow_up=True, links=OSRI_LINKS)` | Closed-form joint angles for a tool point at a given tool pitch. Raises `ValueError` if the point is out of reach. |
| `racu_to_geometric(angles)`, `geometric_to_racu(angles)` | Convert between the controller's angles (each link above horizontal) and joint-relative angles. |
| `OSRI_LINKS`, `PAPER_2014_LINKS` | The two published sets of link lengths, which disagree (see below). |

**`labvolt5250.units`** and **`labvolt5250.protocol`**

| Name | What it does |
|---|---|
| `degrees_to_counts(joint, deg)`, `counts_to_degrees(joint, counts)` | The controller accepts integer counts only. These convert with Eqs. (1)–(5) of the OSRI paper. |
| `GRIPPER_COUNTS_PER_UNIT` | 20000 counts per gripper unit, from the OSRI Matlab code. |
| `run_command(counts, gripper)` | Builds the `run` string that moves all joints. |
| `parse_line(line)` → `Reply(kind, values, text)` | Classifies a reply: `ok`, `estop`, `busy`, `err`, `limit`, `end`, `step`, `status`, `position` or `unknown`. |

The whole library is about 450 lines. [docs/code-walkthrough-library.md](docs/code-walkthrough-library.md) explains it line by line.

## What this work adds

The 5250 is a common teaching arm, but its serial protocol is not in the manufacturer's user guide. The only open description is Elsharif, Drawil and Osman, "Open Source Interfacing for LabVolt 5250 Robotic Arm" (CIT2017), with its Matlab library. This project builds on that work:

- **A tested Python library.** It runs without hardware: the tests use a fake serial port. It refuses to move outside measured limits, and turns every controller reply into either a result or an error.
- **The controller's behaviour, as observed on a real arm:**
  - which reply spellings it actually sends;
  - that it ignores a `run` sent while it is moving;
  - that the position reply is gripper-first, as in the Matlab code, not base-first as in the paper's table;
  - that `hard_home` takes about 38 s.

  Where the paper's text and its Matlab code differ, the code was taken as authoritative. Each such place is marked in the source.
- **Kinematics.** The forward and inverse models round-trip to 3.6 × 10⁻¹³ mm on 5,946 joint configurations, so they are exact inverses. The two published link-length sets differ, mainly on the upper arm. Because of this, absolute positions are uncertain by about ±30 mm until the arm is measured (`tools/link_sensitivity.py`).
- **Measured joint limits** of one arm, with the elbow and wrist end stops relative to the link before them (`settings.py`).
- **Two-camera hand tracking without synchronised cameras.** Each camera is calibrated once. A ChArUco board then locks the two cameras together, and samples are paired only if their frames are at most 40 ms apart. Each camera tracks up to two hands and keeps the pair that the two views agree on.
- **Three ways to handle a pitch the arm cannot reach:** hold the arm still, search over pitch (Algorithm 1 of the OIKS paper), or solve numerically (SQP). They are compared offline and on the arm in Chapter 5 of the thesis. `tools/compare_ik.py` reproduces the comparison.

## Measured results and data

The results below were measured on the department's arm in November and December 2026:

- **Latency:** the median time from camera frame to command sent was 156 ms on the command line (two cameras; 95th percentile 172–187 ms).
- **Web app latency:** about 650 ms in the web app on 30 November. Its cause was found: a position request held the serial line. The fix has not been tried on the arm.
- **Following lag:** the time from the hand moving to the arm following was 1.3–2.7 s. About 1 s of that is the arm's own move.

The raw material is published so others can analyse it:

| Path | What it is |
|---|---|
| `lab-logs/` | Server output and arm-run logs from the lab sessions. |
| `docs/*-2026-11-30.json`, `docs/*-2026-12-05.json` | Analysed results: latency, IK statistics, tracking quality, move timing, replays. |
| `webapp/demo/` | A recorded following session with labels. The format is in [docs/dataset-schema.md](docs/dataset-schema.md). |
| `docs/measurements/` | Joint-limit readings. |
| `tools/` | The scripts that turned the recordings into the numbers, for example `following_lag.py`, `ik_stats.py`, `tracking_quality.py`, `move_timing.py` and `link_sensitivity.py`. |

## Repository map

| Path | What it is |
|---|---|
| `labvolt5250/` | The arm library. |
| `settings.py` | This setup's port, cameras, joint limits and workspace. Change it for your arm. |
| `hand_tracking.py`, `filters.py`, `vision3d.py` | Camera threads and MediaPipe, the One-Euro filter, and two-camera calibration and triangulation. |
| `following.py`, `follow.py`, `follow_single.py` | The following controller, and the two-camera and one-camera programs. |
| `calibrate_camera.py`, `calibration_check.py` | Lens calibration, and the direction check. |
| `webapp/` | The web app: `serve.py` (server), `backend.py`, and the React site in `ui/`. |
| `tests/` | Tests that need no hardware. |
| `models/arm3d/` | A 3D model of the arm for the browser. |
| `docs/` | Setup guide, runbook, architecture, lab checklist, decision records (`adr/`) and knowledge base. |
| `legacy/` | The first single-camera prototype and early experiments. Kept for reference; nothing imports them. |
| `CONTEXT.md` | Glossary of the project's terms. |

## Sources

- **Serial protocol and unit conversions:** Elsharif, Drawil and Osman, "Open Source Interfacing for LabVolt 5250 Robotic Arm", 1st Conference of Industrial Technology (CIT2017), University of Tripoli.
- **Second set of link lengths:** Al-Tameemi and Hadi, "Kinematics Analysis of 5250 Lab-Volt 5-DoF Robot Arm", Eng. & Tech. Journal 32(A) no. 9, 2014.
- **Pitch search:** Elsharif, Drawil and Elbuni (2017), the OIKS paper.
- **Full reference list:** [docs/knowledge-base/06-research.md](docs/knowledge-base/06-research.md).

The manuals and papers are not included here, because their copyright belongs to their authors and publishers.

## Citing

If this work helps you, please cite it as:

> Alsabei, A. A. (2026). *Real-Time Gesture Control of a 5-DOF Robotic Arm using Computer Vision*. Graduation project, Department of Computer Engineering, University of Tripoli.
