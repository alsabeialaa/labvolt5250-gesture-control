# 01 — Requirements from the proposal

Source: `Graduation Project Proposal - Alaa Alsabei.pdf` (7 pages). Quotes are short. Section numbers are the proposal's own.

## Problem statement (§1), summarised

- Legacy RoboCIM software limits the 5250 to pre-programmed tasks or manual "jogging", with no real-time reaction to a human.
- Data gloves (flex sensors + IMUs) are intrusive, fragile, and need frequent recalibration.
- Proposed answer: non-intrusive, vision-based, human-in-the-loop control, with remote operation from a safe distance, plus a custom Python driver to replace RoboCIM.

## Objectives (§2)

| ID | Objective (proposal wording, condensed) | Measurable? |
|---|---|---|
| O1 | Python driver: reverse-engineer the 5250 serial protocol, "high-performance", bypass RoboCIM | Partly. No performance target given. |
| O2 | CV tracking with OpenCV + MediaPipe of "the 3D coordinates of the human operator's arm and hand joints in real-time" | No accuracy target given. |
| O3 | IK "for the 5-DOF arm" mapping human joint positions to the robot servo angles | Yes, if all 5 joints are solved. |
| O4 | Multi-threaded integration "optimized for minimal latency and high precision" | No latency/precision numbers given. |

## Procedure / phases (§3)

| Phase | Proposal says | Code today |
|---|---|---|
| 1 Driver | pySerial link to RACU; connection, calibration (`hardhome`), articulate movement | `robot_driver.py` has all three. Responses are mostly ignored (see [02](02-hardware-5250-arm.md) §Protocol). |
| 2 Vision | High-frame-rate camera; **MediaPipe Pose/Hands**; stable 3D coords of **shoulder, elbow, wrist, fingertip** | Hands only. Uses wrist (lm 0), thumb tip (4), index tip (8), middle MCP (9), all in **2D pixels**. Depth is inferred from apparent hand size. No Pose. |
| 3 Kinematic mapping | Translate 3D Cartesian → **five** joint angles | 3-joint planar IK (base, shoulder, elbow). Wrist and gripper-rotate are fixed at 0. Gripper is on/off. |
| 4 Integration & testing | Multithreading to decouple vision and control. "Rigorous testing to measure accuracy and response time" | Thread + queue exists. **No tests and no measurements yet.** |
| 5 Documentation | Report: architecture, maths, experimental results | Starts with this knowledge base. |

## Resources and tools (§4)

- Lab-Volt 5250 arm + RACU; reference: OSRI paper (Elsharif, Drawil, Osman).
- Webcam "e.g., Logitech C920 or similar".
- Python 3.x; pySerial, OpenCV, MediaPipe, NumPy **& SciPy** (SciPy is not used in the code yet).

## Not in the proposal (must come from you in Phase 2)

- Timeline / deadlines (the proposal only gives the term, Spring 2025).
- Evaluation criteria and success metrics (no numbers for latency, accuracy or update rate).
- What the examiners grade, and the demo scenario.

## Scope gaps to decide (do not "fix" without your decision)

1. **Hands-only vs Pose+Hands.** The proposal promises arm joints (shoulder/elbow). The code tracks one hand point. Either update the scope statement or add Pose.
2. **"3D coordinates".** The code infers depth from 2D hand size, which is a relative estimate, not measured 3D. MediaPipe also outputs a relative `z` per landmark and "world landmarks" in metres; neither is used.
3. **"5-DOF IK".** Wrist pitch and roll are not solved.
4. **"Rigorous testing to measure accuracy and response time".** No test harness or measurement plan exists.
