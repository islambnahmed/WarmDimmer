"""The parts that decide what the screen should look like, without a screen."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from warmdimmer import gamma, hotkeys  # noqa: E402
from warmdimmer.platforms.base import Monitor  # noqa: E402


class FakeSystem:
    """Two screens; `refuses` take no ramps, `limit` clamps like Windows does."""

    def __init__(self, keeps_calibration=False, refuses=(), limit=None, start=None):
        self.KEEPS_CALIBRATION, self.refuses, self.limit = keeps_calibration, refuses, limit
        self.start = start or list(gamma.identity_ramp())
        self.ramps, self.writes = {"A": self.start, "B": self.start}, 0

    def enumerate_monitors(self):
        return [Monitor("A", (0, 0, 100, 100), True), Monitor("B", (100, 0, 100, 100), False)]

    def gamma_supported(self, device):
        return device not in self.refuses

    def get_ramp(self, device):
        return self.ramps[device]

    def set_ramp(self, device, ramp):
        self.writes += 1
        if self.limit and ramp[767] < self.limit:
            return False
        self.ramps[device] = list(ramp)
        return True

    def after_restore(self):
        pass


class Gamma(unittest.TestCase):
    def controller(self, **kw):
        self.system = FakeSystem(**kw)
        patch = mock.patch.object(gamma, "system", self.system)
        patch.start()
        self.addCleanup(patch.stop)
        return gamma.GammaController()

    def test_warm_is_less_blue_and_restore_undoes_it(self):
        c = self.controller()
        self.assertEqual(c.apply(3000, 0.8), 1.0)
        ramp = self.system.ramps["A"]
        self.assertAlmostEqual(ramp[255] / 65535, 0.8, places=2)
        self.assertLess(ramp[767], ramp[511])
        self.assertLess(ramp[511], ramp[255])
        c.restore()
        self.assertEqual(self.system.ramps["A"], self.system.start)

    def test_a_colour_profile_stays_underneath(self):
        profile = [int(v * 0.9) for v in gamma.identity_ramp()]
        c = self.controller(keeps_calibration=True, start=profile)
        c.apply(6500, 0.5)
        self.assertAlmostEqual(self.system.ramps["A"][255], profile[255] * 0.5, delta=2)
        c.restore()
        self.assertEqual(self.system.ramps["A"], profile)

    def test_a_curved_ramp_after_a_crash_is_not_kept_elsewhere(self):
        c = self.controller(start=[v // 2 for v in gamma.identity_ramp()])
        c.apply(3000, 0.8)
        c.restore()
        self.assertEqual(self.system.ramps["A"], list(gamma.identity_ramp()))

    def test_a_screen_that_takes_no_ramps_is_reported_not_retried(self):
        c = self.controller(refuses=("B",))
        self.assertEqual(c.apply(3000, 0.8), 1.0)
        self.assertEqual(c.refused, {"B"})
        self.assertFalse(c.limited)
        self.assertEqual(self.system.writes, 1)
        c.apply(6500, 1.0)
        self.assertEqual(c.refused, set())

    def test_an_excluded_screen_gets_no_overlay(self):
        c = self.controller(refuses=("B",))
        c.set_enabled("B", False)
        c.apply(3000, 0.8)
        self.assertEqual(c.refused, set())

    def test_clamped_driver(self):
        c = self.controller(limit=40000)
        factor = c.apply(6500, 0.5)
        self.assertTrue(c.limited)
        self.assertTrue(0.7 < factor < 0.8, factor)


class Tint(unittest.TestCase):
    def test_neutral_needs_no_overlay(self):
        self.assertEqual(gamma.overlay_tint(6500, 1.0)[0], 0.0)

    def test_dimming_alone_is_plain_black(self):
        alpha, color = gamma.overlay_tint(6500, 0.6)
        self.assertAlmostEqual(alpha, 0.4)
        self.assertEqual(color, "#000000")

    def test_white_comes_out_warm(self):
        alpha, color = gamma.overlay_tint(3000, 1.0)
        r, g, b = ((1 - alpha) + alpha * int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        self.assertAlmostEqual(r, 1.0, places=2)
        self.assertTrue(b < g < r)


class Hotkeys(unittest.TestCase):
    def fails_with(self, text, key):
        with self.assertRaises(hotkeys.HotkeyError) as caught:
            hotkeys.parse_hotkey(text)
        self.assertEqual(caught.exception.key, key)

    def test_the_defaults_work_on_every_system(self):
        from warmdimmer.config import DEFAULTS
        parsed = [hotkeys.parse_hotkey(text) for text in DEFAULTS["hotkeys"].values()]
        self.assertEqual(len(set(parsed)), len(parsed))

    def test_reasons(self):
        self.fails_with("", "hotkeys.err_empty")
        self.fails_with("ctrl+alt", "hotkeys.err_no_key")
        self.fails_with("a", "hotkeys.err_no_modifier")
        self.fails_with("ctrl+a+b", "hotkeys.err_two_keys")
        self.fails_with("ctrl+nonsense", "hotkeys.err_unknown")

    def test_one_bad_entry_does_not_stop_the_others(self):
        class Backend:
            def __init__(self, on_press): self.got = {}
            def start(self, wanted): self.got = wanted; return {"b": "hotkeys.err_in_use"}
            def stop(self): pass

        with mock.patch.object(hotkeys.system, "HotkeyBackend", Backend):
            manager = hotkeys.HotkeyManager(None)
            failed = manager.set_bindings({"a": "ctrl+f1", "b": "ctrl+f2", "c": "ctrl+zz", "d": ""})
        self.assertEqual(set(manager.backend.got), {"a", "b"})
        self.assertEqual({k: e.key for k, e in failed.items()},
                         {"b": "hotkeys.err_in_use", "c": "hotkeys.err_unknown"})


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux only")
class Resample(unittest.TestCase):
    def test_round_trip_keeps_the_ends(self):
        from warmdimmer.platforms.linux import _resample
        line = [i * 257 for i in range(256)]
        for size in (256, 1024, 4096):
            stretched = _resample(line, size)
            self.assertEqual((len(stretched), stretched[0], stretched[-1]), (size, 0, 65535))
            back = _resample(stretched, 256)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(back, line)), 1)


if __name__ == "__main__":
    unittest.main()
