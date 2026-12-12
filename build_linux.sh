#!/usr/bin/env bash
# Builds the Oko3D AppImage for Linux:  dist/Oko3D.AppImage
#
#   conda activate oko3d
#   ./build_linux.sh
#
# Needs the oko3d conda environment (environment.yml) and an internet connection the
# first time (appimagetool is downloaded into build/). Run it on Linux (x86_64).
set -euo pipefail
cd "$(dirname "$0")"

APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"

echo "[1/5] Checking the Python environment ..."
if ! python -c "import OCC, PySide6, PyInstaller, oko3d" >/dev/null 2>&1; then
    echo "ERROR: the oko3d environment is not active. Run:  conda activate oko3d" >&2
    exit 1
fi
eval "$(python - <<'PY'
from oko3d.app_info import APP_ID, APP_NAME, APP_TAGLINE, APP_VERSION, EXE_NAME
print(f'APP_ID="{APP_ID}"; APP_NAME="{APP_NAME}"; APP_VERSION="{APP_VERSION}"; EXE_NAME="{EXE_NAME}"')
print(f'APP_TAGLINE="{APP_TAGLINE}"')
PY
)"
echo "      $APP_NAME $APP_VERSION"

echo "[2/5] Checking the icon files ..."
python tools/rename_icons.py
if [ ! -f "assets/icon/$APP_ID.png" ]; then
    echo "ERROR: assets/icon/$APP_ID.png is missing. Put the icon files into assets/icon." >&2
    exit 1
fi

echo "[3/5] Building the program folder dist/$EXE_NAME with PyInstaller ..."
python -m PyInstaller --noconfirm --clean oko3d.spec

echo "[4/5] Preparing the AppImage folder ..."
APPDIR="build/$APP_NAME.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/512x512/apps"
cp -a "dist/$EXE_NAME" "$APPDIR/usr/lib/$APP_ID"
cp "assets/icon/$APP_ID.png" "$APPDIR/usr/share/icons/hicolor/512x512/apps/$APP_ID.png"
cp "assets/icon/$APP_ID.png" "$APPDIR/$APP_ID.png"
cat > "$APPDIR/$APP_ID.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=$APP_NAME
GenericName=3D CAD viewer
Comment=$APP_TAGLINE
Exec=$EXE_NAME %F
Icon=$APP_ID
Terminal=false
Categories=Graphics;Engineering;3DGraphics;Viewer;
MimeType=model/step;model/iges;model/stl;model/obj;model/3mf;model/gltf+json;model/gltf-binary;application/sla;image/vnd.dxf;
Keywords=CAD;STEP;STL;IGES;3D;measure;compare;
StartupWMClass=$EXE_NAME
DESKTOP
cp "$APPDIR/$APP_ID.desktop" "$APPDIR/usr/share/applications/$APP_ID.desktop"
cat > "$APPDIR/AppRun" <<APPRUN
#!/bin/sh
HERE="\$(dirname "\$(readlink -f "\$0")")"
exec "\$HERE/usr/lib/$APP_ID/$EXE_NAME" "\$@"
APPRUN
chmod +x "$APPDIR/AppRun"

echo "[5/5] Packing dist/$APP_NAME.AppImage ..."
TOOL="build/appimagetool-x86_64.AppImage"
if [ ! -x "$TOOL" ]; then
    mkdir -p build
    curl -fL --retry 3 -o "$TOOL" "$APPIMAGETOOL_URL"
    chmod +x "$TOOL"
fi
# APPIMAGE_EXTRACT_AND_RUN lets the tool run without FUSE (e.g. in containers).
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "dist/$APP_NAME.AppImage"

echo
echo "Done. The program is:  $(pwd)/dist/$APP_NAME.AppImage"
echo "Make it executable once (chmod +x) and double-click it, or run it from a terminal."
