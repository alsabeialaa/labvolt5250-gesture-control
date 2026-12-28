# Methods A, B and C: test plan

**Question:** when the tool pitch that was asked for cannot reach the hand's target, is it better to hold the arm still (A, `--ik hold`), to send the nearest pitch that does reach it (B, `--ik search`), or to let an optimiser choose all three angles with the pitch kept close (C, `--ik sqp`)?

B is Algorithm 1 of Elsharif, Drawil & Elbuni (2017), applied to the follower. C is the SQP solver the same paper compares against, started from the angles last sent.

## The code

- **`following.py`:** `Follower(..., ik_method='hold' | 'search' | 'sqp')`. Method B is in `Follower._search`. It tries pitches 1° at a time outward from the one asked for, up to ±90°, the side nearer the last pitch sent first. It keeps the first pitch that is inside `arm.limits` (`labvolt5250.arm.limit_problem`, the same check `Arm.move_to` uses).
- Method C is in `Follower._sqp`. scipy SLSQP over the three link angles (each above horizontal): squared position error (mm²) plus the squared distance from the pitch asked for (rad²), bounded by the joint limits and the same ±90° pitch span as B, with the elbow and wrist bend limits as linear constraints. It starts from the angles last sent (`_sqp_start`; the hard-home pose before the first move). Converged means within 0.5 mm of the target and inside the limits. Needs scipy (`requirements.txt`).
- **`settings.IK_METHOD`** sets the default (`'hold'`). `python webapp/serve.py ... --ik search` overrides it for one run. Every session file records the method used, under `metadata.settings.IK_METHOD`.
- **`tools/compare_ik.py`** replays recorded sessions through both methods offline, with no hardware. Tests: `tests/test_following.py` (`PitchSearch`, `Optimiser`) and `tests/test_compare_ik.py`.

## Part 1: offline replay (done 2026-11-27)

Every session in `webapp/sessions` was replayed through every method with today's settings (C added the same day; times are from the run with all three methods).

| Data | Pitch | Method | Loops stuck | Following error p95 | Pitch change median / p95 | Joint step p95 | Solve time median / p95 |
|---|---|---|---|---|---|---|---|
| real or unrecorded camera, 5 files, 3124 loops | follows the hand | A | 27.2 % | 152 mm | 0 / 0° | 10.1° | 3 / 51 µs |
| | | B | 0 % | 0 mm | 0 / 47° | 10.2° | 7 / 329 µs |
| | | C | 0.8 % | 0 mm | 0 / 47° | 10.1° | 16 / 38 ms |
| | fixed (0°) | A | 23.7 % | 128 mm | 0 / 0° | 8.6° | 2 / 4 µs |
| | | B | 0 % | 0 mm | 0 / 33° | 9.7° | 5 / 194 µs |
| | | C | 0 % | 0 mm | 0 / 33° | 9.8° | 14 / 31 ms |
| all 8 files, including made-up motion | follows the hand | A | 48.2 % | 238 mm | 0 / 5° | 4.5° | |
| | | B | 1.9 % | 0 mm | 4 / 75° | 5.3° | |
| | | C | 2.4 % | 0 mm | 4 / 75° | 5.2° | |

**How to read the table**
- **"Stuck"** means the latest solve was refused, so the arm waits while the hand points elsewhere.
- **"Following error"** is the distance from the hand's target to the tool point of the last pose sent. Here it is IK-level only: the arm's real accuracy is not in it.
- **Method B's cost** is the gripper angle. In 1 attempt in 4 it differs from the hand's, by up to about 47° at the 95th percentile.
- **Smoothness is the same:** the largest joint change per command matches, so B does not flip between sides.
- **Method A's pitch change** (0–11°) comes from its existing halving for the wrist-bend limit.
- **C lands where B does.** Same stuck rate within 1 %, same pitch change and smoothness. Its 0.8 % stuck are solves that did not converge (24 of 663).
- **C's cost is time.** A median of 16 ms and p95 of 38 ms per solve, against B's 0.3 ms p95. The vision loop runs every 50 ms, so C uses most of a loop near the edges. B does not.

**Method C's starting guess** (the paper's question; real or unrecorded camera data, pitch following the hand). `python tools/compare_ik.py --fis <the paper's fis_3angle.fis>` replays C three ways:

| Start | Loops stuck | Joint step p95 | Solve time median / p95 |
|---|---|---|---|
| the angles last sent (what following uses) | 0.8 % | 10.1° | 16 / 38 ms |
| the paper's fuzzy system (`fis_3angle.fis`, read as data) | 4.5 % | 118° | 37 / 83 ms |
| zeros | 42.8 % | 29° | 3 / 34 ms |

- From zeros, SQP falls into local minima, as the paper reports.
- The paper's fuzzy system was tuned for its own arm, not this one. Its guesses converge, but often to the other elbow solution: joint steps of up to 118° between commands.
- The angles last sent are the best start: the arm is always close to its next pose.

Figure: `docs/knowledge-base/diagrams/ik-compare-sqp-start.png`.

Figure: `docs/knowledge-base/diagrams/ik-compare-replay.png`. Full table: `python tools/compare_ik.py`.

**Limits**
- The real or unrecorded files are short: 22 Nov (camera not recorded) and 24 Nov (front camera, by the lab notebook), 130 s in all.
- The 26 Nov two-camera arm runs did not save hand positions, so they could not be replayed.
- The pretend arm takes each move at once, so per-command rates are not comparable with the real arm.

## Part 2: on the arm (needs "the arm is clear, run it")

**Setup**
- Same setup for both methods: cameras locked, the same `HAND_TO_ARM`, a hard home before every run.
- Start the server with `python webapp/serve.py --arm COM6 --cameras real --ik hold` (or `--ik search`, `--ik sqp`).
- Run the methods in **A B C C B A** order, so that getting better with practice does not favour one.
- Type the test name in the task box before *Start following*, so the session file is labelled.

| # | Test | What is done | Measured from the session file |
|---|---|---|---|
| T1 | Edge sweep | From home, move the hand slowly to each of the four fence corners and back, about 60 s. | Loops held at a limit or out of reach (status column); time to reach each corner; pitch sent (`cmd_pitch`) |
| T2 | Still hand | Hold the hand still at a near, a middle and a far point, 20 s each. | Jitter of the target and of the commands. Should be the same for A and B: a check that nothing else changed |
| T3 | Pick and place | Move a block from a mark near home to a mark the arm can reach only with a changed pitch (high and close, around x 210, z 790 mm; check it in the replay first). 5 tries per method. | Success (yes/no), time per try, labels in History |
| T4 | Free following | 2 minutes of ordinary use. | Frame-to-command latency (median, p95), loops stuck |

**After the runs**
- Run `python tools/compare_ik.py <the new session files>`. It gives the pitch asked for against the pitch sent for the same hand path, which the session file does not record.
- Report the median and p95 for every measure, and the T3 success rate out of 5. A CDF per measure, with both methods on one plot, follows the style of the paper.

**Expected:** B and C are stuck less and completes more of the far or high picks. Its cost is a gripper angle that differs from the hand's near the edges. Whether that matters is what T3 shows.
