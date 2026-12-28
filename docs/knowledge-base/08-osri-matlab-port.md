# 08 — Porting the OSRI Matlab library to Python

Source: M. Elsharif, *LabVolt-5250-Library* (Matlab), https://github.com/Moejoe90/LabVolt-5250-Library, commit `6cd3ffd` (2017-03-27). It is the code behind the OSRI paper. Its README allows educational use only and forbids commercial use; there is no formal licence file. Read on 2026-11-16. The Matlab code was read, not run.

## Function map

| Matlab function | What it does | Python (`labvolt5250`) | State |
|---|---|---|---|
| `init_Robot(port)` | Open the serial port, 9600 8N1, RTS/DTR off | `Arm.open(port)` | Ported. Used on the arm. |
| `Close_Robot` | Close the port | `Arm.close()`, or `with Arm.open(...)` | Ported |
| `Shutdown_Robot` | Send `shutdown`, close the port | `Arm.shutdown()` | Ported. Not yet tried on the arm. |
| `Check_Robot_State` | Send `remote`, fail on `>ERR` / `>ESTOP` | `Arm.status()`; every command also checks its reply | Ported. Used on the arm. |
| `Calibrate_Robot`, `Wait_Robot` | Send `hardhome`, wait for `>END` | `Arm.hard_home()` | Ported, with a timeout the Matlab lacks. Used on the arm. |
| `Release_Emergency` | Send `set estop 0` | `Arm.release_estop()` | Ported. Raises if still latched. |
| `Stop_Robot` | Send `stop` | `Arm.stop()` | Ported. Not yet tried on the arm. |
| `Troque_Robot`, `Free_Robot` | Send `torque` / `free` | `Arm.torque()`, `Arm.free()` | Ported. Not yet tried on the arm. |
| `Pos_Robot` | Raw joint counts | (inside `Arm.get_position`) | Ported |
| `Get_Degree_Robot` | Position in degrees | `Arm.get_position()` | Ported. Field order changed to match (see below). |
| `Go_Robot` | Send a `run` move, return at once | `Arm.move_to(..., wait=False)` | Ported, with limit checking the Matlab lacks. Not yet tried on the arm. |
| `Go_Robot_Lock`, `Wait_For_Robot` | Move, then block until two position reads are equal | `Arm.move_to(...)`, `Arm.wait_until_still()` | Ported. Not yet tried on the arm. |
| `Get_Cart_Robot` | Tool position (x, y, z) from the joint angles | `Arm.get_cartesian()`, `kinematics.forward` | Ported. Home pose reproduces the Matlab formula. |
| `Go_Cart_Robot` | Inverse kinematics, then move | `kinematics.inverse` + `geometric_to_racu` | Maths ported in a simpler closed form. The move wrapper comes with the following loop. |
| `Efficient_cart`, `Ironman_cart` | Generate training tables for the fuzzy system | not needed | Our inverse takes the tool pitch directly, so no fuzzy system is required. |
| `Calib_Cordinates`, `Cam_to_World` | Fit camera pixels to table millimetres with a 2nd-order polynomial | not ported | Replaced by ChArUco calibration and triangulation. Worth citing as the earlier method. |
| `Locate_obj`, `Locate_obj_Color`, `Locate_And_Catch` | Find objects by image difference and colour, then pick them up | not ported | Only relevant if the pick-and-place stretch goal goes ahead. |
| `Move_Joint_Robot` (called, but not in the repository) | Jog one joint with `mov 50 Y X` | not ported | Command is known from the paper's Table III. |

## Where the Matlab code differs from the OSRI paper

The code ran on the arm, so where the two disagree the code is taken as right. Each point still needs one check on the arm.

1. **Position reply order.** The paper's Table III says `get pos` returns base first. `Get_Degree_Robot` reads it as **gripper, gripper rotate, wrist, elbow, shoulder, base**, the same order as the `run` command. Our original Python driver assumed base-first. The library now follows the Matlab order. *Check: jog only the base and see which field changes.*
2. **`run` ending.** The paper prints `… F 0 0 1`. `Go_Robot.m` sends `… %5d 0 1`. Our string matches the Matlab one.
3. **Gripper units.** The paper gives no gripper equation. The code uses `counts = grip × 20000`, and the pick-and-place code opens the gripper with values of 5.5 to 5.7. The original Python driver sent raw 0 or 1, which is one count: effectively no movement.
4. **Flow control.** The paper says none. `init_Robot.m` sets software flow control. Our port uses none, and that worked on 2026-11-15.
5. **Extra replies.** The code also handles `>LIMIT` (a joint reached its limit switch) and `>GRIP_OBJECT` (the gripper closed on something; marked "buggy" by the author). Both are now parsed.
6. **Commands while moving.** The paper says the RACU cannot receive commands while executing. `Wait_For_Robot` polls `get pos` every 0.25 s during a move, so position reads evidently work then. (While the hand-held terminal is jogging we saw `>BUSY` instead.)

## What the Matlab code tells us that nothing else did

- **The RACU's angles are absolute.** `Get_Cart_Robot.m` computes
  `Z = 384 + 360.4·sin(shoulder) + 228.5·sin(elbow) + 165.4·sin(wrist)` and
  `R = 360.4·cos(shoulder) + 228.5·cos(elbow) + 165.4·cos(wrist) + 3`.
  So each of shoulder, elbow and wrist is that link's own angle above horizontal. At home (105°, 0°, 0°) the upper arm leans 15° back from vertical and the forearm and gripper are level. This is the mapping that was missing. `racu_to_geometric()` and `geometric_to_racu()` implement it.
- **Link lengths as used on this arm:** base height 384 mm, upper arm 360.4 mm, forearm 228.5 mm, gripper 165.4 mm, plus a 3 mm radial offset. The 2014 paper says 380 / 380 / 230 / 150. The upper arm differs by about 20 mm, so a tape-measure check is needed. The library defaults to the Matlab values because they were used on this very arm.
- **Joint limits used by the authors** (`Go_Cart_Robot.m`): shoulder −29° to 120°; elbow within −120° to +118° of the shoulder angle; wrist within ±78° of the elbow angle. Base and gripper rotate are not limited there. These are a sourced starting point, to be confirmed by measurement before they go into `Arm(limits=...)`.
- **Move completion** is detected by position polling, not by a reply to `run`.

## Still to verify on the arm

1. Position reply order (jog the base only).
2. A first small `move_to`, to confirm the `run` string and `wait_until_still`.
3. One known angle per joint against a protractor, to confirm the unit equations and the absolute-angle reading.
4. Gripper: what opening one unit corresponds to.
5. Upper-arm length with a tape measure (360.4 or 380 mm).
