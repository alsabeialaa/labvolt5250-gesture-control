// The one seam between the UI and the data. The UI imports only `api` from here.
// To connect real code: write a module with the same shape that talks to the Python
// backend over a WebSocket (contract in ../README.md) and swap the two lines below.
//
// Commands (each returns a Promise; it rejects with an Error that has a `.code`):
//   connect()  releaseEstop()  hardHome({areaClear})  torque()  free({areaClear})  stop()
//   setGripper(percentOpen, {areaClear})  setSpeed(percent)
//   setCameraMode('single'|'dual')  cameraOn(name)  cameraOff(name)  calibrateCameras()
//   startFollowing({areaClear})  stopFollowing()
// Events:
//   on('state'|'pose'|'hand'|'stats'|'log', callback) -> unsubscribe function
// Mock only:
//   api.sim  (absent on a real backend; the UI hides the Simulator drawer without it)
import { createMockBackend } from './mock-backend.js';
import { createRemoteBackend } from './remote-backend.js';

// `serve.py --arm ...` answers /api/hello with backend: true; plain serve.py (or no server) means the mock.
const hello = await fetch('/api/hello').then((r) => r.json()).catch(() => ({}));
export const api = hello.backend ? createRemoteBackend() : createMockBackend();
