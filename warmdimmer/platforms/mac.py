"""
macOS: CoreGraphics transfer tables, Carbon hotkeys (which need no
Accessibility permission), AppKit windows for the overlay.
"""
import ctypes
import os
import plistlib
import subprocess
import threading

import AppKit
import Foundation

from . import posix
from .base import Monitor

NAME = "mac"
MODIFIERS = "ctrl/opt/shift/cmd"
HAS_TEXT_TAB = False
HAS_RANGE_LOCK = False
# macOS puts the ramps back by itself when a process ends, so whatever is
# there at start is the user's colour profile and is kept underneath ours.
KEEPS_CALIBRATION = True
DRAWS_OWN_TEXT = False
HOTKEY_DEFAULTS = {}

_cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")


class _Rect(ctypes.Structure):
    _fields_ = [(n, ctypes.c_double) for n in ("x", "y", "w", "h")]


_u32, _table = ctypes.c_uint32, ctypes.c_float * 256
_cg.CGMainDisplayID.restype = _u32
_cg.CGGetActiveDisplayList.argtypes = [_u32, ctypes.c_void_p, ctypes.c_void_p]
_cg.CGDisplayBounds.argtypes, _cg.CGDisplayBounds.restype = [_u32], _Rect
for _name in ("CGDisplayVendorNumber", "CGDisplayModelNumber", "CGDisplaySerialNumber",
              "CGDisplayIsBuiltin"):
    getattr(_cg, _name).argtypes, getattr(_cg, _name).restype = [_u32], _u32
_cg.CGSetDisplayTransferByTable.argtypes = [_u32, _u32] + [ctypes.c_void_p] * 3
_cg.CGGetDisplayTransferByTable.argtypes = [_u32, _u32] + [ctypes.c_void_p] * 4
_cg.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, _u32]
_cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double


# ------------------------------------------------------------------ process
_activity = None


def prepare():
    """Opt out of App Nap, which would stretch the timers of an app that sits
    in the menu bar with no window."""
    global _activity
    NSActivityUserInitiatedAllowingIdleSystemSleep = 0x00FFFFFF & ~(1 << 20)
    _activity = Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
        NSActivityUserInitiatedAllowingIdleSystemSleep, "Screen colour and break timer")


def on_window_ready(root, app):
    AppKit.NSApplication.sharedApplication().setAppearance_(
        AppKit.NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
    root.createcommand("::tk::mac::Quit", app.quit)
    root.createcommand("::tk::mac::ReopenApplication", app.show_window)


def ui_scale(root=None):
    return 1.0                       # Tk works in points here


def config_dir():
    return os.path.expanduser("~/Library/Application Support/WarmDimmer")


def acquire_single_instance():
    return posix.acquire_single_instance(config_dir())


def start_show_listener(on_command, stopping):
    posix.start_show_listener(config_dir(), on_command, stopping)


_AGENT = os.path.expanduser("~/Library/LaunchAgents/com.warmdimmer.app.plist")


def get_autostart():
    return os.path.exists(_AGENT)


def set_autostart(enabled):
    try:
        if not enabled:
            if os.path.exists(_AGENT):
                os.unlink(_AGENT)
            return True
        command = posix.launch_command()
        if "/AppTranslocation/" in command[0]:
            return False             # run from the download; this path is temporary
        os.makedirs(os.path.dirname(_AGENT), exist_ok=True)
        with open(_AGENT, "wb") as f:
            plistlib.dump({"Label": "com.warmdimmer.app", "ProgramArguments": command,
                           "RunAtLoad": True, "ProcessType": "Interactive"}, f)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------- language
def language_tags():
    return [str(tag) for tag in Foundation.NSLocale.preferredLanguages()]


def font_family(language):
    return ".AppleSystemUIFont"      # falls back to the right font per script


# -------------------------------------------------------------------- gamma
_ids = {}            # our device name -> CGDirectDisplayID


def enumerate_monitors():
    ids, count = (_u32 * 16)(), _u32(0)
    if _cg.CGGetActiveDisplayList(16, ids, ctypes.byref(count)):
        return []
    main, found = _cg.CGMainDisplayID(), []
    _ids.clear()
    for n in sorted(ids[:count.value], key=lambda i: (i != main, i)):
        # Display ids change between restarts; what the monitor says does not.
        name = "-".join(str(f(n)) for f in (_cg.CGDisplayVendorNumber, _cg.CGDisplayModelNumber,
                                            _cg.CGDisplaySerialNumber))
        while name in _ids:
            name += "+"
        _ids[name] = n
        r = _cg.CGDisplayBounds(n)
        found.append(Monitor(name, (int(r.x), int(r.y), int(r.w), int(r.h)), n == main,
                             str(len(found) + 1)))
    return found


def _chip():
    try:
        return subprocess.run(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


_CHIP = _chip()


def gamma_supported(device):
    """The built-in screen of M5 Pro and M5 Max Macs reports success and
    changes nothing, so there is no way to find out by trying."""
    broken = _CHIP in ("Apple M5 Pro", "Apple M5 Max")
    return device in _ids and not (broken and _cg.CGDisplayIsBuiltin(_ids[device]))


def get_ramp(device):
    if device not in _ids:
        return None
    r, g, b, got = _table(), _table(), _table(), _u32(0)
    if _cg.CGGetDisplayTransferByTable(_ids[device], 256, r, g, b, ctypes.byref(got)):
        return None
    if got.value != 256:
        return None
    return [int(max(0.0, min(1.0, v)) * 65535 + 0.5) for t in (r, g, b) for v in t]


def set_ramp(device, ramp):
    if device not in _ids:
        return False
    tables = [_table(*(v / 65535.0 for v in ramp[i:i + 256])) for i in (0, 256, 512)]
    return _cg.CGSetDisplayTransferByTable(_ids[device], 256, *tables) == 0


def after_restore():
    _cg.CGDisplayRestoreColorSyncSettings()


def range_unlocked():
    return True


def request_range_unlock():
    return False


# ------------------------------------------------------------------ hotkeys
MODS = {"cmd": 0x100, "command": 0x100, "win": 0x100, "super": 0x100, "shift": 0x200,
        "alt": 0x800, "opt": 0x800, "option": 0x800, "ctrl": 0x1000, "control": 0x1000}

# Where each character sits on a US keyboard; start() corrects it for others.
_US = {c: n for n, c in enumerate("asdfhgzxcv")}
_US.update({"b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19,
            "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27, "8": 28,
            "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "l": 37, "j": 38,
            "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47,
            "`": 50})
KEYS = {c: c for c in _US}
KEYS.update({"plus": "=", "minus": "-", "comma": ",", "period": ".", "slash": "/",
             "backslash": "\\", "semicolon": ";", "quote": "'",
             "left": 123, "right": 124, "down": 125, "up": 126, "space": 49, "tab": 48,
             "esc": 53, "escape": 53, "enter": 36, "return": 36, "backspace": 51, "delete": 117,
             "insert": 114, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
             "add": 69, "subtract": 78, "multiply": 67, "divide": 75})
KEYS.update({f"f{n}": code for n, code in enumerate(
    (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 105, 107, 113, 106, 64, 79, 80, 90), 1)})
KEYS.update({f"{p}{n}": code for n, code in enumerate((82, 83, 84, 85, 86, 87, 88, 89, 91, 92))
             for p in ("num", "numpad")})


def _layout_codes():
    """{character: key code} for the keyboard layout in use."""
    codes = {}
    try:
        for fn in (_carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource,
                   _carbon.TISGetInputSourceProperty, _cf.CFDataGetBytePtr):
            fn.restype = ctypes.c_void_p
        _carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        _cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
        _carbon.UCKeyTranslate.argtypes = [
            ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, _u32, _u32, _u32,
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
        source = _carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource()
        key = ctypes.c_void_p.in_dll(_carbon, "kTISPropertyUnicodeKeyLayoutData")
        layout = _cf.CFDataGetBytePtr(_carbon.TISGetInputSourceProperty(source, key))
        kind = _carbon.LMGetKbdType() & 0xFF
        for code in range(51):
            dead, length, out = _u32(0), ctypes.c_ulong(0), (ctypes.c_uint16 * 4)()
            if _carbon.UCKeyTranslate(layout, code, 3, 0, kind, 1, ctypes.byref(dead), 4,
                                      ctypes.byref(length), out) == 0 and length.value == 1:
                codes.setdefault(chr(out[0]).lower(), code)
    except Exception:
        pass
    return codes


def _four(text):
    return int.from_bytes(text.encode("ascii"), "big")


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", _u32), ("id", _u32)]


class _EventType(ctypes.Structure):
    _fields_ = [("cls", _u32), ("kind", _u32)]


_Handler = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_carbon.GetEventDispatcherTarget.restype = ctypes.c_void_p
_carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, _Handler, ctypes.c_ulong,
                                        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
_carbon.RegisterEventHotKey.argtypes = [_u32, _u32, _HotKeyID, ctypes.c_void_p, _u32,
                                        ctypes.c_void_p]
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
_carbon.GetEventParameter.argtypes = [ctypes.c_void_p, _u32, _u32, ctypes.c_void_p,
                                      ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]


class HotkeyBackend:
    """Carbon hotkeys; the events arrive through Tk's own event loop."""

    def __init__(self, on_press):
        self.on_press = on_press
        self._names, self._refs, self._handler = {}, [], None

    def _handle(self, call, event, data):
        pressed = _HotKeyID()
        if _carbon.GetEventParameter(event, _four("----"), _four("hkid"), None,
                                     ctypes.sizeof(pressed), None, ctypes.byref(pressed)) == 0:
            name = self._names.get(pressed.id)
            if name:
                self.on_press(name)
        return 0

    def start(self, bindings):
        target = _carbon.GetEventDispatcherTarget()
        if self._handler is None:
            self._handler = _Handler(self._handle)      # must outlive the handler
            kind = _EventType(_four("keyb"), 5)         # kEventHotKeyPressed
            _carbon.InstallEventHandler(target, self._handler, 1, ctypes.byref(kind), None, None)
        failed, here = {}, _layout_codes()
        for n, (name, (mods, key)) in enumerate(bindings.items(), 1):
            code = here.get(key, _US[key]) if isinstance(key, str) else key
            ref = ctypes.c_void_p()
            if _carbon.RegisterEventHotKey(code, mods, _HotKeyID(_four("WDim"), n), target, 0,
                                           ctypes.byref(ref)) == 0:
                self._names[n] = name
                self._refs.append(ref)
            else:
                failed[name] = "hotkeys.err_in_use"
        return failed

    def stop(self):
        for ref in self._refs:
            _carbon.UnregisterEventHotKey(ref)
        self._names, self._refs = {}, []


# ----------------------------------------------------- idle and full screen
def idle_seconds():
    hid_system_state, any_input = 1, 0xFFFFFFFF
    return max(0.0, _cg.CGEventSourceSecondsSinceLastEventType(hid_system_state, any_input))


def busy_on_screen():
    """The front app is in full screen, or has hidden the menu bar the way
    games and slide shows do."""
    options = AppKit.NSApplication.sharedApplication().currentSystemPresentationOptions()
    full_screen, hide_menu_bar = 1 << 10, 1 << 3
    return bool(options & (full_screen | hide_menu_bar))


# ------------------------------------------------------------------ overlay
def overlay_supported():
    return True


_EVERY_SPACE = 1 << 0 | 1 << 4 | 1 << 6 | 1 << 8     # all spaces, stationary, no
_SCREEN_SAVER_LEVEL = 1000                           # cycling, over full screen


class OverlayWindow:
    """A plain AppKit window: Tk's cannot be made transparent to the mouse."""

    def __init__(self, root):
        empty = AppKit.NSMakeRect(0, 0, 1, 1)
        w = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(empty, 0, 2, False)
        w.setReleasedWhenClosed_(False)
        w.setOpaque_(False)
        w.setHasShadow_(False)
        w.setIgnoresMouseEvents_(True)
        w.setLevel_(_SCREEN_SAVER_LEVEL)
        w.setCollectionBehavior_(_EVERY_SPACE)
        self.window = w

    def place(self, rect):
        x, y, w, h = rect
        # AppKit counts upwards from the bottom of the main screen.
        top = _cg.CGDisplayBounds(_cg.CGMainDisplayID()).h
        self.window.setFrame_display_(AppKit.NSMakeRect(x, top - y - h, w, h), True)

    def show(self, alpha, color):
        r, g, b = (int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        self.window.setBackgroundColor_(
            AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, 1.0))
        self.window.setAlphaValue_(alpha)
        if not self.window.isVisible():
            self.window.orderFrontRegardless()

    def hide(self):
        self.window.orderOut_(None)

    def keep_on_top(self):
        self.window.orderFrontRegardless()

    def destroy(self):
        self.window.orderOut_(None)
        self.window.close()


def prepare_break_window(top):
    """Above the menu bar and the Dock, in whichever space is showing."""
    title = f"warmdimmer-break-{id(top)}"
    top.title(title)
    top.update_idletasks()
    app = AppKit.NSApplication.sharedApplication()
    top.native = [w for w in app.windows() if w.title() == title]
    for w in top.native:
        w.setCollectionBehavior_(_EVERY_SPACE)
    raise_break_window(top)
    app.activateIgnoringOtherApps_(True)


def raise_break_window(top):
    # Not through Tk: its -topmost is a level below the menu bar.
    for w in top.native:
        w.setLevel_(_SCREEN_SAVER_LEVEL)


# --------------------------------------------------------------------- tray
def tray_backend():
    import pystray
    return pystray


def start_tray(icon):
    """Tk owns the event loop, and AppKit may only be used from its thread."""
    icon.run_detached(setup=lambda icon: None)
    icon.visible = True


def stop_tray(icon):
    icon.visible = False             # icon.stop() would stop Tk's loop too


# ------------------------------------------------------------------- window
def show_window(root):
    """In the Dock and the app switcher while there is a window to switch to."""
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(0)
    app.activateIgnoringOtherApps_(True)


def hide_window(root):
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(1)


def dark_title_bar(window):
    pass                             # the whole app is dark, see on_window_ready


def open_folder(path):
    subprocess.Popen(["/usr/bin/open", path])


def notify(icon, text, title):
    # osascript takes a moment, and this is called from the event loop
    threading.Thread(target=icon.notify, args=(text, title), daemon=True).start()
