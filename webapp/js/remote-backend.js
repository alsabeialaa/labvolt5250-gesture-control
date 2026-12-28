// Client for the Python backend (webapp/backend.py, mounted by `serve.py --arm`).
// Same shape as mock-backend.js: commands are POST /api/cmd, events arrive as Server-Sent Events.
const COMMANDS = ['connect', 'releaseEstop', 'hardHome', 'torque', 'free', 'stop', 'setGripper', 'setSpeed',
  'setCameraMode', 'cameraOn', 'cameraOff', 'calibrateCameras', 'startFollowing', 'stopFollowing'];
const err = (code, message) => Object.assign(new Error(message), { code });

export function createRemoteBackend() {
  const listeners = { state: [], pose: [], hand: [], stats: [], log: [] };
  let lastState = null, nextId = 0;
  const events = new EventSource('/api/events'); // reconnects by itself if the server restarts
  const log = (level, text) => listeners.log.forEach((cb) => cb({ t: Date.now(), level, text }));
  let lost = false; // without this the page would keep showing the last arm state as if it were live
  events.onerror = () => {
    if (!lost) log('error', 'Lost the connection to the Python backend: what this page shows is no longer live. Use the e-stop button if the arm is moving.');
    lost = true;
  };
  events.onopen = () => {
    if (lost) log('info', 'Reconnected to the Python backend.');
    lost = false;
  };
  for (const type of Object.keys(listeners)) {
    events.addEventListener(type, (e) => {
      const data = JSON.parse(e.data);
      if (type === 'state') lastState = data;
      listeners[type].forEach((cb) => cb(data));
    });
  }

  async function call(cmd, args) {
    let reply;
    try {
      const response = await fetch('/api/cmd', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: ++nextId, cmd, args }) });
      reply = await response.json();
    } catch {
      throw err('not_connected', 'The Python backend is not answering. Is serve.py --arm still running?');
    }
    if (!reply.ok) throw err(reply.code, reply.message);
  }

  const api = {
    on(type, cb) {
      if (!listeners[type]) throw new Error(`unknown event type ${type}`);
      listeners[type].push(cb);
      if (type === 'state' && lastState) cb(lastState);
      return () => listeners[type].splice(listeners[type].indexOf(cb), 1);
    },
  };
  for (const cmd of COMMANDS) api[cmd] = (...args) => call(cmd, args);
  api.stop = (...args) => call('stop', args).catch(() => {}); // contract: STOP never rejects
  return api;
}
