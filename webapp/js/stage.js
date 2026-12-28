// Which illustration pose and mood the stage shows for a given arm state.
// Pure function so it can be checked without a browser: node js/stage.check.mjs
export const POSES = ['upright-closed', 'high-open', 'high-closed', 'forward-open', 'forward-closed'];

/**
 * @param s     state event from the backend (or null before the first one)
 * @param grip  reported gripper opening in percent (or null)
 * @returns {{pose: string, mood: 'off'|'estop'|'busy'|'idle'|'live'|'hold', caption: string}}
 */
export function stageFor(s, grip) {
  const open = (grip ?? 0) > 50 ? 'open' : 'closed';
  if (!s || !s.connected) return { pose: 'upright-closed', mood: 'off', caption: 'Not connected' };
  if (s.estop) return { pose: 'upright-closed', mood: 'estop', caption: 'E-stop latched' };
  if (s.busy) return { pose: 'upright-closed', mood: 'busy', caption: `Busy: ${s.busy}` };
  if (s.following) {
    return s.holding
      ? { pose: `forward-${open}`, mood: 'hold', caption: 'Tracking lost: holding' }
      : { pose: `forward-${open}`, mood: 'live', caption: 'Following the hand' };
  }
  if (!s.homed) return { pose: 'upright-closed', mood: 'idle', caption: 'Connected, not homed' };
  return { pose: `high-${open}`, mood: 'idle', caption: s.torque ? 'Ready' : 'Motors free' };
}
