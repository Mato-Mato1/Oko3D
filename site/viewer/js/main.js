// Oko3D Online: a browser viewer for 3D CAD files.
//
// STEP, IGES and BREP are read by OpenCascade compiled to WebAssembly
// (occt-import-js, in a worker). STL, OBJ, PLY, 3MF and glTF are read by
// three.js loaders. three.js draws the model. Everything runs in the browser,
// so the file never leaves the user's computer and is never changed.
//
// The layout follows the desktop app: top bar, tool rail with one panel at a
// time, 3D view with a floating toolbar, inspector and status bar.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { LANGUAGES, lang, locale, setLanguage, t, tn, translatePage } from './i18n.js';

const $ = (id) => document.getElementById(id);
const canvas = $('canvas');
const viewport = $('viewport');

const CAD_FORMATS = { step: 'step', stp: 'step', iges: 'iges', igs: 'iges', brep: 'brep', brp: 'brep' };
const MESH_FORMATS = ['stl', 'obj', 'ply', '3mf', 'gltf', 'glb'];
const srgb = (hex) => new THREE.Color(hex);
const DEFAULT_COLOR = srgb(0x9a9ea6);
const SELECT_COLOR = srgb(0x2db4d8); // palette "selection"
const MEASURE_COLOR = srgb(0xffa62b); // palette "measure"
const CAP_COLOR = srgb(0x9b2a24); // filled cut faces, as in the desktop app
const MAX_TRIANGLES_FOR_EDGES = 3_000_000;
const SNAP_PIXELS = 14;
const icon = (name, cls = '') => `<i class="ic ${cls}" style="--i:url(vendor/icons/${name}.svg)"></i>`;

// ---------------------------------------------------------------- state

/** The open model, or null. */
let model = null;
const selected = new Set();
let edgesOn = true;
let measuring = false;
let firstPoint = null;
const measurements = [];
let measureCount = 0;
const section = { on: false, axis: 'z', t: 0.5, flip: false, outline: true, plane: new THREE.Plane() };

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

const hemi = new THREE.HemisphereLight(0xffffff, 0x50586a, 1.7);
hemi.position.set(0, 0, 1);
scene.add(hemi);
// A light that moves with the camera, so the side you look at is always lit.
const keyLight = new THREE.DirectionalLight(0xffffff, 1.6);
keyLight.position.set(0.5, 0.8, 0);
keyLight.target.position.set(0, 0, -1);
camera.add(keyLight, keyLight.target);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.2;
controls.zoomToCursor = true;
controls.screenSpacePanning = true;
// Same mouse as the desktop app: left rotates, middle (and right) pans.
controls.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.PAN };

const modelRoot = new THREE.Group();
const overlay = new THREE.Group(); // measurement lines and points, drawn on top
scene.add(modelRoot, overlay);

const edgeMaterial = new THREE.LineBasicMaterial({ color: 0xe8eaf0, transparent: true, opacity: 0.5 });
const capMaterial = new THREE.MeshBasicMaterial({ color: CAP_COLOR, side: THREE.BackSide });
const planeOutline = new THREE.LineLoop(
  new THREE.BufferGeometry().setFromPoints([0, 1, 2, 3].map(() => new THREE.Vector3())),
  new THREE.LineBasicMaterial({ color: MEASURE_COLOR }),
);
planeOutline.visible = false;
scene.add(planeOutline);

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

// ---------------------------------------------------------------- parts

function makePart(geometry, color, name, faces = 0) {
  if (!geometry.attributes.normal) geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  const common = { metalness: 0.05, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 };
  const material = new THREE.MeshStandardMaterial({ color, roughness: 0.6, ...common });
  const backMaterial = new THREE.MeshStandardMaterial({ color, roughness: 0.7, side: THREE.BackSide, ...common });
  const group = new THREE.Group();
  const face = new THREE.Mesh(geometry, material);
  const back = new THREE.Mesh(geometry, backMaterial);
  group.add(face, back);
  const triangles = (geometry.index ? geometry.index.count : geometry.attributes.position.count) / 3;
  const part = {
    name: name || t('Part'), color: color.clone(), group, face, back, backMaterial,
    edges: null, geometry, triangles, faces,
    center: geometry.boundingBox.getCenter(new THREE.Vector3()),
    visible: true, nodes: [], stats: null,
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
      if (ev.data.error) job.reject(new Error(t(ev.data.error)));
      else job.resolve(ev.data);
    };
    worker.onerror = (ev) => {
      for (const job of workerWaiting.values()) job.reject(new Error(ev.message || t('The file reader stopped.')));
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
        const part = makePart(g, colorFromArray(m.color), name, m.faces);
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
    object = new THREE.Mesh(new STLLoader().parse(buffer), new THREE.MeshStandardMaterial({ color: DEFAULT_COLOR }));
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

// ---------------------------------------------------------------- opening and closing files

async function openBuffer(fileName, buffer) {
  const ext = fileName.split('.').pop().toLowerCase();
  if (!CAD_FORMATS[ext] && !MESH_FORMATS.includes(ext)) {
    toast(t('Oko3D Online cannot open .{0} files. Try STEP, IGES, BREP, STL, OBJ, PLY, 3MF or glTF.', ext), true);
    return;
  }
  const isCad = !!CAD_FORMATS[ext];
  showBusy(isCad && !worker
    ? t('Reading the file… The first STEP or IGES file takes a little longer, because the reader (about 8 MB) is loaded first.')
    : t('Reading the file…'));
  try {
    const result = isCad ? await readWithOcct(CAD_FORMATS[ext], buffer) : await readWithThree(ext, buffer, fileName);
    if (!result.parts.length) throw new Error(t('the file has no surfaces to show.'));
    setModel(fileName, ext.toUpperCase(), isCad, result);
  } catch (err) {
    console.error(err);
    toast(t('Could not open {0}: {1}', fileName, err.message), true);
  } finally {
    hideBusy();
  }
}

async function openFile(file) {
  if (!file) return;
  openBuffer(file.name, await file.arrayBuffer());
}

function clearModel() {
  setMeasuring(false);
  clearMeasurements();
  selected.clear();
  if (model) {
    for (const p of model.parts) {
      p.geometry.dispose();
      p.face.material.dispose();
      p.backMaterial.dispose();
      if (p.edges) p.edges.geometry.dispose();
    }
    modelRoot.clear();
  }
  model = null;
  edgeJob++;
  section.on = false;
  $('explode').value = 0;
  $('explode-value').textContent = '0 %';
  applySection();
  $('tree').innerHTML = `<p class="hint">${t('No model open.')}</p>`;
  $('tree-search').disabled = true;
  $('welcome').hidden = false;
  $('floating').hidden = true;
  $('file-tab').hidden = true;
  document.body.classList.remove('has-model');
  document.title = 'Oko3D Online';
  updateRailBadges();
  showInspector();
  updateStatus();
  requestRender();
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

  $('welcome').hidden = true;
  $('floating').hidden = false;
  $('file-tab').hidden = false;
  $('file-tab-name').textContent = fileName;
  $('tree-search').disabled = false;
  $('tree-search').value = '';
  document.body.classList.add('has-model');
  renderTree();
  showInspector();
  updateStatus();
  setView('iso');
  if (edgesOn) buildEdges();
  document.title = `${fileName} - Oko3D Online`;
}

// Edge lines are worked out a few parts at a time, so the page does not freeze.
let edgeJob = 0;
function buildEdges() {
  if (!model) return;
  if (model.triangles > MAX_TRIANGLES_FOR_EDGES) {
    toast(t('This model is large, so edge lines are left out to keep it fast.'));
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
  back: new THREE.Vector3(0, 1, 0),
  left: new THREE.Vector3(-1, 0, 0),
  right: new THREE.Vector3(1, 0, 0),
  top: new THREE.Vector3(0, -0.0001, 1),
  bottom: new THREE.Vector3(0, -0.0001, -1),
};

// setView(null) keeps the direction and fits everything; 'zoom' fits the selection.
function setView(name) {
  if (!model) return;
  const parts = name === 'zoom' && selected.size ? [...selected] : model.parts;
  frame(boxOf(parts), VIEWS[name]);
}

// ---------------------------------------------------------------- rail and panels

let activePanel = 'model';

function openPanel(key) {
  activePanel = key;
  for (const b of $('rail').querySelectorAll('button')) b.classList.toggle('active', b.dataset.panel === key);
  for (const p of document.querySelectorAll('.panel')) p.classList.toggle('active', p.dataset.panel === key);
  $('panel-host').classList.toggle('closed', !key);
}

function togglePanel(key) {
  openPanel(activePanel === key ? null : key);
}

for (const b of $('rail').querySelectorAll('button')) {
  b.addEventListener('click', () => togglePanel(b.dataset.panel));
}
for (const b of document.querySelectorAll('[data-action="close-panel"]')) b.addEventListener('click', () => openPanel(null));

// Fill the panels of the tools that are only in the desktop app.
function fillDesktopPanels() {
  for (const p of document.querySelectorAll('.desktop-panel')) {
    const railIcon = $('rail').querySelector(`[data-panel="${p.dataset.panel}"] .ic`).getAttribute('style');
    p.innerHTML = `
      <div class="panel-head"><h2></h2><span class="grow"></span>
        <button class="icon-btn small" data-action="close-panel" title="${t('Close the panel')}">${icon('chevron-left')}</button></div>
      <i class="ic big" style="${railIcon}"></i>
      <p class="what"></p>
      <p>${t('This tool needs more computing power than a browser tab has, so it is only in the free desktop app for Windows, macOS and Linux.')}</p>
      <a class="btn primary" href="https://github.com/Mato-Mato1/Oko3D/releases">${t('Download Oko3D')}</a>`;
    p.querySelector('h2').textContent = t(p.dataset.title);
    p.querySelector('.what').textContent = t(p.dataset.text);
    p.querySelector('[data-action="close-panel"]').addEventListener('click', () => openPanel(null));
  }
}

function updateRailBadges() {
  const badge = (key, on) => $('rail').querySelector(`[data-panel="${key}"]`).classList.toggle('badge', on);
  badge('section', section.on);
  badge('explode', Number($('explode').value) > 0);
  badge('measure', measuring);
  $('tb-section').classList.toggle('checked', section.on);
}

// ---------------------------------------------------------------- model tree

function descendantParts(node) {
  if (!node.allParts) {
    node.allParts = [...node.parts];
    for (const c of node.children) node.allParts.push(...descendantParts(c));
  }
  return node.allParts;
}

function renderTree() {
  const container = $('tree');
  container.textContent = '';
  const ul = document.createElement('ul');
  ul.appendChild(treeItem(model.tree, 0));
  container.appendChild(ul);
  updateTreeRows();
}

function treeItem(node, depth) {
  const li = document.createElement('li');
  const row = document.createElement('div');
  row.className = 'tree-row';
  row.style.paddingLeft = `${4 + depth * 16}px`;
  const hasKids = node.children.length > 0;
  const isPart = node.parts.length === 1 && !hasKids;
  const collapsed = hasKids && depth >= 2;
  row.innerHTML = `
    <span class="twist">${hasKids ? icon(collapsed ? 'chevron-right' : 'chevron-down') : ''}</span>
    ${icon(isPart ? 'box' : 'layers', 'kind ' + (isPart ? 'part' : 'assembly'))}
    <span class="name"></span>
    <button class="vis" title="${t('Show or hide')}"><span class="dot"></span>${icon('eye', 'eye')}</button>`;
  row.querySelector('.name').textContent = node.name || t('Unnamed');
  row.querySelector('.name').title = node.name || '';
  if (isPart) row.querySelector('.dot').style.background = '#' + node.parts[0].color.getHexString();
  else row.querySelector('.dot').style.background = 'var(--text2)';
  node.li = li;
  node.row = row;
  for (const p of descendantParts(node)) p.nodes.push(node);

  const twist = row.querySelector('.twist');
  twist.addEventListener('click', (e) => {
    if (!hasKids) return;
    e.stopPropagation();
    setCollapsed(node, !li.classList.contains('collapsed'));
  });
  row.querySelector('.vis').addEventListener('click', (e) => {
    e.stopPropagation();
    const parts = descendantParts(node);
    const show = !parts.some((p) => p.visible);
    for (const p of parts) setPartVisible(p, show);
    afterVisibilityChange();
  });
  row.addEventListener('click', (e) => select(descendantParts(node), e.ctrlKey || e.metaKey || e.shiftKey));
  row.addEventListener('dblclick', () => { select(descendantParts(node), false); setView('zoom'); });

  li.appendChild(row);
  if (hasKids) {
    const ul = document.createElement('ul');
    for (const c of node.children) ul.appendChild(treeItem(c, depth + 1));
    li.appendChild(ul);
    if (collapsed) li.classList.add('collapsed');
  }
  return li;
}

function setCollapsed(node, collapsed) {
  node.li.classList.toggle('collapsed', collapsed);
  const t = node.row.querySelector('.twist');
  if (node.children.length) t.innerHTML = icon(collapsed ? 'chevron-right' : 'chevron-down');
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
    node.row.querySelector('.vis .ic').style.setProperty('--i', `url(vendor/icons/${anyVisible ? 'eye' : 'eye-off'}.svg)`);
    node.row.classList.toggle('selected', parts.length > 0 && parts.every((p) => selected.has(p)));
  });
}

function revealInTree(part) {
  const node = part.nodes[part.nodes.length - 1];
  if (!node) return;
  forEachNode(model.tree, (n) => {
    if (n !== node && n.children.length && descendantParts(n).includes(part) && n.li.classList.contains('collapsed')) {
      setCollapsed(n, false);
    }
  });
  node.row.scrollIntoView({ block: 'nearest' });
}

$('tree-search').addEventListener('input', (e) => {
  if (!model) return;
  const q = e.target.value.trim().toLowerCase();
  const visit = (node) => {
    let match = !q || (node.name || '').toLowerCase().includes(q);
    for (const c of node.children) if (visit(c)) match = true;
    node.li.classList.toggle('filtered-out', !match);
    if (q && match && node.children.length) setCollapsed(node, false);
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
  updateStatus();
  requestRender();
}

function select(parts, add) {
  if (!add) selected.clear();
  const all = parts.length > 0 && parts.every((p) => selected.has(p));
  for (const p of parts) {
    if (add && all) selected.delete(p);
    else selected.add(p);
  }
  if (model) {
    for (const p of model.parts) {
      // Selected parts are painted in the selection colour, as in the desktop app.
      const c = selected.has(p) ? SELECT_COLOR : p.color;
      p.face.material.color.copy(c);
      p.backMaterial.color.copy(c);
    }
  }
  if (parts.length === 1 && selected.has(parts[0])) revealInTree(parts[0]);
  updateTreeRows();
  showInspector();
  updateStatus();
  requestRender();
}

document.querySelector('[data-action="show-all"]').addEventListener('click', () => {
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

// ---------------------------------------------------------------- inspector and status bar

const fmt = (v) => v.toFixed(3);
const vec = (v) => `${fmt(v.x)}, ${fmt(v.y)}, ${fmt(v.z)}`;

function partStats(p) {
  if (p.stats) return p.stats;
  const pos = p.geometry.attributes.position;
  const idx = p.geometry.index;
  const n = idx ? idx.count : pos.count;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  const ab = new THREE.Vector3(), ac = new THREE.Vector3(), bc = new THREE.Vector3();
  const centroid = new THREE.Vector3();
  let area = 0, volume = 0;
  for (let i = 0; i < n; i += 3) {
    a.fromBufferAttribute(pos, idx ? idx.getX(i) : i);
    b.fromBufferAttribute(pos, idx ? idx.getX(i + 1) : i + 1);
    c.fromBufferAttribute(pos, idx ? idx.getX(i + 2) : i + 2);
    ab.subVectors(b, a); ac.subVectors(c, a);
    area += ab.cross(ac).length() / 2;
    const v = a.dot(bc.crossVectors(b, c)) / 6; // signed volume of the tetrahedron with the origin
    volume += v;
    centroid.x += v * (a.x + b.x + c.x) / 4;
    centroid.y += v * (a.y + b.y + c.y) / 4;
    centroid.z += v * (a.z + b.z + c.z) / 4;
  }
  p.stats = { area, volume, centroid };
  return p.stats;
}

function group(title, rows, note) {
  const g = document.createElement('div');
  g.className = 'group';
  g.innerHTML = `<button class="group-head">${icon('chevron-down')}<span></span></button><dl class="props"></dl>`;
  g.querySelector('span').textContent = title;
  const dl = g.querySelector('dl');
  for (const [k, v] of rows) {
    const dt = document.createElement('dt');
    dt.textContent = k;
    const dd = document.createElement('dd');
    dd.textContent = v;
    dl.append(dt, dd);
  }
  if (note) {
    const p = document.createElement('p');
    p.className = 'hint';
    p.textContent = note;
    g.appendChild(p);
  }
  g.querySelector('.group-head').addEventListener('click', () => {
    g.classList.toggle('collapsed');
    g.querySelector('.group-head .ic').style.setProperty('--i', `url(vendor/icons/${g.classList.contains('collapsed') ? 'chevron-right' : 'chevron-down'}.svg)`);
  });
  return g;
}

function sizeRows(box, u) {
  const s = box.getSize(new THREE.Vector3());
  return [['X', `${fmt(s.x)} ${u}`], ['Y', `${fmt(s.y)} ${u}`], ['Z', `${fmt(s.z)} ${u}`],
    ['Min', `${vec(box.min)} ${u}`], ['Max', `${vec(box.max)} ${u}`]];
}

function showInspector() {
  const body = $('insp-body');
  body.textContent = '';
  $('insp-actions').hidden = !selected.size;
  if (!model) {
    $('insp-title').textContent = t('Nothing open');
    $('insp-sub').textContent = '';
    body.innerHTML = `<p class="hint">${t('Open a file to see its size and properties here.')}</p>`;
    return;
  }
  const u = model.unit;
  const general = [[t('Source file'), model.name], [t('Format'), model.format], [t('File units'), model.isCad ? u : t('{0} (assumed)', u)]];
  if (!selected.size) {
    $('insp-title').textContent = model.name;
    $('insp-sub').textContent = t('Model · {0}', tn('parts', model.parts.length));
    body.append(
      group(t('General'), [...general, [t('Parts'), String(model.parts.length)], [t('Triangles'), model.triangles.toLocaleString(locale())]],
        model.isCad ? '' : t('Mesh files do not store units, so millimetres are assumed.')),
      group(t('Size'), sizeRows(model.box, u)),
    );
    return;
  }
  const parts = [...selected];
  const one = parts.length === 1;
  $('insp-title').textContent = one ? parts[0].name : tn('parts', parts.length);
  $('insp-sub').textContent = `${one ? t('Part') : t('Selection')} · ${model.name}`;
  const box = new THREE.Box3();
  let area = 0, volume = 0, faces = 0, triangles = 0;
  const centroid = new THREE.Vector3();
  for (const p of parts) {
    box.union(p.geometry.boundingBox);
    const s = partStats(p);
    area += s.area;
    volume += s.volume;
    centroid.add(s.centroid);
    faces += p.faces;
    triangles += p.triangles;
  }
  if (Math.abs(volume) > 1e-12) centroid.divideScalar(volume);
  else box.getCenter(centroid);
  const topology = [[t('Triangles'), triangles.toLocaleString(locale())]];
  if (model.isCad) topology.unshift([t('Faces'), String(faces)]);
  body.append(
    group(t('General'), general),
    group(t('Size'), sizeRows(box, u)),
    group(t('Mass properties'), [
      [t('Volume'), `${fmt(Math.abs(volume))} ${u}³`],
      [t('Surface area'), `${fmt(area)} ${u}²`],
      [t('Centre of mass'), `${vec(centroid)} ${u}`],
    ], t('Worked out from the displayed shape, so close but not exact. Volume is right only for closed parts.')),
    group(t('Topology'), topology),
  );
}

const DEFAULT_HINT = 'Left: rotate · Middle: pan · Wheel: zoom · Double-click: set rotation centre';

function updateStatus(hint) {
  const left = [];
  if (model) {
    left.push(model.unit, tn('parts', model.parts.length));
    const hidden = model.parts.filter((p) => !p.visible).length;
    if (hidden) left.push(tn('hidden', hidden));
    if (selected.size) left.push(tn('selected', selected.size));
  }
  $('status-left').textContent = left.join('  ·  ');
  $('status-right').textContent = hint || (measuring ? measureHint() : t(DEFAULT_HINT));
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

function toScreen(v) {
  const p = v.clone().project(camera);
  const rect = canvas.getBoundingClientRect();
  return { x: (p.x + 1) / 2 * rect.width, y: (1 - p.y) / 2 * rect.height, behind: p.z > 1 };
}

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
  return best ? { ...hit, point: best, snapped: true } : hit;
}

// ---------------------------------------------------------------- measuring

// Round markers like the desktop app's: an orange ring with a light centre.
function ringTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  g.beginPath(); g.arc(32, 32, 24, 0, Math.PI * 2);
  g.fillStyle = '#ffffff'; g.fill();
  g.lineWidth = 12; g.strokeStyle = '#ffa62b'; g.stroke();
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
const ring = ringTexture();
const pointMaterial = new THREE.PointsMaterial({ size: 12, sizeAttenuation: false, depthTest: false, map: ring, transparent: true });
const hoverMaterial = new THREE.PointsMaterial({ size: 12, sizeAttenuation: false, depthTest: false, map: ring, transparent: true, opacity: 0.7 });
const lineMaterial = new THREE.LineBasicMaterial({ color: MEASURE_COLOR, depthTest: false });

function marker(material) {
  const m = new THREE.Points(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3()]), material);
  m.visible = false;
  m.renderOrder = 1000;
  overlay.add(m);
  return m;
}
const hoverMarker = marker(hoverMaterial);
const firstMarker = marker(pointMaterial);

function measureHint() {
  return firstPoint
    ? t('Distance: click the second point (snaps to corners) · Esc: cancel')
    : t('Distance: click the first point (snaps to corners)');
}

function setMeasuring(on) {
  measuring = on;
  firstPoint = null;
  firstMarker.visible = false;
  hoverMarker.visible = false;
  $('tb-measure').classList.toggle('checked', on);
  $('tb-select').classList.toggle('checked', !on);
  canvas.style.cursor = on ? 'crosshair' : '';
  if (on) openPanel('measure');
  updateRailBadges();
  updateStatus();
  requestRender();
}

function addMeasurement(a, b) {
  const geometry = new THREE.BufferGeometry().setFromPoints([a, b]);
  const line = new THREE.Line(geometry, lineMaterial);
  const points = new THREE.Points(geometry, pointMaterial);
  line.renderOrder = 999;
  points.renderOrder = 1000;
  overlay.add(line, points);
  const d = b.clone().sub(a);
  const label = document.createElement('div');
  label.className = 'label';
  label.innerHTML = '<div></div><div></div>';
  $('labels').appendChild(label);
  const m = { a: a.clone(), b: b.clone(), d, number: ++measureCount, line, points, label };
  measurements.push(m);
  writeLabel(m);
  renderMeasureList();
  requestRender();
}

const measureName = (m) => t('Distance {0}', m.number);

function writeLabel(m) {
  const d = m.d;
  m.label.children[0].textContent = `${measureName(m)}: ${fmt(d.length())} ${model.unit}`;
  m.label.children[1].textContent = `dX ${fmt(d.x)} · dY ${fmt(d.y)} · dZ ${fmt(d.z)} ${model.unit}`;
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
  measureCount = 0;
}

function renderMeasureList() {
  const list = $('measure-list');
  list.textContent = '';
  if (!measurements.length) list.innerHTML = `<p class="hint">${t('No measurements yet.')}</p>`;
  for (const m of measurements) {
    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `<div class="name"><span></span><button class="icon-btn small" title="${t('Remove')}">${icon('trash-2')}</button></div>
      <div class="value"></div><div class="delta"></div>`;
    card.querySelector('.name span').textContent = measureName(m);
    card.querySelector('.value').textContent = `${fmt(m.d.length())} ${model.unit}`;
    card.querySelector('.delta').textContent = `dX ${fmt(m.d.x)} · dY ${fmt(m.d.y)} · dZ ${fmt(m.d.z)} ${model.unit}`;
    card.querySelector('button').addEventListener('click', () => removeMeasurement(m));
    list.appendChild(card);
  }
  $('btn-measure-clear').hidden = measurements.length === 0;
}

function updateLabels() {
  for (const m of measurements) {
    const s = toScreen(m.a.clone().add(m.b).multiplyScalar(0.5));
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
  } else {
    addMeasurement(firstPoint, hit.point);
    firstPoint = null;
    firstMarker.visible = false;
  }
  updateStatus();
  requestRender();
}

let hoverQueued = null;
function measureHover(clientX, clientY) {
  const first = !hoverQueued;
  hoverQueued = [clientX, clientY];
  if (!first) return;
  requestAnimationFrame(() => {
    const [x, y] = hoverQueued;
    hoverQueued = null;
    if (!measuring) return;
    const hit = snap(pick(x, y), x, y);
    hoverMarker.visible = !!hit;
    if (hit) hoverMarker.geometry.setFromPoints([hit.point]);
    requestRender();
  });
}

$('btn-measure-clear').addEventListener('click', clearMeasurements);

// ---------------------------------------------------------------- section view

function applySection() {
  const on = section.on && !!model;
  const planes = on ? [section.plane] : null;
  planeOutline.visible = on && section.outline;
  if (model) {
    const i = { x: 0, y: 1, z: 2 }[section.axis];
    const min = model.box.min, max = model.box.max;
    const lo = min.getComponent(i), hi = max.getComponent(i);
    const pad = (hi - lo) * 0.01;
    const value = lo - pad + (hi - lo + 2 * pad) * section.t;
    const n = new THREE.Vector3();
    n.setComponent(i, section.flip ? 1 : -1);
    section.plane.set(n, section.flip ? -value : value);
    $('section-value').textContent = `${fmt(value)} ${model.unit}`;
    $('section-name').textContent = t('{0} plane', section.axis.toUpperCase());
    // Orange outline of the plane, a little larger than the model.
    const m = model.radius * 0.15;
    const [j, k] = [0, 1, 2].filter((x) => x !== i);
    const corners = [[min, min], [max, min], [max, max], [min, max]].map(([u, v]) => {
      const p = new THREE.Vector3();
      p.setComponent(i, value);
      p.setComponent(j, u.getComponent(j) + (u === min ? -m : m));
      p.setComponent(k, v.getComponent(k) + (v === min ? -m : m));
      return p;
    });
    planeOutline.geometry.setFromPoints(corners);
    for (const p of model.parts) {
      p.face.material.clippingPlanes = planes;
      p.backMaterial.clippingPlanes = planes;
      p.back.material = on ? capMaterial : p.backMaterial;
    }
  }
  capMaterial.clippingPlanes = planes;
  edgeMaterial.clippingPlanes = planes;
  $('section-card').hidden = !on;
  for (const b of $('section-axis').querySelectorAll('button')) b.classList.toggle('active', on && b.dataset.axis === section.axis);
  $('section-show').classList.toggle('checked', section.outline);
  updateRailBadges();
  requestRender();
}

for (const b of $('section-axis').querySelectorAll('button')) {
  b.addEventListener('click', () => {
    if (!model) { toast(t('Open a model first.')); return; }
    section.axis = b.dataset.axis;
    section.on = true;
    section.t = 0.5;
    // Keep the half away from the camera, so the cut faces you.
    const i = { x: 0, y: 1, z: 2 }[section.axis];
    section.flip = camera.position.getComponent(i) < model.center.getComponent(i);
    $('section-pos').value = 500;
    applySection();
  });
}
$('section-pos').addEventListener('input', (e) => { section.t = e.target.value / 1000; applySection(); });
$('section-flip').addEventListener('click', () => { section.flip = !section.flip; applySection(); });
$('section-show').addEventListener('click', () => { section.outline = !section.outline; applySection(); });
$('section-remove').addEventListener('click', () => { section.on = false; applySection(); });

// ---------------------------------------------------------------- exploded view

function applyExplode() {
  const value = Number($('explode').value);
  $('explode-value').textContent = `${value} %`;
  if (model) {
    const k = (value / 100) * 1.5;
    for (const p of model.parts) p.group.position.copy(p.center).sub(model.center).multiplyScalar(k);
  }
  updateRailBadges();
  requestRender();
}
$('explode').addEventListener('input', applyExplode);
$('explode-reset').addEventListener('click', () => { $('explode').value = 0; applyExplode(); });

// ---------------------------------------------------------------- screenshot

function screenshot(transparent) {
  if (!model) return;
  const outline = planeOutline.visible;
  planeOutline.visible = false;
  renderer.render(scene, camera);
  planeOutline.visible = outline;
  const w = canvas.width, h = canvas.height;
  const out = document.createElement('canvas');
  out.width = w; out.height = h;
  const ctx = out.getContext('2d');
  if (!transparent) {
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, '#2A2F3A');
    g.addColorStop(1, '#15171C');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  }
  ctx.drawImage(canvas, 0, 0);
  // Measurement labels are HTML on the page, so draw them into the picture too.
  const ratio = w / canvas.clientWidth;
  ctx.font = `${13 * ratio}px Inter, system-ui, sans-serif`;
  ctx.textBaseline = 'top';
  for (const m of measurements) {
    const s = toScreen(m.a.clone().add(m.b).multiplyScalar(0.5));
    if (s.behind) continue;
    const lines = [...m.label.children].map((d) => d.textContent);
    const lh = 16 * ratio, pad = 4 * ratio;
    const tw = Math.max(...lines.map((t) => ctx.measureText(t).width)) + 2 * pad;
    const x = s.x * ratio, y = s.y * ratio;
    ctx.fillStyle = 'rgba(37,41,51,0.9)';
    ctx.fillRect(x, y, tw, lines.length * lh + ratio * 2);
    ctx.fillStyle = '#FFA62B';
    lines.forEach((t, i) => ctx.fillText(t, x + pad, y + ratio + i * lh));
  }
  out.toBlob((blob) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = model.name.replace(/\.[^.]+$/, '') + '.png';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    toast(t('Screenshot saved to your downloads.'));
  }, 'image/png');
}

// ---------------------------------------------------------------- small helpers

let toastTimer = 0;
function toast(text, isError) {
  const t = $('toast');
  t.textContent = text;
  t.classList.toggle('error', !!isError);
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, isError ? 8000 : 3000);
}
function showBusy(text) { $('busy-text').textContent = text; $('busy').hidden = false; }
function hideBusy() { $('busy').hidden = true; }

// ---------------------------------------------------------------- floating toolbar

$('tb-select').addEventListener('click', () => setMeasuring(false));
$('tb-fit').addEventListener('click', () => setView(null));
$('tb-measure').addEventListener('click', () => setMeasuring(!measuring));
$('tb-section').addEventListener('click', () => togglePanel('section'));
$('tb-zoom').addEventListener('click', () => setView(selected.size ? 'zoom' : null));
$('tb-screenshot').addEventListener('click', (e) => screenshot(e.shiftKey));
$('tb-display').addEventListener('click', () => {
  edgesOn = !edgesOn;
  $('tb-display-icon').style.setProperty('--i', `url(vendor/icons/${edgesOn ? 'cuboid' : 'box'}.svg)`);
  $('tb-display').title = edgesOn ? t('Display: shaded with edges') : t('Display: shaded');
  if (model) {
    for (const p of model.parts) if (p.edges) p.edges.visible = edgesOn;
    if (edgesOn) buildEdges();
  }
  requestRender();
});
$('tb-views').addEventListener('click', (e) => {
  e.stopPropagation();
  $('views-menu').hidden = !$('views-menu').hidden;
});
for (const b of $('views-menu').querySelectorAll('button')) {
  b.addEventListener('click', () => { setView(b.dataset.view); $('views-menu').hidden = true; });
}
window.addEventListener('click', () => { $('views-menu').hidden = true; });

// ---------------------------------------------------------------- files

for (const id of ['file-input', 'file-input-2']) {
  $(id).addEventListener('change', (e) => {
    openFile(e.target.files[0]);
    e.target.value = '';
  });
}
$('btn-close').addEventListener('click', clearModel);

$('btn-sample').addEventListener('click', async () => {
  showBusy(t('Loading the sample…'));
  try {
    const res = await fetch('vendor/sample/assembly.step');
    if (!res.ok) throw new Error(t('the sample is missing'));
    await openBuffer('assembly.step', await res.arrayBuffer());
  } catch (err) {
    hideBusy();
    toast(t('Could not load the sample: {0}', err.message), true);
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

// ---------------------------------------------------------------- mouse and keyboard in the 3D view

// Click (not drag): select a part, or place a measuring point.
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
// Double-click: rotate around the point under the cursor, as in the desktop app.
canvas.addEventListener('dblclick', (e) => {
  if (measuring || !model) return;
  const hit = pick(e.clientX, e.clientY);
  if (hit) {
    controls.target.copy(hit.point);
    controls.update();
    requestRender();
  }
});

window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') {
    e.preventDefault();
    $('file-input').click();
    return;
  }
  if (e.target instanceof HTMLInputElement && !['range', 'checkbox'].includes(e.target.type)) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === 'Escape') {
    if (measuring && firstPoint) { firstPoint = null; firstMarker.visible = false; updateStatus(); requestRender(); }
    else if (measuring) setMeasuring(false);
    else select([], false);
  } else if (e.key === 'f' || e.key === 'F') {
    setView(null);
  } else if ((e.key === 'm' || e.key === 'M') && model) {
    setMeasuring(!measuring);
  }
});

// ---------------------------------------------------------------- language

// The links back to oko3d.com go to the page in the same language.
function languageLinks() {
  const home = lang === 'en' ? '../' : `../${lang}/`;
  $('home-link').href = home;
  $('licences-link').href = `${home}licenses.html`;
  for (const b of $('lang-switch').querySelectorAll('button')) {
    b.setAttribute('aria-pressed', String(b.dataset.lang === lang));
  }
}

function applyLanguage() {
  translatePage();
  fillDesktopPanels();
  languageLinks();
  for (const m of measurements) writeLabel(m);
  renderMeasureList();
  if (model) {
    applySection();
    for (const v of $('tree').querySelectorAll('.vis')) v.title = t('Show or hide');
  } else {
    $('tree').innerHTML = `<p class="hint">${t('No model open.')}</p>`;
  }
  $('tb-display').title = edgesOn ? t('Display: shaded with edges') : t('Display: shaded');
  showInspector();
  updateStatus();
}

for (const l of LANGUAGES) {
  const b = document.createElement('button');
  b.dataset.lang = l.code;
  b.textContent = l.label;
  b.title = l.name;
  b.lang = l.code;
  b.addEventListener('click', () => {
    if (l.code === lang) return;
    setLanguage(l.code);
    applyLanguage();
  });
  $('lang-switch').appendChild(b);
}

// ---------------------------------------------------------------- start

translatePage();
fillDesktopPanels();
languageLinks();
openPanel('model');
showInspector();
updateStatus();
loop();
