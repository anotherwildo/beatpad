"""Starts BeatPad in the packaged macOS and Windows apps."""
import sys


def selftest() -> int:
    """`BeatPad --selftest [log file]`: check that everything BeatPad needs is in the
    package (the build runs this; it needs no sound card, MIDI gear or screen).
    A Windows app has no console, so what it finds can go in a file."""
    import faulthandler
    import os
    log = open(sys.argv[2], "w", encoding="utf-8", buffering=1) if len(sys.argv) > 2 else sys.stdout
    if log:
        faulthandler.enable(log)

    def say(text):
        if log:
            print(text, file=log, flush=True)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import rtmidi
    import sounddevice
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QApplication
    from beatpad import __version__, gui, midi_portable, tutor
    from beatpad.model import starter_project
    from beatpad.support import IMAGE
    import tempfile
    from pathlib import Path
    gui.AUTOSAVE = Path(tempfile.mkdtemp()) / "autosave.beatpad"    # leave the real one alone
    qInstallMessageHandler(lambda _kind, _where, text: say(f"Qt: {text}"))
    app = QApplication([])
    say("Qt started")
    icon = gui.app_icon().pixmap(64, 64)
    win = gui.MainWindow(starter_project())
    win.show()
    app.processEvents()
    say("window made")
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
    win._tutor.stop()
    bad = [k for k, ok in checks.items() if not ok]
    text = f"Ouroboros BeatPad {__version__}: " + (f"FAILED: {', '.join(bad)}" if bad else "all good")
    say(text)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from beatpad.gui import main
    sys.exit(main())
