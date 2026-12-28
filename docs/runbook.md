# Runbook

How to operate the system safely. Sources: Lab-Volt user guide 34175-E0 (UG), OSRI (Elsharif, Drawil & Osman, CIT2017), and what was observed on the department's arm in November 2026.

## Safety rules (always)

- No person or object within **750 mm** of the arm's base (UG p. 2-2, p. 5-1).
- The **emergency-stop button** within the operator's reach whenever the controller is on (UG p. 5-1).
- Safety glasses on. Tie back long hair; no loose sleeves, ties or jewellery (UG p. 5-1).
- Never connect or remove cables with the controller powered (UG p. 2-3).
- If the arm does anything unexpected, press the emergency stop first and think afterwards.

## 1. Bring-up

1. Controller **off**. Check the cables: motor drive, motor feedback, emergency-stop module, serial adapter.
2. Clear the area to 750 mm.
3. Switch the controller on. Check the front panel: **MOTORS** button in the Enabled position, red "Disabled" LED off.
4. Check the emergency-stop module: button out, LED off.
5. Run a status check. From Python:
   ```python
   from labvolt5250.arm import Arm
   with Arm.open('COM5') as arm:
       print(arm.status())
   ```
   This sends `remote`, which does not move the arm. A status tuple means the link works. If it raises `EStopError`, go to section 4.
6. **Hard home (the arm moves).** Announce it, check the area, then:
   ```python
   with Arm.open('COM5') as arm:
       arm.hard_home()
   ```
   Every joint drives to its limit switch and back; it took 37.7 s on 2026-11-15. It must be done at the start of every session and after any restart of the controller (UG p. 3-8, p. 3-9).
7. Afterwards `arm.get_position()` should read about 0 for every joint except the shoulder, which reads 105°.

## 2. Camera calibration

**Once per camera** (repeat if the camera's zoom or focus changes):

```bash
python calibrate_camera.py --camera 0 --name front
```

```bash
python calibrate_camera.py --camera 1 --name overhead
```

Hold the board in view and keep changing its angle and distance. Tilt it; do not only hold it flat-on. The tool takes 20 views and reports a reprojection error. Under 1 px is good. Above about 1.5 px, run it again with more varied views.

**Every session** (whenever a camera has moved): run `follow.py`, lay the board flat where **both** cameras see it **at an angle**, and press `c`. Then take the board away.

## 3. Following

1. Dry run first, every session. Arm commands are only printed:
   ```bash
   python follow.py
   ```
   Press `c` (board visible to both cameras), hold your hand in view, press `s`, and move slowly. Check that the printed joint angles change in the direction you expect.
2. With the arm. This is only allowed after the lab checklist is complete and `settings.LIMITS` is filled in:
   ```bash
   python follow.py --arm
   ```
   The arm starts from where it is; only your hand's movement after pressing `s` is copied.
3. Press `q` to stop. The program sends `stop` to the arm on exit, including after an error.
4. To measure latency and jitter (thesis experiment E4), add `--record run.csv` to either command, then:
   ```bash
   python tools/analyse_recording.py run.csv --still 12 22
   ```
   `--still` is the stretch of loop time (column `t`) when the hand rested on a support.

The arm holds still, and the status line says why, when:
- either camera loses the hand;
- the two cameras' pictures are more than 40 ms apart;
- the two views disagree;
- the target is out of reach;
- a joint limit would be crossed.

## 4. Emergency procedure

**To stop the arm:** press the emergency-stop button. In software, `q` in `follow.py` or `arm.stop()` sends `stop`, but the button is the primary stop.

**To recover after an emergency stop:**
1. Remove whatever caused the stop. If someone was hit or anything was damaged, stop the session and report it.
2. Release the button with the key (UG p. 1-7).
3. On the hand-held terminal, if connected: **Esc**, **Clear Error**, **Enter** (UG p. 3-15).
4. In Python, `arm.release_estop()`.
5. If the controller still answers `>ESTOP` (Python raises `EStopError`), switch the controller off, wait 10 s, and switch it on. On 2026-11-15 only a power cycle cleared the latch.
6. Hard home again (section 1, step 6).

## 5. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `EStopError` on every command | Emergency stop latched | Section 4. Power-cycle if releasing the button is not enough. |
| `BusyError` | The hand-held terminal is in a jog or Teach menu, or a move is still running | Return the terminal to the main menu; wait for the move to finish |
| `ArmTimeout` during hard home | No `>END` within 120 s | The library has already sent `stop`. Check the arm for an obstruction, then power-cycle and retry. |
| `ArmError: a joint reached its limit switch` | Target beyond a joint's travel | Tighten `settings.LIMITS` or `settings.WORKSPACE` |
| `LimitError` | A requested angle is outside `settings.LIMITS` | Expected protection; nothing was sent |
| `could not open port 'COM5'` | Wrong port, adapter unplugged, or another program has the port | Check Device Manager; close RoboCIM, serial monitors or other Python windows |
| Status "hand not seen by both cameras" | Hand outside one view, or poor light | Move into both views; add light |
| Status "views disagree" | Calibration stale (a camera was bumped) or fast motion | Press `c` again with the board in view; move more slowly |
| Board not detected | Mirrored image, glare, or board too far | Do not mirror; tilt the board away from lights; move it closer |
| Arm moves the wrong way | `settings.HAND_TO_ARM` does not match where the board lies | Lab checklist step C4 |
| Old environment fails to start | The `.venv` was moved | Recreate it (setup section 2) |
