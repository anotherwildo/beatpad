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
    if sys.platform == "win32":
        from beatpad import audio
        checks["PortAudio with ASIO"] = any(a["name"] == "ASIO" for a in audio._sounddevice(asio=True).query_hostapis())
        if "--asio" in sys.argv:        # play through this driver, then Windows audio, then it again
            name = sys.argv[sys.argv.index("--asio") + 1]
            audio.save_prefs = lambda _prefs: None
            out = audio.Audio(win.engine, prefs={"asio": "", "block": 0, "output": 0})
            import time

            def plays(what):
                n = [0]
                real = win.engine.render
                win.engine.render = lambda frames: (n.__setitem__(0, n[0] + 1), real(frames))[1]
                time.sleep(1.0)
                win.engine.render = real
                say(f"{what}: {n[0]} blocks in a second, {out.latency_ms:.1f} ms, asio {out.asio!r}, "
                    f"{out.outputs} outputs, problem {out.problem!r}, error {out.error!r}")
                return n[0] > 20
            say(f"drivers: {audio.asio_drivers()}")
            win.engine.play()
            out.choose(asio=name)
            checks["plays through ASIO"] = plays("ASIO") and out.asio == name
            out.choose(output=2)
            checks["other outputs"] = plays("outputs 3 and 4") and out.asio == name
            out.choose(asio="Not A Driver")
            checks["a missing driver"] = not out.asio and "Not A Driver" in out.problem
            out.choose(asio="")
            checks["leaves ASIO"] = not out.asio and not out.problem
            out.choose(asio=name)
            checks["and comes back"] = plays("again") and out.asio == name
            out.close()
            win.engine.stop()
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
