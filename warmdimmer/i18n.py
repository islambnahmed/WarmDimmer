"""
Interface languages.

Every string the user sees lives in locales/<code>.json and is fetched with
t("tab.break").  en.json is the reference: a key missing from another language
falls back to it, so an incomplete translation still gives a working app.

Adding a language: copy en.json, translate the values, add one line to
LANGUAGES below, then run  python -m unittest discover tests

Two things Tk does not do for us are handled here as well:

  Right-to-left text.  Windows and macOS join and order Arabic letters, but
  Tk always asks for a left-to-right paragraph, so a sentence that mixes in a
  number or a Latin word comes out in the wrong order.  Every line is wrapped
  in Unicode embedding marks to state its direction, which is also why such
  text has to be broken into lines here rather than by Tk.  On Linux nothing
  joins or orders them, so shaping.py draws those lines instead.

  Chinese and Japanese line breaks.  Tk only breaks at spaces, and these
  languages have none.
"""
import functools
import json
import locale
import os
import re

from .platforms import system

LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")
DEFAULT = "en"
AUTO = "auto"

# code -> the language's own name, in the order the picker shows them
LANGUAGES = {
    "en": "English",
    "ar": "العربية",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "hi": "हिन्दी",
    "id": "Bahasa Indonesia",
    "it": "Italiano",
    "ja": "日本語",
    "ko": "한국어",
    "pl": "Polski",
    "pt": "Português (Brasil)",
    "ru": "Русский",
    "tr": "Türkçe",
    "zh": "简体中文",
}

RTL = {"ar"}
_BREAK_ANYWHERE = {"ja", "zh"}

# Scripts whose letters change shape or order; see shaping.py.
_COMPLEX = re.compile("[\u0590-\u08ff\u0900-\u0dff\ufb1d-\ufdff\ufe70-\ufeff]")
_RLE, _PDF = "\u202b", "\u202c"
_RTL_LETTER = re.compile("[\u0590-\u08ff]")
_NOT_AT_LINE_START = "。，、；：！？）」』”％ー・.,;:!?)%"
_NOT_AT_LINE_END = "（「『“("


# ----------------------------------------------------------------- loading
def _read(code):
    with open(os.path.join(LOCALE_DIR, code + ".json"), encoding="utf-8") as f:
        return json.load(f)


_reference = _read(DEFAULT)
_strings = _reference
_current = DEFAULT


def _match(tag):
    """'pt-BR' or 'ar_EG.UTF-8' -> a code we ship, or None."""
    code = re.split(r"[-_.]", str(tag or "").lower())[0]
    return code if code in LANGUAGES else None


def system_language():
    """The first of the user's system languages that we have."""
    for tag in _system_tags():
        code = _match(tag)
        if code:
            return code
    return DEFAULT


def _system_tags():
    tags = system.language_tags()
    if tags:
        return tags
    try:
        return [locale.getlocale()[0]]
    except ValueError:
        return []


def set_language(choice):
    """choice is a code from LANGUAGES, or 'auto' to follow the system."""
    global _current, _strings
    code = choice if choice in LANGUAGES else system_language()
    try:
        _strings = _read(code)
        _current = code
    except (OSError, ValueError):
        _strings, _current = _reference, DEFAULT
    return _current


def current():
    return _current


def is_rtl():
    return _current in RTL


def t(key, /, **values):
    text = _strings.get(key) or _reference[key]
    return text.format(**values) if values else text


def upper(text):
    """Section titles are set in capitals; Turkish has its own rule for i."""
    if _current == "tr":
        text = text.replace("i", "İ").replace("ı", "I")
    return text.upper()


def font_family():
    return system.font_family(_current)


# ------------------------------------------------------ values kept in config
# The default presets and break message are saved in config.json in English.
# While they still hold that default they follow the interface language; once
# the user has typed something of their own it is shown untouched.
_PRESET_KEYS = {"Day": "preset.day", "Office": "preset.office", "Evening": "preset.evening",
                "Night": "preset.night", "Bed": "preset.bed"}


def preset_name(stored):
    key = _PRESET_KEYS.get(stored)
    return t(key) if key else stored


def break_message(stored):
    return t("break.message_default") if stored == _reference["break.message_default"] else stored


def store_break_message(typed):
    """The inverse: an untouched or empty box keeps following the language."""
    default = t("break.message_default")
    typed = (typed or "").strip()
    return _reference["break.message_default"] if typed in ("", default) else typed


# ------------------------------------------------------------------- layout
def embed(text):
    """
    Mark each line as right-to-left when the interface is.  Lines with no
    Arabic in them, such as "4200 K", keep their own order.
    """
    if not is_rtl() or system.DRAWS_OWN_TEXT:
        return text
    return "\n".join(_RLE + line + _PDF if _RTL_LETTER.search(line) else line
                     for line in text.split("\n"))


def needs_drawing(text):
    """Tk cannot show this text properly here, so shaping.py has to."""
    return system.DRAWS_OWN_TEXT and bool(_COMPLEX.search(text)) and _can_draw()


@functools.lru_cache(maxsize=None)
def _can_draw():
    from . import shaping
    return shaping.available()


def _pieces(line):
    """Split where a line may break.  Each piece carries its trailing spaces."""
    if _current not in _BREAK_ANYWHERE:
        return re.findall(r"\S+\s*", line)
    out = []
    for piece in re.findall(r"[\x21-\x7e]+\s*|\S\s*", line):
        if out and (piece[0] in _NOT_AT_LINE_START or out[-1].rstrip()[-1] in _NOT_AT_LINE_END):
            out[-1] += piece
        else:
            out.append(piece)
    return out


def layout(text, measure=None, width=0):
    """
    Text ready for a Tk widget.  measure(str) -> pixels and width are needed
    only where the text may wrap; other languages are left for Tk to wrap.
    """
    if width and measure and (is_rtl() or _current in _BREAK_ANYWHERE or needs_drawing(text)):
        lines = []
        for line in text.split("\n"):
            row = ""
            for piece in _pieces(line):
                if row and measure((row + piece).rstrip()) > width:
                    lines.append(row.rstrip())
                    row = piece
                else:
                    row += piece
            lines.append(row.rstrip())
        text = "\n".join(lines)
    return embed(text)
