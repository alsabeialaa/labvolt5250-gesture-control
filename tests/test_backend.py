"""The web app's Python backend against a pretend RACU. No hardware is touched."""
import sys
import time
import json
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'webapp'))
from backend import Backend, FakeRacu, Refused  # noqa: E402
from labvolt5250.arm import Arm  # noqa: E402

WORKSPACE = ((200, 450), (-200, 200), (450, 800))
CLEAR = {'areaClear': True}


def make(estop=False):
    racus = []

    def open_arm(on_line):
        racu = FakeRacu()
        racu.estop = estop
        racus.append(racu)
        return Arm(racu, on_line=on_line)

    backend = Backend(open_arm, WORKSPACE, pose_period=0.01)
    return backend, backend.subscribe(), racus


def drain(q):
    out = []
    while not q.empty():
        out.append(q.get())
    return out


class Commands(unittest.TestCase):
    def tearDown(self):
        self.backend.s['connected'] = False  # ends the pose thread

    def refused(self, code, cmd, *args):
        with self.assertRaises(Refused) as caught:
            self.backend.handle(cmd, list(args))
        self.assertEqual(caught.exception.code, code)

    def test_new_subscriber_gets_the_state_first(self):
        self.backend, q, _ = make()
        kind, state = q.get_nowait()
        self.assertEqual((kind, state['armState']), ('state', 'disconnected'))

    def test_moving_commands_need_the_area_confirmation_and_nothing_is_sent(self):
        self.backend, _, racus = make()
        self.backend.handle('connect', [])
        sent = len(racus[0].sent)
        self.refused('area_not_confirmed', 'hardHome', {})
        self.refused('area_not_confirmed', 'free', {'areaClear': 'yes'})
        self.assertEqual(len(racus[0].sent), sent)

    def test_pose_poll_keeps_off_the_port_just_after_a_move_while_following(self):
        self.backend, _, racus = make()
        self.backend.pose_period = 0.05  # quiet window 0.2 s
        self.backend.handle('connect', [])
        time.sleep(0.12)
        self.assertIn('Get POS', racus[0].sent)  # not following: polled as usual
        self.backend.arm._moving_since = time.monotonic()  # a move under way while following: no Get POS either
        self.backend.s['following'] = True
        time.sleep(0.06)
        racus[0].sent.clear()
        time.sleep(0.15)
        self.assertNotIn('Get POS', racus[0].sent)
        self.backend.arm._moving_since = None  # the move ended: the next one must not wait behind a Get POS
        time.sleep(0.06)
        racus[0].sent.clear()
        time.sleep(0.08)
        self.assertNotIn('Get POS', racus[0].sent)
        time.sleep(0.25)  # the hand stayed still: polling resumes, so an e-stop is still noticed
        self.assertIn('Get POS', racus[0].sent)

    def test_hard_home_reports_progress_then_ready(self):
        self.backend, q, racus = make()
        self.backend.handle('connect', [])
        self.backend.handle('hardHome', [CLEAR])
        states = [data for kind, data in drain(q) if kind == 'state']
        self.assertTrue(any(s['progress'] and s['progress']['step'] == 7 for s in states))
        self.assertEqual(states[-1]['armState'], 'ready')
        self.assertIn('hardhome', racus[0].sent)

    def test_latched_estop_is_reported_with_its_code(self):
        self.backend, q, _ = make(estop=True)
        self.refused('estop', 'connect')
        self.assertEqual(self.backend.state()['armState'], 'estop_latched')
        self.refused('estop', 'hardHome', CLEAR)
        self.backend.handle('releaseEstop', [])
        self.assertEqual(self.backend.state()['armState'], 'not_homed')

    def test_stop_never_refuses_and_reaches_the_racu(self):
        self.backend, _, racus = make()
        self.backend.handle('stop', [])  # disconnected: nothing to send, still no error
        self.backend.handle('connect', [])
        self.backend.handle('stop', [])
        self.assertEqual(racus[0].sent[-1], 'stop')

    def test_pose_is_streamed_in_geometric_angles(self):
        self.backend, q, _ = make()
        self.backend.handle('connect', [])
        time.sleep(0.1)
        poses = [data for kind, data in drain(q) if kind == 'pose']
        self.assertTrue(poses)
        self.assertAlmostEqual(poses[-1]['reported']['shoulder'], 105.0)  # home: 0 counts = 105 deg
        self.assertIsNone(poses[-1]['reported']['gripper'])

    def test_reconnecting_without_a_power_cycle_is_not_an_error(self):
        def open_arm(on_line):  # the RACU sends its ? line only on the first remote after power-on
            racu = FakeRacu()
            racu.REPLIES = {**FakeRacu.REPLIES, 'remote': [b'>OK\n']}
            return Arm(racu, on_line=on_line)
        self.backend = Backend(open_arm, WORKSPACE, pose_period=0.01)
        q = self.backend.subscribe()
        self.backend.handle('connect', [])  # must not raise a timeout
        self.assertTrue(self.backend.state()['connected'])
        self.assertFalse(any(kind == 'log' and data['level'] != 'info' for kind, data in drain(q)))

    def test_a_browser_that_stops_reading_cannot_grow_its_queue_for_ever(self):
        self.backend, q, _ = make()
        for i in range(5000):
            self.backend.emit('hand', {'i': i})  # must never block or raise
        self.assertLessEqual(q.qsize(), 1000)

    def test_pose_reports_the_gripper_in_percent_when_its_range_is_known(self):
        def open_arm(on_line):
            racu = FakeRacu()
            racu.REPLIES = {**FakeRacu.REPLIES, 'Get POS': [b'P 59500 0 0 0 0 0 0 0 \n']}  # gripper 2.975 units
            return Arm(racu, on_line=on_line)
        self.backend = Backend(open_arm, WORKSPACE, pose_period=0.01, gripper_range=(0.4, 5.5))
        q = self.backend.subscribe()
        self.backend.handle('connect', [])
        time.sleep(0.1)
        poses = [data for kind, data in drain(q) if kind == 'pose']
        self.assertTrue(poses)
        self.assertAlmostEqual(poses[-1]['reported']['gripper'], 50.5, places=0)

    def test_unwired_and_unknown_commands_are_refused_clearly(self):
        self.backend, _, _ = make()
        self.refused('not_ready', 'cameraOn', 'front')
        self.refused('not_connected', 'startFollowing', CLEAR)
        self.refused('bad_request', 'selfDestruct')
        self.refused('bad_request', 'setSpeed')
        self.refused('limit', 'setSpeed', 500)


class Hardware(unittest.TestCase):
    """The Setup page picks the port, the cameras and the board size, and remembers them (30 Nov to-dos)."""

    def setUp(self):
        import tempfile
        from backend import FakeVision
        self.folder = tempfile.TemporaryDirectory()
        self.choices = Path(self.folder.name) / 'choices.json'
        self.opened = []

        def open_arm(on_line, port):
            self.opened.append(port)
            if port == 'COM9':
                raise OSError('could not open port COM9: FileNotFoundError')
            return Arm(FakeRacu(), on_line=on_line)

        self.make = lambda **kw: Backend(open_arm, WORKSPACE, pose_period=0.01, vision=FakeVision(), choices_file=self.choices,
                                         list_ports=lambda: [{'device': 'COM5', 'description': 'Prolific PL2303'}],
                                         board={'squareMm': 36.0, 'markerMm': 18.0}, **kw)
        self.backend = self.make()

    def tearDown(self):
        self.backend.s['connected'] = False
        self.backend.cams.clear()
        self.folder.cleanup()

    def refused(self, code, cmd, *args):
        with self.assertRaises(Refused) as caught:
            self.backend.handle(cmd, list(args))
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def test_the_port_is_chosen_on_the_page_and_remembered(self):
        self.refused('not_ready', 'connect')  # nothing chosen yet
        self.backend.handle('listPorts', [])
        self.assertEqual(self.backend.state()['ports'][0]['device'], 'COM5')
        self.assertIn('PL2303', self.refused('error', 'connect', 'COM9'))  # a port that will not open says what to check
        self.backend.handle('connect', ['COM5'])
        self.assertTrue(self.backend.state()['connected'])
        self.backend.s['connected'] = False
        self.assertEqual(self.make().state()['port'], 'COM5')

    def test_cameras_are_found_assigned_and_remembered(self):
        self.backend.handle('scanCameras', [])
        scan = self.backend.state()['cameraScan']
        self.assertEqual([c['index'] for c in scan['found']], [0, 1, 2])
        self.assertTrue(self.backend.scan_pictures[2].startswith(b'\xff\xd8'))  # a JPEG for each
        self.backend.handle('setCameraIndex', ['front', 2])
        self.backend.handle('setCameraIndex', ['overhead', 2])  # one camera cannot be both: front is freed
        self.assertEqual(self.backend.state()['cameraIndices'], {'front': None, 'overhead': 2})
        self.refused('not_ready', 'cameraOn', 'front')
        self.backend.handle('cameraOn', ['overhead'])
        self.refused('busy', 'scanCameras')
        self.refused('busy', 'setCameraIndex', 'overhead', 0)
        self.assertEqual(self.make().state()['cameraIndices'], {'front': None, 'overhead': 2})

    def test_the_board_size_is_used_without_a_restart_and_undoes_the_lock(self):
        self.backend.handle('cameraOn', ['front'])
        self.backend.handle('cameraOn', ['overhead'])
        self.backend.handle('calibrateCameras', [])
        self.refused('bad_request', 'setBoard', 36, 40)  # marker larger than the square
        self.backend.handle('setBoard', [35.5, 17.75])
        self.assertEqual(self.backend.vision.board, (35.5, 17.75))
        self.assertFalse(self.backend.state()['followChecks']['cameras_calibrated'])
        self.assertEqual(self.make().state()['board'], {'squareMm': 35.5, 'markerMm': 17.75})

    def test_a_hard_home_that_ends_too_soon_is_a_failure(self):
        self.backend.min_home_s = 15  # the pretend RACU ends at once, like the real one with the motors off
        self.backend.handle('connect', ['COM5'])
        self.assertIn('MOTORS', self.refused('home_failed', 'hardHome', CLEAR))
        self.assertFalse(self.backend.state()['homed'])
        self.backend.min_home_s = 0
        self.backend.handle('hardHome', [CLEAR])
        self.backend.handle('hardHome', [CLEAR])  # and again: homing twice is allowed
        self.assertTrue(self.backend.state()['homed'])

    def test_an_arm_that_stops_answering_is_reported(self):
        self.backend.handle('connect', ['COM5'])
        self.backend.arm.silent_moves = 1  # a move got no >END within MOVE_TIMEOUT
        deadline = time.monotonic() + 2
        while not self.backend.state()['armSilent'] and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(self.backend.state()['armSilent'])
        self.backend.handle('hardHome', [CLEAR])  # its >END clears the count
        self.assertFalse(self.backend.state()['armSilent'])

    def test_the_state_carries_the_server_start_and_startup_problems(self):
        backend = self.make(problems=['pyserial is not installed'])
        self.assertIsInstance(backend.state()['serverId'], int)
        self.assertEqual(backend.state()['problems'], ['pyserial is not installed'])


class StubFollower:
    drives_gripper = True
    _last_sent, _pitch_sent, _grip_sent = (400.0, 0.0, 600.0), 0.0, 2.0  # what a real Follower keeps of its last move

    def __init__(self, fail=None):
        self.starts, self.updates, self.pinches, self.fail = [], [], [], fail

    def start(self, hand, t, pinch=None, tilt=None):
        self.starts.append(hand)

    def update(self, hand, t, pinch=None, tilt=None):
        self.updates.append(hand)
        self.tilts = getattr(self, 'tilts', []) + [tilt]
        self.pinches.append(pinch)
        if self.fail:
            raise self.fail
        return 'sent' if hand else 'held: tracking lost'


class Cameras(unittest.TestCase):
    def setUp(self):
        from backend import FakeVision
        self.follower = StubFollower()
        import tempfile
        self.folder = tempfile.TemporaryDirectory()
        self.backend = Backend(lambda on_line: Arm(FakeRacu(), on_line=on_line), WORKSPACE, pose_period=0.01,
                               vision=FakeVision(), make_follower=lambda arm, mode: self.follower, vision_period=0.01,
                               sessions_dir=self.folder.name)
        self.q = self.backend.subscribe()

    def tearDown(self):
        self.backend.cmd_stop()
        self.backend.cams.clear()  # ends the vision loop
        self.backend.s['connected'] = False
        self.folder.cleanup()

    def refused(self, code, cmd, *args):
        with self.assertRaises(Refused) as caught:
            self.backend.handle(cmd, list(args))
        self.assertEqual(caught.exception.code, code)

    def hands(self):
        time.sleep(0.08)
        return [data for kind, data in drain(self.q) if kind == 'hand']

    def ready_to_follow(self):
        for cmd, args in (('connect', []), ('hardHome', [CLEAR]), ('cameraOn', ['front']), ('cameraOn', ['overhead']),
                          ('calibrateCameras', [])):
            self.backend.handle(cmd, args)

    def test_the_direction_check_walks_through_and_saves_hand_to_arm(self):
        import calibration_check as cc
        from unittest import mock
        quick = tuple((name, prompt, 0.3) for name, prompt, _ in cc.PHASES)  # the real check takes 24 s
        with mock.patch.multiple(cc, PHASES=quick, GET_READY=0.1, SETTLED=0.15):
            self.backend.directions_file = Path(self.folder.name) / 'hand_to_arm.json'
            self.ready_to_follow()
            self.backend.handle('checkLenses', [])
            self.assertEqual(self.backend.state()['lenses'], {'front': None, 'overhead': None})
            self.refused('not_ready', 'saveDirections', {'forwardGain': 1.5})  # nothing measured yet
            self.backend.handle('calibrateCameras', [{'fresh': True}])
            self.assertTrue(self.backend.state()['lockedFresh'])
            self.backend.handle('startDirectionCheck', [])
            deadline = time.monotonic() + 5
            while self.backend.state()['directionCheck']['running'] and time.monotonic() < deadline:
                time.sleep(0.05)
            result = self.backend.state()['directionCheck']['result']
            self.assertEqual(result['problems'], [])
            for row, axis in zip(result['rotation'], ('forward', 'left', 'up')):  # the pretend hand's layout comes back
                for got, want in zip(row, self.backend.vision.ROWS[axis]):
                    self.assertAlmostEqual(got, want, places=2)
            self.backend.handle('saveDirections', [{'forwardGain': 1.5}])
            saved = json.loads(self.backend.directions_file.read_text(encoding='utf-8'))
            self.assertAlmostEqual(saved['hand_to_arm'][0][1], -0.9, places=2)  # forward row x1.5
            self.refused('bad_request', 'saveDirections', {'forwardGain': 10})

    def test_hand_is_tracked_only_after_calibration(self):
        self.backend.handle('cameraOn', ['front'])
        self.backend.handle('cameraOn', ['overhead'])
        self.assertFalse(any(h['tracked'] for h in self.hands()))
        self.backend.handle('calibrateCameras', [])
        self.assertTrue(self.hands()[-1]['tracked'])
        self.assertEqual(set(self.hands()[-1]['target']), {'x', 'y', 'z'})

    def test_calibration_needs_both_cameras_and_dual_mode(self):
        self.backend.handle('cameraOn', ['front'])
        self.refused('not_ready', 'calibrateCameras')
        self.backend.handle('setCameraMode', ['single'])
        self.refused('not_ready', 'calibrateCameras')

    def test_following_drives_the_follower_and_stop_ends_it_at_once(self):
        self.refused('not_connected', 'startFollowing', CLEAR)
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.assertEqual(self.backend.state()['armState'], 'following')
        self.hands()
        self.assertTrue(self.follower.updates)
        self.assertTrue(all(isinstance(p, float) for p in self.follower.pinches), 'the hand openness must reach the follower')
        self.refused('busy', 'cameraOff', 'front')
        self.refused('busy', 'setCameraMode', 'single')
        self.refused('busy', 'hardHome', CLEAR)  # the whole arm would move under the follower
        self.backend.handle('stop', [])
        count = len(self.follower.updates)
        self.hands()
        self.assertEqual(len(self.follower.updates), count)
        self.assertFalse(self.backend.state()['following'])

    def test_a_move_sent_while_stop_was_pressed_is_stopped_again(self):
        backend = self.backend

        def update(hand, t, pinch=None, tilt=None):  # STOP arrives after the loop took the follower, before its run goes out
            backend.cmd_stop()
            backend.arm._ser.write(b'run 50 0 0 0 0 0 0 0 0 1\r')
            return 'sent'

        self.ready_to_follow()
        self.hands()
        self.follower.update = update
        backend.handle('startFollowing', [CLEAR])
        self.hands()
        sent = backend.arm._ser.sent
        after_run = sent[sent.index('run 50 0 0 0 0 0 0 0 0 1') + 1:]
        self.assertIn('stop', after_run, 'the run that slipped past STOP must be stopped')

    def test_ending_a_session_never_breaks_the_row_being_written(self):
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.hands()
        session = self.backend.session
        self.backend._end_session()
        self.assertIn('_t0', session, 'the vision thread may still be reading the shared session')

    def test_an_unexpected_error_stops_following_but_keeps_tracking(self):
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.follower.fail = OSError('USB adapter pulled')  # not an ArmError: nothing caught it before
        time.sleep(0.1)
        self.follower.fail = None
        events = drain(self.q)
        state = self.backend.state()
        self.assertFalse(state['following'])
        self.assertTrue(any(kind == 'log' and 'USB adapter pulled' in data['text'] for kind, data in events))
        time.sleep(0.6)  # the guard pauses 0.5 s after an error
        self.assertTrue(self.hands(), 'the hand must still be tracked after the error')
        self.assertIn('stop', self.backend.arm._ser.sent)

    def test_an_estop_seen_by_the_pose_poll_stops_following(self):
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.hands()
        self.backend.arm._ser.estop = True  # the button is pressed: every reply is now >ESTOP
        time.sleep(0.2)
        state = self.backend.state()
        self.assertFalse(state['following'])
        self.assertEqual(state['armState'], 'estop_latched')

    def test_an_arm_error_while_following_stops_following(self):
        from labvolt5250.arm import EStopError
        self.follower.fail = EStopError('latched')
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.hands()
        state = self.backend.state()
        self.assertFalse(state['following'])
        self.assertEqual(state['armState'], 'estop_latched')

    def test_last_camera_off_clears_the_frame_rate(self):
        self.backend.handle('cameraOn', ['front'])
        time.sleep(0.05)
        self.backend.handle('cameraOff', ['front'])
        time.sleep(0.05)
        stats = [data for kind, data in drain(self.q) if kind == 'stats']
        self.assertEqual(stats[-1]['fps'], {'front': None, 'overhead': None})

    def test_turning_a_camera_off_drops_its_calibration(self):
        self.ready_to_follow()
        self.backend.handle('cameraOff', ['overhead'])
        self.assertFalse(self.backend.state()['followChecks']['cameras_calibrated'])


    def test_a_following_session_is_recorded_and_listed(self):
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.hands()
        self.backend.handle('stopFollowing', [])
        [summary] = self.backend.sessions()
        self.assertGreater(summary['samples'], 0)
        self.assertEqual(summary['cameraMode'], 'dual')
        data = json.loads(self.backend.session_path(summary['id']).read_text(encoding='utf-8'))
        row = dict(zip(data['columns'], data['rows'][0]))
        self.assertIsInstance(row['front_u'], float)
        self.assertEqual(row['status'], 'sent')
        self.assertGreaterEqual(data['ended'], data['started'])
        last = dict(zip(data['columns'], data['rows'][-1]))  # the pretend arm reports the hard home pose
        self.assertEqual((last['arm_base'], last['arm_shoulder'], last['arm_elbow'], last['arm_wrist']), (0, 105, -105, 0))

    def test_the_pretend_racu_reports_where_the_last_run_sent_it(self):
        arm = Arm(FakeRacu(), limits={joint: (-180, 180) for joint in ('base', 'shoulder', 'elbow', 'wrist', 'gripper_rotate')})
        arm.move_to({'base': 20, 'shoulder': 90, 'elbow': 10, 'wrist': -5, 'gripper_rotate': 0}, gripper=3, wait=False)
        position = arm.get_position()
        self.assertAlmostEqual(position['base'], 20, places=2)
        self.assertAlmostEqual(position['shoulder'], 90, places=2)
        self.assertAlmostEqual(position['gripper'], 3)

    def record_session(self, task=None, video=False):
        self.ready_to_follow()
        if video:
            self.backend.handle('setRecordVideo', [True])
        self.hands()
        self.backend.handle('startFollowing', [CLEAR | ({'task': task} if task else {})])
        time.sleep(0.6)
        self.backend.handle('stopFollowing', [])
        [summary] = self.backend.sessions()
        return summary, json.loads(self.backend.session_data(summary['id']))

    def test_schema_2_records_the_action_cameras_and_events(self):
        from labvolt5250.kinematics import forward
        _, data = self.record_session()
        self.assertEqual(data['schema'], 2)
        rows = [dict(zip(data['columns'], row)) for row in data['rows']]
        sent = [r for r in rows if r['sent']]
        self.assertTrue(sent)
        r = sent[-1]
        self.assertEqual((r['cmd_x'], r['cmd_y'], r['cmd_z'], r['cmd_gripper']), (400.0, 0.0, 600.0, 2.0))
        x, y, z = forward({'base': r['cmd_base'], 'shoulder': r['cmd_geo_shoulder'], 'elbow': r['cmd_geo_elbow'], 'wrist': r['cmd_geo_wrist']})
        self.assertAlmostEqual(x, 400, delta=0.1)  # the angles stored are the ones that reach the target sent
        self.assertAlmostEqual(z, 600, delta=0.1)
        self.assertAlmostEqual(r['cmd_shoulder'], r['cmd_geo_shoulder'], places=2)  # RACU shoulder = geometric shoulder
        self.assertEqual(len(r['front_landmarks']), 42)  # 21 points, u and v
        self.assertEqual(r['front_handedness'], 'Right')
        self.assertLessEqual(r['front_t'], r['t'])
        self.assertIsNotNone(r['arm_t'])
        held = [r for r in rows if not r['sent']]
        self.assertTrue(all(r['cmd_x'] is None for r in held))
        kinds = [e['kind'] for e in data['events']]
        for kind in ('connect', 'hardhome_start', 'hardhome_end', 'camera_on', 'calibration', 'following_start', 'following_stop'):
            self.assertIn(kind, kinds)
        self.assertLess(data['events'][0]['t'], 0)  # connecting happened before the session started
        self.assertEqual(data['metadata']['display'], 'front and overhead are mirrored on screen only; stored pixels are raw')
        self.assertFalse(data['metadata']['video']['recorded'])

    def test_labels_are_kept_beside_the_session_and_checked(self):
        summary, data = self.record_session(task='touch the red block')
        self.assertEqual(data['labels']['task'], 'touch the red block')  # typed before Start following
        self.assertEqual(data['metadata']['task'], 'touch the red block')
        self.assertIsNone(data['labels']['labelled_at'])  # a task alone is not a label
        labels = {'outcome': 'partial', 'task': 'touch the red block', 'tags': ['jitter', 'tracking_lost'], 'notes': 'slow', 'labeller': 'A. A.'}
        self.backend.handle('labelSession', [summary['id'], labels])
        [summary] = self.backend.sessions()  # the labels file is not listed as a session
        self.assertEqual(summary['labels']['outcome'], 'partial')
        self.assertEqual(summary['labels']['tags'], ['tracking_lost', 'jitter'])
        self.assertTrue(summary['labels']['labelled_at'])
        self.refused('bad_request', 'labelSession', summary['id'], {'outcome': 'great'})
        self.refused('bad_request', 'labelSession', summary['id'], {'outcome': 'good', 'tags': ['sneezed']})
        self.refused('bad_request', 'labelSession', '20990101-000000', {'outcome': 'good'})

    def test_the_export_has_labelled_sessions_old_and_new(self):
        import dataset
        import io
        import zipfile
        summary, _ = self.record_session()
        old = {'id': '20261122-182215', 'started': 1.0, 'ended': 2.0, 'cameraMode': 'single', 'frameSize': {'front': [640, 480]},
               'columns': ['t', 'front_u', 'front_v', 'x', 'y', 'z', 'status'], 'rows': [[0.0, 300.0, 200.0, 1.0, 2.0, 3.0, 'sent']]}
        Path(self.folder.name, '20261122-182215.json').write_text(json.dumps(old), encoding='utf-8')
        self.assertEqual(json.loads(self.backend.session_data('20261122-182215'))['schema'], 1)  # old files still open
        self.assertEqual(dataset.export_zip(self.folder.name)[1], 0)  # nothing labelled yet
        self.backend.handle('labelSession', ['20261122-182215', {'outcome': 'good'}])
        self.backend.handle('labelSession', [summary['id'], {'outcome': 'bad', 'tags': ['wrong_direction']}])
        data, count = dataset.export_zip(self.folder.name)
        self.assertEqual(count, 2)
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertIn('README.md', z.namelist())
        self.assertIn('cmd_geo_elbow', z.read('README.md').decode())
        first = json.loads(z.read('sessions/20261122-182215/rows.jsonl').decode().splitlines()[0])
        self.assertEqual(first['front_u'], 300.0)
        self.assertEqual(json.loads(z.read(f'sessions/{summary["id"]}/labels.json'))['outcome'], 'bad')
        self.assertEqual(json.loads(z.read(f'sessions/{summary["id"]}/meta.json'))['schema'], 2)
        self.assertNotIn('rows', json.loads(z.read('sessions/20261122-182215/meta.json')))

    def test_the_demo_session_is_listed_after_recordings_and_left_out_of_the_export(self):
        import dataset
        import io
        import zipfile
        recorded, _ = self.record_session()
        self.backend.demo_dir = Path(__file__).resolve().parent.parent / 'webapp' / 'demo'  # the one kept in git
        summaries = self.backend.sessions()
        self.assertEqual([s['demo'] for s in summaries], [False, True])
        demo = summaries[1]
        self.assertEqual(demo['labels']['outcome'], 'good')
        data = json.loads(self.backend.session_data(demo['id']))
        columns, rows = data['columns'], data['rows']
        for name in ('front_u', 'overhead_u', 'arm_base', 'arm_gripper'):  # both camera trails and the arm moving
            self.assertTrue(any(row[columns.index(name)] is not None for row in rows), name)
        self.assertEqual(data['metadata']['arm'], 'pretend')
        self.refused('bad_request', 'labelSession', demo['id'], {'outcome': 'bad'})
        self.backend.handle('labelSession', [recorded['id'], {'outcome': 'good'}])
        z = zipfile.ZipFile(io.BytesIO(dataset.export_zip(self.folder.name, labelled_only=False)[0]))
        self.assertFalse(any(demo['id'] in name for name in z.namelist()))
        self.assertTrue(z.read('README.md').decode().endswith('<sub>© 2026 Alaa Alsabei</sub></p>\n'))

    def test_video_is_saved_only_when_asked(self):
        summary, data = self.record_session(video=True)
        self.assertTrue(data['metadata']['video']['recorded'])
        pictures = list(Path(self.folder.name, summary['id'], 'video', 'front').glob('*.jpg'))
        self.assertGreater(len(pictures), 0)
        self.assertEqual(len(self.backend.sessions()), 1)  # the video folder is not a session

    def test_the_state_says_when_following_started_so_a_reloaded_page_keeps_its_timer(self):
        self.ready_to_follow()
        self.hands()
        self.assertIsNone(self.backend.state()['followingSince'])
        self.backend.handle('startFollowing', [CLEAR])
        self.assertEqual(self.backend.state()['followingSince'], self.backend.session['started'])
        self.backend.handle('stopFollowing', [])
        self.assertIsNone(self.backend.state()['followingSince'])

    def test_stop_also_saves_the_session(self):
        self.ready_to_follow()
        self.hands()
        self.backend.handle('startFollowing', [CLEAR])
        self.hands()
        self.backend.handle('stop', [])
        self.assertEqual(len(self.backend.sessions()), 1)

    def test_session_ids_cannot_reach_other_files(self):
        self.assertIsNone(self.backend.session_path('../settings'))
        self.assertIsNone(self.backend.session_path('20261122-153000'))  # well formed but not recorded

    def test_single_camera_mode_follows_without_calibration(self):
        self.backend.handle('setCameraMode', ['single'])
        for cmd, args in (('connect', []), ('hardHome', [CLEAR]), ('cameraOn', ['front'])):
            self.backend.handle(cmd, args)
        self.assertTrue(self.hands()[-1]['tracked'])
        self.backend.handle('startFollowing', [CLEAR])
        self.hands()
        self.assertTrue(self.follower.updates)
        self.assertTrue(all(isinstance(t, float) for t in self.follower.tilts), 'the hand bend must reach the follower')

    def test_live_picture_is_a_jpeg_only_while_the_camera_is_on(self):
        self.assertIsNone(self.backend.snapshot('front'))
        self.backend.handle('cameraOn', ['front'])
        self.assertEqual(self.backend.snapshot('front')[:2], bytes([0xFF, 0xD8]))  # the JPEG start marker


if __name__ == '__main__':
    unittest.main()
