#!/bin/sh
# Copies the few library files the viewer needs from node_modules into vendor/.
# Run "npm ci" in this folder first. The website workflow runs both for you.
set -e
cd "$(dirname "$0")"
T=node_modules/three
O=node_modules/occt-import-js/dist
rm -rf vendor
mkdir -p vendor/three/build vendor/occt \
  vendor/three/examples/jsm/controls vendor/three/examples/jsm/loaders \
  vendor/three/examples/jsm/utils vendor/three/examples/jsm/libs
cp $T/LICENSE vendor/three/
cp $T/build/three.module.js $T/build/three.core.js vendor/three/build/
cp $T/examples/jsm/controls/OrbitControls.js vendor/three/examples/jsm/controls/
for f in STLLoader OBJLoader GLTFLoader PLYLoader 3MFLoader; do
  cp $T/examples/jsm/loaders/$f.js vendor/three/examples/jsm/loaders/
done
cp $T/examples/jsm/utils/BufferGeometryUtils.js $T/examples/jsm/utils/SkeletonUtils.js vendor/three/examples/jsm/utils/
cp $T/examples/jsm/libs/fflate.module.js vendor/three/examples/jsm/libs/
cp $O/occt-import-js.js $O/occt-import-js.wasm $O/license.occt-import-js.txt $O/license.occt.txt vendor/occt/
# The interface icons of the desktop app (Lucide, ISC licence).
cp -r ../../assets/ui-icons vendor/icons
# The sample model is the small test assembly of the desktop app.
mkdir -p vendor/sample
cp ../../tests/data/assembly.step vendor/sample/
echo "vendor/ is ready"
