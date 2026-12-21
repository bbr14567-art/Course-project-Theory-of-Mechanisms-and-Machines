import * as THREE from 'three';

export const MODULE = 0.065;
export const TEETH = Object.freeze({ z1: 18, z2: 48, z3: 24, z4: 90 });
export const SATELLITES = 3;
export const RATIO = 1 + (TEETH.z2 * TEETH.z4) / (TEETH.z1 * TEETH.z3);
export const CENTER_DISTANCE = MODULE * (TEETH.z1 + TEETH.z2) / 2;

export function pitchRadius(z) {
  return MODULE * z / 2;
}

function toothedPoints(z, radius, kind = 'external') {
  const points = [];
  const addendum = MODULE;
  const dedendum = MODULE * 1.25;
  const outer = kind === 'external' ? radius + addendum : radius + dedendum;
  const inner = kind === 'external' ? radius - dedendum : radius - addendum;
  const stations = [
    [0.00, inner], [0.16, inner], [0.29, outer],
    [0.71, outer], [0.84, inner], [1.00, inner],
  ];

  for (let tooth = 0; tooth < z; tooth += 1) {
    for (const [fraction, r] of stations) {
      const angle = ((tooth + fraction) / z) * Math.PI * 2;
      points.push(new THREE.Vector2(Math.cos(angle) * r, Math.sin(angle) * r));
    }
  }
  return points;
}

function extrudeHorizontal(shape, thickness, bevel = 0.012) {
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: thickness,
    steps: 1,
    bevelEnabled: true,
    bevelSegments: 2,
    bevelSize: bevel,
    bevelThickness: bevel,
    curveSegments: 96,
  });
  geometry.center();
  geometry.rotateX(Math.PI / 2);
  geometry.computeVertexNormals();
  return geometry;
}

export function externalGearGeometry(z, bore = 0.11) {
  const shape = new THREE.Shape(toothedPoints(z, pitchRadius(z), 'external'));
  if (bore > 0) {
    const hole = new THREE.Path();
    hole.absarc(0, 0, bore, 0, Math.PI * 2, true);
    shape.holes.push(hole);
  }
  return extrudeHorizontal(shape, 0.24);
}

export function internalGearGeometry(z) {
  const outerRadius = pitchRadius(z) + MODULE * 6.2;
  const shape = new THREE.Shape();
  shape.absarc(0, 0, outerRadius, 0, Math.PI * 2, false);

  // The toothed hole makes the teeth point toward the mechanism axis.
  const holePoints = toothedPoints(z, pitchRadius(z), 'internal').reverse();
  const hole = new THREE.Path(holePoints);
  shape.holes.push(hole);

  return extrudeHorizontal(shape, 0.34, 0.008);
}

export function addEdges(mesh, color = 0x111820, opacity = 0.42) {
  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(mesh.geometry, 28),
    new THREE.LineBasicMaterial({ color, transparent: true, opacity }),
  );
  edges.renderOrder = 2;
  mesh.add(edges);
  return mesh;
}

export function cylinder(radius, height, material, segments = 48) {
  const mesh = new THREE.Mesh(
    new THREE.CylinderGeometry(radius, radius, height, segments),
    material,
  );
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

export function makeLabel(text, accent = '#dbe7ee', width = 512) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = 128;
  const context = canvas.getContext('2d');
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = 'rgba(10, 18, 25, 0.88)';
  context.beginPath();
  context.roundRect(8, 14, canvas.width - 16, 100, 22);
  context.fill();
  context.strokeStyle = 'rgba(153, 181, 194, 0.35)';
  context.lineWidth = 2;
  context.stroke();
  context.fillStyle = accent;
  context.font = '600 35px "Segoe UI", sans-serif';
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(text, canvas.width / 2, 65);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.minFilter = THREE.LinearFilter;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthTest: false,
    depthWrite: false,
  }));
  sprite.scale.set(width / 180, 0.71, 1);
  sprite.renderOrder = 20;
  sprite.userData.isLabel = true;
  return sprite;
}
