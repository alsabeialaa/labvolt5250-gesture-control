# Lab run sheet: 29 and 30 November 2026

These are the last two lab days: after 1 December there is no access to the arm. This sheet puts the open lab work in priority order with a time budget, so that if only one day happens, the thesis still gets what it needs most. Details of each test are in `docs/ik-comparison-tests.md` (T1–T4) and `docs/lab-checklist.md` (checks 5, 6, 11, C3, N1–N6).

**Safety, every time:** area clear to 750 mm around the base, e-stop within reach, glasses on. Nothing that moves the arm or opens the serial port runs from the chat until you say "the arm is clear, run it". You can also start the commands yourself in your own terminal.

## Priority

| Tier | Item | Needed for | Time |
|---|---|---|---|
| **Must** | T1–T4, methods A, B, C in order A B C C B A | Chapter 5's three "Planned:" lines, slide 14 | ~90 min |
| **Must** | G1 scale and G2 accumulated error (section 3b), asked for by the supervisor | How far the arm moves per cm of hand; whether error builds up | ~25 min |
| **Must** | Demo videos: writing (E7), pick-and-place (E8). Short on time: film T3 and T4 instead | The defence (ADR-0001), slides 4 and 18 | ~45 min |
| **Should** | Tape-measure the link lengths (check 6, N1) | Clears 3 `[TO VERIFY]` (Ch 2, Ch 4, App B) | 10 min |
| **Should** | Setup photo and camera positions (N2) | Ch 4 hardware section | 10 min |
| **Should** | Angle check (5) and torque/free (11) (N3) | The last open E1 checks | 15 min |
| Could | Fingertip on board points (C3 / E3) | First absolute accuracy number | 20 min |
| Could | Still hand with the filter on (N5) | Jitter with filter (Ch 4 E4) | 5 min |
| Could | Status field 8, one condition at a time (N6) | Ch 4, App A, Ch 7 | 15 min |

**If only one day:** Must items, then link lengths and the photo. That is about 3.5 hours with setup and the shakedown.
**30 Nov, 2:30–5:00:** setup (to 3:00), shakedown (to 3:10), G1 and G2 (to 3:35), T slots A, B, C only (to 4:20), link lengths with the meter (to 4:30), slots C, B, A if time, copy files at 4:55.

**Full logs:** every session file already saves each loop: the hand from both cameras, the landmarks, the target, the joints sent, the arm's reported joints and the matrix used. To also keep the server's console, start it like this, with the slot's method and name:
```powershell
New-Item -ItemType Directory -Force lab-logs
```
```powershell
python -u webapp/serve.py --arm COM6 --cameras real --ik hold 2>&1 | Tee-Object -FilePath "lab-logs\serve-A-$(Get-Date -Format HHmmss).txt"
```
**If two days:** day 1 = setup, shakedown, T1–T4. Day 2 = demo videos, then the Should and Could items.

## Bring

- Laptop and charger; the PL2303 adapter; the USB hub. One camera must go **directly into the laptop**: the hub can't stream both.
- Both cameras and their mounts; the ChArUco board on its backing.
- A block for T3 and E8; two paper marks or tape for the pick and drop spots.
- A thick black marker and a whiteboard for E7.
- A tape measure; a set square or a phone level.
- A phone on a stand to film the arm. Keep other people's faces out of the frame.
- A USB stick, or cloud access, to copy the session files after each block.

## 1. Setup (30 min, once per day)

1. Plug in the RACU cable and cameras **with the controller off**. Clear the area, then switch it on and set the hand-held terminal to remote host control. After a power cycle the controller answers nothing until you do.
2. Check the COM port in Device Manager: COM6 on the hub, COM5 on the laptop's own port. The driver must be 3.3.11.152, because 3.9.6 refuses the chip.
3. Start the server, method A first:
   ```powershell
   python webapp/serve.py --arm COM6 --cameras real --ik hold
   ```
   If the camera numbers have changed, add `--front N --overhead N`. Last checked: front 2, overhead 0.
4. Setup page: release the e-stop, hard home (34–44 s), then **lock the cameras on the board and run the direction check**. The cameras will have moved since 26 Nov, so the old matrix is not valid. From now on **don't touch either camera** until the T-tests are done: every method must use the same lock and matrix.

## 2. Shakedown (15 min, day 1 only)

The web interface has never driven the real arm (N4). Before the tests count, check it once:

- Start following for about 30 s with small motions. Check that the arm moves the way the hand does, the gripper follows, **STOP** halts it, and a session file appears in History.
- **If the web interface misbehaves**, don't debug in the lab. Use the command-line program:
  ```powershell
  python follow.py --arm --record T1-A-1.csv
  ```
  - The method comes from `IK_METHOD` in `settings.py` (`'hold'`, `'search'` or `'sqp'`), so change it between slots.
  - Warning: `follow.py` doesn't follow the hand's bend, so the pitch stays fixed. The comparison then becomes the "fixed pitch" case of Table 5.1, which is still valid.

## 3. T1–T4 (about 90 min)

Six slots in the order **A B C C B A**. For each slot:

1. Stop the server (Ctrl+C) and start it with the slot's method:
   ```powershell
   python webapp/serve.py --arm COM6 --cameras real --ik hold
   ```
   ```powershell
   python webapp/serve.py --arm COM6 --cameras real --ik search
   ```
   ```powershell
   python webapp/serve.py --arm COM6 --cameras real --ik sqp
   ```
2. Hard home.
3. Run the four tests as four sessions. Before each *Start following*, type its name in the task box, for example `T2 A slot1`.

| Order in the slot | Test | Do | Note on paper |
|---|---|---|---|
| 1 | **T2** still hand (warm-up) | Hold still near, middle and far, 20 s each, on a support if you can | nothing |
| 2 | **T1** edge sweep | From home, slowly to each of the four corners of the box and back, about 60 s | which corners it reached |
| 3 | **T4** free following | 2 min of ordinary use | nothing |
| 4 | **T3** pick and place, 5 tries | Pick the block near home and put it on the high, close mark. Use the same marks in every slot | per try: success yes/no, time |

**T3 drop-off spot, checked offline (Figure 5.1):** at x 210, y 0, z 790 mm, a level gripper breaks the shoulder limit (118° against 113.7° allowed). Only pitches from −35° to −16° reach it. So A should hold there, and B and C should tilt to about −17° and reach it. The window is narrow, so if B and C also fail there, move the mark a little lower or nearer.

Two things to keep in mind:
- Keep the settings the same in every slot: gains, workspace and gripper range. Change only `--ik`.
- One slot (four sessions plus a hard home) takes about 14 min.

**After the six slots**, before anything else, copy `webapp/sessions/` to the USB stick or the cloud.

## 3b. G: scale and accumulated error (about 25 min, method A)

Do this in the middle of the workspace, where all three methods behave the same. Following computes each command as *arm position at start + M × (hand now − hand at start)*. M is `HAND_TO_ARM`, from the direction check, with the forward row multiplied by 1.5. **Expected: 3 cm of hand gives 4.5 cm of arm forward or back, and 3 cm left, right, up or down.** Moves under 5 mm are ignored.

**G1, scale (3 sessions: `G fwd`, `G left`, `G up`):**
1. Lay the meter along the axis being tested: on the table, or on a box if the cameras don't see your hand that low. For up, stand the meter upright against a box.
2. Start following. Move your hand to 0, 3, 6, 9 and 12 cm, then back through 9, 6, 3 and 0. Hold about 3 s at each stop.
3. At each stop, measure the gripper tip's distance from a fixed object (the table edge or a box) and write it down.

| Stop (cm) | 0 | 3 | 6 | 9 | 12 | 9 | 6 | 3 | 0 |
|---|---|---|---|---|---|---|---|---|---|
| fwd: tip (cm) | | | | | | | | | |
| left: tip (cm) | | | | | | | | | |
| up: tip (cm) | | | | | | | | | |

**G2, accumulated error (1 session: `G drift`):**
1. Tape an X where your hand starts. Measure the gripper tip from two fixed references at the start.
2. Do 10 rounds: move your hand out to a different place each time, back to the X, and hold 3 s.
3. After each return, measure the tip from both references.

| Round | start | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ref 1 (cm) | | | | | | | | | | | |
| ref 2 (cm) | | | | | | | | | | | |

**What the analysis gives afterwards:**
- the hand's move as the cameras measured it, against the meter (camera scale);
- the commanded arm move against the hand's measured move (the mapping: expected 1.5 forward and 1.0 on the other axes);
- the arm's reported position against what was commanded (arm tracking);
- the meter against the arm's reported position (true position, including any link-length error).

Each gives a slope (the gain), how straight the line is, and an out-and-back difference (backlash). G2 gives error against round number: a flat line means nothing accumulates. Commands are worked out from the start position, not added onto the last command, so any drift comes from the cameras or the arm.

## 4. Demo videos (about 45 min)

Film with the phone, and also record a session with the task box set to `E7 writing` or `E8 pick`. The method is your choice; use the one you'd present.

- **E7 writing:** marker in the gripper, whiteboard in the workspace. Write a short word, two or three tries, and keep the best.
- **E8 pick-and-place:** 10 tries. Note the successes out of 10.
- Keep 30–45 s of the best take for slides 4 and 18.

## 5. Measurements (Should items, about 35 min)

- **Link lengths (check 6):** arm still and powered, area clear. Measure, in mm:
  - table to the shoulder axis;
  - shoulder axis to elbow axis;
  - elbow axis to wrist axis;
  - wrist axis to the gripper tip.

  Compare with 384 / 360.4 / 228.5 / 165.4 (OSRI Matlab) and 380 / 380 / 230 / 150 (2014 paper).
- **Photo and positions (N2):** one photo of the whole setup. Measure each camera's height above the table and its distance from the arm's base.
- **Angle check (5):** with the terminal, jog the upper arm vertical (set square or phone level), and read the position. Then jog the forearm level and read it again. Expect shoulder 90° and elbow 0°.
- **Torque/free (11):** **hold the arm before `free`**, because the joints may sag. Then send `torque`, and note whether the joints released and what the replies were.

## 6. Could items, if time is left

- **C3 / E3:** with the cameras still locked, hold a fingertip on three marked board points and one at a measured height, about 5 s each. Write down the true positions.
- **N5:** hold the hand still for 10 s while following with the filter on. Note it in the task box as `N5 still filtered`.
- **N6:** read the status line, change one condition (e-stop pressed, or one joint at its switch), and read it again.

## Afterwards

Copy `webapp/sessions/` again, then tell me "lab done". I'll:
- replay the new files through `tools/compare_ik.py`;
- work out the T1–T4 medians, p95 and CDFs;
- fill the Chapter 5 tables and figures as a skeleton, for you to write the prose;
- put the link lengths into the thesis and `labvolt5250`, if they settle which set is right.
