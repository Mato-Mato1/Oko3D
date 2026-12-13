// Reads STEP, IGES and BREP files with OpenCascade (occt-import-js, compiled to
// WebAssembly). It runs in a worker so the page stays responsive while a big
// file is read. Everything happens in the browser: the file is not uploaded.
importScripts('../vendor/occt/occt-import-js.js');

let occtPromise = null;

function getOcct() {
  if (!occtPromise) {
    occtPromise = occtimportjs({
      locateFile: (path) => '../vendor/occt/' + path,
    });
  }
  return occtPromise;
}

onmessage = async (ev) => {
  const { id, format, buffer } = ev.data;
  try {
    const occt = await getOcct();
    const params = {
      linearUnit: 'millimeter',
      linearDeflectionType: 'bounding_box_ratio',
      linearDeflection: 0.001,
      angularDeflection: 0.35,
    };
    const result = occt.ReadFile(format, new Uint8Array(buffer), params);
    if (!result || !result.success) {
      postMessage({ id, error: 'OpenCascade could not read this file.' });
      return;
    }
    // Turn the plain number arrays into typed arrays and hand them over
    // without copying.
    const transfer = [];
    const meshes = result.meshes.map((m) => {
      const position = new Float32Array(m.attributes.position.array);
      const normal = m.attributes.normal ? new Float32Array(m.attributes.normal.array) : null;
      const index = new Uint32Array(m.index.array);
      transfer.push(position.buffer, index.buffer);
      if (normal) transfer.push(normal.buffer);
      return { name: m.name, color: m.color || null, faces: m.brep_faces ? m.brep_faces.length : 0, position, normal, index };
    });
    const strip = (n) => ({
      name: n.name,
      meshes: n.meshes,
      children: n.children.map(strip),
    });
    postMessage({ id, root: strip(result.root), meshes }, transfer);
  } catch (err) {
    postMessage({ id, error: String(err && err.message ? err.message : err) });
  }
};
