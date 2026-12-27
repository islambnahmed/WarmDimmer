"""
Runs the real app on the real screen, checks what only a real system can tell,
and saves screenshots:  python tests/smoke.py OUT_FOLDER [language ...]

Settings go to a temporary folder, so yours are left alone.
"""
import os
import sys
import tempfile
import time
import traceback

out = os.path.abspath(sys.argv[1])
languages = sys.argv[2:] or ["en", "ar"]
os.makedirs(out, exist_ok=True)
home = tempfile.mkdtemp()
os.environ.update(HOME=home, APPDATA=home, XDG_CONFIG_HOME=home)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from PIL import ImageGrab  # noqa: E402

from warmdimmer import app as app_module, breaks, config, i18n  # noqa: E402
from warmdimmer.platforms import system  # noqa: E402

problems = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name, detail, flush=True)
    if not ok:
        problems.append(name)


def note(name, value):
    print("info  " + name, value, flush=True)


def settle(app, seconds=0.4):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update()
        time.sleep(0.01)


def screen():
    return (ImageGrab.grab(all_screens=True) if sys.platform == "win32" else
            ImageGrab.grab()).convert("RGB")


def shot(app, name, whole=False):
    settle(app)
    try:
        image = screen()
        if not whole:
            r = app.root
            k = image.width / r.winfo_screenwidth() if sys.platform == "darwin" else 1
            x, y = r.winfo_rootx(), r.winfo_rooty()
            image = image.crop([int(v * k) for v in (x, max(0, y - 32), x + r.winfo_width(),
                                                     y + r.winfo_height())])
            # A card's background has to be somewhere in a window that was drawn.
            if not drawn(app, image):
                image.save(os.path.join(out, name + "-BLANK.png"))
                settle(app, 1)
                note(name + " blank; after another second drawn:", drawn(app, screen()))
                check(name + " is drawn", False)
        image.save(os.path.join(out, name + ".png"))
        return image
    except Exception as e:
        note("no screenshot " + name, repr(e))


def drawn(app, image):
    # as it looks through the overlay, where the screen needs one
    alpha, tint = app.overlay._wanted(app.gamma.monitors[0].device)
    card = [c * (1 - alpha) + int(tint[i:i + 2], 16) * alpha
            for c, i in zip((0x1b, 0x1e, 0x26), (1, 3, 5))]
    small = image.resize((image.width // 4, image.height // 4), 0)
    data = small.tobytes()
    pixels = [data[i:i + 3] for i in range(0, len(data), 3)]
    near = sum(all(abs(a - b) < 9 for a, b in zip(p, card)) for p in pixels)
    return near > len(pixels) // 40


def brightness(image):
    return sum(image.convert("L").resize((64, 64)).tobytes()) / 4096


def press(*names):
    """Real key presses: the last name is the key, the others are held."""
    if sys.platform == "darwin":
        import subprocess
        code = {"left": 123, "esc": 53}[names[-1]]
        held = ", ".join({"ctrl": "control down", "alt": "option down"}[n] for n in names[:-1])
        done = subprocess.run(["osascript", "-e", f'tell application "System Events" to key code {code}'
                               + (f" using {{{held}}}" if held else "")],
                              capture_output=True, text=True, timeout=20)
        if done.returncode:
            note("cannot press keys here:", done.stderr.strip())
            return False
    elif sys.platform == "win32":
        import ctypes
        codes = [{"ctrl": 0x11, "alt": 0x12, "left": 0x25, "esc": 0x1B}[n] for n in names]
        for code in codes:
            ctypes.windll.user32.keybd_event(code, 0, 1 if code == 0x25 else 0, 0)
        for code in reversed(codes):
            ctypes.windll.user32.keybd_event(code, 0, 3 if code == 0x25 else 2, 0)
    else:
        from Xlib import X, XK, display
        from Xlib.ext import xtest
        d = display.Display()
        syms = {"ctrl": "Control_L", "alt": "Alt_L", "left": "comma", "esc": "Escape"}
        codes = [d.keysym_to_keycode(XK.string_to_keysym(syms[n])) for n in names]
        for code in codes:
            xtest.fake_input(d, X.KeyPress, code)
        for code in reversed(codes):
            xtest.fake_input(d, X.KeyRelease, code)
        d.sync()
    return True


def ramp_top(device):
    """Red, green and blue at full white, 0..1."""
    ramp = system.get_ramp(device)
    return None if ramp is None else tuple(round(ramp[i] / 65535, 3) for i in (255, 511, 767))


def main():
    system.prepare()
    lock = system.acquire_single_instance()
    check("first copy gets the lock", lock is not None)
    note("system", (system.NAME, "languages", system.language_tags()))
    before = {m.device: ramp_top(m.device) for m in system.enumerate_monitors()}

    app = app_module.WarmDimmerApp()
    errors = []
    app.root.report_callback_exception = lambda *e: errors.append(
        "".join(traceback.format_exception(*e)))
    app.root.geometry("+40+60")
    settle(app, 2)
    monitors = app.gamma.monitors
    note("monitors", monitors)
    check("at least one monitor", bool(monitors))
    check("hotkeys", not app.hotkey_failures,
          {k: e.key for k, e in app.hotkey_failures.items()})
    note("tray available", app.tray.available)
    note("idle seconds", breaks.idle_seconds())
    note("busy on screen", breaks.busy_on_screen())
    note("overlay supported", system.overlay_supported())
    note("autostart", system.get_autostart())

    # colour, read back from the system
    app.cfg["transition_ms"] = 0
    app.set_values(temperature=3400, brightness=80)
    settle(app, 1)
    for m in monitors:
        top = ramp_top(m.device)
        note("ramp at 3400 K / 80 %", (m.device, "before", before.get(m.device), "now", top,
                                       "supported", system.gamma_supported(m.device)))
        if system.gamma_supported(m.device) and top and not app.limited:
            check("ramp is warm", top[2] < top[1] < top[0], top)
    note("limited, refused", (app.limited, set(app.refused)))
    shot(app, "whole-screen", whole=True)

    # overlay, forced: it must show, and let clicks through to what is below
    if system.overlay_supported():
        app.root.after_cancel(app._reapply_job)       # it would take the overlay away
        settle(app, 0.5)
        plain = brightness(screen())
        app.overlay.set(0.5)
        dimmed = brightness(shot(app, "overlay", whole=True))
        app.overlay.set(0.0)
        settle(app, 0.5)
        check("overlay dims", dimmed < plain * 0.8, (plain, dimmed))
        check("overlay goes away", brightness(screen()) > dimmed, brightness(screen()))
        app._tick_reapply()

    was = app.temperature
    if press("ctrl", "alt", "left"):       # on Linux the default is a comma
        settle(app, 1)
        check("hotkey pressed for real", app.temperature < was, (was, app.temperature))

    app.cfg["break_enabled"] = True
    app.breaks.reset()
    tabs = list(app.window.tab_frames)
    for language in languages:
        app.set_language(language)
        for tab in tabs:
            app.window._show_tab(tab)
            shot(app, f"{language}-{tab}")
            if tab != "control":
                getattr(app.window, tab + "_scroll").canvas.yview_moveto(1)
                shot(app, f"{language}-{tab}-end")
            else:
                app.window._show_tab(tab)              # a click on the open tab
                shot(app, f"{language}-{tab}-clicked")
        app.take_break_now()
        settle(app, 1.2)
        shot(app, f"{language}-break-screen", whole=True)
        if language == languages[0] and press("esc"):
            settle(app, 0.8)
            check("Esc skips the break", not app.break_screen.visible)
        if app.break_screen.visible:
            app._skip_break()
        settle(app)
        for again in range(3):                         # redrawn on the same tab
            app.window._show_tab("control")
            app.set_language(language)
            shot(app, f"{language}-control-again")

    # window and commands
    app.hide_window()
    settle(app, 0.5)
    note("hidden window state", app.root.state())
    app.queue.put(("command", "show"))
    settle(app, 0.5)
    check("show brings the window back", app.root.state() == "normal", app.root.state())
    was = app.temperature
    app.queue.put(("command", "warmer"))
    settle(app, 0.3)
    check("command 'warmer'", app.temperature < was)

    check("autostart on", system.set_autostart(True) and system.get_autostart())
    check("autostart off", system.set_autostart(False) and not system.get_autostart())

    app.quit()
    after = {d: ramp_top(d) for d in before}
    check("colours restored on exit", after == before, (before, after))
    check("settings saved", os.path.exists(config.CONFIG_PATH), config.CONFIG_PATH)
    check("no errors in callbacks", not errors, "\n".join(errors))
    note("language at the end", i18n.current())


try:
    main()
except Exception:
    traceback.print_exc()
    problems.append("crashed")
print("PROBLEMS:" if problems else "ALL OK", *problems, flush=True)
os._exit(1 if problems else 0)
