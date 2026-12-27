"""
Windows: GDI gamma ramps, RegisterHotKey, a layered click-through overlay and
the registry.
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import tkinter as tk
import winreg

from .base import Monitor

NAME = "windows"
MODIFIERS = "ctrl/alt/shift/win"
HAS_TEXT_TAB = True          # ClearType and the per-element font sizes
HAS_RANGE_LOCK = True        # GdiIcmGammaRange
KEEPS_CALIBRATION = False    # a ramp left by a crash can outlive the process
DRAWS_OWN_TEXT = False       # Windows shapes and orders every script
HOTKEY_DEFAULTS = {}

gdi32 = ctypes.windll.gdi32
user32 = ctypes.windll.user32
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# explicit signatures: essential on 64-bit so handles are not truncated
gdi32.CreateDCW.restype = ctypes.c_void_p
gdi32.CreateDCW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.GetDeviceGammaRamp.restype = wt.BOOL
gdi32.GetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.SetDeviceGammaRamp.restype = wt.BOOL
gdi32.SetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CreateEventW.restype = ctypes.c_void_p
kernel32.OpenEventW.restype = ctypes.c_void_p
kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
kernel32.SetEvent.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


# ------------------------------------------------------------------ process
MUTEX_NAME = "Local\\WarmDimmer.SingleInstance"
EVENT_NAME = "Local\\WarmDimmer.ShowWindow"
ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "WarmDimmer"


def prepare():
    """Before any window exists: ask for real pixels on scaled screens."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def on_window_ready(root, app):
    pass


def ui_scale(root=None):
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:
        return 1.0


def config_dir():
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "WarmDimmer")


def acquire_single_instance():
    """Returns a mutex handle, or None if another instance is running
    (in which case that instance is asked to show its window)."""
    # ctypes.get_last_error() reads the value saved by the call itself.  Going
    # through kernel32.GetLastError() runs a GetProcAddress on first use, which
    # can overwrite the code we are about to test and let a second instance
    # start and fight the first over gamma and hotkeys.
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        ev = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, EVENT_NAME)
        if ev:
            kernel32.SetEvent(ev)
            kernel32.CloseHandle(ev)
        return None
    return handle


def start_show_listener(on_command, stopping):
    """Call on_command("show") whenever the app is started a second time."""
    def run():
        ev = kernel32.CreateEventW(None, False, False, EVENT_NAME)
        if not ev:
            return
        while not stopping():
            if kernel32.WaitForSingleObject(ev, 500) == 0:
                on_command("show")
        kernel32.CloseHandle(ev)

    threading.Thread(target=run, name="show-listener", daemon=True).start()


def autostart_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"
    entry = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "WarmDimmer.pyw"))
    return f'"{exe}" "{entry}"'


def get_autostart():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,     # a new account
                                winreg.KEY_SET_VALUE) as k:              # may not have it
            if enabled:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


# ----------------------------------------------------------------- language
def language_tags():
    try:
        fn = ctypes.windll.kernel32.GetUserPreferredUILanguages
        count, size = ctypes.c_ulong(0), ctypes.c_ulong(0)
        MUI_LANGUAGE_NAME = 0x8
        if fn(MUI_LANGUAGE_NAME, ctypes.byref(count), None, ctypes.byref(size)) and size.value:
            buf = ctypes.create_unicode_buffer(size.value)
            if fn(MUI_LANGUAGE_NAME, ctypes.byref(count), buf, ctypes.byref(size)):
                return [s for s in buf[:size.value].split("\0") if s]
    except (AttributeError, OSError):
        pass
    return []


# Segoe UI has no glyphs for these; each font ships with Windows 10 and 11.
_FONTS = {
    "hi": "Nirmala UI",
    "ja": "Yu Gothic UI",
    "ko": "Malgun Gothic",
    "zh": "Microsoft YaHei UI",
}


def font_family(language):
    return _FONTS.get(language, "Segoe UI")


# -------------------------------------------------------------------- gamma
MONITORINFOF_PRIMARY = 1


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
        ("szDevice", wt.WCHAR * 32),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wt.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wt.RECT), wt.LPARAM
)
user32.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, MONITORENUMPROC, wt.LPARAM]
user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]


def enumerate_monitors():
    """Return active monitors with their device names and physical rects."""
    found = []

    def _cb(hmon, hdc, prect, lparam):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcMonitor
            found.append(Monitor(
                device=mi.szDevice,
                rect=(r.left, r.top, r.right - r.left, r.bottom - r.top),
                primary=bool(mi.dwFlags & MONITORINFOF_PRIMARY),
                number=mi.szDevice.rsplit("DISPLAY", 1)[-1],
            ))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(_cb), 0)
    found.sort(key=lambda m: (not m.primary, m.device))
    return found


def gamma_supported(device):
    return True


def _with_dc(device, fn):
    hdc = gdi32.CreateDCW(device, device, None, None)
    if not hdc:
        return None
    try:
        return fn(hdc)
    finally:
        gdi32.DeleteDC(hdc)


def get_ramp(device):
    ramp = (ctypes.c_ushort * 768)()
    ok = _with_dc(device, lambda hdc: gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(ramp)))
    return ramp if ok else None


def set_ramp(device, ramp):
    return bool(_with_dc(device, lambda hdc: gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(ramp))))


def after_restore():
    pass


def range_unlocked():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ICM") as k:
            val, _ = winreg.QueryValueEx(k, "GdiIcmGammaRange")
            return int(val) == 256
    except OSError:
        return False


def request_range_unlock():
    """Elevate and write GdiIcmGammaRange=256 (takes effect after sign-out/restart)."""
    cmd = (r'add "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ICM" '
           r'/v GdiIcmGammaRange /t REG_DWORD /d 256 /f')
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "reg.exe", cmd, None, 0)
    return rc > 32


# ------------------------------------------------------------------ hotkeys
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000

MODS = {"ctrl": 0x0002, "control": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}

KEYS = {
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "space": 0x20, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "enter": 0x0D, "return": 0x0D,
    "backspace": 0x08, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "pause": 0x13, "printscreen": 0x2C,
    "plus": 0xBB, "=": 0xBB, "minus": 0xBD, "-": 0xBD, "comma": 0xBC, ",": 0xBC,
    "period": 0xBE, ".": 0xBE, "slash": 0xBF, "/": 0xBF, "backslash": 0xDC, "\\": 0xDC,
    "semicolon": 0xBA, ";": 0xBA, "quote": 0xDE, "'": 0xDE, "[": 0xDB, "]": 0xDD, "`": 0xC0,
    "add": 0x6B, "subtract": 0x6D, "multiply": 0x6A, "divide": 0x6F,
}
for _i in range(1, 25):
    KEYS[f"f{_i}"] = 0x6F + _i
for _i in range(10):
    KEYS[f"numpad{_i}"] = 0x60 + _i
    KEYS[f"num{_i}"] = 0x60 + _i
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    KEYS[_c] = ord(_c.upper())


class HotkeyBackend:
    """RegisterHotKey on a dedicated message-loop thread."""

    def __init__(self, on_press):
        self.on_press = on_press
        self._thread = None
        self._tid = None
        self._ready = threading.Event()

    def start(self, bindings):
        """{name: (modifiers, vk)} -> {name: translation key} for failures."""
        self._ready.clear()
        failed = {}
        self._thread = threading.Thread(target=self._run, args=(bindings, failed),
                                        name="hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        return failed

    def stop(self):
        if self._thread and self._thread.is_alive() and self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self._thread.join(2.0)
        self._thread = None
        self._tid = None

    def _run(self, bindings, failed):
        self._tid = kernel32.GetCurrentThreadId()
        ids = {}
        for hid, (name, (mods, vk)) in enumerate(bindings.items(), 1):
            if user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                ids[hid] = name
            else:
                failed[name] = "hotkeys.err_in_use"
        self._ready.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in ids:
                    self.on_press(ids[msg.wParam])
        finally:
            for hid in ids:
                user32.UnregisterHotKey(None, hid)


# ----------------------------------------------------- idle and full screen
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


try:
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    _tick = kernel32.GetTickCount64
except AttributeError:
    kernel32.GetTickCount.restype = wt.DWORD
    _tick = kernel32.GetTickCount


def idle_seconds():
    """How long since the last key press or mouse move, in seconds."""
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    # GetLastInputInfo is a 32-bit tick count; mask so it lines up after the
    # ~49 day wrap instead of reporting a wildly negative idle time.
    return max(0.0, ((_tick() & 0xFFFFFFFF) - info.dwTime) & 0xFFFFFFFF) / 1000.0


# SHQueryUserNotificationState: the documented way to ask "is now a bad moment
# to put something on screen".  Anything other than ACCEPTS_NOTIFICATIONS means
# a game, a video, a presentation or a full-screen call is in front.
QUNS_ACCEPTS_NOTIFICATIONS = 5
MONITOR_DEFAULTTONEAREST = 2
# Windows itself is always full screen; so is the desktop.  Neither counts.
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"}


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _foreground_covers_a_screen():
    """Fallback for apps that never set the notification state."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    if buf.value in _SHELL_CLASSES:
        return False
    rect = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        return False
    m = mi.rcMonitor
    return (rect.left <= m.left and rect.top <= m.top
            and rect.right >= m.right and rect.bottom >= m.bottom)


def busy_on_screen():
    """
    True while something is running full screen: a video call, a game, a film,
    a presentation.  Covering that with a rest reminder is at best rude and, if
    a screen is being shared, embarrassing.
    """
    state = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
            if state.value and state.value != QUNS_ACCEPTS_NOTIFICATIONS:
                return True
    except Exception:
        pass
    try:
        return _foreground_covers_a_screen()
    except Exception:
        return False


# ------------------------------------------------------------------ overlay
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
GA_ROOT = 2

if ctypes.sizeof(ctypes.c_void_p) == 8:
    _get_long = user32.GetWindowLongPtrW
    _set_long = user32.SetWindowLongPtrW
    _get_long.restype = ctypes.c_longlong
    _set_long.restype = ctypes.c_longlong
    _get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
else:
    _get_long = user32.GetWindowLongW
    _set_long = user32.SetWindowLongW
user32.GetAncestor.restype = ctypes.c_void_p
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]


def overlay_supported():
    return True


class OverlayWindow:
    """Borderless, topmost, see-through to the mouse."""

    def __init__(self, root):
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", 0.0)
        self.top.configure(bg="#000000")
        self.top.withdraw()

    def place(self, rect):
        x, y, w, h = rect
        self.top.geometry(f"{w}x{h}+{x}+{y}")

    def show(self, alpha, color):
        top = self.top
        top.configure(bg=color)
        top.attributes("-alpha", alpha)
        if not top.winfo_viewable():
            top.deiconify()
            top.update_idletasks()
            self._make_click_through()
            self.keep_on_top()

    def _make_click_through(self):
        try:
            hwnd = user32.GetAncestor(self.top.winfo_id(), GA_ROOT)
            style = _get_long(hwnd, GWL_EXSTYLE)
            style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            _set_long(hwnd, GWL_EXSTYLE, style)
        except Exception:
            pass

    def hide(self):
        if self.top.winfo_viewable():
            self.top.withdraw()

    def keep_on_top(self):
        self.top.attributes("-topmost", True)
        self.top.lift()

    def destroy(self):
        self.top.destroy()


def prepare_break_window(top):
    pass


def raise_break_window(top):
    top.attributes("-topmost", True)


# --------------------------------------------------------------------- tray
def tray_backend():
    import pystray
    return pystray


def start_tray(icon):
    threading.Thread(target=icon.run, name="tray", daemon=True).start()


def stop_tray(icon):
    icon.stop()


# ------------------------------------------------------------------- window
def show_window(root):
    try:
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def hide_window(root):
    pass


def dark_title_bar(window):
    """Ask DWM for a dark title bar (Windows 10 20H1+; falls back to older attribute)."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value),
                                                          ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def open_folder(path):
    os.startfile(path)


def notify(icon, text, title):
    icon.notify(text, title)
