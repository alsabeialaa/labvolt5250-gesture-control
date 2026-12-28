# 02 — Hardware: Lab-Volt Servo Robot System, Model 5250

**Citation key:**
- **[UG p. X-Y / PDF n]**: *Servo Robot System Model 5250 User Guide 34175-E0*, printed page X-Y, PDF page n.
- **[OSRI p. n]**: Elsharif, Drawil & Osman, *Open Source Interfacing for LabVolt 5250 Robotic Arm*, CIT2017, PDF page n.

> **Important finding:** the Lab-Volt user guide does **not** contain the RS-232 command protocol, the joint angle ranges, the encoder units, or link lengths. It only describes the teach pendant and the RoboCIM/"Robotics" software. Everything about the serial protocol comes from **OSRI**, which reverse-engineered it by sniffing RoboCIM traffic. So joint limits and link lengths are **unsourced** until you measure them or find a spec sheet ([05](05-open-questions.md) H-3, H-4).

## 1. The machine

| Fact | Value | Source |
|---|---|---|
| Kinematic type | Articulated arm, 5 axes of rotation, 6 servo drives (5 joints + gripper), closed loop via optical encoders | OSRI p. 2; UG p. 1-1 / PDF 15 |
| Joints (pendant names) | Base, Shoulder, Elbow, Wrist P (pitch), Wrist R (roll/rotation), Gripper | UG p. 3-3 / PDF 31 |
| Wrist roll | Can rotate 360° CW or CCW | UG p. 1-1 / PDF 15 |
| Drive | Belts, gears, belt-driven pulleys; gripper via worm gear + spur gears | OSRI p. 2; UG p. 1-1 / PDF 15 |
| Max reach radius | 732 mm (28.5 in) | OSRI p. 2 (cites the Lab-Volt catalogue) |
| Payload / mass | 1.4 kg payload; 20.4 kg robot | OSRI p. 2 |
| Controller | RACU: embedded microprocessor, PID servo loops, floppy drive, TTL I/O, CNC ports, CH1/CH2 external motors | OSRI p. 2; UG p. 1-6 / PDF 20 |
| Link lengths | Base height 380 mm, upper arm 380 mm, forearm 230 mm, gripper (wrist axis to tool point) 150 mm. The authors report about 0.5 % error against the physical arm. The old code's L1 = L2 = 300 mm is wrong by this source. | Al-Tameemi & Hadi 2014, Table 1 ([06](06-research.md) ref. 2). Confirm with a tape measure. |

## 2. Serial link

| Parameter | Value | Source |
|---|---|---|
| Physical | RS-232, RACU rear "Serial Port" → host serial port (cable p/n 93017) | UG p. 2-3 / PDF 25 |
| Baud / framing | 9600 baud, 8 data bits, no parity, 1 stop bit, no flow control | OSRI p. 2, Table I |
| Host → RACU terminator | `0x0D` (CR) | OSRI p. 2–3 |
| RACU → host terminator | `0x0A` (LF) | OSRI p. 3 |
| Encoding | ASCII text commands | OSRI p. 3 |
| COM port range in RoboCIM | COM1–COM6 | UG p. 4-13 / PDF 57 |

Code (`robot_driver.py:14-24`) matches: 9600 8N1, no flow control, 2 s timeout, RTS/DTR forced low. The PL2303 `.exe` suggests a Prolific USB-serial adapter is in use, and `COM5` is hard-coded.

## 3. Protocol rules (OSRI p. 3, §II-C)

1. Commands must be sent **exactly** as found. A missing or extra part can overflow the buffer and **crash the RACU, which then needs a manual reboot**.
2. Every command ends with `0D`. Without it, the interpreter waits forever.
3. **Commands cannot be received while the RACU is executing.** It replies `BSY` or `ERR` if a command arrives before the previous one completes.
4. Only `stop` can interrupt an executing command.
5. The RACU "might crash if unknown commands are sent, or a command is sent while busy" (OSRI p. 6).

## 4. Command set (OSRI p. 3, Table III)

| Command | Meaning | Reply |
|---|---|---|
| `remote` | Status: Ready or Disconnected | — |
| `hardhome` | Drive all joints to their limit switches, then to home (sync encoders) | Streams corrected positions; ends with `END` |
| `shutdown` | Shut down RACU and arm | Ends with `END` |
| `mov 50 Y X` | Jog joint Y (0 gripper, 1 grip-rotate, 2 wrist, 3 elbow, 4 shoulder, 5 base) in direction X (1 CW, −1 CCW) until `stop` or a limit | — |
| `stop` | Override and stop immediately | — |
| `set estop 0` | Release the e-stop lock after the physical button was released | `OK` / `ERR` |
| `free` | Free (de-power) the servo motors | `OK` / `ERR` |
| `torque` | Torque (power) the servo motors | `OK` / `ERR` |
| `Get POS` | Current articulate position | `P A B C D E F 0 0` (base, shoulder, elbow, wrist, grip-rot, gripper) |
| `run 50 0 A B C D E F 0 0 1` | Move all joints concurrently to an articulate position. A gripper, B grip-rotate, C wrist, D elbow, E shoulder, F base. | Position returned **when the final position is reached** |

Notes:
- In Table III the `50` is called "a separator". Whether it is really a speed (RoboCIM speeds are 0–99, UG p. 4-13) is unknown [TO VERIFY].
- **Field order differs between commands.** `run` takes gripper-first (A=gripper … F=base), while `Get POS` returns base-first. The code follows both orders (`robot_driver.py:149-150` and `:179`).
  - **Update 27 Nov 2026:** the base-first `Get POS` order above is what the paper's Table III says, but the OSRI Matlab library's `Get_Degree_Robot` reads it gripper-first, and so does `labvolt5250/arm.py` (`Arm._position`). The lab moves fit gripper-first. Treat the Table III order as a likely error in the paper.
- OSRI's Matlab library also had `Emergency_Robot` (software e-stop). Its serial command is not listed in Table III [TO VERIFY].

### Observed on the real RACU (2026-11-15, COM5 via PL2303)

These facts were observed directly, not taken from any document:
- Replies start with `>` and end with `\n`. A second line can follow, ending `\n\r`.
- While the e-stop is latched, the RACU answers **every** command (including `set estop 0` and `remote`) with `>ESTOP`. It does not reply `OK`/`ERR` as OSRI suggests, and the command is not executed.
- Physically resetting the button **did not** clear the latch. Software release didn't either. **Power-cycling the RACU did.**
- `remote` after the power cycle returned `>OK` followed by a status line: `? 1 1 0 0 0 0 0 0 99 0 0 0 0 0 0 0 0 0 253 0 0 0`. The field meanings are undocumented [TO VERIFY].
- Reading only up to the first `\n` (as the current driver does) leaves the status line in the buffer.
- **If `hardhome` stalls at `>STEP 1`** (seen 2026-11-23): `?` field 8 was non-zero from power-on (a limit switch reading pressed, most likely the wrist pitch on its end). Fix: power-cycle, jog every joint to mid-range, retry. See the lab notebook 2026-11-23.
- **`hardhome` worked**: 37.7 s, `>STEP 1` … `>STEP 14`, `>STEP 16`, `>STEP 18`, then `>END`. After every step there were one or two `?` status lines; steps 15 and 17 were not printed. Final line: `? 1 1 1 0 0 0 0 0 99 0 0 0 0 0 0 0 0 0 253 0 0 0`, so all position fields read 0 at home.
- Tentative reading of the `?` line, from how the fields changed during homing [TO VERIFY]:
  - field 3 went 0 → 1 at the end ("homed" flag?);
  - field 8 took values 16, 8, 4, 2, 32 ("limit switch hit" bits?);
  - field 9 changed between 99, 30 and 75 (speed?);
  - fields 11–15 moved one at a time (joint counts?).
  
  The joint order is not established.
- The driver's `calibrate()` stop condition (`">END" in response`) matches the real end message.
- `Get POS` right after hard home replied `P 0 0 0 0 0 1 0 0 \n` (note the trailing space). That's base … gripper = 0 0 0 0 0 1, which matches OSRI's `P A B C D E F 0 0` layout. The gripper reads 1 count at home.
- **Discrepancy:** OSRI Table III writes `run 50 0 A B C D E F 0 0 1`, while the project's code (`robot_driver.py`, `gripper_test.py`) sends `… F 0 1`, one zero fewer [TO VERIFY with the first move].

## 5. Units: RACU integers ↔ degrees (OSRI p. 3, Eqs. 1–5)

The RACU only accepts integers `n_joint`. OSRI derived one linear map per joint. The example given is that 64995 corresponds to 89.9°.

| Joint | degrees from n | n from degrees (code) | Code location |
|---|---|---|---|
| Wrist | θ = −n × 0.001699 | n = −θ / 0.001699 | `robot_driver.py:31,39` |
| Elbow | θ = −n / 666.66667 | n = −θ × 666.6667 | `:30,38` |
| Shoulder | θ = 105 + n × 0.0015 | n = (θ − 105) / 0.0015 | `:29,37` |
| Base | θ = n / 666.667 | n = θ × 666.667 | `:28,36` |
| Gripper rotate | θ = n / 525 | n = θ × 525 | `:32,40` |
| Gripper open | **no equation in OSRI** | code sends raw `0`/`1` | `:173` |

Observations:
- Shoulder: 0.0015 °/count ≈ 1/666.67, so it's the same scale as base and elbow, with a 105° offset. The wrist scale (0.001699 ≈ 1/588.6) differs.
- Code uses `int()` (truncates toward zero), not `round()`. That's at most 1 count (≈0.0015°), which is negligible.
- **The gripper is a servo with an encoder position**, as `Get POS` returns an integer for it. Sending `0` or `1` probably means "fully closed vs one count open", not open/closed [TO VERIFY on hardware].
- After calibration the arm reports "0, 0, 0, 105, −0.0015" (OSRI p. 5). That's the hard-home pose in degrees: shoulder at 105° and the others at about 0°.

## 6. Homing, limits, speed

| Topic | Fact | Source |
|---|---|---|
| Hard home | Fixed reference point where the robot resets all settings. **Must be done at the start of every session.** | UG p. 3-8 / PDF 36; UG p. 4-17 / PDF 61 |
| Calibration procedure | Each joint drives to its limit switch, the counter is reset, then the joint moves to home | OSRI p. 4 |
| Calibration must block | Sending anything while calibrating causes `BSY` or a crash | OSRI p. 5 |
| Hardware reset | After a hardware reset, always hard home | UG p. 3-9 / PDF 37 |
| Soft limits | "Programmed positions that limit the movement of each articulation… to prevent excessive movements". Pendant menu ON/OFF, **default OFF**. Values are not given. | UG p. 3-9 / PDF 37 |
| Limit switches | Every joint has one. Hitting it gives `*LIMIT ERROR*`, normally self-correcting | UG p. I-1 / PDF 125 |
| Speed | 0–99. RoboCIM defaults: Transit 75, Approach 40, Precision 15 | UG p. 4-13 / PDF 57; UG p. 3-12 / PDF 40 |
| Joint angle ranges | **Not documented.** Code's `smart_home` has `base 150, shoulder 140/30, elbow 100, wrist 90, gripper_rot 180` with no source. | [TO VERIFY] |

## 7. Safety (UG §5 p. 5-1 / PDF 75, plus others)

- No wall or obstacle within **750 mm** of the robot base in any direction (UG p. 2-2 / PDF 24; p. 5-1 / PDF 75).
- The instructor checks the robot and work area before use. Safety glasses at all times. No loose clothing, jewellery or loose hair.
- **The Emergency Stop module must be easily reachable by the operator at all times.**
- If the equipment malfunctions, stop immediately and report it.
- Don't connect or remove cables while the controller is powered (UG p. 2-3 / PDF 25).
- E-stop: pressing it halts everything. A **key** is needed to release the switch (UG p. 1-7 / PDF 21). To resume, the instructor checks the setup and releases the key, then you clear the error (UG p. 3-15 / PDF 43). In software, `set estop 0` only works once the button is physically released, otherwise `ERR` (OSRI p. 6).
- Motor enable/disable push-button on the controller's front panel. A red "Disabled" LED means motors are freed (UG p. 1-6 / PDF 20; p. I-1 / PDF 125).

## 8. Firmware error codes (UG App. I, p. I-1 / PDF 125)

| Error | Meaning / recovery |
|---|---|
| `*EMERGENCY STOP*` | E-stop pushed. Turn the key, then Clear Error. |
| `*LIMIT ERROR*` (G/R/P/E/S/B/1/2) | Limit switch hit. Usually self-correcting; otherwise jog away with the pendant. |
| `*SYSTEM ERROR*` | Illegal instruction. **Power-cycle the controller.** |
| `*CONTROL ERROR*` | A motor controller failed (likely hardware). |
| `MOTORS APPEAR TO BE FREED…` | Motor enable button is off. |
| `*MOTOR ERROR* MOTOR STALL` | Position error. The load is too heavy or blocked. |
| `ROBOT ERROR RUN POINT REFUSED` | Bad point data (speed or position) **or the robot is already executing**. |

How these strings appear on the serial line (versus only on the pendant) is unknown [TO VERIFY].
