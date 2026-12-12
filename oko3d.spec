# PyInstaller build description for Oko3D (folder mode, "--onedir").
#
# Used by build_windows.bat, build_macos.sh and build_linux.sh:
#     pyinstaller --noconfirm --clean oko3d.spec
# The result is dist/Oko3D/ (Windows, Linux) or dist/Oko3D.app (macOS).
#
# Folder mode keeps every library as a separate file next to the program. That starts
# faster than a single-file build and keeps the LGPL libraries (Qt, OpenCASCADE)
# replaceable, as their licence requires.

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH)
ICON_DIR = ROOT / "assets" / "icon"
sys.path.insert(0, str(ROOT))
from oko3d.app_info import APP_ID, APP_NAME, APP_TAGLINE, APP_VERSION, BUNDLE_ID, EXE_NAME, ORG_NAME  # noqa: E402

# Icon files that still have the program's earlier name get their new names first.
from tools.rename_icons import rename_icons  # noqa: E402

rename_icons(ICON_DIR)

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

datas = [
    (str(ROOT / "assets" / "icon"), "assets/icon"),
    (str(ROOT / "assets" / "ui-icons"), "assets/ui-icons"),
    (str(ROOT / "assets" / "fonts"), "assets/fonts"),
    (str(ROOT / "oko3d" / "resources"), "oko3d/resources"),
    (str(ROOT / "LICENSE"), "."),
]

hiddenimports = [
    # pythonocc chooses its Qt binding at run time
    "OCC.Display.backend",
    "OCC.Display.qtDisplay",
    "OCC.Display.OCCViewer",
    # background jobs are started by module name in a separate process
    *collect_submodules("oko3d.core"),
    *collect_submodules("oko3d.ui"),
    # optional formats and helpers that are imported inside functions
    "trimesh.exchange.threemf",
    "trimesh.exchange.gltf",
    "trimesh.exchange.ply",
    "trimesh.exchange.obj",
    "trimesh.exchange.off",
    "trimesh.exchange.stl",
    "manifold3d",
    "openpyxl",
    "ezdxf",
    "scipy.spatial",
    "scipy.sparse.csgraph",
    "networkx",
    "lxml.etree",
    "PySide6.QtPrintSupport",  # File > Print View
]

excludes = [
    # GPL libraries that are not used (see THIRD_PARTY_NOTICES.md)
    "readline",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    # large modules that are not used
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtBluetooth",
    "PySide6.QtPdf",
    "tkinter",
    "matplotlib",
    "IPython",
    "pytest",
    "pytestqt",
    "PyInstaller",
]

a = Analysis(
    [str(ROOT / "oko3d" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

# Leave out the GNU readline library even if a dependency pulls it in.
a.binaries = [b for b in a.binaries if "libreadline" not in Path(b[0]).name.lower()]

pyz = PYZ(a.pure)

icon = None
if IS_WIN and (ICON_DIR / f"{APP_ID}.ico").exists():
    icon = str(ICON_DIR / f"{APP_ID}.ico")
elif IS_MAC and (ICON_DIR / f"{APP_ID}.icns").exists():
    icon = str(ICON_DIR / f"{APP_ID}.icns")

version_file = None
if IS_WIN:
    # Version details shown in Explorer (right-click > Properties > Details).
    numbers = tuple(int(n) for n in APP_VERSION.split(".")) + (0,)
    version_path = ROOT / "build" / "version_info.txt"
    version_path.parent.mkdir(parents=True, exist_ok=True)
    version_path.write_text(
        f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}),
  kids=[
    StringFileInfo([StringTable("040904B0", [
      StringStruct("CompanyName", "{ORG_NAME}"),
      StringStruct("FileDescription", "{APP_NAME} – {APP_TAGLINE}"),
      StringStruct("FileVersion", "{APP_VERSION}"),
      StringStruct("InternalName", "{EXE_NAME}"),
      StringStruct("LegalCopyright", "MIT licence"),
      StringStruct("OriginalFilename", "{EXE_NAME}.exe"),
      StringStruct("ProductName", "{APP_NAME}"),
      StringStruct("ProductVersion", "{APP_VERSION}")])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])
  ]
)
""",
        encoding="utf-8",
    )
    version_file = str(version_path)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=EXE_NAME,
    icon=icon,
    version=version_file,
    console=False,  # a window program: no black console window
    upx=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name=EXE_NAME, upx=False)

if IS_MAC:
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=icon,
        bundle_identifier=BUNDLE_ID,
        version=APP_VERSION,
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": f"{APP_NAME} model",
                    "CFBundleTypeRole": "Viewer",
                    "LSHandlerRank": "Alternate",
                    "CFBundleTypeExtensions": [
                        "step", "stp", "iges", "igs", "brep", "stl", "obj",
                        "ply", "3mf", "gltf", "glb", "off", "dxf",
                    ],
                }
            ],
        },
    )
