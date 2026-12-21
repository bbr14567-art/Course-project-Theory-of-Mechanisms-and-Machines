import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import {
  MODULE, TEETH, SATELLITES, RATIO, CENTER_DISTANCE,
  pitchRadius, externalGearGeometry, internalGearGeometry,
  addEdges, cylinder, makeLabel,
} from './gears.js';

const DURATION = 44;
const TAU = Math.PI * 2;
const params = new URLSearchParams(location.search);
const captureMode = params.has('capture') || params.has('t');

const palette = {
  sky: 0x0b1218,
  ground: 0x111c24,
  base: 0x24333d,
  sun: 0xd98945,
  satelliteLarge: 0x4f9f9a,
  satelliteSmall: 0x82c6b8,
  ring: 0x78909b,
  carrier: 0xd2ad62,
  steel: 0x9cadb5,
  dark: 0x15232c,
};

const viewport = document.getElementById('viewport');
const renderer = new THREE.WebGLRenderer({
  antialias: true,
  alpha: false,
  preserveDrawingBuffer: true,
  powerPreference: 'high-performance',
});
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.88;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.domElement.setAttribute('aria-label', 'Интерактивная трёхмерная модель планетарной передачи');
renderer.domElement.setAttribute('role', 'img');
viewport.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(palette.sky);
scene.fog = new THREE.Fog(palette.sky, 14, 40);

const pmrem = new THREE.PMREMGenerator(renderer);
const environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environment = environment;
pmrem.dispose();

const camera = new THREE.PerspectiveCamera(42, innerWidth / innerHeight, 0.08, 120);
camera.position.set(6.7, 6.1, 7.5);
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 0.05, 0);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.minDistance = 5.2;
controls.maxDistance = 17;
controls.maxPolarAngle = Math.PI * 0.495;
controls.update();

scene.add(new THREE.HemisphereLight(0xc7dfec, 0x17232b, 0.95));
const key = new THREE.DirectionalLight(0xffe4bd, 2.15);
key.position.set(5, 9, 4);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
key.shadow.camera.left = -5;
key.shadow.camera.right = 5;
key.shadow.camera.top = 5;
key.shadow.camera.bottom = -5;
key.shadow.camera.near = 1;
key.shadow.camera.far = 20;
key.shadow.normalBias = 0.025;
scene.add(key);
const fill = new THREE.DirectionalLight(0x9bc7e2, 0.8);
fill.position.set(-6, 4, -5);
scene.add(fill);

const materials = {
  base: new THREE.MeshStandardMaterial({ color: palette.base, metalness: 0.72, roughness: 0.42 }),
  sun: new THREE.MeshStandardMaterial({ color: palette.sun, metalness: 0.82, roughness: 0.27 }),
  large: new THREE.MeshStandardMaterial({ color: palette.satelliteLarge, metalness: 0.78, roughness: 0.3 }),
  small: new THREE.MeshStandardMaterial({ color: palette.satelliteSmall, metalness: 0.76, roughness: 0.28 }),
  ring: new THREE.MeshPhysicalMaterial({
    color: palette.ring, metalness: 0.72, roughness: 0.32,
    transparent: true, opacity: 0.42, depthWrite: false, side: THREE.DoubleSide,
  }),
  carrier: new THREE.MeshStandardMaterial({ color: palette.carrier, metalness: 0.8, roughness: 0.3 }),
  steel: new THREE.MeshStandardMaterial({ color: palette.steel, metalness: 0.88, roughness: 0.23 }),
  dark: new THREE.MeshStandardMaterial({ color: palette.dark, metalness: 0.55, roughness: 0.48 }),
};

// A large ground and a compact pedestal keep the mechanism visually grounded.
const ground = new THREE.Mesh(
  new THREE.CircleGeometry(60, 96).rotateX(-Math.PI / 2),
  new THREE.MeshStandardMaterial({ color: palette.ground, roughness: 0.94, metalness: 0.08 }),
);
ground.position.y = -1.02;
ground.receiveShadow = true;
scene.add(ground);

const grid = new THREE.GridHelper(34, 68, 0x2c404a, 0x1a2b34);
grid.position.y = -1.005;
grid.material.transparent = true;
grid.material.opacity = 0.34;
scene.add(grid);

const pedestal = new THREE.Group();
const base = cylinder(3.62, 0.22, materials.base, 96);
base.position.y = -0.89;
pedestal.add(base);
const baseInset = cylinder(3.35, 0.035, materials.dark, 96);
baseInset.position.y = -0.755;
pedestal.add(baseInset);
scene.add(pedestal);

const boltGeometry = new THREE.CylinderGeometry(0.065, 0.065, 0.055, 6);
for (let i = 0; i < 12; i += 1) {
  const angle = i * TAU / 12;
  const bolt = new THREE.Mesh(boltGeometry, materials.steel);
  bolt.position.set(Math.cos(angle) * 3.34, -0.72, Math.sin(angle) * 3.34);
  bolt.rotation.y = angle;
  bolt.castShadow = true;
  pedestal.add(bolt);
}

const mechanism = new THREE.Group();
mechanism.position.y = 0;
scene.add(mechanism);

// Fixed internal gear z4 = 90.
const ringGroup = new THREE.Group();
const ring = new THREE.Mesh(internalGearGeometry(TEETH.z4), materials.ring);
ring.position.y = 0.38;
ring.castShadow = false;
ring.receiveShadow = true;
ring.renderOrder = 4;
ringGroup.add(ring);
const ringRim = new THREE.Mesh(
  new THREE.TorusGeometry(pitchRadius(TEETH.z4) + MODULE * 5.4, 0.035, 10, 128),
  materials.steel,
);
ringRim.rotation.x = Math.PI / 2;
ringRim.position.y = 0.57;
ringGroup.add(ringRim);
mechanism.add(ringGroup);

// Input sun gear z1 = 18.
const sunGroup = new THREE.Group();
const sunGear = addEdges(new THREE.Mesh(externalGearGeometry(TEETH.z1, 0.13), materials.sun), 0x482818, 0.5);
sunGear.position.y = -0.18;
sunGear.castShadow = true;
sunGear.receiveShadow = true;
sunGroup.add(sunGear);
const sunHub = cylinder(0.24, 0.38, materials.sun);
sunHub.position.y = -0.18;
sunGroup.add(sunHub);
const inputShaft = cylinder(0.105, 1.26, materials.steel);
inputShaft.position.y = -0.27;
sunGroup.add(inputShaft);
mechanism.add(sunGroup);

// Output carrier and three compound satellites.
const carrier = new THREE.Group();
const carrierHub = cylinder(0.36, 0.18, materials.carrier);
carrierHub.position.y = -0.57;
carrier.add(carrierHub);
const outputShaft = cylinder(0.16, 0.6, materials.carrier);
outputShaft.position.y = -0.58;
carrier.add(outputShaft);
mechanism.add(carrier);

const largeGeometry = externalGearGeometry(TEETH.z2, 0.105);
const smallGeometry = externalGearGeometry(TEETH.z3, 0.105);
const satelliteSpins = [];
const labelObjects = [];

for (let i = 0; i < SATELLITES; i += 1) {
  const angle = i * TAU / SATELLITES;

  const arm = new THREE.Mesh(
    new THREE.BoxGeometry(CENTER_DISTANCE, 0.13, 0.2),
    materials.carrier,
  );
  arm.position.set(CENTER_DISTANCE / 2, -0.56, 0);
  arm.rotation.y = 0;
  arm.castShadow = true;
  const armPivot = new THREE.Group();
  armPivot.rotation.y = -angle;
  armPivot.add(arm);
  carrier.add(armPivot);

  const satelliteAxis = new THREE.Group();
  satelliteAxis.position.set(Math.cos(angle) * CENTER_DISTANCE, 0, Math.sin(angle) * CENTER_DISTANCE);
  carrier.add(satelliteAxis);

  const bearing = cylinder(0.22, 0.18, materials.carrier);
  bearing.position.y = -0.53;
  satelliteAxis.add(bearing);

  const spin = new THREE.Group();
  satelliteAxis.add(spin);
  satelliteSpins.push(spin);

  const largeGear = addEdges(new THREE.Mesh(largeGeometry, materials.large), 0x123d3b, 0.48);
  largeGear.position.y = -0.18;
  largeGear.castShadow = true;
  largeGear.receiveShadow = true;
  spin.add(largeGear);

  const smallGear = addEdges(new THREE.Mesh(smallGeometry, materials.small), 0x204943, 0.48);
  smallGear.position.y = 0.38;
  smallGear.castShadow = true;
  smallGear.receiveShadow = true;
  spin.add(smallGear);

  const shaft = cylinder(0.09, 1.1, materials.steel, 32);
  shaft.position.y = 0.05;
  spin.add(shaft);

  const largeHub = cylinder(0.19, 0.31, materials.large, 32);
  largeHub.position.y = -0.18;
  spin.add(largeHub);
  const smallHub = cylinder(0.18, 0.31, materials.small, 32);
  smallHub.position.y = 0.38;
  spin.add(smallHub);

  if (i === 0) {
    const satelliteLabel = makeLabel('48 / 24', '#a7ded2', 300);
    satelliteLabel.position.set(0, 0.86, 0);
    satelliteLabel.scale.set(1.15, 0.42, 1);
    satelliteAxis.add(satelliteLabel);
    labelObjects.push(satelliteLabel);
  }
}

// Rotation markers make the motion readable even though the hubs are axisymmetric.
const markerMaterial = new THREE.MeshStandardMaterial({
  color: 0xf4e4c2, metalness: 0.45, roughness: 0.32,
});
const sunMarker = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.018, 0.19), markerMaterial);
sunMarker.position.set(0, 0.37, 0.055);
sunGroup.add(sunMarker);

for (const spin of satelliteSpins) {
  const marker = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.018, 0.055), markerMaterial);
  marker.position.set(0.31, 0.542, 0);
  spin.add(marker);
}

// Spatial labels are attached to the corresponding moving or fixed links.
const sunLabel = makeLabel('z₁ · вход', '#efad73', 360);
sunLabel.position.set(0, 0.92, 0);
sunLabel.scale.set(1.4, 0.43, 1);
mechanism.add(sunLabel);
labelObjects.push(sunLabel);

const ringLabel = makeLabel('z₄ · неподвижно', '#c4d3da', 480);
ringLabel.position.set(2.7, 0.8, -2.45);
ringLabel.scale.set(1.65, 0.43, 1);
ringGroup.add(ringLabel);
labelObjects.push(ringLabel);

const carrierLabel = makeLabel('H · выход', '#e4c47f', 340);
carrierLabel.position.set(0, -0.72, 0.58);
carrierLabel.scale.set(1.35, 0.43, 1);
carrier.add(carrierLabel);
labelObjects.push(carrierLabel);

// A small bearing support visually separates the fixed ring from the moving carrier.
const support = new THREE.Group();
for (let i = 0; i < 3; i += 1) {
  const angle = (i + 0.5) * TAU / 3;
  const strut = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.54, 0.34), materials.base);
  strut.position.set(Math.cos(angle) * 3.24, -0.48, Math.sin(angle) * 3.24);
  strut.rotation.y = -angle;
  strut.castShadow = true;
  support.add(strut);
}
scene.add(support);

const ui = {
  play: document.getElementById('play'),
  playText: document.getElementById('play-text'),
  playIcon: document.getElementById('play-icon'),
  reset: document.getElementById('reset'),
  timeline: document.getElementById('timeline'),
  time: document.getElementById('time'),
  speed: [...document.querySelectorAll('[data-speed]')],
  views: [...document.querySelectorAll('[data-view]')],
  ring: document.getElementById('show-ring'),
  labels: document.getElementById('show-labels'),
  loading: document.getElementById('loading'),
  motionState: document.getElementById('motion-state'),
};

const SUN_PHASE = Math.PI / TEETH.z1;
let elapsed = Number.isFinite(Number(params.get('t'))) ? Number(params.get('t')) : 0;
let playing = !captureMode;
let speed = 1;
let lastFrame = null;
let lastUiUpdate = -Infinity;
let labelsRequested = ui.labels.checked;

function normalizedTime(t) {
  return ((t % DURATION) + DURATION) % DURATION;
}

/**
 * Exact kinematics for the fixed-ring compound planetary train.
 * One 44 s cycle: sun +44 turns, carrier +4 turns,
 * satellites −15 turns relative to the carrier (−11 turns in the fixed frame).
 */
function sample(t) {
  const phase = normalizedTime(t) / DURATION;
  sunGroup.rotation.y = SUN_PHASE + TAU * 44 * phase;
  carrier.rotation.y = TAU * 4 * phase;
  for (const spin of satelliteSpins) {
    spin.rotation.y = -TAU * 15 * phase;
  }
}

function formatTime(value) {
  return value.toFixed(2).replace('.', ',');
}

function updateUi(force = false) {
  const now = performance.now();
  if (!force && now - lastUiUpdate < 80) return;
  lastUiUpdate = now;
  const shownTime = normalizedTime(elapsed);
  ui.timeline.value = String(shownTime);
  ui.time.textContent = `${formatTime(shownTime)} / 44 с`;
  ui.playText.textContent = playing ? 'Пауза' : 'Пуск';
  ui.play.setAttribute('aria-label', playing ? 'Приостановить анимацию' : 'Запустить анимацию');
  ui.playIcon.innerHTML = playing
    ? '<path d="M7 5h4v14H7zm6 0h4v14h-4z"/>'
    : '<path d="m8 5 11 7-11 7z"/>';
  ui.motionState.textContent = playing ? 'Механизм в движении' : 'Положение зафиксировано';
  document.body.classList.toggle('is-paused', !playing);
}

function updateVisibility() {
  ringGroup.visible = ui.ring.checked;
  const roomForLabels = innerWidth >= 700 && innerHeight >= 470;
  for (const label of labelObjects) {
    label.visible = labelsRequested && roomForLabels;
  }
}

function renderFrame() {
  controls.update();
  renderer.render(scene, camera);
}

function setPlaying(next) {
  playing = next;
  lastFrame = null;
  updateUi(true);
}

function setView(name) {
  const views = {
    iso: { position: [6.2, 5.7, 7.0], target: [0, 0.02, 0] },
    top: { position: [0.001, 11.3, 0.001], target: [0, 0, 0] },
    side: { position: [8.6, 2.25, 0.2], target: [0, 0.02, 0] },
  };
  const view = views[name] ?? views.iso;
  camera.position.fromArray(view.position);
  controls.target.fromArray(view.target);
  controls.update();
  for (const button of ui.views) {
    const active = button.dataset.view === name;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  }
  renderFrame();
}

ui.play.addEventListener('click', () => setPlaying(!playing));
ui.reset.addEventListener('click', () => {
  elapsed = 0;
  sample(elapsed);
  setPlaying(false);
  renderFrame();
  updateUi(true);
});
ui.timeline.addEventListener('input', () => {
  elapsed = Number(ui.timeline.value);
  sample(elapsed);
  renderFrame();
  updateUi(true);
});
for (const button of ui.speed) {
  button.addEventListener('click', () => {
    speed = Number(button.dataset.speed);
    for (const candidate of ui.speed) {
      const active = candidate === button;
      candidate.classList.toggle('active', active);
      candidate.setAttribute('aria-pressed', String(active));
    }
  });
}
for (const button of ui.views) {
  button.addEventListener('click', () => setView(button.dataset.view));
}
controls.addEventListener('start', () => {
  for (const button of ui.views) {
    button.classList.remove('active');
    button.setAttribute('aria-pressed', 'false');
  }
});
ui.ring.addEventListener('change', () => {
  updateVisibility();
  renderFrame();
});
ui.labels.addEventListener('change', () => {
  labelsRequested = ui.labels.checked;
  updateVisibility();
  renderFrame();
});

window.addEventListener('keydown', (event) => {
  if (event.target instanceof HTMLInputElement || event.target instanceof HTMLButtonElement) return;
  if (event.code === 'Space') {
    event.preventDefault();
    setPlaying(!playing);
  } else if (event.key.toLowerCase() === 'r' || event.key.toLowerCase() === 'к') {
    elapsed = 0;
    sample(elapsed);
    setPlaying(false);
    renderFrame();
  } else if (event.key === '1') setView('iso');
  else if (event.key === '2') setView('top');
  else if (event.key === '3') setView('side');
});

function resize() {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.setSize(innerWidth, innerHeight);
  updateVisibility();
  renderFrame();
}
window.addEventListener('resize', resize);

window.__seek = (t) => {
  const value = Number(t);
  if (!Number.isFinite(value)) return;
  elapsed = normalizedTime(value);
  sample(elapsed);
  renderFrame();
  updateUi(true);
};
window.__play = (next = true) => setPlaying(Boolean(next));
window.__setView = setView;
window.__getState = () => ({
  time: normalizedTime(elapsed),
  duration: DURATION,
  playing,
  speed,
  ratio: RATIO,
  teeth: { ...TEETH },
  sunTurns: 44 * normalizedTime(elapsed) / DURATION,
  carrierTurns: 4 * normalizedTime(elapsed) / DURATION,
  satelliteRelativeTurns: -15 * normalizedTime(elapsed) / DURATION,
  satelliteAbsoluteTurns: -11 * normalizedTime(elapsed) / DURATION,
  sunRotation: sunGroup.rotation.y,
  carrierRotation: carrier.rotation.y,
  satelliteRelativeRotation: satelliteSpins[0].rotation.y,
  ringVisible: ringGroup.visible,
  labelsVisible: labelObjects.some((label) => label.visible),
});

sample(elapsed);
updateVisibility();
setView(params.get('view') || 'iso');
renderFrame();
updateUi(true);
ui.loading.classList.add('is-hidden');
window.__SCENE_READY__ = true;

if (!captureMode) {
  renderer.setAnimationLoop((timestamp) => {
    if (lastFrame === null) lastFrame = timestamp;
    const delta = Math.min((timestamp - lastFrame) / 1000, 0.08);
    lastFrame = timestamp;
    if (playing) elapsed = normalizedTime(elapsed + delta * speed);
    sample(elapsed);
    renderFrame();
    updateUi();
  });
}
