// The two 3D views: the arm's pose, and the hand space reconstructed from the cameras.
// Everything is built in the arm frame (x ahead, y left, z up, mm) inside a root group
// that is rotated once into three.js's y-up world.
import * as THREE from 'three';
import { OrbitControls } from '../vendor/OrbitControls.js';
import { BASE_HEIGHT, UPPER_ARM, FOREARM, GRIPPER, OFFSET } from './kinematics.js';

const GREY = 0x8f8c8d;   // neutral structure, readable on light and dark (docs/brand.md)
const SIGNAL = 0x2f7ad8; // live data: commanded pose, hand target (signal blue, lifted for 3D lighting)
const rad = (d) => (d * Math.PI) / 180;

const stages = []; // each stage's mark(): redraw on the next frame
THREE.DefaultLoadingManager.onLoad = () => stages.forEach((mark) => mark()); // textures (the logo) arrive late

function createStage(container, eye, target) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  container.append(renderer.domElement);
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x444444, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.5);
  sun.position.set(600, 1500, 900);
  scene.add(sun);
  const root = new THREE.Group();
  root.rotation.x = -Math.PI / 2; // arm frame (x, y, z) -> three.js (x, z, -y)
  scene.add(root);
  const camera = new THREE.PerspectiveCamera(40, 1, 10, 20000);
  camera.position.set(eye[0], eye[2], -eye[1]);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(target[0], target[2], -target[1]);
  controls.update();
  // Draw only when something changed (a pose, the hand, orbiting, a resize, a texture arriving):
  // an idle page then costs almost nothing during a long demo.
  let dirty = true;
  const mark = () => { dirty = true; };
  controls.addEventListener('change', mark);
  stages.push(mark);
  new ResizeObserver(() => {
    const w = container.clientWidth, h = container.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    mark();
  }).observe(container);
  return {
    scene, root, mark,
    render: () => { if (dirty) { dirty = false; renderer.render(scene, camera); } },
  };
}

function label(text) {
  const c = document.createElement('canvas');
  c.width = 512; c.height = 96;
  const g = c.getContext('2d');
  g.font = '600 56px Outfit, Segoe UI, sans-serif';
  g.fillStyle = '#8f8c8d';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(text, 256, 48);
  // A fixed size on screen, not in millimetres: at the zoom that shows the workspace, world-sized text was a few pixels tall.
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, sizeAttenuation: false }));
  sprite.scale.set(0.48, 0.09, 1);
  return sprite;
}

function at(object, x, y, z) { object.position.set(x, y, z); return object; }

// A box running from the local origin along +x.
const link = (length, thick, mat) => new THREE.Mesh(new THREE.BoxGeometry(length, thick, thick).translate(length / 2, 0, 0), mat);
// A cylinder along local y, which is every pitch joint's axis.
const axle = (radius, width, mat) => new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, width, 24), mat);

// --- the detailed model, proportioned from photographs of the lab's 5250 (assets/photos) ---
// Joint positions are the kinematic ones; only the surfaces are dressed up.
const M = {
  shell: new THREE.MeshStandardMaterial({ color: 0xf2f2f0, roughness: 0.62 }), // powder-coated white
  shade: new THREE.MeshStandardMaterial({ color: 0xd9d9d7, roughness: 0.7 }),
  belt: new THREE.MeshStandardMaterial({ color: 0x1b1718, roughness: 0.85 }), // belts and motors
  brass: new THREE.MeshStandardMaterial({ color: 0xb4935c, metalness: 0.7, roughness: 0.35 }),
  alu: new THREE.MeshStandardMaterial({ color: 0xb8b8b8, metalness: 0.65, roughness: 0.38 }),
};

/** Flat shape drawn in the arm's x-z plane, extruded across y from y0 to y0 + depth. */
function slab(shape, y0, depth, mat) {
  const g = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false, curveSegments: 20 });
  g.rotateX(Math.PI / 2).translate(0, y0 + depth, 0); // shape y -> arm z, extrusion -> arm y
  return new THREE.Mesh(g, mat);
}
/** Link side plate: a stadium joining two joint axes, like the real stamped plates. */
function stadium(length, r) {
  const s = new THREE.Shape();
  s.absarc(0, 0, r, Math.PI / 2, (3 * Math.PI) / 2, false);
  s.absarc(length, 0, r, -Math.PI / 2, Math.PI / 2, false);
  s.closePath();
  return s;
}
const polygon = (points) => new THREE.Shape(points.map(([x, y]) => new THREE.Vector2(x, y)));
function hub(x, y, side) { // brass bearing cap on the outside of a plate
  const g = new THREE.Group();
  g.add(new THREE.Mesh(new THREE.CylinderGeometry(15, 15, 6, 24).translate(0, side * 3, 0), M.brass),
    new THREE.Mesh(new THREE.CylinderGeometry(6, 6, 9, 16).translate(0, side * 4.5, 0), M.belt));
  return at(g, x, y, 0);
}
/** Link: two side plates with the dark belt drive between them. */
function plates(length, r, halfWidth) {
  const g = new THREE.Group();
  g.add(slab(stadium(length, r), halfWidth - 6, 6, M.shell), slab(stadium(length, r), -halfWidth, 6, M.shell));
  g.add(new THREE.Mesh(new THREE.BoxGeometry(length, 2 * halfWidth - 14, r * 1.2).translate(length / 2, 0, 0), M.belt));
  g.add(hub(0, halfWidth, 1), hub(0, -halfWidth, -1), hub(length, halfWidth, 1), hub(length, -halfWidth, -1));
  return g;
}
/** A flat picture on a surface facing -y (the side the default camera sees). */
function decal(texture, width, height) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(width, height),
    new THREE.MeshStandardMaterial({ map: texture, transparent: true, roughness: 0.6, polygonOffset: true, polygonOffsetFactor: -2 }));
  m.rotateX(Math.PI / 2); // normal -> -y, picture up -> +z
  return m;
}
function cautionTexture() { // the label from the illustration
  const c = document.createElement('canvas');
  c.width = 512; c.height = 230;
  const g = c.getContext('2d');
  g.fillStyle = '#F8AD2B'; g.fillRect(0, 0, 512, 230);
  g.fillStyle = '#0C0306'; g.font = '800 88px Segoe UI, system-ui, sans-serif'; g.textAlign = 'center';
  g.fillText('CAUTION', 256, 100);
  g.fillRect(24, 128, 464, 80);
  g.fillStyle = '#F8F8F8'; g.font = '600 40px Segoe UI, system-ui, sans-serif';
  g.fillText('Alaa Alsabei', 256, 182);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
const logo = new THREE.TextureLoader().load('img/labvolt.png', (t) => { t.colorSpace = THREE.SRGBColorSpace; });

function buildDetailed() {
  const root = new THREE.Group();
  // Fixed: floor plate and pedestal (they do not turn with the base).
  root.add(new THREE.Mesh(new THREE.BoxGeometry(340, 340, 10).translate(0, 0, 5), M.shell));
  root.add(slab(polygon([[-105, 10], [105, 10], [105, 175], [60, 215], [-60, 215], [-105, 175]]), -105, 210, M.shade));
  root.add(at(decal(cautionTexture(), 110, 50), 0, -106, 75));
  // Turning: base waist and shoulder housing, whose chamfered side matches the photos.
  const base = new THREE.Group();
  base.add(new THREE.Mesh(new THREE.CylinderGeometry(70, 70, 20, 32).rotateX(Math.PI / 2).translate(0, 0, 225), M.belt));
  base.add(slab(polygon([[-175, 235], [70, 235], [125, 290], [125, 370], [70, 430], [-120, 430], [-175, 375]]), -125, 250, M.shell));
  const shoulder = at(new THREE.Group(), OFFSET, 0, BASE_HEIGHT);
  shoulder.add(plates(UPPER_ARM, 50, 60));
  shoulder.add(at(decal(logo, 170, 53), UPPER_ARM * 0.55, -61, 0));
  const elbow = at(new THREE.Group(), UPPER_ARM, 0, 0);
  elbow.add(plates(FOREARM, 38, 46));
  const wrist = at(new THREE.Group(), FOREARM, 0, 0);
  const hand = new THREE.Group(); // gripper rotate turns about the tool axis
  hand.add(new THREE.Mesh(new THREE.CylinderGeometry(30, 30, 46, 28).rotateZ(Math.PI / 2).translate(23, 0, 0), M.belt)); // wrist collar
  hand.add(new THREE.Mesh(new THREE.BoxGeometry(22, 120, 46).translate(57, 0, 0), M.alu)); // bridge plate
  const finger = () => {
    const f = new THREE.Group();
    f.add(new THREE.Mesh(new THREE.BoxGeometry(GRIPPER - 68, 14, 40).translate(68 + (GRIPPER - 68) / 2, 0, 0), M.alu));
    f.add(new THREE.Mesh(new THREE.BoxGeometry(34, 10, 34).translate(GRIPPER - 17, 0, 0), M.alu)); // V-block pad
    return f;
  };
  const fingers = [finger(), finger()];
  const tip = at(new THREE.Object3D(), GRIPPER, 0, 0);
  hand.add(...fingers, tip);
  wrist.add(hand); elbow.add(wrist); shoulder.add(elbow); base.add(shoulder); root.add(base);
  return { root, base, shoulder, elbow, wrist, hand, fingers, tip };
}

function buildSimple(mat) { // the commanded-pose ghost: plain boxes read better as a wireframe
  const root = new THREE.Group();
  const base = new THREE.Group();
  base.add(new THREE.Mesh(new THREE.CylinderGeometry(75, 90, BASE_HEIGHT, 16).rotateX(Math.PI / 2).translate(0, 0, BASE_HEIGHT / 2), mat));
  const shoulder = at(new THREE.Group(), OFFSET, 0, BASE_HEIGHT);
  shoulder.add(link(UPPER_ARM, 60, mat), axle(48, 110, mat));
  const elbow = at(new THREE.Group(), UPPER_ARM, 0, 0);
  elbow.add(link(FOREARM, 48, mat), axle(40, 90, mat));
  const wrist = at(new THREE.Group(), FOREARM, 0, 0);
  const hand = new THREE.Group();
  const fingers = [link(GRIPPER - 80, 12, mat), link(GRIPPER - 80, 12, mat)];
  fingers.forEach((f) => { f.position.x = 80; });
  const tip = at(new THREE.Object3D(), GRIPPER, 0, 0);
  hand.add(link(80, 44, mat), ...fingers, tip);
  wrist.add(axle(30, 76, mat), hand);
  elbow.add(wrist); shoulder.add(elbow); base.add(shoulder); root.add(base);
  return { root, base, shoulder, elbow, wrist, hand, fingers, tip };
}

/** No material: the detailed model. A material: the plain ghost made of it. */
function buildArm(mat) {
  const p = mat ? buildSimple(mat) : buildDetailed();
  return {
    object: p.root, tip: p.tip,
    set(a) {
      p.base.rotation.z = rad(a.base);
      // A positive angle lifts the link, which is a negative turn about local y.
      p.shoulder.rotation.y = -rad(a.shoulder);
      p.elbow.rotation.y = -rad(a.elbow);
      p.wrist.rotation.y = -rad(a.wrist);
      p.hand.rotation.x = rad(a.gripper_rotate);
      const half = 8 + 0.32 * a.gripper; // gripper is percent open
      p.fingers[0].position.y = half;
      p.fingers[1].position.y = -half;
    },
  };
}

export function createArmView(container) {
  const stage = createStage(container, [1500, -1300, 1000], [250, 0, 420]);
  const table = new THREE.GridHelper(1600, 16, GREY, GREY); // 100 mm squares on the table plane
  table.material.transparent = true;
  table.material.opacity = 0.35;
  stage.scene.add(table);
  const solid = buildArm(); // detailed model
  const ghost = buildArm(new THREE.MeshBasicMaterial({ color: SIGNAL, wireframe: true, transparent: true, opacity: 0.18 }));
  stage.root.add(solid.object, ghost.object);
  ghost.object.visible = false;
  return {
    render: stage.render,
    set(commanded, reported) {
      solid.set(reported);
      ghost.set(commanded);
      ghost.object.visible = true;
      stage.mark();
    },
    /** Tool point of the solid model in the arm frame, for checking it against forward(). */
    toolPoint(angles) {
      solid.set({ gripper_rotate: 0, gripper: 0, ...angles });
      stage.mark();
      const p = stage.root.worldToLocal(solid.tip.getWorldPosition(new THREE.Vector3()));
      return [p.x, p.y, p.z];
    },
  };
}

function frustum(pose, depth = 380) {
  const eye = new THREE.Vector3(...pose.position);
  const dir = new THREE.Vector3(...pose.lookAt).sub(eye).normalize();
  const up = Math.abs(dir.z) > 0.9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 0, 1);
  const right = new THREE.Vector3().crossVectors(dir, up).normalize().multiplyScalar(depth * 0.48); // about 16:9
  const top = new THREE.Vector3().crossVectors(right, dir).normalize().multiplyScalar(depth * 0.27);
  const centre = eye.clone().addScaledVector(dir, depth);
  const corners = [[1, 1], [1, -1], [-1, -1], [-1, 1]].map(([a, b]) => centre.clone().addScaledVector(right, a).addScaledVector(top, b));
  const points = [];
  corners.forEach((corner, i) => points.push(eye, corner, corner, corners[(i + 1) % 4]));
  return new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: GREY }));
}

export function createSpaceView(container) {
  const stage = createStage(container, [1900, -1700, 1500], [520, 0, 600]);
  const { root } = stage;
  root.add(new THREE.AxesHelper(300), at(label('x'), 340, 0, 0), at(label('y'), 0, 340, 0), at(label('z'), 0, 0, 340), at(label('arm base'), 0, 0, -260));
  const box = new THREE.Box3Helper(new THREE.Box3(), GREY);
  const cameras = new THREE.Group();
  const TRAIL = 40; // 2 s at 20 Hz
  const trailGeometry = new THREE.BufferGeometry();
  trailGeometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(TRAIL * 3), 3));
  const trail = new THREE.Line(trailGeometry, new THREE.LineBasicMaterial({ color: SIGNAL }));
  trail.frustumCulled = false;
  const dot = new THREE.Mesh(new THREE.SphereGeometry(16, 16, 12), new THREE.MeshStandardMaterial({ color: SIGNAL, emissive: SIGNAL, emissiveIntensity: 0.35 }));
  dot.visible = false;
  root.add(box, cameras, trail, dot);
  const points = [];
  let poseKey = '';
  return {
    render: stage.render,
    setScene(state) {
      box.box.set(new THREE.Vector3(...state.workspace.min), new THREE.Vector3(...state.workspace.max));
      const shown = Object.entries(state.cameras).filter(([name, cam]) => cam.pose && (name === 'front' || state.cameraMode === 'dual'));
      const key = JSON.stringify(shown) + JSON.stringify(state.workspace);
      if (key === poseKey) return;
      stage.mark();
      poseKey = key;
      cameras.clear();
      for (const [name, cam] of shown) {
        cameras.add(frustum(cam.pose), at(label(name === 'front' ? 'Front camera' : 'Overhead camera'), cam.pose.position[0], cam.pose.position[1], cam.pose.position[2] + 70));
      }
    },
    setHand(hand) {
      if (!hand.tracked && !dot.visible && !points.length) return; // nothing on screen changes
      stage.mark();
      dot.visible = hand.tracked;
      if (!hand.tracked) points.length = 0; // a trail must not bridge a tracking loss
      else {
        dot.position.set(hand.target.x, hand.target.y, hand.target.z);
        points.push(hand.target);
        if (points.length > TRAIL) points.shift();
      }
      points.forEach((p, i) => trailGeometry.attributes.position.setXYZ(i, p.x, p.y, p.z));
      trailGeometry.attributes.position.needsUpdate = true;
      trailGeometry.setDrawRange(0, points.length);
    },
  };
}
