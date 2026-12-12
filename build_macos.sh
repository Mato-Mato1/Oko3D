#!/usr/bin/env bash
# Builds Oko3D for macOS:  dist/Oko3D.app, packed in dist/Oko3D.dmg
#
#   conda activate oko3d
#   ./build_macos.sh
#
# Needs a Mac (macOS 12 or newer) with the oko3d conda environment (environment.yml).
# The app is built for the processor of the Mac it is built on (Apple silicon or Intel).
# Without an Apple developer certificate the app is only "ad-hoc" signed: macOS shows
# a security warning on the first start (see README, "Installing on macOS").
set -euo pipefail
cd "$(dirname "$0")"

echo "[1/4] Checking the Python environment ..."
if ! python -c "import OCC, PySide6, PyInstaller, oko3d" >/dev/null 2>&1; then
    echo "ERROR: the oko3d environment is not active. Run:  conda activate oko3d" >&2
    exit 1
fi
eval "$(python -c 'from oko3d.app_info import APP_ID, APP_NAME, APP_VERSION; print(f"APP_ID={APP_ID}; APP_NAME={APP_NAME}; APP_VERSION={APP_VERSION}")')"
echo "      $APP_NAME $APP_VERSION"

echo "[2/4] Checking the icon files ..."
python tools/rename_icons.py
if [ ! -f "assets/icon/$APP_ID.icns" ]; then
    echo "ERROR: assets/icon/$APP_ID.icns is missing. Put the icon files into assets/icon." >&2
    exit 1
fi

echo "[3/4] Building dist/$APP_NAME.app with PyInstaller ..."
python -m PyInstaller --noconfirm --clean oko3d.spec
APP="dist/$APP_NAME.app"
if [ ! -d "$APP" ]; then
    echo "ERROR: $APP was not created." >&2
    exit 1
fi
# Ad-hoc signature: required for Apple silicon, no developer certificate needed.
codesign --force --deep --sign - "$APP"

echo "[4/4] Packing dist/$APP_NAME.dmg ..."
STAGE="build/dmg"
rm -rf "$STAGE" "dist/$APP_NAME.dmg"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"   # drag the app onto this link to install
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -ov -format UDZO "dist/$APP_NAME.dmg"

echo
echo "Done. The disk image is:  $(pwd)/dist/$APP_NAME.dmg"
echo "Open it and drag $APP_NAME onto the Applications folder."
