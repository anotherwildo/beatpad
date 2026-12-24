"""Starts BeatPad in the packaged macOS and Windows apps."""
import sys


def selftest() -> int:
    """`BeatPad --selftest`: check that everything BeatPad needs is in the package
    (the build runs this; it needs no sound card, MIDI gear or screen)."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import rtmidi
    import sounddevice
    from PySide6.QtWidgets import QApplication
    from beatpad import __version__, gui, midi_portable, tutor
    from beatpad.model import starter_project
    from beatpad.support import IMAGE
    import tempfile
    from pathlib import Path
    gui.AUTOSAVE = Path(tempfile.mkdtemp()) / "autosave.beatpad"    # leave the real one alone
    app = QApplication([])
    icon = gui.app_icon().pixmap(64, 64)
    win = gui.MainWindow(starter_project())
    win.show()
    app.processEvents()
    win.engine.play()
    loud = max(float(abs(win.engine.render(1024)).max()) for _ in range(20))
    win.engine.stop()
    checks = {"icon": not icon.isNull() and icon.toImage().pixelColor(14, 14).alpha() > 0,
              "support image": IMAGE.is_file(),
              "manual": bool(tutor.find_docs("beatpad", "beatpad")),
              "sound": loud > 0.01,
              "PortAudio": bool(sounddevice.get_portaudio_version()[1]),
              "RtMidi": bool(rtmidi.get_compiled_api()) and bool(midi_portable.Midi)}
    win.close()
    bad = [k for k, ok in checks.items() if not ok]
    text = f"BeatPad {__version__}: " + (f"FAILED: {', '.join(bad)}" if bad else "all good")
    if sys.stdout:
        print(text, flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from beatpad.gui import main
    sys.exit(main())
