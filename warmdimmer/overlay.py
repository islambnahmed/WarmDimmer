"""
Click-through dimming overlay: one borderless, topmost, transparent window
per monitor.  Used only for what the gamma ramp cannot do: the part of the
dimming a locked Windows driver refuses, or everything on a screen that takes
no ramps at all.  Normally it stays hidden.
"""
from .platforms import system

BLACK = "#000000"


class DimOverlay:
    def __init__(self, root):
        self.root = root
        self.windows = {}      # device -> OverlayWindow
        self.alpha = 0.0
        self.tint = (0.0, BLACK)
        self.tinted = frozenset()      # devices that get the tint instead

    def sync_monitors(self, monitors):
        wanted = {m.device: m.rect for m in monitors}
        for dev in list(self.windows):
            if dev not in wanted:
                self.windows.pop(dev).destroy()
        for dev, rect in wanted.items():
            if dev not in self.windows:
                self.windows[dev] = system.OverlayWindow(self.root)
            self.windows[dev].place(rect)
        self._apply()

    def set(self, alpha, tint=(0.0, BLACK), tinted=frozenset()):
        self.alpha, self.tint, self.tinted = alpha, tint, tinted
        self._apply()

    def _wanted(self, device):
        alpha, color = self.tint if device in self.tinted else (self.alpha, BLACK)
        return max(0.0, min(0.92, float(alpha))), color

    def _apply(self):
        possible = system.overlay_supported()
        for device, window in self.windows.items():
            alpha, color = self._wanted(device)
            if alpha < 0.01 or not possible:
                window.hide()
            else:
                window.show(alpha, color)

    def keep_on_top(self):
        for device, window in self.windows.items():
            if self._wanted(device)[0] >= 0.01 and system.overlay_supported():
                window.keep_on_top()

    def destroy(self):
        for window in self.windows.values():
            window.destroy()
        self.windows.clear()
