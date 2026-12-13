// Oko3D Online: a browser viewer for 3D CAD files.
//
// STEP, IGES and BREP are read by OpenCascade compiled to WebAssembly
// (occt-import-js, in a worker). STL, OBJ, PLY, 3MF and glTF are read by
// three.js loaders. three.js draws the model. Everything runs in the browser,
// so the file never leaves the user's computer and is never changed.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const $ = (id) => document.getElementById(id);
const canvas = $('canvas');
const viewport = $('viewport');

const CAD_FORMATS = { step: 'step', stp: 'step', iges: 'iges', igs: 'iges', brep: 'brep', brp: 'brep' };
const MESH_FORMATS = ['stl', 'obj', 'ply', '3mf', 'gltf', 'glb'];
const DEFAULT_COLOR = new THREE.Color().setRGB(0.72, 0.76, 0.84, THREE.SRGBColorSpace);
const SELECT_COLOR = new THREE.Color(0x2db4d8);
const MEASURE_COLOR = 0xf39a1e;
const MAX_TRIANGLES_FOR_EDGES = 3_000_000;
const SNAP_PIXELS = 14;

// ---------------------------------------------------------------- scene

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setClearColor(0x000000, 0);
renderer.localClippingEnabled = true; // needed for the section view

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 1000);
camera.up.set(0, 0, 1); // CAD models usually have Z pointing up
camera.position.set(100, -100, 100);
scene.add(camera);

const hemi = new THREE.HemisphereLight(0xffffff, 0x3a4560, 1.6);
hemi.position.set(0, 0, 1);
scene.add(hemi);
// A light that moves with the camera, so the side you look at is always lit.
const keyLight = new THREE.DirectionalLight(0xffffff, 1.8);
keyLight.position.set(0.6, 0.9, 0);
keyLight.target.position.set(0, 0, -1);
camera.add(keyLight, keyLight.target);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.18;
controls.zoomToCursor = true;
controls.screenSpacePanning = true;

const modelRoot = new THREE.Group();
const overlay = new THREE.Group(); // measurement lines and points, drawn on top
overlay.renderOrder = 999;
scene.add(modelRoot, overlay);

const edgeMaterial = new THREE.LineBasicMaterial({ color: 0x0a1226, transparent: true, opacity: 0.7 });
const capMaterial = new THREE.MeshBasicMaterial({ color: 0xd8343a, side: THREE.BackSide });

let needsRender = true;
const requestRender = () => { needsRender = true; };
controls.addEventListener('change', requestRender);

function resize() {
  const w = viewport.clientWidth;
  const h = viewport.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  requestRender();
}
new ResizeObserver(resize).observe(viewport);

function updateNearFar() {
  const r = model ? model.radius : 50;
  const dist = camera.position.distanceTo(controls.target);
  camera.near = THREE.MathUtils.clamp(dist * 0.01, r * 0.0002, r * 0.5);
  camera.far = dist + r * 6;
  camera.updateProjectionMatrix();
}

function loop() {
  requestAnimationFrame(loop);
  controls.update();
  if (!needsRender) return;
  needsRender = false;
  updateNearFar();
  renderer.render(scene, camera);
  updateLabels();
}

// ---------------------------------------------------------------- model state

/** @type {null | {name: string, format: string, unit: string, parts: any[], tree: any, box: THREE.Box3, center: THREE.Vector3, radius: number, triangles: number}} */
let model = null;
const selected = new Set();
let edgesOn = true;

function makePart(geometry, color, name) {
  if (!geometry.attributes.normal) geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  const material = new THREE.MeshStandardMaterial({
    color, metalness: 0.05, roughness: 0.55,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  });
  const backMaterial = new THREE.MeshStandardMaterial({
    color, metalness: 0.05, roughness: 0.7, side: THREE.BackSide,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  });
  const group = new THREE.Group();
  const face = new THREE.Mesh(geometry, material);
  const back = new THREE.Mesh(geometry, backMaterial);
  group.add(face, back);
  const triangles = (geometry.index ? geometry.index.count : geometry.attributes.position.count) / 3;
  const part = {
    name: name || 'Part', color: color.clone(), group, face, back, backMaterial,
    edges: null, geometry, triangles,
    center: geometry.boundingBox.getCenter(new THREE.Vector3()),
    visible: true, rows: [], stats: null,
  };
  face.userData.part = part;
  back.userData.part = part;
  return part;
}

function colorFromArray(c) {
  return c ? new THREE.Color().setRGB(c[0], c[1], c[2], THREE.SRGBColorSpace) : DEFAULT_COLOR.clone();
}

// --- STEP, IGES, BREP through OpenCascade in a worker

let worker = null;
let workerJobs = 0;
const workerWaiting = new Map();

function readWithOcct(format, buffer) {
  if (!worker) {
    worker = new Worker('js/occt-worker.js');
    worker.onmessage = (ev) => {
      const job = workerWaiting.get(ev.data.id);
      workerWaiting.delete(ev.data.id);
      if (!job) return;
      if (ev.data.error) job.reject(new Error(ev.data.error));
      else job.resolve(ev.data);
    };
    worker.onerror = (ev) => {
      for (const job of workerWaiting.values()) job.reject(new Error(ev.message || 'The file reader stopped.'));
      workerWaiting.clear();
      worker = null; // start a fresh one next time
    };
  }
  const id = ++workerJobs;
  return new Promise((resolve, reject) => {
    workerWaiting.set(id, { resolve, reject });
    worker.postMessage({ id, format, buffer }, [buffer]);
  }).then((data) => {
    const parts = [];
    const build = (n) => {
      const node = { name: n.name || '', children: [], parts: [] };
      const own = n.meshes.map((i) => {
        const m = data.meshes[i];
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(m.position, 3));
        if (m.normal) g.setAttribute('normal', new THREE.BufferAttribute(m.normal, 3));
        g.setIndex(new THREE.BufferAttribute(m.index, 1));
        const name = n.meshes.length === 1 && n.name ? n.name : (m.name || n.name);
        const part = makePart(g, colorFromArray(m.color), name);
        parts.push(part);
        return part;
      });
      if (own.length === 1 && n.children.length === 0) {
        node.parts.push(own[0]);
        node.name = own[0].name;
      } else {
        for (const p of own) node.children.push({ name: p.name, children: [], parts: [p] });
      }
      for (const c of n.children) node.children.push(build(c));
      return node;
    };
    return { tree: build(data.root), parts };
  });
}

// --- mesh formats through three.js loaders

async function readWithThree(ext, buffer, fileName) {
  const baseName = fileName.replace(/\.[^.]+$/, '');
  let object;
  if (ext === 'stl') {
    const { STLLoader } = await import('three/addons/loaders/STLLoader.js');
    const g = new STLLoader().parse(buffer);
    object = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: DEFAULT_COLOR }));
    object.name = baseName;
  } else if (ext === 'ply') {
    const { PLYLoader } = await import('three/addons/loaders/PLYLoader.js');
    const g = new PLYLoader().parse(buffer);
    g.deleteAttribute('color');
    object = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: DEFAULT_COLOR }));
    object.name = baseName;
  } else if (ext === 'obj') {
    const { OBJLoader } = await import('three/addons/loaders/OBJLoader.js');
    object = new OBJLoader().parse(new TextDecoder().decode(buffer));
  } else if (ext === '3mf') {
    const { ThreeMFLoader } = await import('three/addons/loaders/3MFLoader.js');
    object = new ThreeMFLoader().parse(buffer);
  } else {
    const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
    const gltf = await new GLTFLoader().parseAsync(buffer, '');
    object = gltf.scene;
    object.rotation.x = Math.PI / 2; // glTF has Y up, turn it to Z up
  }
  object.updateMatrixWorld(true);

  const parts = [];
  const build = (obj) => {
    const node = { name: obj.name || '', children: [], parts: [] };
    if (obj.isMesh && obj.geometry && obj.geometry.attributes.position) {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', obj.geometry.attributes.position.clone());
      if (obj.geometry.attributes.normal) g.setAttribute('normal', obj.geometry.attributes.normal.clone());
      if (obj.geometry.index) g.setIndex(obj.geometry.index.clone());
      g.applyMatrix4(obj.matrixWorld);
      const mat = Array.isArray(obj.material) ? obj.material[0] : obj.material;
      const color = mat && mat.color ? mat.color.clone() : DEFAULT_COLOR.clone();
      const part = makePart(g, color, obj.name || baseName);
      parts.push(part);
      node.parts.push(part);
      node.name = part.name;
    }
    for (const c of obj.children) {
      const child = build(c);
      if (child) node.children.push(child);
    }
    if (!node.parts.length && !node.children.length) return null;
    // An unnamed group with one child adds nothing: skip it.
    if (!node.parts.length && node.children.length === 1 && !node.name) return node.children[0];
    return node;
  };
  const tree = build(object) || { name: baseName, children: [], parts: [] };
  if (!tree.name) tree.name = baseName;
  return { tree, parts };
}

// ---------------------------------------------------------------- opening files

async function openBuffer(fileName, buffer) {
  const ext = fileName.split('.').pop().toLowerCase();
  if (!CAD_FORMATS[ext] && !MESH_FORMATS.includes(ext)) {
    toast(`Oko3D Online cannot open .${ext} files. Try STEP, IGES, BREP, STL, OBJ, PLY, 3MF or glTF.`, true);
    return;
  }
  const isCad = !!CAD_FORMATS[ext];
  showBusy(isCad && !worker
    ? 'Reading the file… The first STEP or IGES file takes a little longer, because the reader (about 8 MB) is loaded first.'
    : 'Reading the file…');
  try {
    const result = isCad ? await readWithOcct(CAD_FORMATS[ext], buffer) : await readWithThree(ext, buffer, fileName);
    if (!result.parts.length) throw new Error('The file has no surfaces to show.');
    setModel(fileName, ext.toUpperCase(), isCad, result);
  } catch (err) {
    console.error(err);
    toast(`Could not open ${fileName}: ${err.message}`, true);
  } finally {
    hideBusy();
  }
}

async function openFile(file) {
  if (!file) return;
  openBuffer(file.name, await file.arrayBuffer());
}

function clearModel() {
  clearMeasurements();
  setMeasuring(false);
  selected.clear();
  if (!model) return;
  for (const p of model.parts) {
    p.geometry.dispose();
    p.face.material.dispose();
    p.backMaterial.dispose();
    if (p.edges) p.edges.geometry.dispose();
  }
  modelRoot.clear();
  model = null;
}

function setModel(fileName, format, isCad, { tree, parts }) {
  clearModel();
  // Leave out an empty unnamed top level, as STEP files often have one.
  while (!tree.name && !tree.parts.length && tree.children.length === 1) tree = tree.children[0];
  if (!tree.name) tree.name = fileName;

  const box = new THREE.Box3();
  let triangles = 0;
  for (const p of parts) {
    box.union(p.geometry.boundingBox);
    triangles += p.triangles;
    modelRoot.add(p.group);
  }
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  model = {
    name: fileName, format, unit: 'mm', isCad, parts, tree, box, triangles,
    center: box.getCenter(new THREE.Vector3()), radius: Math.max(sphere.radius, 1e-6),
  };

  $('empty').hidden = true;
  $('tree-search').disabled = false;
  $('tree-search').value = '';
  $('explode').value = 0;
  applySection();
  renderTree();
  showModelInfo();
  showSelection();
  setView('iso');
  if (edgesOn) buildEdges();
  document.title = `${fileName} - Oko3D Online`;
}

// Edge lines are worked out a few parts at a time, so the page does not freeze.
let edgeJob = 0;
function buildEdges() {
  if (!model) return;
  if (model.triangles > MAX_TRIANGLES_FOR_EDGES) {
    toast('This model is large, so edge lines are left out to keep it fast.');
    return;
  }
  const job = ++edgeJob;
  const queue = model.parts.filter((p) => !p.edges);
  const step = () => {
    if (job !== edgeJob || !model) return;
    const start = performance.now();
    while (queue.length && performance.now() - start < 25) {
      const p = queue.shift();
      p.edges = new THREE.LineSegments(new THREE.EdgesGeometry(p.geometry, 25), edgeMaterial);
      p.edges.raycast = () => {};
      p.edges.visible = edgesOn;
      p.group.add(p.edges);
    }
    requestRender();
    if (queue.length) setTimeout(step, 0);
  };
  step();
}

// ---------------------------------------------------------------- camera views

function boxOf(parts) {
  const box = new THREE.Box3();
  for (const p of parts) if (p.visible) box.expandByObject(p.group);
  return box;
}

function frame(box, direction) {
  if (box.isEmpty()) return;
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const vfov = THREE.MathUtils.degToRad(camera.fov);
  const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
  const dist = sphere.radius / Math.sin(Math.min(vfov, hfov) / 2) * 1.05;
  const dir = direction
    ? direction.clone().normalize()
    : camera.position.clone().sub(controls.target).normalize();
  controls.target.copy(sphere.center);
  camera.position.copy(sphere.center).addScaledVector(dir, dist);
  camera.lookAt(sphere.center);
  controls.update();
  requestRender();
}

const VIEWS = {
  iso: new THREE.Vector3(1, -1, 0.8),
  front: new THREE.Vector3(0, -1, 0),
  top: new THREE.Vector3(0, -0.0001, 1),
  right: new THREE.Vector3(1, 0, 0),
};

// setView(null) keeps the current direction and fits the whole model.
function setView(name) {
  if (!model) return;
  const parts = name === 'zoom' && selected.size ? [...selected] : model.parts;
  frame(boxOf(parts), VIEWS[name]);
}

// ---------------------------------------------------------------- model tree

function renderTree() {
  const container = $('tree');
  container.textContent = '';
  const ul = document.createElement('ul');
  ul.appendChild(treeItem(model.tree, 0));
  container.appendChild(ul);
  updateTreeRows();
}

function descendantParts(node) {
  if (!node.allParts) {
    node.allParts = [...node.parts];
    for (const c of node.children) node.allParts.push(...descendantParts(c));
  }
  return node.allParts;
}

function treeItem(node, depth) {
  const li = document.createElement('li');
  node.li = li;
  const row = document.createElement('div');
  row.className = 'tree-row';
  const hasKids = node.children.length > 0;

  const twist = document.createElement('span');
  twist.className = 'twist';
  twist.textContent = hasKids ? '▾' : '';
  row.appendChild(twist);

  if (node.parts.length === 1 && !hasKids) {
    const sw = document.createElement('span');
    sw.className = 'swatch';
    sw.style.background = '#' + node.parts[0].color.getHexString(THREE.SRGBColorSpace);
    row.appendChild(sw);
  }
  const name = document.createElement('span');
  name.className = 'name';
  name.textContent = node.name || 'Unnamed';
  name.title = node.name;
  row.appendChild(name);

  const eye = document.createElement('button');
  eye.className = 'eye';
  eye.title = 'Show or hide';
  row.appendChild(eye);
  node.eye = eye;
  node.row = row;
  for (const p of descendantParts(node)) p.rows.push(node);

  twist.addEventListener('click', (e) => {
    e.stopPropagation();
    li.classList.toggle('collapsed');
    twist.textContent = li.classList.contains('collapsed') ? '▸' : '▾';
  });
  eye.addEventListener('click', (e) => {
    e.stopPropagation();
    const parts = descendantParts(node);
    const show = !parts.some((p) => p.visible);
    for (const p of parts) setPartVisible(p, show);
    afterVisibilityChange();
  });
  row.addEventListener('click', (e) => {
    select(descendantParts(node), e.ctrlKey || e.metaKey || e.shiftKey);
  });
  row.addEventListener('dblclick', () => {
    select(descendantParts(node), false);
    setView('zoom');
  });

  li.appendChild(row);
  if (hasKids) {
    const ul = document.createElement('ul');
    for (const c of node.children) ul.appendChild(treeItem(c, depth + 1));
    li.appendChild(ul);
    if (depth >= 2) {
      li.classList.add('collapsed');
      twist.textContent = '▸';
    }
  }
  return li;
}

function forEachNode(node, fn) {
  fn(node);
  for (const c of node.children) forEachNode(c, fn);
}

function updateTreeRows() {
  if (!model) return;
  forEachNode(model.tree, (node) => {
    const parts = descendantParts(node);
    const anyVisible = parts.some((p) => p.visible);
    node.row.classList.toggle('hidden-part', !anyVisible);
    node.eye.textContent = anyVisible ? '◉' : '○';
    node.row.classList.toggle('selected', parts.length > 0 && parts.every((p) => selected.has(p)));
  });
}

function revealInTree(part) {
  const node = part.rows[part.rows.length - 1];
  if (!node) return;
  let li = node.li.parentElement && node.li.parentElement.closest('li');
  while (li) {
    if (li.classList.contains('collapsed')) {
      li.classList.remove('collapsed');
      const t = li.querySelector(':scope > .tree-row .twist');
      if (t) t.textContent = '▾';
    }
    li = li.parentElement && li.parentElement.closest('li');
  }
  node.row.scrollIntoView({ block: 'nearest' });
}

$('tree-search').addEventListener('input', (e) => {
  if (!model) return;
  const q = e.target.value.trim().toLowerCase();
  const visit = (node) => {
    let match = !q || (node.name || '').toLowerCase().includes(q);
    for (const c of node.children) if (visit(c)) match = true;
    node.li.classList.toggle('filtered-out', !match);
    if (q && match && node.children.length) node.li.classList.remove('collapsed');
    return match;
  };
  visit(model.tree);
});

// ---------------------------------------------------------------- visibility and selection

function setPartVisible(part, visible) {
  part.visible = visible;
  part.group.visible = visible;
}

function afterVisibilityChange() {
  updateTreeRows();
  requestRender();
}

function select(parts, add) {
  if (!add) selected.clear();
  const all = parts.every((p) => selected.has(p));
  for (const p of parts) {
    if (add && all) selected.delete(p);
    else selected.add(p);
  }
  if (model) {
    for (const p of model.parts) p.face.material.emissive.copy(selected.has(p) ? SELECT_COLOR : new THREE.Color(0));
    for (const p of model.parts) p.face.material.emissiveIntensity = 0.3;
  }
  if (parts.length === 1 && selected.has(parts[0])) revealInTree(parts[0]);
  updateTreeRows();
  showSelection();
  requestRender();
}

$('btn-show-all').addEventListener('click', () => {
  if (!model) return;
  for (const p of model.parts) setPartVisible(p, true);
  afterVisibilityChange();
});
$('btn-isolate').addEventListener('click', () => {
  if (!model || !selected.size) return;
  for (const p of model.parts) setPartVisible(p, selected.has(p));
  afterVisibilityChange();
  setView('zoom');
});
$('btn-hide').addEventListener('click', () => {
  for (const p of selected) setPartVisible(p, false);
  select([], false);
  afterVisibilityChange();
});
$('btn-zoom').addEventListener('click', () => setView('zoom'));

// ---------------------------------------------------------------- information panel

function fmt(v, unit) {
  const a = Math.abs(v);
  const digits = a >= 1000 ? 1 : a >= 1 ? 2 : 4;
  return v.toFixed(digits) + (unit ? ' ' + unit : '');
}

function sizeText(box, unit) {
  const s = box.getSize(new THREE.Vector3());
  return `${fmt(s.x)} × ${fmt(s.y)} × ${fmt(s.z)} ${unit}`;
}

function partStats(p) {
  if (p.stats) return p.stats;
  const pos = p.geometry.attributes.position;
  const idx = p.geometry.index;
  const n = idx ? idx.count : pos.count;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  const ab = new THREE.Vector3(), ac = new THREE.Vector3();
  let area = 0, volume = 0;
  for (let i = 0; i < n; i += 3) {
    const i0 = idx ? idx.getX(i) : i, i1 = idx ? idx.getX(i + 1) : i + 1, i2 = idx ? idx.getX(i + 2) : i + 2;
    a.fromBufferAttribute(pos, i0); b.fromBufferAttribute(pos, i1); c.fromBufferAttribute(pos, i2);
    ab.subVectors(b, a); ac.subVectors(c, a);
    area += ab.cross(ac).length() / 2;
    volume += a.dot(b.clone().cross(c)) / 6;
  }
  p.stats = { area, volume: Math.abs(volume) };
  return p.stats;
}

function dl(el, rows) {
  el.textContent = '';
  for (const [k, v] of rows) {
    const dt = document.createElement('dt');
    dt.textContent = k;
    const dd = document.createElement('dd');
    dd.textContent = v;
    el.append(dt, dd);
  }
}

function showModelInfo() {
  const u = model.unit;
  const rows = [
    ['File', model.name],
    ['Format', model.format],
    ['Parts', String(model.parts.length)],
    ['Triangles', model.triangles.toLocaleString('en')],
    ['Size', sizeText(model.box, u)],
  ];
  dl($('model-info'), rows);
  if (!model.isCad) {
    const dd = document.createElement('dd');
    dd.className = 'hint';
    dd.textContent = 'Mesh files do not store units, so millimetres are assumed.';
    $('model-info').appendChild(dd);
  }
}

function showSelection() {
  const has = selected.size > 0;
  for (const id of ['btn-isolate', 'btn-hide', 'btn-zoom']) $(id).disabled = !has;
  const el = $('part-info');
  if (!has) {
    el.innerHTML = '<dd class="hint">Click a part in the window or in the tree.</dd>';
    return;
  }
  const u = model.unit;
  const parts = [...selected];
  const box = new THREE.Box3();
  for (const p of parts) box.union(p.geometry.boundingBox);
  let area = 0, volume = 0;
  for (const p of parts) { const s = partStats(p); area += s.area; volume += s.volume; }
  const c = box.getCenter(new THREE.Vector3());
  dl(el, [
    [parts.length === 1 ? 'Name' : 'Parts', parts.length === 1 ? parts[0].name : String(parts.length)],
    ['Size', sizeText(box, u)],
    ['Centre', `${fmt(c.x)}, ${fmt(c.y)}, ${fmt(c.z)}`],
    ['Surface', `${fmt(area)} ${u}²`],
    ['Volume', `${fmt(volume)} ${u}³`],
  ]);
  const note = document.createElement('dd');
  note.className = 'hint';
  note.textContent = 'Surface and volume are worked out from the displayed shape, so they are close but not exact. The volume is only right for closed parts.';
  el.appendChild(note);
}

// ---------------------------------------------------------------- picking

const raycaster = new THREE.Raycaster();
const ndc = new THREE.Vector2();

function pick(clientX, clientY) {
  if (!model) return null;
  const rect = canvas.getBoundingClientRect();
  ndc.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  const targets = [];
  for (const p of model.parts) {
    if (!p.visible) continue;
    targets.push(p.face);
    if (section.on) targets.push(p.back);
  }
  const hits = raycaster.intersectObjects(targets, false);
  for (const h of hits) {
    if (section.on && section.plane.distanceToPoint(h.point) < -1e-9) continue;
    if (h.object === h.object.userData.part.back) {
      // The ray went into the part through the cut: the point is on the cut face.
      const onCut = raycaster.ray.intersectPlane(section.plane, new THREE.Vector3());
      return { point: onCut || h.point, part: h.object.userData.part, snapped: false };
    }
    return { point: h.point.clone(), part: h.object.userData.part, face: h.face, object: h.object, snapped: false };
  }
  return null;
}

const toScreen = (v) => {
  const p = v.clone().project(camera);
  const rect = canvas.getBoundingClientRect();
  return { x: (p.x + 1) / 2 * rect.width, y: (1 - p.y) / 2 * rect.height, behind: p.z > 1 };
};

// Move the point to a nearby corner of the triangle that was hit, if one is close on screen.
function snap(hit, clientX, clientY) {
  if (!hit || !hit.face) return hit;
  const rect = canvas.getBoundingClientRect();
  const mx = clientX - rect.left, my = clientY - rect.top;
  const pos = hit.object.geometry.attributes.position;
  let best = null, bestD = SNAP_PIXELS;
  for (const i of [hit.face.a, hit.face.b, hit.face.c]) {
    const v = new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(hit.object.matrixWorld);
    const s = toScreen(v);
    const d = Math.hypot(s.x - mx, s.y - my);
    if (d < bestD) { bestD = d; best = v; }
  }
  if (best) return { ...hit, point: best, snapped: true };
  return hit;
}

// ---------------------------------------------------------------- measuring

let measuring = false;
let firstPoint = null;
const measurements = [];

const pointMaterial = new THREE.PointsMaterial({ color: MEASURE_COLOR, size: 9, sizeAttenuation: false, depthTest: false });
const hoverMaterial = new THREE.PointsMaterial({ color: 0xffffff, size: 11, sizeAttenuation: false, depthTest: false });
const lineMaterial = new THREE.LineBasicMaterial({ color: MEASURE_COLOR, depthTest: false });

const hoverMarker = new THREE.Points(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3()]), hoverMaterial);
hoverMarker.visible = false;
hoverMarker.renderOrder = 1000;
overlay.add(hoverMarker);
const firstMarker = new THREE.Points(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3()]), pointMaterial);
firstMarker.visible = false;
firstMarker.renderOrder = 1000;
overlay.add(firstMarker);

function setMeasuring(on) {
  measuring = on;
  firstPoint = null;
  firstMarker.visible = false;
  hoverMarker.visible = false;
  const b = $('btn-measure');
  b.setAttribute('aria-pressed', String(on));
  b.textContent = on ? 'Stop measuring' : 'Start measuring';
  modeHint(on ? 'Click the first point' : null);
  canvas.style.cursor = on ? 'crosshair' : '';
  requestRender();
}

function addMeasurement(a, b) {
  const geometry = new THREE.BufferGeometry().setFromPoints([a, b]);
  const line = new THREE.Line(geometry, lineMaterial);
  const points = new THREE.Points(geometry, pointMaterial);
  line.renderOrder = points.renderOrder = 999;
  overlay.add(line, points);
  const label = document.createElement('div');
  label.className = 'label';
  $('labels').appendChild(label);
  const m = { a: a.clone(), b: b.clone(), line, points, label, n: measurements.length + 1 };
  label.textContent = `${m.n}: ${fmt(a.distanceTo(b), model.unit)}`;
  measurements.push(m);
  renderMeasureList();
  requestRender();
}

function removeMeasurement(m) {
  overlay.remove(m.line, m.points);
  m.line.geometry.dispose();
  m.label.remove();
  measurements.splice(measurements.indexOf(m), 1);
  renderMeasureList();
  requestRender();
}

function clearMeasurements() {
  while (measurements.length) removeMeasurement(measurements[0]);
}

function renderMeasureList() {
  const ol = $('measure-list');
  ol.textContent = '';
  for (const m of measurements) {
    const d = m.b.clone().sub(m.a);
    const li = document.createElement('li');
    li.innerHTML = `<span class="dist"></span><button class="link">remove</button><div class="delta"></div>`;
    li.querySelector('.dist').textContent = fmt(d.length(), model.unit);
    li.querySelector('.delta').textContent = `ΔX ${fmt(d.x)}  ΔY ${fmt(d.y)}  ΔZ ${fmt(d.z)}`;
    li.querySelector('button').addEventListener('click', () => removeMeasurement(m));
    ol.appendChild(li);
  }
  $('btn-measure-clear').hidden = measurements.length === 0;
}

function updateLabels() {
  for (const m of measurements) {
    const mid = m.a.clone().add(m.b).multiplyScalar(0.5);
    const s = toScreen(mid);
    m.label.style.display = s.behind ? 'none' : '';
    m.label.style.left = s.x + 'px';
    m.label.style.top = s.y + 'px';
  }
}

function measureClick(clientX, clientY) {
  const hit = snap(pick(clientX, clientY), clientX, clientY);
  if (!hit) return;
  if (!firstPoint) {
    firstPoint = hit.point.clone();
    firstMarker.geometry.setFromPoints([firstPoint]);
    firstMarker.visible = true;
    modeHint('Click the second point');
  } else {
    addMeasurement(firstPoint, hit.point);
    firstPoint = null;
    firstMarker.visible = false;
    modeHint('Click the first point of the next measurement, or press Esc to stop');
  }
  requestRender();
}

let hoverQueued = null;
function measureHover(clientX, clientY) {
  if (hoverQueued) { hoverQueued = [clientX, clientY]; return; }
  hoverQueued = [clientX, clientY];
  requestAnimationFrame(() => {
    const [x, y] = hoverQueued;
    hoverQueued = null;
    if (!measuring) return;
    const hit = snap(pick(x, y), x, y);
    hoverMarker.visible = !!hit;
    if (hit) {
      hoverMarker.geometry.setFromPoints([hit.point]);
      hoverMaterial.color.set(hit.snapped ? 0x2db4d8 : 0xffffff);
    }
    requestRender();
  });
}

$('btn-measure').addEventListener('click', () => {
  if (!model) { toast('Open a model first.'); return; }
  setMeasuring(!measuring);
});
$('btn-measure-clear').addEventListener('click', clearMeasurements);

// ---------------------------------------------------------------- section view

const section = { on: false, axis: 'z', t: 0.5, flip: false, plane: new THREE.Plane() };

function applySection() {
  section.on = $('section-on').checked && !!model;
  const planes = section.on ? [section.plane] : null;
  if (model) {
    const min = model.box.min, max = model.box.max;
    const i = { x: 0, y: 1, z: 2 }[section.axis];
    const lo = min.getComponent(i), hi = max.getComponent(i);
    const pad = (hi - lo) * 0.01;
    const value = lo - pad + (hi - lo + 2 * pad) * section.t;
    const n = new THREE.Vector3();
    n.setComponent(i, section.flip ? 1 : -1);
    section.plane.set(n, section.flip ? -value : value);
    $('section-value').textContent = `${section.axis.toUpperCase()} = ${fmt(value, model.unit)}`;
    for (const p of model.parts) {
      p.face.material.clippingPlanes = planes;
      p.backMaterial.clippingPlanes = planes;
      p.back.material = section.on ? capMaterial : p.backMaterial;
    }
  }
  capMaterial.clippingPlanes = planes;
  edgeMaterial.clippingPlanes = planes;
  requestRender();
}

$('section-on').addEventListener('change', applySection);
$('section-pos').addEventListener('input', (e) => {
  section.t = e.target.value / 1000;
  if (!$('section-on').checked) $('section-on').checked = true;
  applySection();
});
$('section-flip').addEventListener('click', () => { section.flip = !section.flip; applySection(); });
for (const b of $('section-axis').querySelectorAll('button')) {
  b.addEventListener('click', () => {
    section.axis = b.dataset.axis;
    for (const o of $('section-axis').querySelectorAll('button')) o.classList.toggle('active', o === b);
    applySection();
  });
}

// ---------------------------------------------------------------- exploded view

$('explode').addEventListener('input', (e) => {
  if (!model) return;
  const k = (e.target.value / 100) * 1.5;
  for (const p of model.parts) p.group.position.copy(p.center).sub(model.center).multiplyScalar(k);
  requestRender();
});

// ---------------------------------------------------------------- screenshot

function screenshot(transparent) {
  if (!model) { toast('Open a model first.'); return; }
  renderer.render(scene, camera);
  const w = canvas.width, h = canvas.height;
  const out = document.createElement('canvas');
  out.width = w; out.height = h;
  const ctx = out.getContext('2d');
  if (!transparent) {
    const g = ctx.createRadialGradient(w / 2, h * 0.3, 0, w / 2, h * 0.3, Math.max(w, h) * 0.8);
    g.addColorStop(0, '#23365f');
    g.addColorStop(1, '#101b36');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  }
  ctx.drawImage(canvas, 0, 0);
  // Measurement labels are HTML on the page, so draw them into the picture too.
  const ratio = w / canvas.clientWidth;
  ctx.font = `600 ${12 * ratio}px Inter, system-ui, sans-serif`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  for (const m of measurements) {
    const s = toScreen(m.a.clone().add(m.b).multiplyScalar(0.5));
    if (s.behind) continue;
    const text = m.label.textContent;
    const tw = ctx.measureText(text).width + 16 * ratio, th = 22 * ratio;
    const x = s.x * ratio, y = s.y * ratio;
    ctx.fillStyle = 'rgba(12,22,48,0.9)';
    ctx.strokeStyle = '#f39a1e';
    ctx.lineWidth = ratio;
    ctx.beginPath();
    ctx.roundRect(x - tw / 2, y - th / 2, tw, th, 6 * ratio);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#e8eefb';
    ctx.fillText(text, x, y);
  }
  out.toBlob((blob) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = model.name.replace(/\.[^.]+$/, '') + '.png';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }, 'image/png');
}

$('btn-screenshot').addEventListener('click', (e) => screenshot(e.shiftKey));
$('btn-screenshot').title = 'Save the view as a PNG picture. Shift+click for a transparent background.';

// ---------------------------------------------------------------- small UI helpers

let toastTimer = 0;
function toast(text, isError) {
  const t = $('toast');
  t.textContent = text;
  t.classList.toggle('error', !!isError);
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, isError ? 8000 : 4000);
}
function showBusy(text) { $('busy-text').textContent = text; $('busy').hidden = false; }
function hideBusy() { $('busy').hidden = true; }
function modeHint(text) { const m = $('mode-hint'); m.hidden = !text; m.textContent = text || ''; }

for (const tab of document.querySelectorAll('.tab')) {
  tab.addEventListener('click', () => {
    for (const t of document.querySelectorAll('.tab')) t.classList.toggle('active', t === tab);
    for (const p of document.querySelectorAll('.tab-page')) p.classList.toggle('active', p.dataset.page === tab.dataset.tab);
  });
}

for (const b of document.querySelectorAll('[data-view]')) {
  b.addEventListener('click', () => setView(b.dataset.view === 'fit' ? null : b.dataset.view));
}

$('btn-edges').addEventListener('click', (e) => {
  edgesOn = !edgesOn;
  e.currentTarget.setAttribute('aria-pressed', String(edgesOn));
  if (model) {
    for (const p of model.parts) if (p.edges) p.edges.visible = edgesOn;
    if (edgesOn) buildEdges();
  }
  requestRender();
});

$('file-input').addEventListener('change', (e) => {
  openFile(e.target.files[0]);
  e.target.value = '';
});

$('btn-sample').addEventListener('click', async () => {
  showBusy('Loading the sample…');
  try {
    const res = await fetch('vendor/sample/assembly.step');
    if (!res.ok) throw new Error('the sample is missing');
    await openBuffer('assembly.step', await res.arrayBuffer());
  } catch (err) {
    hideBusy();
    toast('Could not load the sample: ' + err.message, true);
  }
});

// Drag and drop a file anywhere on the page
let dragDepth = 0;
window.addEventListener('dragenter', (e) => { e.preventDefault(); dragDepth++; document.body.classList.add('dragging'); });
window.addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; document.body.classList.remove('dragging'); } });
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('drop', (e) => {
  e.preventDefault();
  dragDepth = 0;
  document.body.classList.remove('dragging');
  const file = e.dataTransfer && e.dataTransfer.files[0];
  if (file) openFile(file);
});

// Click (not drag) in the 3D window: select a part, or place a measuring point
let down = null;
canvas.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY, button: e.button }; });
canvas.addEventListener('pointerup', (e) => {
  if (!down || down.button !== 0) return;
  const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
  down = null;
  if (moved > 5 || !model) return;
  if (measuring) { measureClick(e.clientX, e.clientY); return; }
  const hit = pick(e.clientX, e.clientY);
  select(hit ? [hit.part] : [], e.ctrlKey || e.metaKey || e.shiftKey);
});
canvas.addEventListener('pointermove', (e) => { if (measuring) measureHover(e.clientX, e.clientY); });
canvas.addEventListener('dblclick', (e) => {
  if (measuring || !model) return;
  const hit = pick(e.clientX, e.clientY);
  if (hit) { select([hit.part], false); setView('zoom'); }
});

window.addEventListener('keydown', (e) => {
  if (e.target instanceof HTMLInputElement && e.target.type !== 'range' && e.target.type !== 'checkbox') return;
  if (e.key === 'Escape') {
    if (measuring && firstPoint) { firstPoint = null; firstMarker.visible = false; modeHint('Click the first point'); requestRender(); }
    else if (measuring) setMeasuring(false);
    else select([], false);
  } else if (e.key === 'f' || e.key === 'F') {
    setView(null);
  } else if (e.key === 'm' || e.key === 'M') {
    if (model) setMeasuring(!measuring);
  }
});

// Start drawing once everything above is set up.
loop();
