"""
Global hotkeys: 'ctrl+alt+up' is understood here, registering it is up to
platforms/.  Events are pushed to a queue as ("hotkey", name).
"""
from .platforms import system


class HotkeyError(ValueError):
    """Carries a translation key, so the reason follows the interface language."""

    def __init__(self, key, /, **values):
        super().__init__(key)
        self.key, self.values = key, values


def parse_hotkey(text):
    """'ctrl+alt+up' -> (modifiers, key code).  Raises HotkeyError on bad input."""
    parts = [p.strip().lower() for p in str(text).replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise HotkeyError("hotkeys.err_empty")
    mods, key = 0, None
    for p in parts:
        if p in system.MODS:
            mods |= system.MODS[p]
        elif p in system.KEYS:
            if key is not None:
                raise HotkeyError("hotkeys.err_two_keys")
            key = system.KEYS[p]
        else:
            raise HotkeyError("hotkeys.err_unknown", key=p)
    if key is None:
        raise HotkeyError("hotkeys.err_no_key")
    if mods == 0:
        raise HotkeyError("hotkeys.err_no_modifier", mods=system.MODIFIERS)
    return mods, key


class HotkeyManager:
    def __init__(self, out_queue):
        self.backend = system.HotkeyBackend(lambda name: out_queue.put(("hotkey", name)))

    def set_bindings(self, bindings):
        """
        bindings: {name: 'ctrl+alt+x'}; empty string disables that action.
        Returns {name: HotkeyError} for the ones that did not work out.
        """
        self.backend.stop()
        wanted, failed = {}, {}
        for name, text in bindings.items():
            if text:
                try:
                    wanted[name] = parse_hotkey(text)
                except HotkeyError as e:
                    failed[name] = e
        for name, key in self.backend.start(wanted).items():
            failed[name] = HotkeyError(key)
        return failed

    def stop(self):
        self.backend.stop()
