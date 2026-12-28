"""The Python side of the web app's backend contract (webapp/README.md), arm part.

Commands arrive as POST /api/cmd {"id", "cmd", "args": [...]} and are answered with
{"id", "ok": true} or {"id", "ok": false, "code", "message"}. Events go out as Server-Sent
Events on GET /api/events (event name = type, data = JSON). webapp/serve.py --arm mounts it.

Cameras, calibration and following run on a `vision` object: CameraVision (the real cameras, through
hand_tracking.HandCamera and follow.py's lock_cameras and locate) or FakeVision (made-up hand motion).
Dual-camera mode triangulates the hand; single-camera mode (follow_single.py) takes its depth from the
hand's apparent size and needs no calibration. Each following session is recorded to sessions_dir.
"""
import collections
import json
import math
import queue
import re
import threading
import time
from pathlib import Path

from labvolt5250.arm import Arm, ArmError, ArmTimeout, BusyError, EStopError, LimitError
from labvolt5250.kinematics import geometric_to_racu, inverse, racu_to_geometric

import calibration_check
import dataset
from follow_single import hand_position, held_depth
from following import pinch_to_gripper

# Most specific first: every arm exception derives from ArmError.
ERROR_CODES = ((EStopError, 'estop'), (BusyError, 'busy'), (ArmTimeout, 'timeout'), (LimitError, 'limit'), (ArmError, 'error'))
NOT_WIRED = 'This server was started without cameras (add --cameras).'
MOVES = {'hardHome', 'free', 'setGripper', 'startFollowing'}  # refused unless the person confirmed the area is clear
SESSION_ID = dataset.SESSION_ID
# One recorded row per vision loop while following. Pixel points are as the camera sees them (not mirrored).
# arm_*: the newest pose the arm reported (Get POS), joint-relative degrees (kinematics.racu_to_geometric) and the
# gripper in OSRI units; None until the first reading. Files from before 2026-11-26 have no arm_* columns.
ARM_COLUMNS = ('arm_base', 'arm_shoulder', 'arm_elbow', 'arm_wrist', 'arm_roll', 'arm_gripper')
# Schema 2 (docs/dataset-schema.md) adds when each reading was taken, the hand landmarks, and the action sent.
CAMERA_COLUMNS = ('front_t', 'overhead_t', 'front_landmarks', 'overhead_landmarks',
                  'front_handedness', 'front_hand_score', 'overhead_handedness', 'overhead_hand_score')
ACTION_COLUMNS = ('sent', 'cmd_x', 'cmd_y', 'cmd_z', 'cmd_pitch', 'cmd_base', 'cmd_shoulder', 'cmd_elbow', 'cmd_wrist',
                  'cmd_geo_shoulder', 'cmd_geo_elbow', 'cmd_geo_wrist', 'cmd_gripper')
SESSION_COLUMNS = ('t', 'front_u', 'front_v', 'overhead_u', 'overhead_v', 'x', 'y', 'z', 'open', 'bend', 'status', *ARM_COLUMNS,
                   'arm_t', *CAMERA_COLUMNS, *ACTION_COLUMNS)
SCHEMA = 2
DISPLAY_NOTE = 'front and overhead are mirrored on screen only; stored pixels are raw'
VIDEO_PERIOD = 0.5  # s between saved pictures per camera when recording video


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Backend:
    def __init__(self, open_arm, workspace, pose_period=0.25, vision=None, make_follower=None, vision_period=0.05,
                 pinch_range=None, sessions_dir=None, directions_file=None, lock_file=None, describe=None, gripper_range=None,
                 demo_dir=None, choices_file=None, list_ports=None, min_home_s=0, board=None, problems=None):
        """open_arm(on_line) -> Arm, called by connect. workspace: ((xmin, xmax), (ymin, ymax), (zmin, zmax)) mm.
        vision: CameraVision, FakeVision or None (no cameras). make_follower(arm, camera_mode) -> following.Follower.
        sessions_dir: folder for the recorded sessions, or None to record nothing.
        demo_dir: sample sessions kept in git, listed under History after the recorded ones; never relabelled or exported.
        directions_file: where the Setup page's direction check saves HAND_TO_ARM (JSON); lock_file: the saved camera lock.
        describe() -> dict: what the session metadata says about the code, settings, calibration and hardware.
        choices_file: JSON where the Setup page's hardware choices are remembered (port, camera numbers, board size).
        list_ports() -> [{'device', 'description'}]: the serial ports to choose from; None for the pretend RACU (no choice).
        min_home_s: a hard home that ends sooner is taken as failed (30 Nov: with the motors off it ended in 5 s).
        board: {'squareMm', 'markerMm'}, the printed board's sizes. problems: what the startup check found, for the page."""
        self.open_arm, self.arm, self.pose_period = open_arm, None, pose_period
        self.vision, self.make_follower, self.vision_period = vision, make_follower, vision_period
        self.cams, self.calib, self.follower, self.xyz, self.vision_thread = {}, None, None, None, None
        self._vision_start = threading.Lock()  # two overlapping cameraOn requests must not start two vision loops
        self.pinch, self.pinch_range = None, pinch_range  # hand openness from the front camera; (closed, open) ratios
        self.gripper_range = gripper_range  # (closed, open) OSRI gripper units: the pose event's gripper becomes percent open
        self.tilt, self.sessions_dir, self.session = None, sessions_dir and Path(sessions_dir), None
        self.demo_dir = demo_dir and Path(demo_dir)
        self.reported = None  # the arm's newest reported pose (geometric degrees), for the session file
        self.directions_file, self.lock_file = directions_file, lock_file
        self.check, self.check_result = None, None  # the direction check running, and its last result
        self.describe, self.reported_t, self.video_at = describe, None, {}
        self.events = collections.deque(maxlen=2000)  # everything logged, for the session's events list
        self.fps = {}  # newest frames per second per camera, for the live pictures
        self.subscribers, self.lock = [], threading.Lock()
        self.choices_file, self.list_ports, self.min_home_s = choices_file and Path(choices_file), list_ports, min_home_s
        self.scan_pictures, self.no_reply = {}, 0  # camera scan previews by index; Get POS polls in a row with no answer
        (x0, x1), (y0, y1), (z0, z1) = workspace
        self.s = {
            'connected': False, 'estop': False, 'homed': False, 'torque': False,
            'busy': None, 'progress': None, 'following': False, 'holding': False,
            'speed': 50, 'cameraMode': 'dual', 'calibration': None,
            'cameras': {name: {'on': False, 'calibrated': False, 'pose': None} for name in ('front', 'overhead')},
            'workspace': {'min': [x0, y0, z0], 'max': [x1, y1, z1]},
            # the Setup page's two-camera checks: lens problems per camera ({code, message, blocking} or None),
            # whether the cameras were locked on the board afresh, and the direction check's progress and result
            'lenses': None, 'lockedFresh': False, 'directionCheck': None, 'directionsSaved': None,
            'recordVideo': False,  # raw camera pictures saved beside the session (they show the operator's face)
            'serverId': int(time.time() * 1000),  # a page that sees this change knows the server restarted
            'problems': list(problems or []),  # the startup check's findings (a missing package), in plain words
            'port': None, 'ports': None, 'portChoice': list_ports is not None, 'armSilent': False, 'board': board, 'cameraScan': None,
            'cameraIndices': dict(getattr(vision, 'indices', None) or {}) or None,
        }
        chosen = self._choices()  # the Setup page's last choices win over settings.py
        if list_ports is not None:
            self.s['port'] = chosen.get('port')
        for name, index in (chosen.get('cameras') or {}).items():
            if self.s['cameraIndices'] is not None and name in self.s['cameraIndices']:
                self.vision.indices[name] = self.s['cameraIndices'][name] = index
        if chosen.get('board') and board is not None:
            self._use_board(chosen['board']['squareMm'], chosen['board']['markerMm'])

    # --- events -----------------------------------------------------------------

    def state(self):
        s = self.s
        arm_state = ('disconnected' if not s['connected'] else 'estop_latched' if s['estop'] else 'busy' if s['busy']
                     else 'following' if s['following'] else 'not_homed' if not s['homed'] else 'ready')
        used = [s['cameras'][name] for name in self.used()]
        checks = {'connected': s['connected'], 'estop_clear': s['connected'] and not s['estop'], 'homed': s['homed'],
                  'torque': s['torque'], 'cameras_on': all(c['on'] for c in used),
                  'cameras_calibrated': s['cameraMode'] == 'single' or all(c['calibrated'] for c in used)}
        session = self.session  # read once: a stop on another thread may clear it
        since = session['started'] if s['following'] and session else None  # Unix seconds: a reloaded page's timer goes on
        return {**json.loads(json.dumps(s)), 'armState': arm_state, 'followChecks': checks, 'followingSince': since}

    def used(self):
        return ('front', 'overhead') if self.s['cameraMode'] == 'dual' else ('front',)

    def subscribe(self):
        """A queue of (type, data) events for one browser; it starts with the current state."""
        q = queue.Queue(maxsize=1000)  # about 40 s of events; a tab that stops reading must not grow it for ever
        q.put(('state', self.state()))
        with self.lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.subscribers.remove(q)

    def emit(self, kind, data):
        with self.lock:
            for q in self.subscribers:
                try:
                    q.put_nowait((kind, data))
                except queue.Full:
                    pass  # that browser is not reading (lid closed): drop, never block the camera or arm threads

    def set(self, **patch):
        self.s.update(patch)
        self.emit('state', self.state())

    def log(self, level, text, kind='log'):
        self.events.append({'mono': time.monotonic(), 'kind': kind, 'level': level, 'text': text})
        self.emit('log', {'t': time.time() * 1000, 'level': level, 'text': text})

    # --- the Setup page's remembered choices ----------------------------------------

    def _choices(self):
        try:
            return json.loads(self.choices_file.read_text(encoding='utf-8')) if self.choices_file else {}
        except (OSError, ValueError):
            return {}  # none yet, or unreadable: settings.py's values stand

    def _remember(self, **choice):
        if self.choices_file:
            self.choices_file.parent.mkdir(parents=True, exist_ok=True)
            self.choices_file.write_text(json.dumps({**self._choices(), **choice}, indent=2), encoding='utf-8')

    def _use_board(self, square_mm, marker_mm):
        if self.vision is not None and hasattr(self.vision, 'set_board'):
            self.vision.set_board(square_mm, marker_mm)
        self.s['board'] = {'squareMm': square_mm, 'markerMm': marker_mm}

    # --- commands ---------------------------------------------------------------

    def handle(self, cmd, args):
        """Run one command. Returns None, or raises Refused with a contract error code."""
        method = getattr(self, 'cmd_' + str(cmd), None)
        if method is None or not isinstance(args, list):
            raise Refused('bad_request', f'Unknown command {cmd!r}.')
        if cmd in MOVES and not (args and isinstance(args[-1], dict) and args[-1].get('areaClear') is True):
            raise Refused('area_not_confirmed', 'This command moves the arm and needs the "area is clear" confirmation.')
        try:
            method(*args)
        except TypeError as e:
            raise Refused('bad_request', str(e)) from None
        except ArmError as e:
            if isinstance(e, EStopError):
                self.set(estop=True, busy=None, progress=None)
            code = next(code for kind, code in ERROR_CODES if isinstance(e, kind))
            self.log('error' if code == 'estop' else 'warn', str(e), {'estop': 'estop', 'limit': 'limit'}.get(code, 'arm_error'))
            raise Refused(code, str(e)) from None

    def _ready(self, idle=True):
        if not self.s['connected']:
            raise Refused('not_connected', 'Not connected to the RACU.')
        if self.s['estop']:
            raise EStopError('RACU is latched in emergency stop. Release the button; '
                             'if it stays latched, power-cycle the RACU and hard home.')
        if idle and self.s['busy']:
            raise Refused('busy', f"RACU is busy ({self.s['busy']}).")

    def cmd_listPorts(self):
        """The serial ports Windows has now, for the Setup page to choose the controller's from."""
        if self.list_ports is None:
            raise Refused('not_ready', 'This server uses the pretend controller: there is no port to choose.')
        self.set(ports=self.list_ports())

    def cmd_connect(self, port=None):
        """port: the serial port chosen on the page (remembered for next time); None keeps the last one."""
        if self.s['connected']:
            return
        if port is not None:
            if not isinstance(port, str) or not port.strip():
                raise Refused('bad_request', 'The port must be a name such as COM5.')
            self.set(port=port.strip())
        if self.list_ports is not None and not self.s['port']:
            raise Refused('not_ready', 'Choose the controller’s serial port first.')
        try:
            self.arm = self.open_arm(self._on_line) if self.list_ports is None else self.open_arm(self._on_line, port=self.s['port'])
        except OSError as e:  # serial.SerialException is an OSError: no such port, or another program has it
            raise Refused('error', f"Could not open {self.s['port']}: {e}. Check that the USB adapter is plugged in and that no other "
                                   'program (another server, the terminal software) has the port open. If Windows lists no port for '
                                   'the adapter, it needs the PL2303 driver 3.3.11.152 (see the note under Connect).') from None
        if self.list_ports is not None:
            self._remember(port=self.s['port'])
        self.set(connected=True, homed=False, torque=False)
        threading.Thread(target=self._poll_pose, daemon=True).start()
        self.log('info', 'Connected to the RACU. Hard home is required before moving.', 'connect')
        try:
            self.arm.status()  # sends remote, which does not move the arm; an EStopError here marks the latch
        except ArmTimeout:  # >OK but no ? line: normal after the first remote since power-on (seen 2026-11-26)
            self.log('info', 'The controller was already in remote mode (no status line); that is normal after the first connect.', 'connect')

    def cmd_releaseEstop(self):
        if not self.s['connected']:
            raise Refused('not_connected', 'Not connected to the RACU.')
        self.arm.release_estop()
        self.set(estop=False)
        self.log('info', 'E-stop released.', 'estop_released')

    def cmd_hardHome(self, opts):
        self._ready()
        self._not_following('a hard home')
        self.set(busy='hard home', homed=False, torque=True)
        self.log('info', 'Hard home started (about 38 s).', 'hardhome_start')
        started = time.monotonic()
        try:
            self.arm.hard_home()
        finally:
            self.set(busy=None, progress=None)
        took = time.monotonic() - started
        if took < self.min_home_s:  # 30 Nov: with the MOTORS switch off the controller still answered >END, after 5 s
            self.log('error', f'Hard home ended after {took:.0f} s without the arm moving through it.', 'hardhome_failed')
            raise Refused('home_failed', f'The hard home ended after only {took:.0f} s; a real one takes about 35 s. The motors are '
                                         'probably off: enable the MOTORS switch (the red “Disabled” light goes off), then hard home again.')
        self.no_reply = 0
        self.set(homed=True, armSilent=False)
        self.log('info', f'Hard home finished ({took:.0f} s).', 'hardhome_end')

    def cmd_torque(self):
        self._ready()
        self.arm.torque()
        self.set(torque=True)
        self.log('info', 'Motors torqued: joints hold position.', 'torque')

    def cmd_free(self, opts):
        self._ready()
        self.arm.free()
        self.set(torque=False)
        self.log('warn', 'Motors freed: joints no longer hold position.', 'free')

    def cmd_stop(self):
        """Never waits for another command (Arm.stop skips the lock) and never refuses."""
        self.follower = None  # first, so the vision loop can tell a move it sent after this point (see _vision_loop)
        if self.arm:
            self.arm.stop()
        self.set(busy=None, progress=None, following=False, holding=False)
        self.log('warn', 'STOP sent.' if self.arm else 'STOP pressed while disconnected: nothing was sent.', 'stop')
        self._end_session()

    def cmd_setGripper(self, percent_open, opts):
        raise Refused('not_ready', 'The gripper unit has not been measured yet (lab checklist step 10).')

    def cmd_setSpeed(self, percent):
        if not (isinstance(percent, (int, float)) and 1 <= percent <= 100):
            raise Refused('limit', 'Speed must be 1 to 100 percent.')
        self.set(speed=round(percent))  # shortcut: no RACU speed command is known yet, so this is only stored

    def _not_following(self, what):
        if self.s['following']:
            raise Refused('busy', f'Stop following before {what}.')

    def _camera(self, name):
        if name not in self.s['cameras']:
            raise Refused('bad_request', f'Unknown camera {name!r}.')
        if self.vision is None:
            raise Refused('not_ready', NOT_WIRED)

    def cmd_setCameraMode(self, mode):
        if mode not in ('single', 'dual'):
            raise Refused('bad_request', f'Unknown camera mode {mode!r}.')
        self._not_following('changing the camera mode')
        self.set(cameraMode=mode)

    def cmd_cameraOn(self, name):
        self._camera(name)
        if name not in self.cams:
            if self.s['cameraIndices'] is not None and self.s['cameraIndices'].get(name) is None:
                raise Refused('not_ready', f'Choose which camera is the {name} camera first (Find cameras).')
            try:
                self.cams[name] = self.vision.open(name)
            except RuntimeError as e:  # HandCamera: "camera N could not be opened"
                raise Refused('error', f'{e}. Choose another camera number under Find cameras, or plug the camera into another USB port.') from None
        self.s['cameras'][name]['on'] = True
        self.set()
        self.log('info', f'{name.capitalize()} camera on.', 'camera_on')
        with self._vision_start:
            if not (self.vision_thread and self.vision_thread.is_alive()):
                self.vision_thread = threading.Thread(target=self._vision_guarded, daemon=True)
                self.vision_thread.start()

    def cmd_cameraOff(self, name):
        self._camera(name)
        self._not_following('turning a camera off')
        camera = self.cams.pop(name, None)
        if camera:
            camera.close()
        self.s['cameras'][name].update(on=False, calibrated=False)  # it may be moved while off: lock again
        self.calib = None
        self.set()
        self.log('info', f'{name.capitalize()} camera off.', 'camera_off')

    def cmd_scanCameras(self):
        """Opens every camera number in turn for one picture each, so the page can show which is which. Only while the
        cameras are off: a camera in use cannot be opened twice."""
        if self.vision is None or not hasattr(self.vision, 'scan'):
            raise Refused('not_ready', NOT_WIRED)
        if self.cams:
            raise Refused('busy', 'Turn the cameras off before looking for cameras.')
        self.set(cameraScan={'running': True, 'found': [], 'names': []})
        try:
            found, names = self.vision.scan()
        finally:
            self.s['cameraScan'] = None
        self.scan_pictures = {item['index']: item['picture'] for item in found}
        self.set(cameraScan={'running': False, 'at': int(time.time() * 1000), 'names': names,
                             'found': [{'index': item['index'], 'picture': item['picture'] is not None} for item in found]})

    def cmd_setCameraIndex(self, name, index):
        """Which camera number is the front or overhead camera (index None: none yet). Remembered for next time."""
        self._camera(name)
        if index is not None and not (isinstance(index, int) and 0 <= index < 20):
            raise Refused('bad_request', 'A camera number is 0 to 19.')
        if name in self.cams:
            raise Refused('busy', f'Turn the {name} camera off before changing it.')
        indices = self.s['cameraIndices']
        if indices is None:
            raise Refused('not_ready', 'The pretend cameras have no numbers to choose.')
        other = 'overhead' if name == 'front' else 'front'
        if index is not None and indices.get(other) == index:  # one camera cannot be both: the other role is freed
            if other in self.cams:
                raise Refused('busy', f'Camera {index} is the {other} camera and is on. Turn it off first.')
            indices[other] = self.vision.indices[other] = None
        indices[name] = self.vision.indices[name] = index
        self.s['cameras'][name]['calibrated'] = False  # another camera: its place must be locked again
        self.calib = None
        self._remember(cameras=dict(indices))
        self.set()

    def cmd_setBoard(self, square_mm, marker_mm):
        """The printed board's measured square and marker sides in mm. Used from the next lock; the lock is undone."""
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (square_mm, marker_mm)):
            raise Refused('bad_request', 'The board sizes must be numbers of millimetres.')
        if not 10 <= square_mm <= 100 or not 0.3 * square_mm <= marker_mm < square_mm:
            raise Refused('bad_request', 'A square is 10 to 100 mm, and its marker smaller than the square (about half of it).')
        self._not_following('changing the board size')
        if self.check:
            raise Refused('busy', 'Finish or cancel the direction check first.')
        self._use_board(round(float(square_mm), 2), round(float(marker_mm), 2))
        for camera in self.s['cameras'].values():
            camera['calibrated'] = False
        self.calib, self.s['lockedFresh'] = None, False
        self._remember(board=self.s['board'])
        self.set()
        self.log('info', f"Board set to {self.s['board']['squareMm']} mm squares with {self.s['board']['markerMm']} mm markers. "
                         'Lock the cameras again (Lock and save): the saved lock was measured with the old size.', 'board')

    def cmd_calibrateCameras(self, opts=None):
        """opts {'fresh': true}: find the board even if a saved lock exists, and save the new lock (the direction check
        is measured in its frame). Without it, the saved lock is used when there is one."""
        fresh = bool(opts and opts.get('fresh'))
        self._not_following('camera calibration')
        names = self.used()
        if self.s['cameraMode'] != 'dual':
            raise Refused('not_ready', 'Single-camera mode needs no calibration.')
        if not all(name in self.cams for name in names):
            raise Refused('not_ready', 'Camera calibration needs both cameras on.')
        self.set(calibration={'step': 1, 'total': 1, 'label': 'Finding the board in both pictures'})
        try:
            calib, problem = self.vision.lock({name: self.cams[name] for name in names}, fresh=fresh)
        finally:
            self.set(calibration=None)
        if not calib:
            raise Refused('not_ready', 'Camera calibration failed. ' + calibration_check.lock_advice(problem))
        self.calib = calib
        if fresh:
            self.s.update(lockedFresh=True, directionCheck=None)
            self.check_result = None  # directions measured with the old lock no longer hold
        for name in names:
            self.s['cameras'][name]['calibrated'] = True
        self.set()
        self.log('info', f'Camera positions locked{placed(calib)}. Take the board away before following.', 'calibration')

    def cmd_setRecordVideo(self, on):
        """Save raw camera pictures (2 a second) beside each session from the next Start following. Off by default:
        they show the operator's face."""
        if not isinstance(on, bool):
            raise Refused('bad_request', 'setRecordVideo takes true or false.')
        self._not_following('changing video recording')
        self.set(recordVideo=on)
        self.log('info', 'Video will be recorded with the next session.' if on else 'Video recording off.')

    def cmd_labelSession(self, session_id, labels):
        """Labels for a recorded session (outcome, task, tags, notes, labeller), kept beside it as <id>.labels.json."""
        path = self.session_path(session_id)
        if path is None:
            raise Refused('bad_request', f'No recorded session {session_id!r}.')
        if path.parent != self.sessions_dir:
            raise Refused('bad_request', 'The demo session keeps its own labels.')
        try:
            dataset.write_labels(self.sessions_dir, session_id, labels)
        except ValueError as e:
            raise Refused('bad_request', str(e)) from None

    def cmd_checkLenses(self):
        """Is each used camera's lens calibrated, at the picture size it gives now?"""
        if self.vision is None:
            raise Refused('not_ready', NOT_WIRED)
        lenses = {}
        for name in self.used():
            frame = self.cams[name].frame() if name in self.cams else None
            size = (640, 480) if frame is None else (frame.shape[1], frame.shape[0])
            lenses[name] = self.vision.lens_problem(name, size)
        self.set(lenses=lenses)

    def cmd_startDirectionCheck(self):
        """The guided moves of tools/two_cam_directions.py: prompts and progress arrive as state.directionCheck."""
        self._not_following('the direction check')
        if self.s['cameraMode'] != 'dual' or not self.calib:
            raise Refused('not_ready', 'The direction check needs two cameras, locked on the board.')
        self.check_result = None
        self.check = calibration_check.DirectionCheck(time.monotonic())
        self._check_progress(*self.check.phase(time.monotonic()))
        self.log('info', 'Direction check started: follow the prompts.', 'direction_check')

    def cmd_cancelDirectionCheck(self):
        self.check = None
        self._act(None)
        self.set(directionCheck=None)

    def cmd_saveDirections(self, opts=None):
        """Saves the last direction check as HAND_TO_ARM for following; opts {'forwardGain': 1.5} scales the forward row."""
        gain = float((opts or {}).get('forwardGain', calibration_check.FORWARD_GAIN))
        if not 0.5 <= gain <= 3:
            raise Refused('bad_request', 'The forward gain must be between 0.5 and 3.')
        if self.directions_file is None:
            raise Refused('not_ready', 'This server has nowhere to save the directions.')
        if not (self.check_result and self.check_result['rotation']):
            raise Refused('not_ready', 'There is no direction check without problems to save. Run the check first.')
        data = calibration_check.save_directions(self.directions_file, self.check_result, self.lock_file, gain)
        self.set(directionsSaved={'file': Path(self.directions_file).name, 'handToArm': data['hand_to_arm'], 'forwardGain': gain})
        self.log('info', f'Hand directions saved to {Path(self.directions_file).name}; following uses them from now on.')

    def _act(self, phase):
        act = getattr(self.vision, 'act', None)  # the pretend hand follows the prompts
        if act:
            act(phase)

    def _check_progress(self, index, name, prompt, left, moved=None):
        self.check_moved = moved
        self.set(directionCheck={'running': True, 'index': index, 'total': len(calibration_check.PHASES), 'phase': name,
                                 'prompt': prompt, 'secondsLeft': round(left, 1), 'result': None,
                                 'movedMm': None if moved is None else round(moved), 'targetMm': calibration_check.TARGET_MM})

    def _feed_check(self, now, xyz, reason, samples):
        check = self.check
        if check is None:
            return
        stamp = lambda name: samples[name].t if samples.get(name) is not None else None
        before = check.phase(now - self.vision_period)
        index, name, prompt, left = check.feed(now, xyz, reason, stamp('front'), stamp('overhead'))
        self._act(name if index >= 0 else 'ready')
        if index < len(calibration_check.PHASES):
            moved, shown = check.moved_mm, getattr(self, 'check_moved', None)
            moved_changed = moved is not None and (shown is None or abs(moved - shown) >= 5)  # the page's bar, live
            if before[0] != index or int(before[3]) != int(left) or moved_changed:  # about once a second, at each phase
                self._check_progress(index, name, prompt, left, moved)
            return
        self.check, result = None, check.finish()
        self.check_result = result
        self._act(None)
        self.set(directionCheck={'running': False, 'index': index, 'total': index, 'phase': 'done', 'prompt': 'Done',
                                 'secondsLeft': 0, 'result': result})
        problems = result['problems']
        self.log('warn' if problems else 'info', 'Direction check finished: ' + (f'{len(problems)} thing(s) to look at.' if problems else 'no problems.'),
                 'direction_check')

    def cmd_startFollowing(self, opts):
        self._ready()
        missing = [key for key, ok in self.state()['followChecks'].items() if not ok]
        if missing:
            raise Refused('not_ready', 'Cannot start following. Missing: ' + ', '.join(missing) + '.')
        if self.xyz is None:
            raise Refused('not_ready', 'The hand is not seen. Hold it in view of the camera(s), then start.')
        follower = self.make_follower(self.arm, self.s['cameraMode'])
        follower.start(self.xyz, time.monotonic(), self.pinch, self.tilt)  # reads the arm's position: may raise an arm error
        self.follower = follower
        task = opts.get('task') if isinstance(opts, dict) else None
        self._begin_session(task.strip()[:200] if isinstance(task, str) and task.strip() else None)
        self.set(following=True, holding=False)
        if self.s['cameraMode'] == 'dual' and self.directions_file is not None:
            source = calibration_check.load_hand_to_arm(self.directions_file, self.lock_file, None)[1]
            self.log('info', f'Hand directions from {source}.')
        self.log('info', 'Following started: only hand movement from now on is copied.', 'following_start')
        if not follower.drives_gripper:
            self.log('warn', 'The gripper is NOT following the hand: PINCH_RANGE and GRIPPER_RANGE in settings.py '
                             'are not measured yet. It stays at its current opening.')

    def cmd_stopFollowing(self):
        if self.s['following']:
            self.follower = None
            self.set(following=False, holding=False)
            self.log('info', 'Following stopped.', 'following_stop')
        self._end_session()

    # --- sessions -----------------------------------------------------------------

    def _begin_session(self, task=None):
        now = time.time()
        sizes = {}
        for name, camera in self.cams.items():
            frame = camera.frame()
            sizes[name] = [640, 480] if frame is None else [frame.shape[1], frame.shape[0]]
        metadata = {}
        if self.describe:
            try:
                metadata = self.describe()
            except Exception as e:  # metadata must never stop a session from being recorded
                metadata = {'describe_error': str(e)}
        if isinstance(self.calib, dict):  # the two cameras' lock: projection into the board frame
            metadata.setdefault('calibration', {})['lock'] = {name: {'P': parts[2].tolist()} for name, parts in self.calib.items()}
        metadata |= {'display': DISPLAY_NOTE, 'task': task,
                     'video': {'recorded': self.s['recordVideo'], 'period_s': VIDEO_PERIOD if self.s['recordVideo'] else None}}
        self.video_at = {}
        self.session = {'schema': SCHEMA, 'id': time.strftime('%Y%m%d-%H%M%S', time.localtime(now)), 'started': now, 'ended': None,
                        'cameraMode': self.s['cameraMode'], 'frameSize': sizes, 'metadata': metadata, 'events': [],
                        'columns': list(SESSION_COLUMNS), 'rows': [], '_t0': time.monotonic()}
        if task and self.sessions_dir:  # the task typed beforehand starts the labels
            self.sessions_dir.mkdir(parents=True, exist_ok=True)
            dataset.write_labels(self.sessions_dir, self.session['id'], {'task': task})

    def _record(self, samples, status, action=None):
        session = self.session
        if session is None:
            return
        t0 = session['_t0']
        since = lambda t: None if t is None else round(t - t0, 4)
        camera = []
        for name in ('front', 'overhead'):  # the landmarks and handedness of the same frame as the hand sample
            sample, source = samples.get(name), self.cams.get(name)
            seen = source.view() if source is not None and sample is not None else (None, None, None)
            points = seen[2] if seen[1] is not None and seen[1].t == sample.t else None
            hand = getattr(source, 'handedness', lambda: None)() if points else None
            camera.append((since(sample and sample.t), None if points is None else [round(v, 1) for point in points for v in point],
                           *(hand or (None, None))))
        cameras = [camera[0][0], camera[1][0], camera[0][1], camera[1][1], *camera[0][2:], *camera[1][2:]]
        actions = [int(status == 'sent'), *([round(v, 3) for v in action] if action else [None] * (len(ACTION_COLUMNS) - 1))]
        point = lambda name, i: None if samples.get(name) is None else round(samples[name].point[i], 1)
        xyz = [None] * 3 if self.xyz is None else [round(v, 1) for v in self.xyz]
        opened = None if self.pinch is None or self.pinch_range is None else round(pinch_to_gripper(self.pinch, self.pinch_range, (0.0, 1.0)), 3)
        session['rows'].append([round(time.monotonic() - session['_t0'], 3), point('front', 0), point('front', 1),
                                point('overhead', 0), point('overhead', 1), *xyz, opened,
                                None if self.tilt is None else round(self.tilt, 1), status, *self._arm_row(),
                                since(self.reported_t if self.reported is not None else None), *cameras, *actions])
        self._save_video()

    def _save_video(self):
        """With recordVideo on: each camera's raw picture every VIDEO_PERIOD s, in <sessions>/<id>/video/<camera>/<ms>.jpg."""
        session = self.session
        if not (session and session['metadata']['video']['recorded'] and self.sessions_dir):
            return
        import cv2
        t = time.monotonic() - session['_t0']
        for name, camera in list(self.cams.items()):
            if t - self.video_at.get(name, -VIDEO_PERIOD) < VIDEO_PERIOD:
                continue
            frame = camera.frame()
            if frame is None:  # the pretend cameras have no raw picture: save the plain one they show
                frame = camera.view()[0]
            if frame is None:
                continue
            folder = self.sessions_dir / session['id'] / 'video' / name
            folder.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(folder / f'{round(t * 1000):08d}.jpg'), frame)
            self.video_at[name] = t

    @staticmethod
    def _action(follower):
        """What the follower just sent: target (mm, arm frame), pitch, RACU angles, geometric angles, gripper.
        Read from the Follower's last-sent state; method C may pick another elbow than inverse(), so the angles
        it sent are used as they are."""
        target, pitch, grip, sent = (getattr(follower, key, None) for key in ('_last_sent', '_pitch_sent', '_grip_sent', '_angles_sent'))
        if target is None or pitch is None:
            return None
        racu = {'base': math.degrees(math.atan2(target[1], target[0])), **sent} if sent else geometric_to_racu(inverse(*target, pitch=pitch))
        geometric = racu_to_geometric(racu)
        return (*target, pitch, racu['base'], racu['shoulder'], racu['elbow'], racu['wrist'],
                geometric['shoulder'], geometric['elbow'], geometric['wrist'], grip)

    def _arm_row(self):
        pose = self.reported
        if pose is None:
            return [None] * len(ARM_COLUMNS)
        return [round(pose[key], 3 if key == 'gripper' else 2) for key in ('base', 'shoulder', 'elbow', 'wrist', 'gripper_rotate', 'gripper')]

    def _end_session(self):
        """Write the session being recorded, if any, to sessions_dir as <id>.json."""
        session, self.session = self.session, None
        if session is None or self.sessions_dir is None:
            return
        # A copy: the vision thread may still be writing a row into the shared dict (it read _t0 from it: KeyError)
        t0 = session['_t0']
        session = {key: value for key, value in session.items() if key != '_t0'}
        session['ended'] = time.time()
        session['events'] = [{'t': round(e['mono'] - t0, 3), 'kind': e['kind'], 'level': e['level'], 'text': e['text']}
                             for e in list(self.events)]
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        (self.sessions_dir / f"{session['id']}.json").write_text(json.dumps(session), encoding='utf-8')
        self.log('info', f"Session {session['id']} saved ({len(session['rows'])} samples).")

    def sessions(self):
        """Summaries of the recorded sessions with their labels, newest first."""
        found = []
        for path in dataset.session_files(self.sessions_dir) + dataset.session_files(self.demo_dir):
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue  # a damaged file must not hide the others
            found.append({key: data.get(key) for key in ('id', 'started', 'ended', 'cameraMode')}
                         | {'samples': len(data.get('rows', [])), 'schema': data.get('schema', 1),
                            'labels': dataset.read_labels(path.parent, path.stem), 'demo': path.parent == self.demo_dir})
        return found

    def session_data(self, session_id):
        """One recorded session with its labels, as JSON bytes, or None."""
        path = self.session_path(session_id)
        if path is None:
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        data.setdefault('schema', 1)
        data['labels'] = dataset.read_labels(path.parent, session_id)
        return json.dumps(data).encode()

    def session_path(self, session_id):
        """The file of one recorded session, or None if the id is malformed or unknown."""
        if not SESSION_ID.match(str(session_id)):
            return None
        for folder in (self.sessions_dir, self.demo_dir):  # a recording wins over a demo with the same id
            if folder and (folder / f'{session_id}.json').is_file():
                return folder / f'{session_id}.json'
        return None

    # --- live pictures --------------------------------------------------------------

    def snapshot(self, name, fps=None):
        """The camera's newest picture with the hand overlay, as JPEG bytes; None if the camera is off."""
        import cv2

        from tools import overlay
        camera = self.cams.get(name)
        if camera is None:
            return None
        frame, sample, points = camera.view()
        if frame is None:
            return None
        image = frame.copy()
        w = image.shape[1]
        import settings
        # front: mirrored like a mirror for the operator; overhead: as settings.OVERHEAD_VIEW_FLIP says (1 = mirrored too)
        mirror = name == 'front' or (name == 'overhead' and getattr(settings, 'OVERHEAD_VIEW_FLIP', None) == 1)
        if mirror:
            image = cv2.flip(image, 1)
            points = points and [(w - x, y) for x, y in points]
        hand = None
        if sample is not None and points:
            u = w - sample.point[0] if mirror else sample.point[0]
            hand = {'points': points, 'point': (u, sample.point[1]), 'pinch': sample.pinch}
        overlay.draw(image, hand, {'camera': name, 'fps': fps or 0.0})
        ok, jpeg = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return jpeg.tobytes() if ok else None

    def _vision_guarded(self):
        """Runs _vision_loop; an unexpected error (USB adapter pulled, a camera gone mid-loop) stops the arm and
        following, is logged, and tracking resumes, instead of the thread dying while the page says "following"."""
        while self.cams:
            try:
                self._vision_loop()
            except Exception as e:  # ArmError is handled inside the loop; this is everything else
                self.follower = None
                if self.arm:
                    try:
                        self.arm.stop()
                    except Exception:
                        pass  # the port itself may be gone; the hardware e-stop is the real stop
                self.set(following=False, holding=False)
                self.log('error', f'Following stopped by an unexpected error: {e!r}. Tracking continues.', 'vision_error')
                self._end_session()
                time.sleep(0.5)  # a fault that repeats every loop must not flood the log

    def _vision_loop(self):
        """Camera samples -> hand events, and -> the follower while following. Runs while any camera is on."""
        last_stats, frames_then, latency, open_depth = time.monotonic(), {}, None, None
        while self.cams:
            now = time.monotonic()
            samples = {name: camera.latest() for name, camera in list(self.cams.items())}
            xyz, reason = (None, 'cameras not calibrated')
            front = samples.get('front')
            if self.s['cameraMode'] == 'single':
                xyz, reason = (None, 'hand not seen by the front camera')
                if front is not None and front.size:
                    frame = self.cams['front'].frame()
                    height, width = (480, 640) if frame is None else frame.shape[:2]
                    xyz, open_depth = held_depth(hand_position(front, width, height), front.pinch, open_depth)
                    reason = None
            elif self.calib and all(name in samples for name in ('front', 'overhead')):
                previous = {name: camera.previous() for name, camera in list(self.cams.items())}
                xyz, reason = self.vision.locate(samples['front'], samples['overhead'], self.calib, previous['front'], previous['overhead'])
                if reason and reason.startswith('views disagree'):
                    self._match_hands(samples)
                self._feed_check(now, xyz, reason, samples)
            self.xyz = None if xyz is None else tuple(float(v) for v in xyz)
            self.pinch = front.pinch if front else None  # the front camera faces the hand
            self.tilt = front.tilt if front else None
            opened = None if self.pinch is None or self.pinch_range is None else pinch_to_gripper(self.pinch, self.pinch_range, (0.0, 1.0))
            # shortcut: target is in the calibration-board frame, not the arm frame; map it when lab step C4 measures the board's place
            target = None if self.xyz is None else dict(zip('xyz', self.xyz))
            self.emit('hand', {'t': time.time() * 1000, 'tracked': target is not None, 'reason': reason, 'confidence': None, 'target': target,
                               'open': opened, 'bend': None if self.tilt is None else round(self.tilt, 1),
                               'depth': 'measured' if self.s['cameraMode'] == 'dual' else 'from hand size', 'stopped': False})
            follower = self.follower
            if follower and self.s['following']:
                try:
                    status = follower.update(self.xyz, now, self.pinch, self.tilt)
                    if status == 'sent' and self.follower is not follower and self.arm:
                        self.arm.stop()  # STOP was pressed while this move was going out: stop it too
                except ArmError as e:
                    self.follower = None
                    self.set(following=False, holding=False, estop=self.s['estop'] or isinstance(e, EStopError))
                    self.log('error', f'Following stopped: {e}', 'following_stop')
                    self._record(samples, f'stopped: {e}')
                    self._end_session()
                    status = None
                session = self.session  # read once: STOP on another thread may clear it between two reads
                rows = session['rows'] if session else None
                if status == 'held: joint limit' and rows is not None and (not rows or rows[-1][SESSION_COLUMNS.index('status')] != status):
                    self.log('warn', 'A move was refused at a joint limit: arm holding.', 'joint_limit')
                if status:
                    self._record(samples, status, self._action(follower) if status == 'sent' else None)
                if status == 'sent':
                    latency = (time.monotonic() - max(s.t for s in samples.values() if s)) * 1000
                holding = status == 'held: tracking lost'
                if status and holding != self.s['holding']:
                    self.set(holding=holding)
                    self.log('warn' if holding else 'info', f'Tracking lost ({reason}): arm holding position.' if holding
                             else 'Hand tracked again: following resumed.', 'hold' if holding else 'resume')
            if now - last_stats >= 0.5:
                counts = {name: camera.frames for name, camera in list(self.cams.items())}
                fps = {name: (counts[name] - frames_then.get(name, counts[name])) / (now - last_stats) if name in frames_then else None
                       for name in ('front', 'overhead') if name in counts}
                self.emit('stats', {'t': time.time() * 1000, 'fps': {'front': fps.get('front'), 'overhead': fps.get('overhead')},
                                    'latencyMs': latency, 'jitterMm': None})
                last_stats, frames_then, self.fps = now, counts, fps
            time.sleep(self.vision_period)
        # the page keeps the last stats it got: say the cameras stopped, or it shows a stale frame rate
        self.emit('stats', {'t': time.time() * 1000, 'fps': {'front': None, 'overhead': None}, 'latencyMs': None, 'jitterMm': None})

    def _match_hands(self, samples):
        """The two cameras may be following different hands (30 Nov: the overhead camera also saw the hand on the
        keyboard). If another pairing of the hands they see agrees, both switch to it from the next frame."""
        match = getattr(self.vision, 'match', None)
        cams = {name: self.cams.get(name) for name in ('front', 'overhead')}
        if match is None or not all(cams.values()) or not all(samples.get(name) for name in cams):
            return
        hands = {name: [samples[name], *getattr(camera, 'others', list)()] for name, camera in cams.items()}
        if len(hands['front']) == len(hands['overhead']) == 1:
            return
        pair = match(hands['front'], hands['overhead'], self.calib)
        if pair and pair != (0, 0):
            for name, k in zip(('front', 'overhead'), pair):
                cams[name].prefer(hands[name][k].point)

    # --- from the arm -------------------------------------------------------------

    def _on_line(self, reply):
        if reply.kind == 'step' and reply.values:  # the RACU does not say how many steps hard home has
            self.set(progress={'step': reply.values[0], 'total': None, 'label': 'Joints driving to their limit switches'})

    def _grip_percent(self, units):
        """Gripper opening in OSRI units -> percent open (the pose event's contract, webapp/README.md), or None."""
        if units is None or self.gripper_range is None:
            return None
        closed, opened = self.gripper_range
        return round(min(100.0, max(0.0, 100 * (units - closed) / (opened - closed))), 1)

    def _poll_pose(self):
        idle_since = None
        while self.s['connected']:
            # While following, keep off the port during a move and for a moment after it ends: a Get POS sent during a
            # move is answered around the move's end, holds the serial lock, and the next move waits behind it (5 Dec
            # replays on the arm: 250-700 ms to send instead of under 20 ms). The arm's pose is then reported only
            # when the hand rests; an e-stop during a move still arrives as the move's reply and stops following.
            # After that moment poll again, so an e-stop pressed while the hand is still is seen within about a second.
            moving = self.s['following'] and getattr(self.arm, 'moving', False)
            between_moves = self.s['following'] and not moving
            idle_since = (idle_since or time.monotonic()) if between_moves else None
            quiet = moving or (between_moves and time.monotonic() - idle_since < 4 * self.pose_period)
            silent = getattr(self.arm, 'silent_moves', 0) >= 1 or self.no_reply >= 3
            if silent != self.s['armSilent']:
                self.set(armSilent=silent)
                if silent:
                    self.log('error', 'The arm isn’t responding: a move got no end-of-move reply within 15 s. '
                                      'Stop, then hard home it.', 'arm_silent')
            if not self.s['busy'] and not self.s['estop'] and not quiet:
                try:
                    racu = self.arm.get_position()
                    self.no_reply = 0
                except EStopError as e:  # the button was pressed: stop following now, not at the next move
                    racu = None
                    if self.s['following']:
                        self.follower = None
                        self.log('error', f'Following stopped: {e}', 'following_stop')
                        self._end_session()
                    self.set(following=False, holding=False, estop=True)
                except (ArmError, OSError) as e:  # OSError: serial port gone (USB adapter pulled)
                    racu = None  # the next command reports the problem; polling must not spam the log
                    self.no_reply += isinstance(e, ArmTimeout)
                if racu:
                    self.reported, self.reported_t = racu_to_geometric(racu), time.monotonic()
                    pose = {**self.reported, 'gripper': self._grip_percent(self.reported.get('gripper'))}
                    self.emit('pose', {'t': time.time() * 1000, 'commanded': pose, 'reported': pose})
            time.sleep(self.pose_period)


class FakeRacu:
    """A pretend RACU on a pretend serial port: replies the way the real one did on 2026-11-15.
    For tests and for trying the web app without the arm; it never moves anything."""

    REPLIES = {
        'remote': [b'>OK\n', b'? 1 1 1 0 0 0 0 0 99 0 0 0 0 0 1 0 0 0 253 0 0 0\n'],
        'hardhome': [b'>STEP %d\n' % n for n in range(1, 8)] + [b'>END\n'],
        'Get POS': [b'P 0 0 0 0 0 0 0 0 \n'],
    }

    def __init__(self):
        self.sent, self._lines, self.is_open, self.estop, self.position = [], [], True, False, None

    def reset_input_buffer(self):
        self._lines = []

    def write(self, data):
        command = data.decode('ascii').rstrip('\r')
        self.sent.append(command)
        if command == 'stop':
            return
        if command == 'set estop 0':
            self.estop = False
        default = [b'>RUN\n', b'>END\n'] if command.startswith('run ') else [b'>OK\n']
        if command.startswith('run '):  # Get POS then reports the run's counts, as if the arm got there at once
            self.position = ('P ' + ' '.join(command.split()[3:9]) + ' 0 0 \n').encode('ascii')
        elif command == 'hardhome':
            self.position = None
        replies = [self.position] if command == 'Get POS' and self.position else self.REPLIES.get(command, default)
        self._lines = [b'>ESTOP\n'] if self.estop else list(replies)

    def flush(self):
        pass

    def readline(self):
        time.sleep(0.002)
        return self._lines.pop(0) if self._lines else b''

    def close(self):
        self.is_open = False


def fake_arm(on_line, limits=None):
    return Arm(FakeRacu(), limits=limits, on_line=on_line)  # same limits as the real arm, or every move is refused


def placed(calib):
    """': front 620 mm from the board, overhead 540 mm, 410 mm apart' for the log (empty for the fake cameras)."""
    if not isinstance(calib, dict):
        return ''
    import numpy as np
    import vision3d
    where = {name: vision3d.camera_centre(K, P) for name, (K, _, P) in calib.items()}
    text = ': ' + ', '.join(f'{name} {np.linalg.norm(c):.0f} mm from the board' for name, c in where.items())
    if len(where) == 2:
        a, b = where.values()
        text += f', {np.linalg.norm(a - b):.0f} mm apart'
    return text


class CameraVision:
    """The real cameras. Opens them only when the web app's camera buttons are pressed."""

    def __init__(self, indices, lens_folder, lock_file=None):
        self.indices, self.lens_folder = indices, lens_folder  # {name: OpenCV index}, folder of <name>.npz
        self.lock_file = lock_file  # where a fresh lock is saved (settings.CAMERA_LOCK_FILE)

    def lens_problem(self, name, size):
        return calibration_check.lens_problem(self.lens_folder / f'{name}.npz', size, name)

    def open(self, name):
        from hand_tracking import HandCamera
        return HandCamera(self.indices[name])

    def set_board(self, square_mm, marker_mm):
        import vision3d
        vision3d.set_board(square_mm, marker_mm)

    def match(self, front_hands, overhead_hands, calibration):
        from follow import match_hands
        return match_hands(front_hands, overhead_hands, calibration)

    def scan(self, count=6):
        """([{'index', 'picture': JPEG bytes or None}] for every camera number that opens, Windows' camera names)."""
        import cv2
        found = []
        for index in range(count):
            capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            try:
                if not capture.isOpened():
                    continue
                frame = None
                for _ in range(5):  # the first pictures after opening are often black
                    ok, picture = capture.read()
                    frame = picture if ok else frame
                ok, jpeg = cv2.imencode('.jpg', cv2.resize(frame, (320, 240))) if frame is not None else (False, None)
                found.append({'index': index, 'picture': jpeg.tobytes() if ok else None})
            finally:
                capture.release()
        return found, windows_camera_names()

    def lock(self, cameras, fresh=False):
        import cv2
        import numpy as np
        from follow import lock_cameras
        lenses = {}
        for name in cameras:
            try:
                data = np.load(self.lens_folder / f'{name}.npz')
            except FileNotFoundError:
                return None, f'no lens calibration for the {name} camera (run calibrate_camera.py --name {name})'
            lenses[name] = (data['K'], data['dist'])
        frames = {name: camera.frame() for name, camera in cameras.items()}
        if any(frame is None for frame in frames.values()):
            return None, 'a camera has not delivered a picture yet'
        for name, frame in frames.items():  # lens values only hold at the picture size they were measured at
            size = tuple(int(v) for v in np.load(self.lens_folder / f'{name}.npz')['size'])
            if size != (frame.shape[1], frame.shape[0]):
                return None, f'the {name} camera was calibrated at {size[0]} x {size[1]} but now gives {frame.shape[1]} x {frame.shape[0]}; calibrate it again'
        calib, problem = lock_cameras(frames, lenses, use_saved=not fresh)
        if calib and fresh and self.lock_file:  # as tools/two_cam_directions.py: the lock, and what each camera saw
            Path(self.lock_file).parent.mkdir(parents=True, exist_ok=True)
            np.savez(self.lock_file, **{f'{n}_{k}': v for n, parts in calib.items() for k, v in zip('KdP', parts)})
            for name, frame in frames.items():
                cv2.imwrite(str(Path(self.lock_file).with_name(f'two_cam_lock_{name}.jpg')), frame)
        return calib, problem

    def locate(self, front, overhead, calibration, front_prev=None, overhead_prev=None):
        from follow import locate
        return locate(front, overhead, calibration, front_prev, overhead_prev)


def windows_camera_names():
    """The cameras' names as Windows lists them (best effort, usually in the same order as the numbers); [] if unknown."""
    import subprocess
    query = ("Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -in 'Camera','Image' -and $_.Status -eq 'OK' } "
             '| Select-Object -ExpandProperty Name')
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command', query], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


class FakeCamera:
    """Stands in for HandCamera: a made-up hand drifting in a loop, about 30 frames a second."""

    def __init__(self):
        self.start = time.monotonic()

    @property
    def frames(self):
        return int((time.monotonic() - self.start) * 30)

    def latest(self):
        from hand_tracking import Sample
        t = math.floor(time.monotonic() * 30) / 30  # one sample per pretend frame, so a sample and its landmarks match
        point = (320.0 + 120 * math.sin(0.4 * t), 240.0 + 90 * math.sin(0.6 * t + 1))
        # the hand slowly opens and closes, nears and recedes, and bends up and down
        return Sample(t, point, 0.6 + 0.4 * math.sin(0.7 * t), 100 + 20 * math.sin(0.5 * t + 2), 30 * math.sin(0.3 * t))

    def frame(self):
        return None

    def previous(self):
        return None

    def handedness(self):
        return 'Right', 0.98

    def view(self):
        import numpy as np
        sample = self.latest()
        frame = np.full((480, 640, 3), 40, np.uint8)  # a plain grey picture: there is no real camera
        u, v = sample.point
        points = [(u + 40 * math.cos(i * 0.3), v - 3 * i) for i in range(21)]  # a rough stand-in for the 21 landmarks
        return frame, sample, points

    def close(self):
        pass


class FakeVision:
    """Made-up hand motion (a slow loop in the board frame) for tests and for trying the web app."""

    # the pretend layout: arm forward, left, up as directions in the board frame (an exact rotation)
    ROWS = {'forward': (0.0, -0.6, -0.8), 'left': (-1.0, 0.0, 0.0), 'up': (0.0, 0.8, -0.6)}

    def __init__(self):
        self.phase = None  # while the direction check runs: the phase the pretend hand acts out
        self.board, self.indices = None, {'front': 0, 'overhead': 1}  # numbers to choose on the page; any opens

    def scan(self):
        """Three pretend cameras with a numbered grey picture each, like CameraVision.scan."""
        import cv2
        import numpy as np
        found = []
        for index in range(3):
            picture = np.full((240, 320, 3), 60 + 30 * index, np.uint8)
            cv2.putText(picture, f'pretend camera {index}', (40, 125), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (235, 235, 235), 2)
            found.append({'index': index, 'picture': cv2.imencode('.jpg', picture)[1].tobytes()})
        return found, ['Pretend camera A', 'Pretend camera B', 'Pretend camera C']

    def open(self, name):
        return FakeCamera()

    def set_board(self, square_mm, marker_mm):
        self.board = (square_mm, marker_mm)

    def lens_problem(self, name, size):
        return None

    def lock(self, cameras, fresh=False):
        return 'fake', None

    def act(self, phase):
        self.phase = phase

    def locate(self, front, overhead, calibration, front_prev=None, overhead_prev=None):
        if front is None or overhead is None:
            return None, 'hand not seen by both cameras at the same moment'
        t = front.t
        if self.phase is not None:  # 15 cm along the prompted direction, a little shaky
            row = self.ROWS.get(self.phase, (0.0, 0.0, 0.0))
            return tuple(c + 150 * r + 0.8 * math.sin(7 * t + k) for k, (c, r) in enumerate(zip((0.0, 50.0, 400.0), row))), None
        return (100 * math.sin(0.4 * t), 80 * math.sin(0.6 * t + 1), 250 + 60 * math.sin(0.5 * t + 2)), None
