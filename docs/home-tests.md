# Home tests: cameras only, no arm (about 30 min)

These give the camera numbers the thesis still lacks, without the lab:

| Test | Gives | Thesis |
|---|---|---|
| **E3 corners** | how far the triangulated fingertip is from known board points, in mm | Ch 4 E3: first absolute accuracy number |
| **G1 scale** (forward, left, up) | how many mm the cameras measure per mm of real hand motion | half of the supervisor's "3 cm of hand gives how much arm"; the other half is the matrix (×1.5 forward, ×1 otherwise) |
| **E4 still** | jitter of a still hand at home | repeat of the lab numbers |
| *(optional)* **more operators** | T1, T2 and T4 hand motions from other people, for the offline IK replay | Ch 5: more than one operator |

The arm is the pretend one throughout; nothing opens a serial port.

## Before you start

1. **Keep the lab lock.** Locking the cameras at home overwrites `calibration/two_cam_lock.npz`, which belongs with the lab's matrix. Copy it first:
   ```powershell
   Copy-Item calibration\two_cam_lock.npz calibration\two_cam_lock_lab_2026-11-30.npz
   ```
   (After the tests, copy it back the same way the other direction.)
2. Both webcams plugged in: one straight into the laptop, the other on the hub is fine. The Fantech in front of you, the Logitech above, both seeing the table.
3. The board flat on the table, where both cameras see all of it. Tape it down: it must not move during the tests.
4. A meter or ruler, and a box or book of known height.

## Start

```powershell
& "python" -u webapp/serve.py --arm fake --cameras real --front 1 --overhead 0
```
Open http://localhost:8765. Setup: connect, hard home (pretend, a few seconds), cameras on, then step 6: **Lock and save** (not "Use the saved lock": the cameras are not where they were in the lab). You don't need the direction check.

On the Session page, tick the area box, type the test's name in the task box, then Start following. Stop following ends the session. One session per test.

## E3 corners (task `E3 corners`, about 2 min)

Touch the board with the **tip of your index finger** on a point where four squares meet. Hold still for 3 s, lift your hand clear of the board, touch the next point. Do 8 points spread over the board (corners and middle), then 2 points on top of the box.

- Keep the rest of the hand out of the way so both cameras see the fingertip.
- Only use points where four squares meet: the analysis snaps each hold to the nearest such point.

Write down the box height. Afterwards: `python tools/home_accuracy.py corners <session id>`.

## G1 scale (tasks `G1 fwd`, `G1 left`, `G1 up`, about 3 min each)

Lay the meter along the direction being tested: toward the front camera (fwd), sideways (left), or standing upright against the box (up). Hand flat, palm down, the middle of your palm over the meter's 0.

Move the palm to **0, 3, 6, 9, 12, 9, 6, 3, 0 cm**. Hold 3 s at each stop and move to the next in under a second. Nine holds in all; don't pause anywhere else.

Afterwards: `python tools/home_accuracy.py scale <session id>`. If it finds a different number of holds, it says so: redo that session.

## E4 still (task `E4 still`, 30 s)

Rest your forearm on a support and hold the hand still for 30 s. Afterwards: `python tools/home_accuracy.py still <session id>`.

## More operators (optional, tasks `T1 <name>`, `T2 <name>`, `T4 <name>`)

Ask one to five other people to do T1 (slowly to the corners of the box and back), T2 (still near, middle, far, 20 s each) and T4 (2 min of free motion) in front of the cameras. Use first names or initials only; leave **Record video** off so no faces are saved. These need the direction check done once with the home lock (Setup step 6d) so that hand motion maps to arm motion as in the lab. Then the offline replay compares A, B and C over many operators: `python tools/compare_ik.py webapp/sessions/<ids>.json --methods hold search sqp`.

## Then tell me the session ids

I'll run the analyses and put the numbers into Chapters 4 and 5.
