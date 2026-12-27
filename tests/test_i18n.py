"""Checks every translation.  Runs anywhere: python -m unittest discover tests"""
import json
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from warmdimmer import i18n  # noqa: E402


def load(code):
    with open(os.path.join(i18n.LOCALE_DIR, code + ".json"), encoding="utf-8") as f:
        # a key written twice would silently drop the first value
        pairs = json.load(f, object_pairs_hook=list)
    assert len(pairs) == len(dict(pairs)), f"{code}.json repeats a key"
    return dict(pairs)


def placeholders(text):
    return sorted(re.findall(r"\{(\w+)\}", text))


class Translations(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_files_match_the_language_list(self):
        files = {f[:-5] for f in os.listdir(i18n.LOCALE_DIR) if f.endswith(".json")}
        self.assertEqual(files, set(i18n.LANGUAGES))

    def test_complete_with_the_same_placeholders(self):
        reference = load("en")
        for code in i18n.LANGUAGES:
            strings = load(code)
            self.assertEqual(set(strings), set(reference), code)
            for key, text in strings.items():
                with self.subTest(language=code, key=key):
                    self.assertTrue(text.strip())
                    self.assertEqual(placeholders(text), placeholders(reference[key]))

    def test_every_key_used_in_the_code_exists(self):
        reference, used = load("en"), set()
        folder = os.path.join(ROOT, "warmdimmer")
        for name in os.listdir(folder):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    code = f.read()
                used |= set(re.findall(r'\bt\("([\w.]+)"[,)]', code))
                for pair in re.findall(r'\bos_text\("([\w.]+)", "([\w.]+)"', code):
                    used |= set(pair)
        self.assertGreater(len(used), 80)
        self.assertEqual(used - set(reference), set())


class Behaviour(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_language_tags(self):
        self.assertEqual(i18n._match("pt-BR"), "pt")
        self.assertEqual(i18n._match("zh-Hans-CN"), "zh")
        self.assertEqual(i18n._match("ar_EG.UTF-8"), "ar")
        self.assertIsNone(i18n._match("sv-SE"))
        self.assertIsNone(i18n._match(None))

    def test_defaults_follow_the_language_but_user_text_does_not(self):
        i18n.set_language("de")
        self.assertEqual(i18n.preset_name("Night"), "Nacht")
        self.assertEqual(i18n.preset_name("Mein Profil"), "Mein Profil")
        english = "Time to rest your eyes"
        shown = i18n.break_message(english)
        self.assertNotEqual(shown, english)
        self.assertEqual(i18n.store_break_message(shown), english)
        self.assertEqual(i18n.store_break_message("  "), english)
        self.assertEqual(i18n.store_break_message("Steh auf"), "Steh auf")

    def test_turkish_capitals(self):
        i18n.set_language("tr")
        self.assertEqual(i18n.upper("dil ısı"), "DİL ISI")

    def test_arabic_lines_are_wrapped_then_marked(self):
        i18n.set_language("ar")
        # as on Windows and macOS; Linux gets pictures of the text instead
        patch = mock.patch.object(i18n.system, "DRAWS_OWN_TEXT", False)
        patch.start()
        self.addCleanup(patch.stop)
        out = i18n.layout("كل عشرين دقيقة راحة", len, 11).split("\n")
        self.assertEqual(len(out), 2)
        for line in out:
            self.assertTrue(line.startswith("\u202b") and line.endswith("\u202c"))
        self.assertEqual(i18n.layout("4200 K"), "4200 K")

    def test_chinese_wraps_without_spaces_or_leading_punctuation(self):
        i18n.set_language("zh")
        text = "看看远处，让眼睛放松。"
        out = i18n.layout(text, len, 4).split("\n")
        self.assertEqual("".join(out), text)
        self.assertGreater(len(out), 1)
        for line in out:
            self.assertNotIn(line[0], "，。")

    def test_other_languages_are_left_to_tk(self):
        text = "a long line that Tk can wrap by itself"
        self.assertEqual(i18n.layout(text, len, 5), text)


if __name__ == "__main__":
    unittest.main()
