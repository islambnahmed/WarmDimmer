"""
Everything that depends on the operating system sits behind this package, one
module per system with the same names in each:

  NAME, MODIFIERS, HAS_TEXT_TAB, HAS_RANGE_LOCK, KEEPS_CALIBRATION,
  DRAWS_OWN_TEXT, HOTKEY_DEFAULTS
  prepare, on_window_ready, ui_scale, config_dir, language_tags, font_family
  acquire_single_instance, start_show_listener
  get_autostart, set_autostart
  enumerate_monitors, gamma_supported, get_ramp, set_ramp, after_restore
  range_unlocked, request_range_unlock
  MODS, KEYS, HotkeyBackend
  idle_seconds, busy_on_screen
  overlay_supported, OverlayWindow, prepare_break_window, raise_break_window
  tray_backend, start_tray, stop_tray, notify
  show_window, hide_window, dark_title_bar, open_folder

The rest of the app imports `system` from here and never asks which one it is.
"""
import sys

if sys.platform == "win32":
    from . import windows as system
elif sys.platform == "darwin":
    from . import mac as system
else:
    from . import linux as system

__all__ = ["system"]
