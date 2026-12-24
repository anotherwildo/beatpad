# PyInstaller spec for BeatPad on macOS (BeatPad.app) and Windows (BeatPad\BeatPad.exe).
# Built by .github/workflows/desktop.yml:  pyinstaller packaging/desktop/BeatPad.spec
import os
import re
import sys

root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
version = re.search(r'^version = "([^"]+)"', open(os.path.join(root, "pyproject.toml"),
                                                  encoding="utf-8").read(), re.M).group(1)
mac = sys.platform == "darwin"
icon = os.path.join(root, "build", "BeatPad.icns" if mac else "BeatPad.ico")

a = Analysis(
    [os.path.join(SPECPATH, "beatpad-app.py")],
    pathex=[root],
    datas=[(os.path.join(root, "beatpad", "icons"), "beatpad/icons"),
           (os.path.join(root, "beatpad", "support"), "beatpad/support"),
           (os.path.join(root, "README.md"), "beatpad/help")],       # the tutor's manual
    # PySide6.QtSvg: Qt needs it to show the SVG icon
    hiddenimports=["rtmidi", "sounddevice", "PySide6.QtSvg", "beatpad.midi_portable"],
    excludes=["tkinter", "alsa_midi", "PIL", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Ouroboros BeatPad", console=False,
          icon=icon if os.path.exists(icon) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="Ouroboros BeatPad")
if mac:
    app = BUNDLE(
        coll,
        name="Ouroboros BeatPad.app",
        icon=icon if os.path.exists(icon) else None,
        bundle_identifier="net.williammaitland.beatpad",
        version=version,
        info_plist={
            "CFBundleName": "Ouroboros BeatPad",
            "CFBundleDisplayName": "Ouroboros BeatPad",
            "CFBundleShortVersionString": version,
            "CFBundleVersion": version,
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.music",
        },
    )
