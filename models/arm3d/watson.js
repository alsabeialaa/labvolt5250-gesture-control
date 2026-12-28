// The Watson arm in 3D, built from the drawing's parts (arm-parts.js). Shared by the standalone page (index.html)
// and the web app's Session tab, which both resolve 'three' to webapp/vendor/three.module.js (r160).
import * as THREE from 'three';
import { OrbitControls } from '../../webapp/vendor/OrbitControls.js';
import { ARM } from './arm-parts.js';

// Joint angles in degrees, 0 = as drawn. Positive turns the part anticlockwise as seen in the drawing (raises it).
export const JOINTS = [
  { key: 'waist', label: 'Waist', min: -180, max: 180 },
  { key: 'shoulder', label: 'Shoulder', min: -60, max: 70 },
  { key: 'elbow', label: 'Elbow', min: -110, max: 90 },
  { key: 'pitch', label: 'Wrist pitch', min: -100, max: 100 },
  { key: 'roll', label: 'Wrist roll', min: -180, max: 180 },
  { key: 'grip', label: 'Gripper open', min: 0, max: 100 },
];
export const POSES = { drawing: { waist: 0, shoulder: 0, elbow: 0, pitch: 0, roll: 0, grip: 0 },
                       landing: { waist: -25, shoulder: 52, elbow: -35, pitch: 0, roll: 0, grip: 40 } }; // as on the landing page

// Each link's angle above horizontal as drawn (drawing y points down). The gripper is taken as drawn level [TO VERIFY].
const above = ([x0, y0], [x1, y1]) => Math.atan2(y0 - y1, x1 - x0) * 180 / Math.PI;
const DRAWN = { upper: above(ARM.joints.shoulder, ARM.joints.elbow), forearm: above(ARM.joints.elbow, ARM.joints.wrist), gripper: 0 };
const GRIPPER_RANGE = [0.4, 5.5]; // (closed, open) in OSRI gripper units: settings.GRIPPER_RANGE, measured 2026-11-21

/**
 * The model's pose for an arm pose in labvolt5250.kinematics' joint-relative degrees (racu_to_geometric of what the
 * arm reported): { base, shoulder, elbow, wrist, gripper_rotate, gripper (OSRI units) }. The model's 0 is the drawn pose.
 * The sign of waist and roll is assumed to match the arm's [TO VERIFY on the arm].
 */
export function modelPose({ base, shoulder, elbow, wrist, gripper_rotate, gripper }) {
  const [closed, open] = GRIPPER_RANGE;
  return {
    waist: base,
    shoulder: shoulder - DRAWN.upper,
    elbow: elbow - (DRAWN.forearm - DRAWN.upper),
    pitch: wrist - (DRAWN.gripper - DRAWN.forearm),
    roll: gripper_rotate ?? 0,
    grip: gripper == null ? 0 : Math.min(100, Math.max(0, (100 * (gripper - closed)) / (open - closed))),
  };
}

/** A slow demonstration at time t (s): every joint moves, the gripper opens and closes. */
export const demoPose = (t) => ({
  waist: 35 * Math.sin(t * 0.35), shoulder: 26 + 22 * Math.sin(t * 0.5), elbow: -30 + 35 * Math.sin(t * 0.6 + 1),
  pitch: 30 * Math.sin(t * 0.8 + 2), roll: 60 * Math.sin(t * 0.45), grip: 50 + 50 * Math.sin(t * 1.3),
});

/**
 * Builds the arm into `container` (it fills the container and follows its size) with orbit controls.
 * Every frame calls onFrame(seconds, pose) and then shows `pose`; change `pose` to move the arm.
 * Returns { pose, dispose }.
 */
export async function createWatson(container, { onFrame } = {}) {
  const scene = new THREE.Scene();
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const camera = new THREE.PerspectiveCamera(35, 1, 10, 20000);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x3a3a40, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.8);
  sun.position.set(600, 1400, 900);
  scene.add(sun);

  // The drawing's units, y flipped to point up; `world` scales them to mm and stands the pedestal on the floor.
  const s = ARM.mmPerUnit;
  const world = new THREE.Group();
  world.scale.setScalar(s);
  const floorY = ARM.parts.pedestal.box[1] + ARM.parts.pedestal.box[3];
  world.position.y = floorY * s;
  scene.add(world);
  const grid = new THREE.GridHelper(1600, 32, 0x4d8fe6, 0x55555c);
  grid.material.transparent = true;
  grid.material.opacity = 0.35;
  scene.add(grid);

  async function texture(svg) {
    const img = new Image();
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    await img.decode();
    const k = Math.min(1, 2048 / Math.max(img.width, img.height));
    const c = document.createElement('canvas');
    c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = renderer.capabilities.getMaxAnisotropy();
    return t;
  }

  const materials = new Map();
  const solidMaterial = (color) => materials.get(color) ?? materials.set(color,
    new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.08, side: THREE.DoubleSide })).get(color);

  /** One part: its outline shapes extruded to the part's thickness, the drawing on both faces. */
  function part({ box: [x, y, w, h], depth }, solids, near, far) {
    const g = new THREE.Group();
    solids.forEach(({ polys, color }, k) => {
      const d = depth * (1 - 0.004 * k); // shapes stacked inside one another do not share a face
      for (const poly of polys) {
        const geo = new THREE.ExtrudeGeometry(new THREE.Shape(poly.map(([px, py]) => new THREE.Vector2(px, -py))), { depth: d, bevelEnabled: false, curveSegments: 1 });
        g.add(new THREE.Mesh(geo.translate(0, 0, -d / 2), solidMaterial(color)));
      }
    });
    const face = (map, z, side) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, transparent: true, alphaTest: 0.35, side }));
      m.position.set(x + w / 2, -(y + h / 2), z);
      return m;
    };
    // seen from the far side, a plane's back shows the drawing mirrored, just as the part itself is
    g.add(face(near, depth / 2 + 1, THREE.FrontSide), face(far, -depth / 2 - 1, THREE.BackSide));
    return g;
  }

  /** A joint at drawing point (x, y): turn `joint`, and put what it carries in `inner`. */
  function pivot(parent, [x, y]) {
    const joint = new THREE.Group();
    joint.position.set(x, -y, 0);
    const inner = new THREE.Group();
    inner.position.set(-x, y, 0);
    joint.add(inner);
    parent.add(joint);
    return { joint, inner };
  }

  const P = ARM.parts, J = ARM.joints;
  const tex = async (p) => [await texture(p.near), await texture(p.far)];
  const [ped, hou, upp, fore] = await Promise.all([P.pedestal, P.housing, P.upper, P.forearm].map(tex));
  const gripTex = await Promise.all(ARM.gripperStates.map((g) => texture(g.svg)));

  world.add(part(P.pedestal, P.pedestal.solids, ...ped));
  const waist = pivot(world, [J.shoulder[0], 0]); // turns about the vertical line through the shoulder
  waist.inner.add(part(P.housing, P.housing.solids, ...hou));
  const shoulder = pivot(waist.inner, J.shoulder);
  shoulder.inner.add(part(P.upper, P.upper.solids, ...upp));
  const elbow = pivot(shoulder.inner, J.elbow);
  elbow.inner.add(part(P.forearm, P.forearm.solids, ...fore));
  const wrist = pivot(elbow.inner, J.wrist);
  const roll = pivot(wrist.inner, J.wrist); // turns about the gripper's own axis
  const grips = ARM.gripperStates.map((g, k) => {
    const m = part(P.gripper, g.solids, gripTex[k], gripTex[k]);
    m.visible = k === 0;
    roll.inner.add(m);
    return m;
  });

  const rad = THREE.MathUtils.degToRad;
  const pose = { ...POSES.drawing };
  function apply() {
    waist.joint.rotation.y = rad(pose.waist);
    shoulder.joint.rotation.z = rad(pose.shoulder);
    elbow.joint.rotation.z = rad(pose.elbow);
    wrist.joint.rotation.z = rad(pose.pitch);
    roll.joint.rotation.x = rad(pose.roll);
    const k = Math.round(pose.grip / 100 * (grips.length - 1));
    grips.forEach((m, i) => { m.visible = i === k; });
  }

  container.append(renderer.domElement);
  const fit = () => {
    const { clientWidth: w, clientHeight: h } = container;
    if (!w || !h) return;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  const sizes = new ResizeObserver(fit);
  sizes.observe(container);
  fit();
  const centre = new THREE.Vector3(1150 * s, (floorY - 1250) * s, 0);
  controls.target.copy(centre);
  camera.position.set(centre.x + 850, centre.y + 550, 1950); // far enough that the raised arm fits a 16:9 panel

  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => {
    onFrame?.(clock.getElapsedTime(), pose);
    apply();
    controls.update();
    renderer.render(scene, camera);
  });

  function dispose() {
    renderer.setAnimationLoop(null);
    sizes.disconnect();
    controls.dispose();
    scene.traverse((o) => {
      o.geometry?.dispose();
      for (const m of [o.material].flat()) { m?.map?.dispose(); m?.dispose(); }
    });
    renderer.dispose();
    renderer.domElement.remove();
  }
  return { pose, dispose };
}
