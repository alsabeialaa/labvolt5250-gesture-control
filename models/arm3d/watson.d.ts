// Types for watson.js, for the web app's TypeScript.
export type JointKey = 'waist' | 'shoulder' | 'elbow' | 'pitch' | 'roll' | 'grip'
export type Pose = Record<JointKey, number>
export const JOINTS: { key: JointKey; label: string; min: number; max: number }[]
export const POSES: Record<'drawing' | 'landing', Pose>
export function demoPose(t: number): Pose
export function createWatson(
  container: HTMLElement,
  options?: { onFrame?: (seconds: number, pose: Pose) => void },
): Promise<{ pose: Pose; dispose: () => void }>
export function modelPose(arm: { base: number; shoulder: number; elbow: number; wrist: number; gripper_rotate?: number | null; gripper?: number | null }): Pose
