# Code walkthrough: the `labvolt5250` library and `settings.py`

> **Update 2026-11-27 (commits f76a72c to 93941e3):** the `arm.py` function sections in section 6 were rewritten for the current code (new `_raise_fault`; changes to `_wait`, `idle`, `_drain`, `stop`, `hard_home`, `release_estop`, `move_to`), with current line numbers in their headings. Line numbers inside sections 1 and 8-12 are from before the change and can be off by up to 30 lines in `arm.py`.

This file explains every class, function and method in `labvolt5250/` and every value in `settings.py`.
It is written from the code as it is on 2026-11-27. Line numbers are `path:line`.
Anything the code alone cannot confirm is marked **[TO VERIFY]**.

Callers were found by searching the whole repository, leaving out `legacy/` and `node_modules/`. `robot_driver.py` and `main_integration.py` are an
older, separate driver: they do not import this library at all.

Contents

1. Call flow of one `move_to`
2. `labvolt5250/__init__.py`
3. `labvolt5250/units.py`
4. `labvolt5250/protocol.py`
5. `labvolt5250/kinematics.py`
6. `labvolt5250/arm.py`
7. `settings.py`
8. Locks and threads, all in one place
9. "To change X, edit here"
10. Worked plan: phantom limits (not implemented)
11. Would C make it faster?
12. Things found while writing this

---

## 1. Call flow of one `move_to`

This is the path of one command while following with two cameras (`follow.py`). The web app takes the same
path from `webapp/backend.py:589`, without `TimedArm`.

```
follow.py:174  follower.update(xyz, now, pinch)                       main thread
 |
 +- following.py:137  arm.idle()                     "is the last move finished?"
 |   +- arm.py:130    no move pending -> True at once
 |   +- arm.py:132    take Arm._lock
 |   +- arm.py:138    _drain(): read lines already waiting (see REPLY PATH)
 |   +- arm.py:134    15 s fallback: forget a move with no >END
 |   returns False -> update() returns 'held: arm still moving'; nothing sent
 |
 +- following.py:142  _solve(target, pitch)
 |   +- kinematics.py:39  inverse(x, y, z, pitch)      mm -> joint-relative degrees
 |   +- kinematics.py:67  geometric_to_racu(...)        -> RACU degrees
 |   (+ up to 20 more inverse() calls if wrist_range clamps the pitch, following.py:91)
 |
 +- following.py:146  arm.move_to({...,'gripper_rotate': 0}, gripper=grip, wait=False)
     |  (follow.py:79 TimedArm.move_to wraps it and stamps sent_at after it returns, follow.py:81)
     |
     +- arm.py:212-214  every joint present?            else ValueError
     +- arm.py:215-216  limits configured?              else LimitError
     +- arm.py:217-220  each joint inside its absolute limits?        else LimitError
     +- arm.py:222-227  elbow vs upper arm, wrist vs forearm inside?  else LimitError
     +- arm.py:228      units.py:30 degrees_to_counts() for each of 5 joints
     +- arm.py:229      take Arm._lock
     +- arm.py:230      protocol.py:41 run_command(counts, gripper counts)
     |                     -> 'run 50 0 G R W E S B 0 1'
     +- arm.py:70       _send(command)
     |   +- arm.py:71   _drain()                  read any old reply first
     |   +- arm.py:72   ser.reset_input_buffer()  throw away anything else unread
     |   +- arm.py:73   ser.write(command + '\r') ASCII bytes -> pyserial -> PL2303 -> RS-232, 9600 8N1
     |   +- arm.py:74   ser.flush()               wait until the bytes are out [TO VERIFY: Windows pyserial]
     +- arm.py:231      _moving_since = now       "a move is pending"
     +- release lock; wait=False so return None (arm.py:232 skipped)

REPLY PATH (nothing waits for it; it is picked up later)
  RACU moves the arm, then sends '>END\n' (seen on the real arm, the lab notebook).
  The bytes sit in the operating system's serial buffer.
  Next loop: following.py:137 arm.idle() -> arm.py:133 _drain()
     +- arm.py:142  ser.readline()           one line, up to ser.timeout = 0.2 s
     +- arm.py:145  protocol.py:27 parse_line(raw) -> Reply(kind='end')
     +- arm.py:147  on_line(reply)           web app only: backend.py:622
     +- arm.py:148  kind in end/err/limit/estop -> _moving_since = None
  idle() returns True, so the next update() may send the next run.

With wait=True instead (only tools/set_gripper.py:21 does this):
  arm.py:233 sleep(poll) -> arm.py:185 wait_until_still()
     loop: _command('Get POS') -> _send -> _wait -> parse_line -> Reply('position')
     until two reads in a row are equal -> _position(counts) -> dict of degrees.
```

What the RACU replies to `run` before `>END` is not established. The pretend RACU sends `>RUN` then `>END`
(`webapp/backend.py:663`), and the progress log says that spelling was never checked on the arm
(the lab notebook) **[TO VERIFY]**. The code does not depend on it: an unknown line is skipped.

---

## 2. `labvolt5250/__init__.py`

One line: a docstring (`labvolt5250/__init__.py:1`). It exports nothing. Every caller imports the
submodules directly, for example `from labvolt5250.arm import Arm`.

---

## 3. `labvolt5250/units.py` — degrees and RACU counts

The RACU only accepts whole numbers per joint ("counts"). This file holds the straight-line maps.

### `_MAP` (`labvolt5250/units.py:9-15`)
`{joint: (degrees per count, degrees at zero counts)}` for base, shoulder, elbow, wrist, gripper_rotate.
Elbow and wrist have a negative scale: more counts means a smaller angle. Shoulder is 105 deg at zero counts,
so hard home (all counts 0) puts the upper arm at 105 deg above horizontal.

### `JOINTS` (`labvolt5250/units.py:16`)
`('base', 'shoulder', 'elbow', 'wrist', 'gripper_rotate')`, in that order. The gripper opening is not a
joint here. Used by `protocol.run_command`, `Arm._position`, `Arm.move_to`, `tools/set_gripper.py:14`.

### `GRIPPER_COUNTS_PER_UNIT` (`labvolt5250/units.py:20`)
20000. One "OSRI gripper unit" is 20000 counts. The physical meaning of a unit is not documented; the lab
measured 1 unit about 10 mm, 3 about 45 mm, 5 about 76 mm (`settings.py:52`). Used at `arm.py:174` and
`arm.py:230`.

### `_joint(joint)` (`labvolt5250/units.py:23-27`)
- Does: looks up a joint's `(scale, offset)`.
- In: joint name (str). Out: tuple of two floats.
- Raises `ValueError` with the list of known joints for an unknown name.
- Called by: `degrees_to_counts`, `counts_to_degrees` only.

### `degrees_to_counts(joint, degrees)` (`labvolt5250/units.py:30-32`)
- Does: RACU degrees -> counts, rounded to the nearest whole count (`round`).
- In: joint name; angle in RACU degrees. Out: int counts.
- One count is about 0.0015 deg (base, shoulder, elbow), 0.0017 deg (wrist), 0.0019 deg (gripper rotate),
  so the rounding error is under 0.001 deg.
- Called by: `Arm.move_to` (`arm.py:228`); tests (`tests/test_units.py`).
- Calls: `_joint`.

### `counts_to_degrees(joint, counts)` (`labvolt5250/units.py:35-37`)
- Does: counts -> RACU degrees. The exact inverse of the line above (before rounding).
- In: joint name; int counts. Out: float degrees.
- Called by: `Arm._position` (`arm.py:173`); tests.

No loops, locks or threads in this file.

---

## 4. `labvolt5250/protocol.py` — the text on the wire

Commands are ASCII ending in CR (`\r`); replies are lines ending in LF (`\n`) (`labvolt5250/protocol.py:3`).

### `_WORDS` (`labvolt5250/protocol.py:10-17`)
Fixed reply words and the "kind" each one maps to. Seen on the real RACU: `>OK`, `>ESTOP`, `>BUSY`, `>END`.
Only from OSRI, never seen: `>ERR`, `>LIMIT`, `>GRIP_OBJECT`, and the spellings `BSY`, `>BSY`, `ERR`.

### `class Reply` (`labvolt5250/protocol.py:20-24`)
A frozen dataclass (it cannot be changed after it is made).
- `kind`: one of ok, estop, busy, err, limit, grip_object, end, step, status, position, unknown.
- `values`: tuple of ints (for step, status and position lines), else `()`.
- `text`: the line without surrounding spaces.
- Made by: `parse_line`. Read by: `Arm._wait`, `Arm._drain`, `Arm.status`, `Arm.get_position`,
  the web app's `_on_line` (`webapp/backend.py:622`).

### `parse_line(line)` (`labvolt5250/protocol.py:27-38`)
- Does: turns one reply line into a `Reply`.
- In: str (may hold `\n`, `\r`, spaces). Out: `Reply`.
- Steps: strip; if the whole text is in `_WORDS`, return that kind (`protocol.py:29-30`). Else split off
  the first word; `>STEP` -> step, `?` -> status, `P` -> position (`protocol.py:32`), and read the rest as
  integers. If any piece is not an integer, fall through to `unknown` (`protocol.py:36-38`).
- Never raises. Anything it does not know becomes `unknown`, which `_wait` skips.
- Called by: `Arm._wait` (`arm.py:83`), `Arm._drain` (`arm.py:145`); tests (`tests/test_protocol.py`).
- Loop: one generator over the numbers (`protocol.py:35`); ends at the end of the line.

### `run_command(counts, gripper)` (`labvolt5250/protocol.py:41-52`)
- Does: builds the "move all joints at once" command.
- In: `counts` = `{joint: int}` for all five JOINTS; `gripper` = int counts. Out: str without the CR.
- Order on the wire: gripper, gripper_rotate, wrist, elbow, shoulder, base (`JOINTS` reversed,
  `protocol.py:49`). Format: `'run 50 0 ' + six numbers + ' 0 1'` (`protocol.py:52`).
- Raises `ValueError` if any field is not exactly `int` (`protocol.py:50-51`). A float such as `5.0`
  is refused, and so is `True` (because `type(True) is bool`).
- The meaning of `50` and of the trailing `0 1` is not established (`protocol.py:44-47`) **[TO VERIFY]**.
- Called by: `Arm.move_to` (`arm.py:230`); tests.
- Lengths (counted with the code, plus 1 for the CR): at hard home `run 50 0 0 0 0 0 0 0 0 1` is
  **25 characters**. A typical following pose is about **45-50**. The longest the current `LIMITS` and
  `GRIPPER_RANGE` allow is about **54-56** (6-digit gripper, five fields of up to 7 characters with a
  minus sign).

No locks or threads.

---

## 5. `labvolt5250/kinematics.py` — millimetres and angles

Pure maths. No serial port, no state, no locks, no threads. Safe to run anywhere.

Two kinds of angle are used, and mixing them up is the easiest mistake to make:
- **RACU angles**: shoulder, elbow and wrist are each link's own angle above horizontal. `Arm`,
  `settings.LIMITS` and the wire use these.
- **Joint-relative ("geometric") angles**: elbow is the forearm relative to the upper arm, wrist is the gripper
  relative to the forearm. `forward` and `inverse` use these (`kinematics.py:9-14`).

### `OSRI_LINKS`, `PAPER_2014_LINKS` (`labvolt5250/kinematics.py:23-24`)
`(base height, upper arm, forearm, gripper, radial offset)` in mm. `OSRI_LINKS` is the default everywhere.
`PAPER_2014_LINKS` is only used by `tools/plot_kinematics.py` and `tests/test_kinematics.py`. Neither set
has been measured on this arm (`kinematics.py:7`) **[TO VERIFY with a tape measure]**.

### `forward(angles, links=OSRI_LINKS)` (`labvolt5250/kinematics.py:27-36`)
- Does: joint angles -> where the tool point is.
- In: dict with `base`, `shoulder`, `elbow`, `wrist` in joint-relative degrees (other keys ignored).
  Out: `(x, y, z)` in mm, arm frame (x forward, y left, z up, origin on the floor under the base axis).
- How: adds the three links in the vertical plane (radius `r`, height `z`), then turns that plane by the
  base angle.
- Example (run here): RACU home `{base 0, shoulder 105, elbow 0, wrist 0}` gives (303.6, 0.0, 732.1) mm.
- Called by: `Arm.get_cartesian` (`arm.py:183`); `tools/plot_kinematics.py:29,66,87,92`; tests
  (`tests/test_kinematics.py`, `tests/test_following.py`, `tests/test_backend.py:269`).

### `inverse(x, y, z, pitch, elbow_up=True, links=OSRI_LINKS)` (`labvolt5250/kinematics.py:39-59`)
- Does: the tool point you want -> the joint angles that put it there.
- In: x, y, z in mm; `pitch` = tool angle above horizontal in degrees; `elbow_up` picks the elbow-above
  solution. Out: dict `base`, `shoulder`, `elbow`, `wrist` in joint-relative degrees.
- How: step back from the tool point along the gripper to the wrist axis (`kinematics.py:47-48`), solve the
  two-link triangle with the law of cosines (`kinematics.py:49`), then the wrist takes whatever is left of
  the pitch (`kinematics.py:58`).
- Raises `ValueError` if the point is out of reach at that pitch (`kinematics.py:50-51`).
- It does **not** know the joint limits. A solution can be valid maths and still be refused by `move_to`.
- Base comes from `atan2(y, x)`, so it never reaches back over the top; for a point behind it turns the
  base about 180 deg instead.
- `elbow_up=False` is never used outside tests and `tools/plot_kinematics.py:92`.
- Cost (timed here, pure function): about 1.5 microseconds together with `geometric_to_racu`.
- Called by: `Follower._solve` (`following.py:87,94,98`), `webapp/backend.py:475`,
  `tools/plot_kinematics.py:92`, tests.

### `racu_to_geometric(angles)` (`labvolt5250/kinematics.py:62-64`)
- Does: RACU degrees -> joint-relative degrees. `elbow - shoulder`, `wrist - elbow`. Other keys copied.
- In/Out: dict of degrees. Makes a new dict; the input is not changed.
- Called by: `Arm.get_cartesian` (`arm.py:183`), `webapp/backend.py:634` (pose poll),
  `tools/plot_kinematics.py:51`, tests.

### `geometric_to_racu(angles)` (`labvolt5250/kinematics.py:67-70`)
- Does: the reverse. `elbow = shoulder + elbow`, `wrist = elbow + wrist`.
- Called by: `Follower._solve` (`following.py:87,94,98`), `webapp/backend.py:476`, tests.

---

## 6. `labvolt5250/arm.py` — talking to the RACU

### Exceptions (`labvolt5250/arm.py:20-37`)

| Class | Means | Raised at |
|---|---|---|
| `ArmError` | base class; also a plain `>ERR`, or a limit **switch** (`>LIMIT`) | `arm.py:92`, `arm.py:94` |
| `EStopError(ArmError)` | RACU latched in e-stop | `arm.py:87` |
| `BusyError(ArmError)` | RACU busy (moving, or the hand-held terminal is jogging) | `arm.py:90` |
| `ArmTimeout(ArmError)` | no finishing reply in time | `arm.py:97`, `arm.py:204` |
| `LimitError(ArmError)` | the **software** limits refused a move; nothing sent | `arm.py:216,220,227` |

Note the naming: `LimitError` is the software check. A real limit switch reply raises plain `ArmError`.

Who catches them: `following.py:147` (`LimitError` -> `'held: joint limit'`); `webapp/backend.py:30`
maps each class to an error code, `backend.py:142-147` turns them into messages, `backend.py:590` stops
following on any `ArmError`, `backend.py:631` ignores them in the pose poll. `wait_until_still` swallows
`BusyError` (`arm.py:198`). `hard_home` catches `ArmTimeout` (`arm.py:160`).

### `class Arm`

#### `__init__(self, ser, limits=None, on_line=None)` (`labvolt5250/arm.py:41-47`)
- Does: wraps an already open port.
- In: `ser` = anything with `write`, `flush`, `readline`, `reset_input_buffer`, `close` (and, optionally,
  `in_waiting`); `limits` = `{joint: (min_deg, max_deg)}` in RACU degrees; `on_line` = function called with
  every `Reply`.
- Makes `self._lock = threading.Lock()` (`arm.py:47`). This is the only lock in the library.
- `_moving_since` is **not** set here; the code reads it with `getattr(self, '_moving_since', None)`.
- Called by: `Arm.open` (`arm.py:57`); `fake_arm` (`webapp/backend.py:683`); tests with a fake port.

#### `open(cls, port, limits=None, on_line=None)` (classmethod, `labvolt5250/arm.py:49-57`)
- Does: opens the real serial port and returns an `Arm`.
- In: port name such as `'COM6'`. Settings used: 9600 baud, read timeout 0.2 s, DTR and RTS low before
  opening, pyserial defaults for 8N1 and no flow control (`arm.py:54-55`).
- No write timeout is set, so `write` can wait for ever if the line is stuck **[TO VERIFY]**.
- Imports `serial` inside, so tests run without pyserial (`arm.py:51`).
- Called by: `follow.py:139`, `follow_single.py:59`, `webapp/serve.py:149`, `tools/set_gripper.py:18`.

#### `close`, `__enter__`, `__exit__` (`labvolt5250/arm.py:59-66`)
- `close` closes the port. No lock, no `stop` first.
- `__enter__`/`__exit__` let you write `with Arm.open(...) as arm:`; leaving the block closes the port.
  Only `tools/set_gripper.py:18` uses `with`.
- `close` is called by `follow.py:190`, `follow_single.py:105`, `shutdown` (`arm.py:167`).

#### `_send(self, command)` (`labvolt5250/arm.py:70-74`)
- Does: sends one command.
- In: command text without CR. Out: nothing.
- Steps: `_drain()` (read an old `>END` first, so `idle()` stays right), `reset_input_buffer()` (throw away
  any other unread bytes), write the ASCII bytes plus `\r`, `flush()`.
- Lock: does **not** take the lock itself; the caller must hold it. `shutdown` calls it without the lock
  (`arm.py:166`).
- Called by: `_command` (`arm.py:101`), `status` (`arm.py:109`), `move_to` (`arm.py:230`), `shutdown`
  (`arm.py:166`).

#### `_wait(self, done, timeout)` (`labvolt5250/arm.py:76-101`)
- Does: reads reply lines until one of the kinds in `done` arrives.
- In: `done` = tuple of kinds, e.g. `('ok',)`; `timeout` in seconds. Out: the finishing `Reply`.
- Loop (`arm.py:79`): `while time.monotonic() < deadline`. Each pass reads one line; `readline` itself
  waits up to 0.2 s (the port timeout), so the real wait can be up to about `timeout + 0.2` s.
  - empty line or silence: go round again (`arm.py:81-82`);
  - every line goes to `on_line` first (`arm.py:84-85`);
  - `end` while a streamed move is pending: the move is over (`arm.py:86-87`). Added 27 Nov: before, an
    `>END` that arrived during a pose poll was skipped and following waited the 15 s fallback;
  - `err` or `limit` while a streamed move is pending: also saved in `_fault` (`arm.py:88-89`), because the
    caller of this command (the web app's pose poll) may swallow the exception. The next `move_to` or
    `idle()` raises it again;
  - `estop` -> `EStopError`, `busy` -> `BusyError`, `err` -> `ArmError`, `limit` -> `ArmError`
    (`arm.py:90-98`). These are checked **before** `done`, so you cannot wait for an `estop` on purpose;
  - kind in `done` -> return it (`arm.py:99-100`);
  - anything else (status, step, unknown) is skipped.
- Ends: return, one of the four exceptions, or `ArmTimeout` at the deadline (`arm.py:101`).
- Lock: none taken; caller holds it.
- Called by: `_command` (`arm.py:106`), `status` (`arm.py:113-114`).

#### `_command(self, command, done=('ok',), timeout=3)` (`labvolt5250/arm.py:103-106`)
- Does: one request and its reply, under the lock.
- Out: the finishing `Reply`.
- Lock: holds `_lock` for the whole round trip, including the wait.
- Called by: `release_estop`, `torque`, `free`, `hard_home`, `get_position`, `wait_until_still`.

#### `status(self)` (`labvolt5250/arm.py:110-115`)
- Does: sends `remote`, waits for `>OK`, then for the `?` status line. Returns its numbers (tuple of ints).
  Their meaning is not established (`arm.py:107`) **[TO VERIFY]**.
- The RACU only sends the `?` line on the first `remote` after power-on (the lab notebook, 2026-11-26).
  A second call will wait 3 s and raise `ArmTimeout` **[TO VERIFY that this is what the web app sees]**.
- Lock: held for both waits (up to about 6 s).
- Called by: `webapp/backend.py:165` (on connect, to detect a latched e-stop); tests.

#### `release_estop`, `torque`, `free` (`labvolt5250/arm.py:117-125`)
- Send `set estop 0`, `torque`, `free`; each waits up to 3 s for `>OK`.
- `release_estop` also forgets a saved fault (`arm.py:119`): the stop you are recovering from is not news.
- Called by: `webapp/backend.py` (release, torque and free buttons); tests.

#### `MOVE_TIMEOUT` (`labvolt5250/arm.py:127`)
15.0 s. After this long with no `>END`, `idle()` forgets the pending move.

#### `idle(self)` (`labvolt5250/arm.py:129-143`)
- Does: says whether the last `move_to` has reported its end. Never waits for the arm.
- Out: bool. **Can raise** (since 27 Nov) `EStopError` or `ArmError` if the controller reported an
  e-stop, a limit switch or an error during a streamed move (`_raise_fault`, `arm.py:136`, `:140`).
- Steps: if no move is pending, raise any saved fault, else return True without the lock (`arm.py:135-137`).
  Otherwise take the lock and `_drain()` (`arm.py:138-139`), raise any fault it found (`arm.py:140`), and if
  the move is older than 15 s, forget it (`arm.py:141-142`).
- Why it exists: the RACU silently drops a `run` that arrives while it is moving (`arm.py:132-133`).
- Lock: takes `_lock` only when a move is pending. If another thread holds it (a 38 s hard home), it waits.
- Called by: `Follower.update` (`following.py`, through `getattr`, so a fake arm without `idle` counts as
  always idle). An exception here leaves `Follower.update`: the command-line programs end (their `finally`
  sends `stop`); the web app stops following and shows the error.

#### `_drain(self)` (`labvolt5250/arm.py:145-158`)
- Does: reads the reply lines already waiting. `end`, `err`, `limit` or `estop` ends the pending move
  (`arm.py:155-156`), and `err`, `limit` or `estop` is also saved in `_fault` (`arm.py:157-158`).
- Loop (`arm.py:147`): runs while a move is pending **and** `in_waiting` is non-zero. A port without
  `in_waiting` (the test fakes) counts as 1, so it reads until `readline` returns empty (`arm.py:149-150`).
- "Never blocks" is nearly true: if half a line has arrived, `readline` waits up to 0.2 s for the rest.
- Raises nothing itself; `_raise_fault` does that for its callers.
- Lock: none taken; callers hold it (`idle`, `move_to`, and `_send` under its caller's lock).

#### `_raise_fault(self)` (`labvolt5250/arm.py:160-170`), new 27 Nov
- Does: if a fault was saved, clears it and raises it once: `estop` -> `EStopError`, `limit` -> `ArmError`
  ("limit switch during the move"), `err` -> `ArmError` with the reply text.
- Why: before 27 Nov an `>ESTOP` during following only ended the pending move, and the follower kept
  reporting "sent". The code walkthrough found it.
- Called by: `idle` (`arm.py:136`, `:140`), `move_to` (`arm.py:257`, under the lock, before anything is sent).

#### `stop(self)` (`labvolt5250/arm.py:172-176`)
- Does: writes `stop\r`, flushes, and ends the pending move (`arm.py:176`). The last part was added 27 Nov:
  a stopped move sends no `>END`, so `idle()` used to wait the 15 s fallback. Does not wait for a reply.
- Lock: **deliberately none**, so it works during a 38 s hard home or a wait. The cost: if another thread is
  writing a `run` at that moment, the two writes could in theory mix on the wire **[TO VERIFY whether
  pyserial on Windows keeps each write whole]**.
- Called by: `hard_home` (`arm.py:183`), `follow.py` and `follow_single.py` (`finally`), the web app's STOP,
  its error guard and Ctrl+C.

#### `hard_home(self, timeout=120)` (`labvolt5250/arm.py:178-185`)
- Does: sends `hardhome` and waits up to 120 s for `>END` (real runs: about 34-44 s). Moves the whole arm to
  its limit switches and back.
- On `ArmTimeout` it sends `stop` and re-raises. Other errors are raised without `stop`.
- On success it forgets a saved fault (`arm.py:185`).
- The software `limits` are not used. This is by design: the hard home must touch the switches.
- Lock: held for the whole homing (`_command`), so every other locked call waits that long. The web app
  refuses a hard home while following (since 27 Nov).
- `>STEP n` lines go to `on_line`; the web app turns them into progress.

#### `shutdown(self)` (`labvolt5250/arm.py:187-190`)
- Sends `shutdown` and closes the port. No lock, no reply read.
- Called by: tests only (`tests/test_arm.py:219`). Unused by the applications.

#### `_position(counts)` (staticmethod, `labvolt5250/arm.py:192-198`)
- Does: the numbers of a `P ...` line -> `{joint: RACU degrees, 'gripper': units}`.
- In: tuple of ints, gripper first: gripper, gripper_rotate, wrist, elbow, shoulder, base (`arm.py:171-172`).
  Out: dict.
- `knowledge-base/02-hardware-5250-arm.md:55` still says `Get POS` is base-first. The code says
  gripper-first, and the lab move of 2026-11-23 (base +5.00 deg, others unchanged to 0.01 deg, the lab notebook)
  fits the code. The knowledge-base line looks out of date **[TO VERIFY and fix the doc]**.
- Called by: `get_position` (`arm.py:179`), `wait_until_still` (`arm.py:201`).

#### `get_position(self)` (`labvolt5250/arm.py:200-202`)
- Sends `Get POS`, waits up to 3 s for a `P` line. Out: dict of RACU degrees plus `gripper` in units.
- Lock: one round trip (8 characters out, about 25-50 back).
- Called by: `get_cartesian`; `Follower.start` (`following.py:60`); the web app pose poll every 0.25 s
  (`webapp/backend.py:630`); `tools/set_gripper.py:19,22`; tests.

#### `get_cartesian(self)` (`labvolt5250/arm.py:204-206`)
- `get_position` -> `racu_to_geometric` -> `forward`. Out: `(x, y, z)` mm.
- Called by: `Follower.start` (`following.py:59`), `follow_single.py:81`; tests.
- `Follower.start` calls `get_cartesian` and then `get_position`: two `Get POS` round trips where one would do.

#### `wait_until_still(self, timeout=30, poll=0.25)` (`labvolt5250/arm.py:208-227`)
- Does: polls `Get POS` until two reads in a row are equal, then returns that position.
- Loop (`arm.py:195`): until the deadline. Each pass: one `_command` (its own timeout `min(3, timeout)`),
  then `sleep(poll)`. `BusyError` counts as "still moving" (`arm.py:198-199`). Other `ArmError`s, including
  `ArmTimeout` from one read, leave the loop at once.
- Ends: return when equal (`arm.py:200-201`), or `ArmTimeout` after `timeout` s (`arm.py:204`).
- Fastest return: about two reads and one `poll` sleep, plus the `poll` sleep before it in `move_to`.
- Known gap (`arm.py:190-191`): two equal reads can happen before the move starts.
- Lock: taken and released for each read, so other threads can slip in between reads.
- Called by: `move_to` with `wait=True` (`arm.py:234`); tests.

#### `move_to(self, angles, gripper=0.0, wait=True, timeout=30, poll=0.25)` (`labvolt5250/arm.py:229-268`)
- Does: checks the target against the limits, then sends one `run` for all five joints and the gripper.
- In: `angles` = `{joint: RACU degrees}` for all five JOINTS (extra keys ignored); `gripper` in OSRI units;
  `wait`, `timeout` and `poll` in seconds.
- Out: with `wait=True`, the position dict when still; with `wait=False`, `None`.
- Checks, in order, all before anything is sent:
  1. all joints present (`arm.py:235-237`) -> `ValueError`;
  2. limits configured (`arm.py:238-239`) -> `LimitError`;
  3. **absolute limits**, loop over JOINTS (`arm.py:240-243`); the test is `arm.py:242`
     `if not low <= angles[joint] <= high`. NaN fails it too;
  4. **relative limits**, loop over two pairs (`arm.py:245-250`), applied only if `elbow_vs_upper_arm` /
     `wrist_vs_forearm` are in `limits`;
  5. **gripper** (since 27 Nov, `arm.py:251-253`): inside `limits['gripper']` if given (settings.py: 0.0 to
     5.5 units), otherwise at least 0. NaN fails.
- Then `degrees_to_counts` (`arm.py:254`), and under the lock (`arm.py:255-259`): `_drain`, then
  `_raise_fault` (a fault from the last move refuses this one, and nothing is sent), then `run_command` and
  `_send`, then mark the move pending.
- Lock: held only while sending (about 50 ms of bytes at 9600 baud, an estimate), not while the arm moves.
- `wait=True` (`arm.py:260-268`): `sleep(poll)`, then `wait_until_still`, then clear the pending move. If
  `wait_until_still` raises, the saved fault is forgotten (it was just raised to this caller) and the error
  goes up.
- Called by: `Follower.update` (`wait=False`), `TimedArm.move_to` (`follow.py`), `tools/set_gripper.py`
  (`wait=True`); tests.

---

## 7. `settings.py` — values for this setup

Plain module-level values. Nothing in `labvolt5250/` imports `settings`: the scripts read it and pass the
values in. `tools/two_cam_run.py:14-27` overwrites several values at run time before starting `follow.py`'s
code, so a change in `settings.py` may not reach that script.

| Name | Line | Meaning, units | Read by |
|---|---|---|---|
| `PORT` | `settings.py:4` | serial port name | `follow.py:139`, `follow_single.py:59`, `tools/set_gripper.py:18`; overwritten `tools/two_cam_run.py:26`. The web app does **not** use it: its port comes from `--arm` (`webapp/serve.py:191`). |
| `FRONT_CAMERA`, `OVERHEAD_CAMERA` | `settings.py:7-8` | OpenCV camera numbers | `follow.py:138`, `follow_single.py:63`, `webapp/serve.py:154,180`; overwritten `tools/two_cam_run.py:14` |
| `LIMITS` | `settings.py:14-22` | `{joint: (min, max)}` RACU degrees, already 5 deg inside the jogged ends; plus `elbow_vs_upper_arm` and `wrist_vs_forearm` (relative) | `Arm` via `follow.py:139`, `follow_single.py:59`, `webapp/serve.py:148-149`; `wrist_range` for the follower `follow_single.py:62`, `webapp/serve.py:146`; recorded in session metadata `webapp/serve.py:166` |
| `WORKSPACE` | `settings.py:26` | tool-point box in mm, arm frame; targets are clamped into it | `follow.py:140`, `follow_single.py:60,81`, `webapp/serve.py:144,185`; overwritten `tools/two_cam_run.py:20` |
| `HAND_TO_ARM` | `settings.py:32` | 3x3, hand mm (board frame) -> arm mm | `follow.py:140`; `webapp/serve.py:143,169` as the fallback when no saved direction check fits; overwritten `tools/two_cam_run.py:17,22` |
| `CAMERA_LOCK_FILE` | `settings.py:35` | saved camera poses | `follow.py:51`, `webapp/serve.py:139` |
| `OVERHEAD_VIEW_FLIP` | `settings.py:36` | display mirroring only | `follow.py:183`, `webapp/backend.py:546` |
| `SINGLE_HAND_TO_ARM` | `settings.py:42` | 3x3 for one camera | `follow_single.py:60`, `webapp/serve.py:144` |
| `PITCH` | `settings.py:44` | tool angle above horizontal, deg | `follow.py:140`, `follow_single.py:60`, `webapp/serve.py:145` |
| `PINCH_RANGE` | `settings.py:50` | (closed, open) hand ratio | `follow.py:141`, `follow_single.py:61`, `webapp/serve.py:145,185`, `tools/overlay.py:77-78` |
| `GRIPPER_RANGE` | `settings.py:52` | (closed, open) OSRI gripper units | `follow.py:141`, `follow_single.py:61`, `webapp/serve.py:145` |
| `MAX_PAIR_GAP` | `settings.py:53` | s between the two cameras' samples | `follow.py:18` |
| `MAX_VIEW_ERROR` | `settings.py:54` | px reprojection error | `follow.py:18`; overwritten `tools/two_cam_run.py:23` |
| `MAX_SAMPLE_SPAN` | `settings.py:55` | s, longest gap still interpolated | `follow.py:21` |

The derived rows `'elbow'` and `'wrist'` in `LIMITS` (`settings.py:18`, `:20`) are typed in by hand as
"shoulder range + relative range". If you change `shoulder` or a relative row, recompute them yourself.

---

## 8. Locks and threads, all in one place

The library starts **no threads**. It has one lock: `Arm._lock`, a plain `threading.Lock`
(`arm.py:47`). A plain Lock cannot be taken twice by the same thread.

| Method | Takes `_lock`? | Held for |
|---|---|---|
| `_command` and everything built on it | yes | one full request and reply (3 s max; hard home 120 s max) |
| `status` | yes | two waits (about 6 s max) |
| `move_to` | yes, only while sending | the bytes (about 50 ms, estimate) |
| `idle` | yes, only if a move is pending | one drain |
| `wait_until_still` | per read | each `Get POS` |
| `_send`, `_wait`, `_drain` | no; caller must hold it | — |
| `stop`, `shutdown`, `close` | **no** | — |

Rules that follow from this:
- `on_line` runs **inside** the lock (`arm.py:84`, `arm.py:146`). If an `on_line` function ever calls an
  `Arm` method that takes the lock, the program will hang (deadlock). The web app's `_on_line`
  (`webapp/backend.py:622`) only updates its own state, so it is safe today.
- `_moving_since` is read and written outside the lock in a few places (`arm.py:130`, `:134-135`, `:235`).
  The worst outcome is one extra loop of "held: arm still moving".

Who uses the `Arm` from which thread:
- `follow.py`, `follow_single.py`: only the main thread. The camera threads (`hand_tracking.py:90-94`) never
  touch the arm.
- Web app: three threads share one `Arm`:
  1. the HTTP request thread runs `cmd_*` (connect, hard home, torque, free, stop, `webapp/backend.py:158-204`);
  2. the pose-poll thread calls `get_position` every 0.25 s while not busy and not in e-stop
     (`webapp/backend.py:163`, `:626-637`);
  3. the vision thread runs `Follower.update` -> `idle` / `move_to` (`webapp/backend.py:241`, `:589`).
  The lock keeps their commands from interleaving. While following, a `run` may wait for a pose-poll
  `Get POS` to finish (about 30-60 ms, estimate).

---

## 9. "To change X, edit here"

| To change | Edit | Notes |
|---|---|---|
| Joint limits | `settings.py:14-22` | Recompute the derived `elbow` and `wrist` rows. The check itself is `arm.py:217-227`. |
| How limits are checked | `labvolt5250/arm.py:217-220` (absolute), `:222-227` (relative) | Both run before anything is sent. |
| Add a gripper range check | `labvolt5250/arm.py:228-230`, before the lock | Today nothing checks it there. |
| Serial port | `settings.py:4` for the scripts; `--arm COM6` for the web app | `tools/two_cam_run.py:26` overwrites it. |
| Baud rate, read timeout | `labvolt5250/arm.py:54` | The RACU must match. Other baud rates are not known to work **[TO VERIFY]**. |
| Command text | `labvolt5250/protocol.py:41-52` | Wire order is reversed JOINTS. |
| A new reply word | `labvolt5250/protocol.py:10-17` | Then decide its effect in `arm.py:86-94` and `arm.py:148`. |
| Degrees per count | `labvolt5250/units.py:9-15` | One line per joint. |
| Gripper unit | `labvolt5250/units.py:20` | Also changes the meaning of `GRIPPER_RANGE`. |
| Link lengths | `labvolt5250/kinematics.py:23` | Or pass `links=` to `forward`/`inverse`. |
| Elbow up / down | `inverse(..., elbow_up=...)`, called at `following.py:87,94,98` | `move_to` limits still apply. |
| Command timeouts | `arm.py:99` (3 s default), `arm.py:156` (hard home 120 s), `arm.py:185` (still 30 s), `arm.py:122` (move 15 s) | |
| Workspace box | `settings.py:26` | Clamped in `following.py:124-127`. |
| How often commands are sent | `Follower(min_step, min_interval)`, `following.py:28-29` | Defaults 5 mm, 0.2 s. |

---

## 10. Worked plan: phantom limits (built 27 Nov on branch `phantom-limits`, merged into main)

> **Branch `phantom-limits`:** `settings.py` adds `PHANTOM_MARGIN = 3` and shrinks every row except
> `gripper` (gripper units, not degrees: a 3 margin would make (0, 5.5) empty and refuse every move; this plan
> was written before that row existed). `LIMITS = None` stays None. `tests/test_settings.py` checks every range
> stays open, the gripper row is untouched, and a move in the margin sends nothing. Cost, simulated (a 21x21x21
> grid over `WORKSPACE`, pitch 0, inverse kinematics plus the same checks as `move_to`): reachable share of the
> fence 64.6% with no margin, 63.2% at 1, 61.8% at 2, **60.5% at 3**, 59.1% at 4, 57.8% at 5. Not tried on the
> arm. To take it: `git merge refs/heads/phantom-limits`.

**The idea.** Keep every joint a few degrees inside its limits, so no joint ever reaches the end it was
measured at (or the RACU's own soft limit or switch).

**What exists already.** `settings.LIMITS` is already 5 deg inside the ends the user jogged to
(`settings.py:10-13`; the comments on `settings.py:15-20` give the ends). So a phantom margin is an
*extra* margin on top of that. Whether the RACU has its own software soft limits, separate from the
switches, is not known from the code: `protocol.py` only knows a `>LIMIT` reply, never seen
(`protocol.py:15`) **[TO VERIFY with the user guide]**.

**Where limits are checked.** Only in `Arm.move_to`:
- absolute: `labvolt5250/arm.py:218` reads `low, high = self.limits[joint]`, `arm.py:219` tests it;
- relative: `labvolt5250/arm.py:224` reads the pair, `arm.py:226` tests it.

One more place uses a limit: the follower clamps the tool pitch to `wrist_vs_forearm`
(`following.py:88-102`), given to it from `settings.LIMITS` at `webapp/serve.py:146` and
`follow_single.py:62`.

**Smallest change that reaches every user: shrink the numbers once, in `settings.py`.**
After the `LIMITS = {...}` block (`settings.py:22`), add two lines:

```python
PHANTOM_MARGIN = 3  # deg kept free inside every limit below, so no joint reaches its measured end
LIMITS = {name: (low + PHANTOM_MARGIN, high - PHANTOM_MARGIN) for name, (low, high) in LIMITS.items()}
```

Why here and not in `arm.py`:
- every `Arm` gets it (`follow.py:139`, `follow_single.py:59`, `webapp/serve.py:148-149`), the pretend arm
  too (`webapp/backend.py:683`);
- the follower's `wrist_range` shrinks with it. If only `arm.py:218` changed, the follower would still
  clamp the pitch to the old wrist edge, and `move_to` would then refuse it: more "held: joint limit" near
  the wrist ends;
- the session files record the shrunk limits automatically (`webapp/serve.py:166`);
- no library code changes, so the 49 library tests are untouched.

Things to check when doing it:
1. `gripper_rotate` is `(-10, 10)`. A margin of 10 or more makes it empty and **every** move is refused.
   Add a guard such as `assert all(low < high for low, high in LIMITS.values())`.
2. The derived `elbow` and `wrist` rows shrink by the margin too. The relative rows also shrink, so the
   relative test (`arm.py:226`) stays the stricter one. Nothing else to recompute.
3. `tools/set_gripper.py:20` sets its own ±2 deg limits and is not affected. `hard_home` ignores limits
   by design.
4. Expect more "held: joint limit" in the session logs. Runs on 2026-11-24 already had 34 and 119 of them
   (the lab notebook).

Alternative (if you want the margin to live in the library instead): change `arm.py:218` to subtract a
`self.margin` set in `__init__`, and pass the same margin to the follower's `wrist_range`. More lines,
two places to keep in step.

How to test it, in order: a unit test with a fake port (like `tests/test_arm.py:175`) that a move just
inside the old limit and just outside the new one is refused and nothing is sent; then the web app with
`serve.py --arm fake`; then, only with the arm clear and your go-ahead, one jog toward each end on the arm.

---

## 11. Would C make it faster?

**Measured (the lab notebook):** two-camera runs, newest camera frame to the end of `move_to`,
**median 156 ms**, 95th percentile 172-187 ms. The frame time is stamped when the frame arrives, before
hand detection (`hand_tracking.py:102`). The end is stamped after `move_to` returns (`follow.py:81`).

Everything below is an **estimate**, not a measurement, unless it says "timed here".

| Part | Estimate | How |
|---|---|---|
| Library Python work per command: limit checks, 5 conversions, `run_command`, `inverse` | **about 5-10 microseconds** | timed here on the pure functions: `inverse`+`geometric_to_racu` 1.5 us, 5x `degrees_to_counts` 1.1 us, `run_command` 1.6 us, `parse_line` 1.8 us |
| Sending the `run` at 9600 baud 8N1 | **about 47-57 ms** | 10 bits per character = 1.04 ms; 45-55 characters (section 4). Counted in the 156 ms only if `flush()` waits for the bytes to leave **[TO VERIFY on Windows pyserial]**; the progress log says it does include it. |
| Reading `>END` in `idle()` before the send | microseconds, up to 200 ms in a rare case | only reads bytes already waiting; a half-arrived line can make `readline` wait up to 0.2 s |
| Hand detection (MediaPipe), per camera | **about 20-40 ms** **[TO VERIFY: time it]** | runs in its own thread |
| Waiting for the detection thread and the main loop to pick the sample up, display, `waitKey` | **about 20-60 ms** | the rest of the 156 ms |

What this says:
- The library's own Python is **under 0.01 %** of the 156 ms. Rewriting `labvolt5250` in C would save a few
  microseconds. You would not be able to measure it.
- The serial line is about a third of the time, and it is fixed by 9600 baud, not by the language. C sends the
  same bytes at the same speed.
- The rest is camera and detection time. MediaPipe is already C++ inside; the Python around it is thin.

Things that could make it faster, none of them a language change:
- a higher baud rate, only if the RACU supports it **[TO VERIFY in the user guide]**;
- a shorter command (fewer digits), only if the RACU accepts it **[TO VERIFY]**;
- in the web app, pausing the 0.25 s pose poll while following, so a `run` never waits behind a `Get POS`;
- smaller camera frames for detection.

The bigger limit on how fast the arm follows is not the 156 ms: each `run` waits for the previous move's
`>END` (`following.py:137`). On 2026-11-24 the mean gap between commands was 1.39 s (the lab notebook).

---

## 12. Things found while writing this

1. **[Fixed 27 Nov: `_raise_fault`]** **An e-stop during following is not reported.** `move_to(wait=False)` never reads the reply to its
   `run`. If the RACU answers `>ESTOP`, the next `_drain` (`arm.py:148`) only clears the pending move and
   raises nothing. `Follower.update` keeps returning `'sent'`; the web app pose poll swallows the
   `EStopError` too (`webapp/backend.py:631`). The arm does not move (it is latched), but the screen says it
   is following. No test covers this.
2. **[Fixed 27 Nov]** **`stop()` does not clear the pending move** (`arm.py:151-154`). After a stop, `idle()` may report
   "still moving" until the 15 s fallback, unless the RACU sends `>END` after `stop` **[TO VERIFY]**.
3. **`stop()` writes without the lock**, by design. A stop pressed while a `run` is being written could mix
   the two on the wire **[TO VERIFY]**.
4. **[Fixed 27 Nov: `limits['gripper']`]** **The gripper value is never range-checked** in `move_to` (`arm.py:230`). Only the follower clamps it.
5. **Naming:** a real limit switch (`>LIMIT`) raises plain `ArmError` (`arm.py:94`), not `LimitError`, which
   means the software check. The web app shows them under different codes.
6. **[Fixed 27 Nov in the web app: `cmd_connect` takes the timeout as "already in remote mode"]** **`status()` waits for a line the RACU sends only once** after power-on (section 6). A second connect
   timed out after 3 s. `Arm.status()` itself still raises `ArmTimeout` then.
7. **[Test added 27 Nov]** **`_drain`'s `in_waiting` branch is never tested**: neither fake port (`tests/test_arm.py:14`,
   `webapp/backend.py:640`) has `in_waiting`. It has worked on the real arm (runs of 2026-11-24 and 26).
8. **Unused code:** `Arm.shutdown` (tests only), `PAPER_2014_LINKS` (plot tool and tests only),
   `inverse(elbow_up=False)` (same), `__exit__` used only by `tools/set_gripper.py`.
9. **[Noted 27 Nov in the knowledge base]** **Docs disagree with code** on the `Get POS` order: `docs/knowledge-base/02-hardware-5250-arm.md:55`
   says base-first, `arm.py:171-173` says gripper-first, and the lab move fits the code.
10. **`Follower.start` asks for the position twice** (`following.py:59-60`): `get_cartesian` already reads it.
