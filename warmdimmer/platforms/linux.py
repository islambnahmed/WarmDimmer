"""
Linux.  Colour goes through whichever door the desktop leaves open:

  X11              RandR gamma ramps, on any desktop
  GNOME, Wayland   the same ramps, through Mutter's DisplayConfig on D-Bus
  KDE, Wayland     no door at all, so a tinted click-through overlay

Other Wayland compositors get neither: they ignore window opacity, and an
overlay there would be a black screen.
"""
import os
import re
import subprocess
import sys
import threading
import tkinter as tk

from Xlib import X, XK, Xatom, display as xdisplay, error as xerror
from Xlib.ext import randr, shape

from . import posix
from .base import Monitor

NAME = "linux"
MODIFIERS = "ctrl/alt/shift/super"
HAS_TEXT_TAB = False
HAS_RANGE_LOCK = False
KEEPS_CALIBRATION = False    # X keeps the last ramp after a crash
DRAWS_OWN_TEXT = True        # Tk on X11 neither joins nor reorders letters
# Most desktops already use ctrl+alt+arrows to move between workspaces.
HOTKEY_DEFAULTS = {"warmer": "ctrl+alt+comma", "cooler": "ctrl+alt+period",
                   "brighter": "ctrl+alt+plus", "dimmer": "ctrl+alt+minus"}

WAYLAND = bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"
DESKTOP = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
GNOME = "gnome" in DESKTOP
KDE = "kde" in DESKTOP


# -------------------------------------------------------------- connections
class _X:
    """One Xlib connection for gamma and queries, used from two threads."""

    def __init__(self):
        self.lock = threading.RLock()
        self._display = None

    @property
    def display(self):
        if self._display is None:
            self._display = xdisplay.Display()
            # Errors for requests without a reply arrive later; by default
            # Xlib prints them to stderr.
            self._display.set_error_handler(lambda err, request: None)
        return self._display

    @property
    def root(self):
        return self.display.screen().root


_x = _X()


class _Bus:
    """A lazily opened session bus connection, shared under a lock."""

    def __init__(self):
        self.lock = threading.RLock()
        self._conn = None

    def call(self, service, path, interface, method, signature=None, body=(), timeout=2.0):
        """The reply body, or None when the call cannot be made."""
        try:
            from jeepney import DBusAddress, MessageType, new_method_call
            from jeepney.io.blocking import open_dbus_connection
        except ImportError:
            return None
        with self.lock:
            try:
                if self._conn is None:
                    self._conn = open_dbus_connection(bus="SESSION")
                reply = self._conn.send_and_get_reply(
                    new_method_call(DBusAddress(path, service, interface), method, signature, body),
                    timeout=timeout)
            except Exception:
                self._conn = None        # start afresh next time
                return None
        return None if reply.header.message_type == MessageType.error else reply.body


_bus = _Bus()


# ------------------------------------------------------------------ process
def prepare():
    pass


def on_window_ready(root, app):
    pass


def ui_scale(root=None):
    """The text scale the desktop publishes as Xft.dpi."""
    try:
        with _x.lock:
            prop = _x.root.get_full_property(Xatom.RESOURCE_MANAGER, X.AnyPropertyType)
        found = re.search(rb"^Xft\.dpi:\s*([\d.]+)", prop.value, re.M)
        return max(1.0, min(4.0, float(found.group(1)) / 96.0))
    except Exception:
        return 1.0


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "WarmDimmer")


def acquire_single_instance():
    return posix.acquire_single_instance(config_dir())


def start_show_listener(on_command, stopping):
    posix.start_show_listener(config_dir(), on_command, stopping)


def _autostart_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "autostart", "warmdimmer.desktop")


def get_autostart():
    return os.path.exists(_autostart_file())


def set_autostart(enabled):
    path = _autostart_file()
    try:
        if not enabled:
            if os.path.exists(path):
                os.unlink(path)
            return True
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # The quoting rules of the Desktop Entry spec, not those of a shell.
        command = " ".join('"%s"' % re.sub(r'(["`$\\])', r"\\\1", part).replace("%", "%%")
                           for part in posix.launch_command())
        with open(path, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Warm Dimmer\n"
                    f"Exec={command}\nX-GNOME-Autostart-enabled=true\n")
        return True
    except OSError:
        return False


# ----------------------------------------------------------------- language
def language_tags():
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name)
        if value and value not in ("C", "POSIX") and not value.startswith("C."):
            return value.split(":")
    return []


_FONTS = {
    "ja": ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic", "TakaoGothic"],
    "ko": ["Noto Sans CJK KR", "Noto Sans KR", "NanumGothic"],
    "zh": ["Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Micro Hei"],
}
_PLAIN_FONTS = ["Inter", "Cantarell", "Ubuntu", "Noto Sans", "Open Sans", "DejaVu Sans"]


def font_family(language):
    from tkinter import font as tkfont
    try:
        installed = set(tkfont.families())
    except (RuntimeError, tk.TclError):      # no window yet
        return "sans-serif"
    for name in _FONTS.get(language, []) + _PLAIN_FONTS:
        if name in installed:
            return name
    return "sans-serif"


# ----------------------------------------------------------------- monitors
def _outputs():
    """Active RandR outputs: [(name, crtc, (x, y, w, h), primary)]."""
    with _x.lock:
        root = _x.root
        res = randr.get_screen_resources_current(root)
        first = randr.get_output_primary(root).output
        out, seen = [], set()
        for output in res.outputs:
            info = randr.get_output_info(root, output, res.config_timestamp)
            if not info.crtc or info.crtc in seen:      # off, or a mirror
                continue
            crtc = randr.get_crtc_info(root, info.crtc, res.config_timestamp)
            if not crtc.width:
                continue
            seen.add(info.crtc)
            name = info.name
            out.append((name.decode() if isinstance(name, bytes) else name, info.crtc,
                        (crtc.x, crtc.y, crtc.width, crtc.height), output == first))
    return out


class _RandrGamma:
    def __init__(self):
        self.crtcs = {}
        self.sizes = {}

    def monitors(self):
        found = _outputs()
        self.crtcs = {name: crtc for name, crtc, _, _ in found}
        self.sizes = {}
        return [Monitor(name, rect, primary, name) for name, _, rect, primary in found]

    def _size(self, device):
        if device not in self.sizes:
            crtc = self.crtcs.get(device)
            self.sizes[device] = randr.get_crtc_gamma_size(_x.root, crtc).size if crtc else 0
        return self.sizes[device]

    def supported(self, device):
        with _x.lock:
            try:
                return self._size(device) > 1
            except Exception:
                return False

    def get(self, device):
        with _x.lock:
            r = randr.get_crtc_gamma(_x.root, self.crtcs[device])
        return r.red, r.green, r.blue

    def set(self, device, channels):
        with _x.lock:
            size = self._size(device)
            caught = xerror.CatchError()
            randr.SetCrtcGamma(
                display=_x.display.display,
                opcode=_x.display.display.get_extension_major(randr.extname),
                crtc=self.crtcs[device], size=size, onerror=caught,
                **dict(zip(("red", "green", "blue"), (_resample(c, size) for c in channels))))
            _x.display.sync()
            return caught.get_error() is None


class _MutterGamma:
    """GNOME on Wayland."""
    WHERE = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
             "org.gnome.Mutter.DisplayConfig")

    def __init__(self):
        self.serial = 0
        self.crtcs = {}
        self.sizes = {}

    def monitors(self):
        reply = _bus.call(*self.WHERE, "GetResources")
        if not reply:
            return []
        self.serial, crtcs, outputs = reply[0], reply[1], reply[2]
        geometry = {c[0]: tuple(c[2:6]) for c in crtcs}
        found, seen = [], set()
        for output in outputs:
            crtc, name, props = output[2], output[4], output[7]
            if crtc < 0 or crtc in seen or not geometry.get(crtc, (0, 0, 0, 0))[2]:
                continue
            seen.add(crtc)
            primary = props.get("primary", ("b", False))[1]
            found.append((name, crtc, geometry[crtc], bool(primary)))
        crtc_of = {name: crtc for name, crtc, _, _ in found}
        if crtc_of != self.crtcs:
            self.crtcs, self.sizes = crtc_of, {}
        # Windows are placed in XWayland's coordinates, which differ from
        # Mutter's once a screen is scaled, so take the rectangles from there.
        placed = {name: rect for name, _, rect, _ in _outputs()}
        if set(placed) != set(crtc_of):
            order = sorted(placed.values())
            ours = sorted(found, key=lambda f: f[2])
            placed = {f[0]: r for f, r in zip(ours, order)} if len(order) == len(ours) else {}
        return [Monitor(name, placed.get(name, rect), primary, name)
                for name, _, rect, primary in found]

    def get(self, device):
        for _ in range(2):
            reply = _bus.call(*self.WHERE, "GetCrtcGamma", "uu", (self.serial, self.crtcs[device]))
            if reply:
                self.sizes[device] = len(reply[0])
                return reply
            self.monitors()              # the serial goes stale on every change
        return None

    def supported(self, device):
        if device not in self.sizes:
            try:
                self.get(device)
            except KeyError:
                return False
        return self.sizes.get(device, 0) > 1

    def set(self, device, channels):
        size = self.sizes.get(device, 0)
        if size < 2:
            return False
        data = [_resample(c, size) for c in channels]
        for _ in range(2):
            if device not in self.crtcs:
                return False
            if _bus.call(*self.WHERE, "SetCrtcGamma", "uuaqaqaq",
                         (self.serial, self.crtcs[device], *data)) is not None:
                return True
            self.monitors()
        return False


class _NoGamma(_RandrGamma):
    """XWayland accepts RandR gamma requests and drops them."""

    def supported(self, device):
        return False

    def get(self, device):
        return None

    def set(self, device, channels):
        return False


def _resample(values, size):
    """Stretch or shrink a curve to the length the driver wants."""
    n = len(values)
    if n == size:
        return list(values)
    step = (n - 1) / (size - 1)
    out = []
    for i in range(size):
        at = i * step
        k = min(int(at), n - 2)
        out.append(int(values[k] + (values[k + 1] - values[k]) * (at - k) + 0.5))
    return out


def _pick_gamma():
    if not WAYLAND:
        return _RandrGamma()
    if GNOME:
        mutter = _MutterGamma()
        if mutter.monitors():
            return mutter
    return _NoGamma()


_gamma = None


def _backend():
    global _gamma
    if _gamma is None:
        _gamma = _pick_gamma()
    return _gamma


def enumerate_monitors():
    found = _backend().monitors()
    if found and not any(m.primary for m in found):
        m = found[0]
        found[0] = Monitor(m.device, m.rect, True, m.number)
    found.sort(key=lambda m: (not m.primary, m.device))
    return found


def gamma_supported(device):
    return _backend().supported(device)


def get_ramp(device):
    """768 values: red, green, blue."""
    try:
        channels = _backend().get(device)
        return [v for c in channels for v in _resample(c, 256)] if channels else None
    except Exception:
        return None


def set_ramp(device, ramp):
    try:
        return _backend().set(device, (ramp[0:256], ramp[256:512], ramp[512:768]))
    except Exception:
        return False


def after_restore():
    pass


def range_unlocked():
    return True


def request_range_unlock():
    return False


# ------------------------------------------------------------------ hotkeys
MODS = {"ctrl": X.ControlMask, "control": X.ControlMask, "alt": X.Mod1Mask, "opt": X.Mod1Mask,
        "option": X.Mod1Mask, "shift": X.ShiftMask, "win": X.Mod4Mask, "super": X.Mod4Mask,
        "cmd": X.Mod4Mask, "command": X.Mod4Mask}

_KEYSYM_NAMES = {
    "up": "Up", "down": "Down", "left": "Left", "right": "Right", "space": "space", "tab": "Tab",
    "esc": "Escape", "escape": "Escape", "enter": "Return", "return": "Return",
    "backspace": "BackSpace", "insert": "Insert", "delete": "Delete", "home": "Home", "end": "End",
    "pageup": "Prior", "pagedown": "Next", "pause": "Pause", "printscreen": "Print",
    "plus": "equal", "=": "equal", "minus": "minus", "-": "minus", "comma": "comma", ",": "comma",
    "period": "period", ".": "period", "slash": "slash", "/": "slash", "backslash": "backslash",
    "\\": "backslash", "semicolon": "semicolon", ";": "semicolon", "quote": "apostrophe",
    "'": "apostrophe", "[": "bracketleft", "]": "bracketright", "`": "grave",
    "add": "KP_Add", "subtract": "KP_Subtract", "multiply": "KP_Multiply", "divide": "KP_Divide",
}
XK.load_keysym_group("latin1")
KEYS = {name: XK.string_to_keysym(sym) for name, sym in _KEYSYM_NAMES.items()}
KEYS.update({f"f{i}": XK.string_to_keysym(f"F{i}") for i in range(1, 25)})
KEYS.update({f"{p}{i}": XK.string_to_keysym(f"KP_{i}") for i in range(10) for p in ("num", "numpad")})
KEYS.update({c: ord(c) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})


class HotkeyBackend:
    """XGrabKey on its own connection and thread."""

    def __init__(self, on_press):
        self.on_press = on_press
        self._thread = None
        self._stop = threading.Event()

    def start(self, bindings):
        if WAYLAND:
            # Wayland lets no app listen for keys; the desktop's own keyboard
            # settings can run `warmdimmer warmer` and friends instead.
            return {name: "hotkeys.err_wayland" for name in bindings}
        try:
            d = xdisplay.Display()
        except Exception:
            return {name: "hotkeys.err_in_use" for name in bindings}
        root, failed, grabbed = d.screen().root, {}, {}
        # Caps Lock and Num Lock are modifiers too, so every state is grabbed.
        locks = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)
        for name, (mods, keysym) in bindings.items():
            code = d.keysym_to_keycode(keysym)
            if not code:
                failed[name] = "hotkeys.err_no_key"
                continue
            caught = xerror.CatchError(xerror.BadAccess)
            for lock in locks:
                root.grab_key(code, mods | lock, False, X.GrabModeAsync, X.GrabModeAsync,
                              onerror=caught)
            d.sync()
            if caught.get_error():
                for lock in locks:
                    root.ungrab_key(code, mods | lock)
                failed[name] = "hotkeys.err_in_use"
            else:
                grabbed[code, mods] = name
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(d, grabbed, self._stop),
                                        name="hotkeys", daemon=True)
        self._thread.start()
        return failed

    def _run(self, d, grabbed, stop):
        import select
        every = X.ControlMask | X.Mod1Mask | X.ShiftMask | X.Mod4Mask
        held = None
        try:
            while not stop.is_set():
                while d.pending_events():
                    event = d.next_event()
                    if event.type == X.KeyPress:
                        key = (event.detail, event.state & every)
                        # Holding the key repeats it; the first press counts.
                        if key != held and key in grabbed:
                            self.on_press(grabbed[key])
                        held = key
                    elif event.type == X.KeyRelease:
                        # Auto-repeat sends a release and a press at one time.
                        if not d.pending_events() or d.display.event_queue[0].type != X.KeyPress \
                                or d.display.event_queue[0].time != event.time:
                            held = None
                select.select([d.fileno()], [], [], 0.25)
        finally:
            d.close()                    # drops the grabs with it

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(2.0)
        self._thread = None


# ----------------------------------------------------- idle and full screen
def idle_seconds():
    if WAYLAND:
        if not GNOME:
            return 0.0                   # no way to ask
        reply = _bus.call("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                          "org.gnome.Mutter.IdleMonitor", "GetIdletime", timeout=0.5)
        return reply[0] / 1000.0 if reply else 0.0
    try:
        with _x.lock:
            return _x.root.screensaver_query_info().idle / 1000.0
    except Exception:
        return 0.0


def _screensaver_held_off():
    """Players, calls and presentations ask the desktop not to blank."""
    if GNOME:
        reply = _bus.call("org.gnome.SessionManager", "/org/gnome/SessionManager",
                          "org.gnome.SessionManager", "IsInhibited", "u", (8,), timeout=0.5)
    else:
        reply = _bus.call("org.freedesktop.PowerManagement",
                          "/org/freedesktop/PowerManagement/Inhibit",
                          "org.freedesktop.PowerManagement.Inhibit", "HasInhibit", timeout=0.5)
    return bool(reply and reply[0])


def busy_on_screen():
    if WAYLAND:                          # other apps' windows are not visible to us
        return _screensaver_held_off()
    try:
        with _x.lock:
            d, root = _x.display, _x.root
            active = root.get_full_property(d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
            if not active or not active.value[0]:
                return False
            window = d.create_resource_object("window", active.value[0])
            state = window.get_full_property(d.intern_atom("_NET_WM_STATE"), Xatom.ATOM)
            return bool(state) and d.intern_atom("_NET_WM_STATE_FULLSCREEN") in state.value
    except Exception:
        return False


# ------------------------------------------------------------------ overlay
def overlay_supported():
    """Only where something honours window opacity: anywhere else a dimming
    overlay is a solid black screen."""
    if WAYLAND:
        return GNOME or KDE
    try:
        with _x.lock:
            d = _x.display
            atom = d.intern_atom(f"_NET_WM_CM_S{d.get_default_screen()}")
            return d.get_selection_owner(atom) != X.NONE
    except Exception:
        return False


class OverlayWindow:
    def __init__(self, root):
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-alpha", 0.0)
        self.top.configure(bg="#000000")
        self.top.withdraw()

    def place(self, rect):
        x, y, w, h = rect
        self.top.geometry(f"{w}x{h}+{x}+{y}")

    def show(self, alpha, color):
        self.top.configure(bg=color)
        self.top.attributes("-alpha", alpha)
        if not self.top.winfo_viewable():
            self.top.update_idletasks()
            if not self._make_click_through():
                return                   # never cover what cannot be clicked through
            self.top.deiconify()
            self.keep_on_top()

    def _make_click_through(self):
        """An empty input shape on the window and on Tk's wrapper around it."""
        try:
            wid = self.top.winfo_id()
            with _x.lock:
                d = _x.display
                inner = d.create_resource_object("window", wid)
                parent = inner.query_tree().parent
                for window in (inner, parent):
                    if window.id != _x.root.id:
                        shape.rectangles(window, shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, [])
                d.sync()
            return True
        except Exception:
            return False

    def hide(self):
        if self.top.winfo_viewable():
            self.top.withdraw()

    def keep_on_top(self):
        self.top.lift()

    def destroy(self):
        self.top.destroy()


def prepare_break_window(top):
    pass


def raise_break_window(top):
    top.attributes("-topmost", True)


# --------------------------------------------------------------------- tray
def tray_backend():
    from . import sni
    return sni


def start_tray(icon):
    threading.Thread(target=icon.run, name="tray", daemon=True).start()


def stop_tray(icon):
    icon.stop()


# ------------------------------------------------------------------- window
def show_window(root):
    pass


def hide_window(root):
    pass


def dark_title_bar(window):
    """The hint GTK apps use; GNOME, XFCE and Cinnamon read it."""
    try:
        window.update_idletasks()
        with _x.lock:
            d = _x.display
            wrapper = d.create_resource_object("window", window.winfo_id()).query_tree().parent
            if wrapper.id != _x.root.id:
                wrapper.change_property(d.intern_atom("_GTK_THEME_VARIANT"),
                                        d.intern_atom("UTF8_STRING"), 8, b"dark")
                d.flush()
    except Exception:
        pass


def open_folder(path):
    # A packaged build points these at its own libraries, which would break
    # the file manager.
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        for name in ("LD_LIBRARY_PATH", "TCL_LIBRARY", "TK_LIBRARY"):
            before = env.pop(name + "_ORIG", None)
            env.pop(name, None)
            if before:
                env[name] = before
    try:
        subprocess.Popen(["xdg-open", path], env=env)
    except OSError:
        pass


def notify(icon, text, title):
    icon.notify(text, title)
