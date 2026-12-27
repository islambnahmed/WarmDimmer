"""
Arabic and Hindi on Linux.  Tk draws text there letter by letter: Arabic comes
out disconnected and backwards, Hindi with its vowel signs in the wrong place.
So labels in those languages are drawn by Pillow, whose Raqm engine shapes
properly, and handed to Tk as pictures.  Windows and macOS never come here.
"""
import functools
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont, features

_RTL = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")


def available():
    return features.check("raqm") and _font_file("ar", False) is not None


@functools.lru_cache(maxsize=None)
def _font_file(language, bold):
    """(path, index) of a font with the script and Latin in it, or None."""
    style = "bold" if bold else "regular"

    def ask(*command):
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    # Labels mix in Latin words and digits, and Pillow does not switch fonts
    # halfway, so a font that has both comes first.
    both = {line for line in ask("fc-list", f":lang={language}:charset=30 41 61 25",
                                 "-f", "%{file}|%{index}\n").splitlines() if line}
    ranked = ask("fc-match", "-s", f"sans-serif:{style}:lang={language}",
                 "-f", "%{file}|%{index}\n").splitlines()
    for line in [r for r in ranked if r in both] or ranked[:1]:
        path, _, index = line.rpartition("|")
        if path:
            return path, int(index or 0) & 0xFFFF
    return None


@functools.lru_cache(maxsize=64)
def _font(rtl, pixels, bold):
    language = "ar" if rtl else "hi"
    path, index = _font_file(language, bold) or _font_file(language, False)
    return ImageFont.truetype(path, pixels, index=index, layout_engine=ImageFont.Layout.RAQM)


def _font_for(text, pixels, bold):
    return _font(bool(_RTL.search(text)), pixels, bold)


def _direction(text):
    return "rtl" if _RTL.search(text) else "ltr"


def measure(text, pixels, bold):
    return int(_font_for(text, pixels, bold).getlength(text, direction=_direction(text)) + 0.5)


def draw(text, pixels, bold, color, justify="right", margin=(0, 0)):
    """An RGBA image of the text, already broken into lines, with an empty
    margin around it because Tk ignores a widget's own padding for images."""
    font = _font_for(text, pixels, bold)
    ascent, descent = font.getmetrics()
    lines = text.split("\n")
    widths = [int(font.getlength(line, direction=_direction(line)) + 0.5) for line in lines]
    # Room for strokes that reach outside their own advance width.
    pad = max(1, pixels // 8)
    height = ascent + descent
    image = Image.new("RGBA", (max(widths) + 2 * (pad + margin[0]), height * len(lines) + 2 * margin[1]), color + "00")
    pen = ImageDraw.Draw(image)
    for n, (line, width) in enumerate(zip(lines, widths)):
        spare = max(widths) - width
        x = pad + margin[0] + {"right": spare, "center": spare // 2}.get(justify, 0)
        pen.text((x, margin[1] + n * height), line, font=font, fill=color, direction=_direction(line))
    return image
