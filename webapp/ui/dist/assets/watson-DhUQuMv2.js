var e=`// The Watson arm in 3D, built from the drawing's parts (arm-parts.js). Shared by the standalone page (index.html)\r
// and the web app's Session tab, which both resolve 'three' to webapp/vendor/three.module.js (r160).\r
import * as THREE from 'three';\r
import { OrbitControls } from '../../webapp/vendor/OrbitControls.js';\r
import { ARM } from './arm-parts.js';\r
\r
// Joint angles in degrees, 0 = as drawn. Positive turns the part anticlockwise as seen in the drawing (raises it).\r
export const JOINTS = [\r
  { key: 'waist', label: 'Waist', min: -180, max: 180 },\r
  { key: 'shoulder', label: 'Shoulder', min: -60, max: 70 },\r
  { key: 'elbow', label: 'Elbow', min: -110, max: 90 },\r
  { key: 'pitch', label: 'Wrist pitch', min: -100, max: 100 },\r
  { key: 'roll', label: 'Wrist roll', min: -180, max: 180 },\r
  { key: 'grip', label: 'Gripper open', min: 0, max: 100 },\r
];\r
export const POSES = { drawing: { waist: 0, shoulder: 0, elbow: 0, pitch: 0, roll: 0, grip: 0 },\r
                       landing: { waist: -25, shoulder: 52, elbow: -35, pitch: 0, roll: 0, grip: 40 } }; // as on the landing page\r
\r
// Each link's angle above horizontal as drawn (drawing y points down). The gripper is taken as drawn level [TO VERIFY].\r
const above = ([x0, y0], [x1, y1]) => Math.atan2(y0 - y1, x1 - x0) * 180 / Math.PI;\r
const DRAWN = { upper: above(ARM.joints.shoulder, ARM.joints.elbow), forearm: above(ARM.joints.elbow, ARM.joints.wrist), gripper: 0 };\r
const GRIPPER_RANGE = [0.4, 5.5]; // (closed, open) in OSRI gripper units: settings.GRIPPER_RANGE, measured 2026-11-21\r
\r
/**\r
 * The model's pose for an arm pose in labvolt5250.kinematics' joint-relative degrees (racu_to_geometric of what the\r
 * arm reported): { base, shoulder, elbow, wrist, gripper_rotate, gripper (OSRI units) }. The model's 0 is the drawn pose.\r
 * The sign of waist and roll is assumed to match the arm's [TO VERIFY on the arm].\r
 */\r
export function modelPose({ base, shoulder, elbow, wrist, gripper_rotate, gripper }) {\r
  const [closed, open] = GRIPPER_RANGE;\r
  return {\r
    waist: base,\r
    shoulder: shoulder - DRAWN.upper,\r
    elbow: elbow - (DRAWN.forearm - DRAWN.upper),\r
    pitch: wrist - (DRAWN.gripper - DRAWN.forearm),\r
    roll: gripper_rotate ?? 0,\r
    grip: gripper == null ? 0 : Math.min(100, Math.max(0, (100 * (gripper - closed)) / (open - closed))),\r
  };\r
}\r
\r
/** A slow demonstration at time t (s): every joint moves, the gripper opens and closes. */\r
export const demoPose = (t) => ({\r
  waist: 35 * Math.sin(t * 0.35), shoulder: 26 + 22 * Math.sin(t * 0.5), elbow: -30 + 35 * Math.sin(t * 0.6 + 1),\r
  pitch: 30 * Math.sin(t * 0.8 + 2), roll: 60 * Math.sin(t * 0.45), grip: 50 + 50 * Math.sin(t * 1.3),\r
});\r
\r
/**\r
 * Builds the arm into \`container\` (it fills the container and follows its size) with orbit controls.\r
 * Every frame calls onFrame(seconds, pose) and then shows \`pose\`; change \`pose\` to move the arm.\r
 * Returns { pose, dispose }.\r
 */\r
export async function createWatson(container, { onFrame } = {}) {\r
  const scene = new THREE.Scene();\r
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });\r
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));\r
  renderer.outputColorSpace = THREE.SRGBColorSpace;\r
  const camera = new THREE.PerspectiveCamera(35, 1, 10, 20000);\r
  const controls = new OrbitControls(camera, renderer.domElement);\r
  controls.enableDamping = true;\r
  scene.add(new THREE.HemisphereLight(0xffffff, 0x3a3a40, 1.6));\r
  const sun = new THREE.DirectionalLight(0xffffff, 1.8);\r
  sun.position.set(600, 1400, 900);\r
  scene.add(sun);\r
\r
  // The drawing's units, y flipped to point up; \`world\` scales them to mm and stands the pedestal on the floor.\r
  const s = ARM.mmPerUnit;\r
  const world = new THREE.Group();\r
  world.scale.setScalar(s);\r
  const floorY = ARM.parts.pedestal.box[1] + ARM.parts.pedestal.box[3];\r
  world.position.y = floorY * s;\r
  scene.add(world);\r
  const grid = new THREE.GridHelper(1600, 32, 0x4d8fe6, 0x55555c);\r
  grid.material.transparent = true;\r
  grid.material.opacity = 0.35;\r
  scene.add(grid);\r
\r
  async function texture(svg) {\r
    const img = new Image();\r
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);\r
    await img.decode();\r
    const k = Math.min(1, 2048 / Math.max(img.width, img.height));\r
    const c = document.createElement('canvas');\r
    c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);\r
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);\r
    const t = new THREE.CanvasTexture(c);\r
    t.colorSpace = THREE.SRGBColorSpace;\r
    t.anisotropy = renderer.capabilities.getMaxAnisotropy();\r
    return t;\r
  }\r
\r
  const materials = new Map();\r
  const solidMaterial = (color) => materials.get(color) ?? materials.set(color,\r
    new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.08, side: THREE.DoubleSide })).get(color);\r
\r
  /** One part: its outline shapes extruded to the part's thickness, the drawing on both faces. */\r
  function part({ box: [x, y, w, h], depth }, solids, near, far) {\r
    const g = new THREE.Group();\r
    solids.forEach(({ polys, color }, k) => {\r
      const d = depth * (1 - 0.004 * k); // shapes stacked inside one another do not share a face\r
      for (const poly of polys) {\r
        const geo = new THREE.ExtrudeGeometry(new THREE.Shape(poly.map(([px, py]) => new THREE.Vector2(px, -py))), { depth: d, bevelEnabled: false, curveSegments: 1 });\r
        g.add(new THREE.Mesh(geo.translate(0, 0, -d / 2), solidMaterial(color)));\r
      }\r
    });\r
    const face = (map, z, side) => {\r
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, transparent: true, alphaTest: 0.35, side }));\r
      m.position.set(x + w / 2, -(y + h / 2), z);\r
      return m;\r
    };\r
    // seen from the far side, a plane's back shows the drawing mirrored, just as the part itself is\r
    g.add(face(near, depth / 2 + 1, THREE.FrontSide), face(far, -depth / 2 - 1, THREE.BackSide));\r
    return g;\r
  }\r
\r
  /** A joint at drawing point (x, y): turn \`joint\`, and put what it carries in \`inner\`. */\r
  function pivot(parent, [x, y]) {\r
    const joint = new THREE.Group();\r
    joint.position.set(x, -y, 0);\r
    const inner = new THREE.Group();\r
    inner.position.set(-x, y, 0);\r
    joint.add(inner);\r
    parent.add(joint);\r
    return { joint, inner };\r
  }\r
\r
  const P = ARM.parts, J = ARM.joints;\r
  const tex = async (p) => [await texture(p.near), await texture(p.far)];\r
  const [ped, hou, upp, fore] = await Promise.all([P.pedestal, P.housing, P.upper, P.forearm].map(tex));\r
  const gripTex = await Promise.all(ARM.gripperStates.map((g) => texture(g.svg)));\r
\r
  world.add(part(P.pedestal, P.pedestal.solids, ...ped));\r
  const waist = pivot(world, [J.shoulder[0], 0]); // turns about the vertical line through the shoulder\r
  waist.inner.add(part(P.housing, P.housing.solids, ...hou));\r
  const shoulder = pivot(waist.inner, J.shoulder);\r
  shoulder.inner.add(part(P.upper, P.upper.solids, ...upp));\r
  const elbow = pivot(shoulder.inner, J.elbow);\r
  elbow.inner.add(part(P.forearm, P.forearm.solids, ...fore));\r
  const wrist = pivot(elbow.inner, J.wrist);\r
  const roll = pivot(wrist.inner, J.wrist); // turns about the gripper's own axis\r
  const grips = ARM.gripperStates.map((g, k) => {\r
    const m = part(P.gripper, g.solids, gripTex[k], gripTex[k]);\r
    m.visible = k === 0;\r
    roll.inner.add(m);\r
    return m;\r
  });\r
\r
  const rad = THREE.MathUtils.degToRad;\r
  const pose = { ...POSES.drawing };\r
  function apply() {\r
    waist.joint.rotation.y = rad(pose.waist);\r
    shoulder.joint.rotation.z = rad(pose.shoulder);\r
    elbow.joint.rotation.z = rad(pose.elbow);\r
    wrist.joint.rotation.z = rad(pose.pitch);\r
    roll.joint.rotation.x = rad(pose.roll);\r
    const k = Math.round(pose.grip / 100 * (grips.length - 1));\r
    grips.forEach((m, i) => { m.visible = i === k; });\r
  }\r
\r
  container.append(renderer.domElement);\r
  const fit = () => {\r
    const { clientWidth: w, clientHeight: h } = container;\r
    if (!w || !h) return;\r
    renderer.setSize(w, h);\r
    camera.aspect = w / h;\r
    camera.updateProjectionMatrix();\r
  };\r
  const sizes = new ResizeObserver(fit);\r
  sizes.observe(container);\r
  fit();\r
  const centre = new THREE.Vector3(1150 * s, (floorY - 1250) * s, 0);\r
  controls.target.copy(centre);\r
  camera.position.set(centre.x + 850, centre.y + 550, 1950); // far enough that the raised arm fits a 16:9 panel\r
\r
  const clock = new THREE.Clock();\r
  renderer.setAnimationLoop(() => {\r
    onFrame?.(clock.getElapsedTime(), pose);\r
    apply();\r
    controls.update();\r
    renderer.render(scene, camera);\r
  });\r
\r
  function dispose() {\r
    renderer.setAnimationLoop(null);\r
    sizes.disconnect();\r
    controls.dispose();\r
    scene.traverse((o) => {\r
      o.geometry?.dispose();\r
      for (const m of [o.material].flat()) { m?.map?.dispose(); m?.dispose(); }\r
    });\r
    renderer.dispose();\r
    renderer.domElement.remove();\r
  }\r
  return { pose, dispose };\r
}\r
`;export{e as default};