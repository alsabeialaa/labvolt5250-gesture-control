"""Serve the web app locally with caching switched off, and optionally its Python backend.

`python -m http.server` lets browsers keep old copies of the CSS and JavaScript, so after an
update a normal reload can still show the old page. This sends `Cache-Control: no-store`
on every file, so a plain reload always shows the current version.

Run from the project folder:
    python webapp/serve.py               the page with its built-in simulator (no Python backend)
    python webapp/serve.py --arm fake    the Python backend with a pretend RACU: nothing moves
    python webapp/serve.py --arm real --cameras real    the real arm and cameras (THE ARM MOVES on hard home); the serial
                                         port and the camera numbers are chosen on the Setup page and remembered
    --arm COM6 picks the port here instead; --cameras fake gives made-up hand motion
then open http://localhost:8765 (with --arm, the page connects to the backend by itself).
Once the React site is built (npm --prefix webapp/ui run build) it is served instead; --classic serves the old page.
Recorded following sessions are saved in webapp/sessions/ and listed at /api/sessions.
"""
import argparse
import functools
import http.server
import json
import re
import queue
import sys
import time
import traceback
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
backend = None  # set by --arm
CRLF = b'\r\n'  # line ends inside the MJPEG stream
LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1'}
MAX_BODY = 64 * 1024  # bytes; a command is a few hundred


def hint(error):
    """An unexpected error in plain words, with what to do (30 Nov: a missing pyserial showed only as "cannot reach the backend")."""
    where = f'this Python ({sys.executable})'
    if isinstance(error, ModuleNotFoundError):
        package = {'serial': 'pyserial==3.5', 'cv2': 'opencv-contrib-python', 'mediapipe': 'mediapipe==0.10.21'}.get(error.name, error.name)
        return (f'{error.name} is not installed in {where}. Start the server with the hand_gesture_env Python, or install it: '
                f'python -m pip install {package}')
    if isinstance(error, AttributeError) and 'solutions' in str(error):
        return (f'The mediapipe in {where} has no mp.solutions (versions after 0.10.21 dropped it). Start the server with the '
                'hand_gesture_env Python, or: python -m pip install mediapipe==0.10.21')
    return f'The server hit an unexpected error: {error!r}. The details are in the server’s window.'


def startup_problems(port, cameras):
    """What would make Connect or the cameras fail, found before the page is opened: [plain sentence, ...]."""
    problems = []
    checks = [('serial', port not in (None, 'fake')), ('cv2', cameras == 'real'), ('mediapipe', cameras == 'real')]
    for module, needed in checks:
        if not needed:
            continue
        try:
            imported = __import__(module)
            if module == 'cv2' and not hasattr(imported, 'aruco'):
                problems.append(f'OpenCV in {sys.executable} has no cv2.aruco (the calibration board needs it). '
                                'Use the hand_gesture_env Python, or: python -m pip install opencv-contrib-python')
            if module == 'mediapipe' and not hasattr(imported, 'solutions'):
                raise AttributeError('mediapipe has no solutions')
        except (ImportError, AttributeError) as e:
            problems.append(hint(e))
    return problems


def is_local(value):
    """Whether a Host ('localhost:8765') or Origin ('http://localhost:5173') header names this computer."""
    return urlsplit(value if '//' in value else '//' + value).hostname in LOCAL_HOSTS


class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')  # no other site may frame the page and trick a click on Hard home
        super().end_headers()

    def _foreign(self):
        """Refuse (403) unless the request names this computer and, if a page sent it, that page is on this computer.
        Host stops DNS rebinding (a website's own name pointed at 127.0.0.1); Origin stops another website open in
        the same browser from commanding the arm or reading the cameras."""
        origin = self.headers.get('Origin')
        if is_local(self.headers.get('Host', '')) and (origin is None or is_local(origin)):
            return False
        self.send_error(403, 'Only pages served from this computer may use this server.')
        return True

    def do_HEAD(self):
        if not self._foreign():
            super().do_HEAD()

    def do_GET(self):
        if self._foreign():
            return
        if self.path == '/api/hello':
            return self._json({'backend': backend is not None})
        if self.path == '/api/events' and backend:
            return self._events()
        if self.path == '/api/sessions' and backend:
            return self._json(backend.sessions())
        if self.path.startswith('/api/sessions/') and backend:
            data = backend.session_data(self.path.rsplit('/', 1)[1])
            return self._file(data, 'application/json') if data else self.send_error(404)
        if self.path.split('?')[0] == '/api/export.zip' and backend:  # ?all=1 also takes the unlabelled sessions
            import dataset
            data, _ = dataset.export_zip(backend.sessions_dir, labelled_only='all=1' not in self.path)
            self.send_response(200)
            self.send_header('Content-Type', 'application/zip')
            self.send_header('Content-Disposition', f'attachment; filename="watson-sessions-{time.strftime("%Y%m%d-%H%M")}.zip"')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        scan = re.fullmatch(r'/api/scan/(\d+)\.jpg(\?.*)?', self.path)  # /api/scan/<index>.jpg?<when>: from Find cameras
        if scan and backend:
            picture = backend.scan_pictures.get(int(scan.group(1)))
            return self._file(picture, 'image/jpeg') if picture else self.send_error(404)
        path = self.path.split('?')[0]  # the page adds ?s=<server start> so a restarted server's stream loads afresh
        if path.startswith('/api/camera/') and path.endswith('.mjpg') and backend:
            return self._camera(path[len('/api/camera/'):-len('.mjpg')])
        super().do_GET()

    def _file(self, data, content_type):
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _camera(self, name):
        """The camera's picture with the hand overlay, as a stream of JPEGs (MJPEG) that an <img> shows live."""
        if name not in ('front', 'overhead'):
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
        self.end_headers()
        try:
            while True:
                jpeg = backend.snapshot(name, backend.fps.get(name))
                if jpeg is None:  # camera off: end the stream; the page shows its own "camera off" state
                    return
                self.wfile.write(b'--frame' + CRLF + b'Content-Type: image/jpeg' + CRLF + b'Content-Length: %d' % len(jpeg) + CRLF + CRLF + jpeg + CRLF)
                time.sleep(1 / 15)  # 15 pictures a second is plenty to watch and spares the processor
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the browser tab closed or the page moved on

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', 0))
        except ValueError:
            length = -1
        # read even a body about to be refused: closing with unread bytes makes Windows reset the connection,
        # and the sender gets "connection aborted" instead of the refusal
        body = self.rfile.read(length) if 0 <= length <= MAX_BODY else None
        if self._foreign():
            return
        if self.path != '/api/cmd' or not backend:
            return self.send_error(404)
        if self.headers.get_content_type() != 'application/json':  # a plain-text POST from another site needs no preflight
            return self.send_error(415, 'Commands must be sent as application/json.')
        if body is None:  # too big to read: take what has arrived (0.2 s at most) so the refusal is not lost to a reset
            self.close_connection = True
            self.connection.settimeout(0.2)
            try:
                self.rfile.read1(MAX_BODY)
            except OSError:
                pass
            return self.send_error(413, f'A command must be at most {MAX_BODY} bytes.')
        try:
            request = json.loads(body)
            rid, cmd, args = request.get('id'), request.get('cmd'), request.get('args', [])
        except (ValueError, AttributeError):
            return self._json({'ok': False, 'code': 'bad_request', 'message': 'Request is not a JSON command.'})
        from backend import Refused
        try:
            backend.handle(cmd, args)
            self._json({'id': rid, 'ok': True})
        except Refused as e:
            self._json({'id': rid, 'ok': False, 'code': e.code, 'message': str(e)})
        except Exception as e:  # anything else: say what it was, instead of the page guessing "cannot reach the backend"
            traceback.print_exc()
            backend.log('error', f'{cmd}: {hint(e)}')
            self._json({'id': rid, 'ok': False, 'code': 'error', 'message': hint(e)})

    def _json(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _events(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        q = backend.subscribe()
        try:
            while True:
                try:
                    kind, data = q.get(timeout=15)
                    self.wfile.write(f'event: {kind}\ndata: {json.dumps(data)}\n\n'.encode())
                except queue.Empty:
                    self.wfile.write(b': keep-alive\n\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the browser tab closed
        finally:
            backend.unsubscribe(q)

    def log_message(self, format, *args):
        if not self.path.startswith('/api/'):  # pose polling would flood the console
            super().log_message(format, *args)


def make_backend(port, cameras=None):
    sys.path[:0] = [str(HERE), str(HERE.parent)]
    import settings
    from backend import Backend, CameraVision, FakeVision, fake_arm
    from following import Follower
    import calibration_check
    from labvolt5250.arm import Arm

    # The Setup page's direction check saves HAND_TO_ARM here and following uses it while the camera lock it was measured
    # with stays. The pretend cameras get their own file and no lock, so trying the web app never replaces a real measurement.
    real = cameras == 'real'
    lock_file = HERE.parent / settings.CAMERA_LOCK_FILE if real and getattr(settings, 'CAMERA_LOCK_FILE', None) else None
    directions_file = HERE.parent / 'calibration' / ('hand_to_arm.json' if real else 'pretend_hand_to_arm.json')

    def make_follower(arm, camera_mode):
        hand_to_arm = calibration_check.load_hand_to_arm(directions_file, lock_file, settings.HAND_TO_ARM)[0]
        return Follower(arm, settings.WORKSPACE, settings.SINGLE_HAND_TO_ARM if camera_mode == 'single' else hand_to_arm,
                        settings.PITCH, pinch_range=settings.PINCH_RANGE, gripper_range=settings.GRIPPER_RANGE,
                        wrist_range=(settings.LIMITS or {}).get('wrist_vs_forearm'), ik_method=settings.IK_METHOD)

    def list_ports():
        from serial.tools import list_ports as ports
        return [{'device': p.device, 'description': p.description} for p in sorted(ports.comports(), key=lambda p: p.device)]

    open_arm = ((lambda on_line: fake_arm(on_line, settings.LIMITS)) if port == 'fake'
                else (lambda on_line, port: Arm.open(port, limits=settings.LIMITS, on_line=on_line)))
    vision = None  # no --cameras: camera buttons are refused
    if cameras == 'fake':
        vision = FakeVision()
    elif cameras == 'real':
        vision = CameraVision({'front': settings.FRONT_CAMERA, 'overhead': settings.OVERHEAD_CAMERA}, HERE.parent / 'calibration',
                              lock_file)
    def describe():
        """The session metadata about code, settings, calibration and hardware (docs/dataset-schema.md)."""
        import inspect
        import subprocess
        import numpy as np
        git = lambda *a: subprocess.run(['git', *a], cwd=HERE.parent, capture_output=True, text=True, timeout=5).stdout.strip()
        try:
            commit, dirty = git('rev-parse', 'HEAD') or None, bool(git('status', '--porcelain', '--untracked-files=no'))
        except (OSError, subprocess.SubprocessError):
            commit, dirty = None, None
        keys = ('HAND_TO_ARM', 'SINGLE_HAND_TO_ARM', 'WORKSPACE', 'LIMITS', 'PINCH_RANGE', 'GRIPPER_RANGE', 'MAX_VIEW_ERROR', 'MAX_PAIR_GAP', 'PITCH', 'IK_METHOD')
        defaults = {k: v.default for k, v in inspect.signature(Follower.__init__).parameters.items()
                    if k in ('smoothing', 'min_step', 'min_interval', 'min_grip_step', 'min_tilt_step')}
        hand_to_arm, source = calibration_check.load_hand_to_arm(directions_file, lock_file, settings.HAND_TO_ARM)
        lenses = {}
        if real:  # the pretend cameras have no lenses
            for name in ('front', 'overhead'):
                try:
                    lens = np.load(HERE.parent / 'calibration' / f'{name}.npz')
                    lenses[name] = {'K': lens['K'].tolist(), 'dist': lens['dist'].tolist(), 'rms': float(lens['rms']) if 'rms' in lens.files else None}
                except OSError:
                    lenses[name] = None
        return {'git_commit': commit, 'git_dirty': dirty, 'arm': 'pretend' if port == 'fake' else 'real', 'arm_port': backend.s['port'] or port,
                'cameras': 'real' if real else 'pretend',
                'camera_indices': dict(vision.indices) if real else None,
                'settings': {k: getattr(settings, k, None) for k in keys}, 'follower': defaults,
                'hand_to_arm_used': hand_to_arm, 'hand_to_arm_source': source,
                'calibration': {'lenses': lenses, 'lock_sha256': calibration_check.file_hash(lock_file)}}

    # the Setup page's choices (port, camera numbers, board size); the pretend server keeps its own
    choices_file = HERE.parent / 'calibration' / ('webapp_choices.json' if port != 'fake' or real else 'pretend_webapp_choices.json')
    backend = Backend(open_arm, settings.WORKSPACE, vision=vision, pinch_range=settings.PINCH_RANGE, gripper_range=settings.GRIPPER_RANGE,
                      describe=describe, make_follower=make_follower, sessions_dir=HERE / 'sessions', demo_dir=HERE / 'demo',
                      directions_file=directions_file, lock_file=lock_file, choices_file=choices_file,
                      list_ports=None if port == 'fake' else list_ports, min_home_s=0 if port == 'fake' else 15,
                      board={'squareMm': settings.BOARD_SQUARE_MM, 'markerMm': settings.BOARD_MARKER_MM},
                      problems=startup_problems(port, cameras))
    if port not in ('fake', 'real'):
        backend.s['port'] = port  # --arm COM6: the port to start with; the page can still choose another
    return backend


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--arm', metavar='PORT', help="'fake' for a pretend RACU; 'real' for the arm, its port chosen on the "
                        "Setup page; or a serial port such as COM6 to start with")
    parser.add_argument('--cameras', choices=('fake', 'real'), help='with --arm: made-up hand motion, or the real cameras')
    parser.add_argument('--port', type=int, default=8765, help='port to serve on (default 8765)')
    parser.add_argument('--front', type=int, metavar='N', help='OpenCV number of the front camera (default: settings.FRONT_CAMERA)')
    parser.add_argument('--overhead', type=int, metavar='N', help='OpenCV number of the overhead camera (default: settings.OVERHEAD_CAMERA)')
    parser.add_argument('--ik', choices=('hold', 'search', 'sqp'), help='what following does when the pitch asked for cannot '
                        'reach the target: hold (method A), search for the nearest pitch that can (method B) or optimise '
                        'all three angles with SQP (method C, needs scipy); default settings.IK_METHOD')
    parser.add_argument('--classic', action='store_true', help='serve the classic page even if the React site is built')
    args = parser.parse_args()
    if args.cameras and not args.arm:
        parser.error('--cameras needs --arm (the built-in simulator has its own cameras)')
    sys.path.insert(0, str(HERE.parent))
    import settings  # the same module make_backend imports
    if args.ik:  # set on settings so each session file records the method that ran
        settings.IK_METHOD = args.ik
    if args.arm:
        import faulthandler
        faulthandler.enable()  # a crash inside OpenCV or MediaPipe then prints every thread's stack (seen once, 2026-11-19)
        backend = make_backend(args.arm, args.cameras)
        for name, index in (('front', args.front), ('overhead', args.overhead)):  # the Setup page can choose these too
            if index is not None and backend.vision is not None:
                backend.cmd_setCameraIndex(name, index)
        for problem in backend.s['problems']:
            print('PROBLEM:', problem)
    site = HERE / 'ui' / 'dist'  # the React site once built (npm --prefix webapp/ui run build); else the classic page
    handler = functools.partial(NoCacheHandler, directory=str(site if site.is_dir() and not args.classic else HERE))
    with http.server.ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
        where = {None: 'built-in simulator', 'fake': 'Python backend, pretend RACU'}.get(args.arm, f'Python backend on {args.arm}')
        print(f'Web app: http://localhost:{args.port}  ({where}; Ctrl+C to stop)')
        try:
            server.serve_forever()
        finally:  # Ctrl+C: stop the arm and save the session being recorded, like follow.py does
            if args.arm:
                backend.cmd_stop()
