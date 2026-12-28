import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from warmdimmer import i18n


@unittest.skipUnless(sys.platform.startswith("linux"), "Tk draws these itself elsewhere")
class Shaping(unittest.TestCase):
    def test_every_character_has_a_font(self):
        from warmdimmer import shaping
        if not shaping.available():
            self.skipTest("no Raqm or no Arabic font here")
        self.addCleanup(i18n.set_language, "en")
        for language in ("ar", "hi"):
            i18n.set_language(language)
            text = " ".join((i18n.t("language.title"), i18n.t("ranges.step_temperature"), "LANGUAGE (K) (ms) 80% \u25be"))
            for piece, font, _, _ in shaping._line(text, 14, False):
                for char in piece:
                    if not char.isspace() and not shaping._SCRIPT.match(char):
                        self.assertTrue(shaping._has(font, char), (language, char, font.path))

    def test_order(self):
        from warmdimmer import shaping
        if not shaping.available():
            self.skipTest("no Raqm or no Arabic font here")
        self.assertEqual(shaping._levels("ab 1"), [0] * 4)
        self.assertEqual(shaping._levels("\u0627\u0628 K 12"), [1, 1, 1, 2, 2, 2, 2])


if __name__ == "__main__":
    unittest.main()
