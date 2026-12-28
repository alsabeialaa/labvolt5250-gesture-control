# 00 — Project overview

**Title (from proposal):** Real-Time Gesture Control of a 5-DOF Robotic Arm using Computer Vision
**Student:** Alaa A. Alsabei · **Supervisor:** Dr. Nabil Mohamed Drawil · University of Tripoli, Dept. of Computer Engineering · Term on proposal: Spring 2025

## What the system does (one paragraph)

A webcam watches the operator's hand. MediaPipe Hands finds 21 hand landmarks in each frame. The program measures where the wrist moved since a "home" snapshot (pressed `c`), how big the hand looks (a proxy for depth), and how far apart thumb and index finger are (gripper). Those numbers become a target point in millimetres, an inverse-kinematics (IK) solver turns the point into joint angles, the angles are converted into the controller's integer units, and a `run` command goes over RS-232 (9600 baud) to the Lab-Volt 5250's Robot Arm Control Unit (RACU), which drives the servo motors.

> **Inverse kinematics (IK):** given where you want the tool to be (x, y, z), compute the joint angles that put it there. The opposite, forward kinematics, computes the tool position from the angles.

## Folder contents

| File | What it is |
|---|---|
| `legacy/prototype/main_integration.py` | Entry point. Camera loop on the main thread, `robot_worker` on a background thread, `queue.Queue(maxsize=1)` between them. |
| `legacy/prototype/vision_tracker.py` | `VisionTracker`: camera discovery, MediaPipe Hands setup, distance helper, and a standalone demo loop (`run_vision_loop`). |
| `legacy/prototype/mapping.py` | `KinematicsBrain`: `translate_pixels_to_mm` and a 2-link planar IK `solve_ik`. Pure math; safe to run. |
| `legacy/prototype/robot_driver.py` | `RobotArm`: pyserial driver for the RACU (connect, hardhome, smart_home, free/torque, e-stop release, move/read in degrees). |
| `Graduation Project Proposal - Alaa Alsabei.pdf` | Source of truth for goals and scope → [01](01-requirements-from-proposal.md). |
| `Servo Robot System Model 5250 - User Guide 34175-E0.pdf` | Lab-Volt user guide (124 pp). Covers hardware, teach pendant, RoboCIM/"Robotics" software, safety, error codes. **Does not document the serial protocol or joint angle limits** → [02](02-hardware-5250-arm.md). |
| `OSRI.pdf` | *Open Source Interfacing for LabVolt 5250 Robotic Arm*, Elsharif, Drawil & Osman, 1st Conference of Industrial Technology (CIT2017), University of Tripoli. It reverse-engineered the RACU serial protocol and built a Matlab library. It's the proposal's listed technical reference, and the driver's unit conversions come straight from its Eqs. (1)–(5). Your supervisor is a co-author. |
| `PL2303LegacyUpdaterSetup-1.1.0 (1).exe` | Prolific PL2303 USB-to-serial driver installer. Not run. |

## Knowledge-base map

- [01 Requirements from proposal](01-requirements-from-proposal.md): objectives, phases, and how the current code covers them
- [02 Hardware: 5250 arm](02-hardware-5250-arm.md): protocol, units, limits, safety, with page references
- [03 Software architecture](03-software-architecture.md): modules, threads, dependencies, diagrams
- [04 Data flow](04-data-flow.md): frame → landmarks → pixels → mm → IK → angles → RACU ints → serial
- [05 Open questions](05-open-questions.md): everything Phase 2 must resolve

## Status at the start of this work (2026-11-10)

- Git repo initialised. Initial commit `cfb294f` snapshots the untouched files.
- No tests, no `requirements.txt`, no README.
- Environment found: Python 3.11.9, mediapipe 0.10.21 (`mp.solutions` present), pyserial 3.5, numpy 1.26.4. **Both `opencv-python` 4.13 and `opencv-contrib-python` 4.11 are installed.** They share the `cv2` package, and 4.11 is the one that loads.
- The code has not been run in this session. Only the pure `KinematicsBrain` math was executed (results in [04](04-data-flow.md)).
