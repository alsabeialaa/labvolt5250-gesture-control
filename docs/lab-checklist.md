# Lab checklist: first session with the new library

Do these in order. Each one confirms something the code currently assumes. Stop at the first surprise and note what happened.

**Before anything moves:** area clear to 750 mm around the base, e-stop within reach, safety glasses on. Say "the arm is clear, run it" in the chat before any step marked **MOVES**.

| # | Step | What you do | What it confirms | Result |
|---|---|---|---|---|
| 1 | Power on, status | Switch the RACU on. The laptop sends `remote`. | Connection. If the reply is `>ESTOP`: power-cycle. | |
| 2 | Hard home **MOVES** | The laptop sends `hardhome` (about 38 s). | Arm is calibrated for the session. | |
| 3 | Position order | With the hand-held terminal, jog **only the base** a little. Return to the main menu. The laptop reads the position. | Whether the position reply is gripper-first (Matlab code) or base-first (paper). | |
| 4 | One joint at a time | Same for shoulder, then elbow, then wrist, then gripper rotate, then gripper. | Which field is which joint, and each joint's direction. | |
| 5 | Angle check | Jog the shoulder until the upper arm is vertical (use a set square or phone level). The laptop reads the position. Repeat with the forearm level. | The unit equations, and that each angle is measured from horizontal (expect shoulder 90, elbow 0). | |
| 6 | Tape measure | Measure shoulder axis to elbow axis, elbow axis to wrist axis, wrist axis to gripper tip, and table to shoulder axis. | Which link lengths are right: 360.4 / 228.5 / 165.4 / 384 (Matlab) or 380 / 230 / 150 / 380 (2014 paper). | |
| 7 | Joint limits | Jog each joint to each end you judge safe. Main menu. The laptop reads. 10 readings. | The limits to give the library. | |
| 8 | First small move **MOVES** | The laptop sends one move: base +5 degrees from home, everything else unchanged. | The `run` string, and that "two equal position reads" detects the end of a move. | |
| 9 | Stop **MOVES** | The laptop starts a slow, larger base move and sends `stop`. | That `stop` interrupts a move. | |
| 10 | Gripper **MOVES** | The laptop sends gripper values 1, 3, 5. You measure the opening each time. Then find the value where the jaws just close, and the widest safe value. | What one gripper unit is; `GRIPPER_RANGE = (closed, open)` in `settings.py`, which lets the gripper follow the hand. Also set `PINCH_RANGE` from `python hand_tracking.py` (hand pinched shut, then wide open; use each median). | |
| 11 | Torque / free | The laptop sends `free`, then `torque`. You feel whether the joints release. | Replies to both, and the "free may not release" note in the old driver. | |

## Camera session (can be a different day; ask before the camera runs)

| # | Step | What it confirms |
|---|---|---|
| C1 | Capture 15 or more views of the ChArUco board per camera, at different angles and distances | Lens calibration; reprojection error should be under 1 px |
| C2 | Lay the board where both cameras see it at an angle; lock the two camera poses | The shared 3D frame |
| C3 | Hold a fingertip on three marked board points and one point at a measured height | Triangulation accuracy in mm |
| C4 | Measure where the board sits relative to the arm's base | The hand-to-arm axis mapping |

## Next lab visit (open items as of 27 Nov 2026)

| # | Item | Why |
|---|---|---|
| N1 | Step 6 above: tape-measure the link lengths | The thesis uses published values; the user expects them to match |
| N2 | Measure each camera's height and position (from the arm base and the table), and take a photo of the setup with no one's face in it | Chapter 4 has no mounting figures or setup photo |
| N3 | Steps 5 and 11 above (angle check, torque/free) | Not yet run on the arm |
| N4 | Try the web calibration wizard and the labelled session recording with the real cameras and arm | Tested only with simulated hardware |
| N5 | Record a still hand with the filter on | Jitter so far is unfiltered |
| N6 | Change one condition at a time and read status field 8 | Confirm it is the limit-switch mask |
