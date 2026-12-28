"""
Arabic and Hindi on Linux.  Tk draws text there letter by letter: Arabic comes
out disconnected and backwards, Hindi with its vowel signs in the wrong place.
So labels in those languages are drawn by Pillow, whose Raqm engine shapes
properly, and handed to Tk as pictures.  Windows and macOS never come here.
"""
import ctypes
import functools
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont, features

_RTL = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")
_SCRIPT = re.compile("[\u0590-\u08ff\u0900-\u097f\u200c-\u200f\ufb1d-\ufdff\ufe70-\ufeff]")


def available():
    return features.check("raqm") and _font_file("ar", False) is not None


def _ask(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _parse(line):
    path, _, index = line.rpartition("|")
    return (path, int(index or 0) & 0xFFFF) if path else None


@functools.lru_cache(maxsize=None)
def _font_file(language, bold):
    """(path, index) of a font with the script in it, and Latin if possible, or None."""
    style = "bold" if bold else "regular"
    # Labels mix in Latin words and digits, so a font that has both comes first.
    both = {line for line in _ask("fc-list", f":lang={language}:charset=30 41 61 25",
                                 "-f", "%{file}|%{index}\n").splitlines() if line}
    ranked = _ask("fc-match", "-s", f"sans-serif:{style}:lang={language}",
                 "-f", "%{file}|%{index}\n").splitlines()
    return _parse(([r for r in ranked if r in both] or ranked or [""])[0])


@functools.lru_cache(maxsize=64)
def _open(path, index, pixels):
    return ImageFont.truetype(path, pixels, index=index, layout_engine=ImageFont.Layout.RAQM)


@functools.lru_cache(maxsize=64)
def _font(rtl, pixels, bold):
    language = "ar" if rtl else "hi"
    path, index = _font_file(language, bold) or _font_file(language, False)
    return _open(path, index, pixels)


@functools.lru_cache(maxsize=None)
def _has(font, char):
    """Whether the font can show it; what it cannot show looks like U+10FFFF."""
    return bytes(font.getmask(char)) != bytes(font.getmask("\U0010ffff"))


@functools.lru_cache(maxsize=None)
def _other_font(char, pixels, bold):
    """A font for a character that the script's own font lacks, or None."""
    style = "bold" if bold else "regular"
    for wanted in ("41 4b 61 28 30", f"{ord(char):x}"):       # one for all of Latin if it can
        found = _parse(_ask("fc-match", f"sans-serif:{style}:charset={wanted}",
                            "-f", "%{file}|%{index}\n").strip())
        if found:
            font = _open(*found, pixels)
            if _has(font, char):
                return font
    return None


def _levels(line):
    """The bidi level of every character: even runs left to right, odd the other way."""
    if not _RTL.search(line):
        return [0] * len(line)
    size = len(line)
    chars = (ctypes.c_uint32 * size)(*map(ord, line))
    types, levels = (ctypes.c_uint32 * size)(), (ctypes.c_int8 * size)()
    paragraph = ctypes.c_uint32(0x111)                       # FRIBIDI_PAR_RTL
    fribidi = ctypes.CDLL("libfribidi.so.0")                 # Pillow's Raqm needs it too
    fribidi.fribidi_get_bidi_types(chars, size, types)
    fribidi.fribidi_get_par_embedding_levels(types, size, ctypes.byref(paragraph), levels)
    return list(levels)


@functools.lru_cache(maxsize=512)
def _line(line, pixels, bold):
    """[(text, font, direction, width)] from left to right.  Pillow does not
    change fonts halfway through a line, and many Hindi and Arabic fonts have
    no Latin letters."""
    main = _font(bool(_RTL.search(line)), pixels, bold)
    fonts = [main if _SCRIPT.match(c) or c.isspace() or _has(main, c)
             else _other_font(c, pixels, bold) or main for c in line]
    if all(font is main for font in fonts):
        direction = "rtl" if _RTL.search(line) else "ltr"
        return [(line, main, direction, main.getlength(line, direction=direction))]
    runs = []
    for char, font, level in zip(line, fonts, _levels(line)):
        if runs and runs[-1][1] is font and runs[-1][2] == level:
            runs[-1][0] += char
        else:
            runs.append([char, font, level])
    for level in range(max(run[2] for run in runs), 0, -1):
        start = 0
        while start < len(runs):
            end = start
            while end < len(runs) and runs[end][2] >= level:
                end += 1
            runs[start:end] = runs[start:end][::-1]
            start = end + 1
    pieces = [(text, font, "rtl" if level % 2 else "ltr") for text, font, level in runs]
    return [(*piece, piece[1].getlength(piece[0], direction=piece[2])) for piece in pieces]


def measure(text, pixels, bold):
    return int(sum(width for *_, width in _line(text, pixels, bold)) + 0.5)


def draw(text, pixels, bold, color, justify="right", margin=(0, 0)):
    """An RGBA image of the text, already broken into lines, with an empty
    margin around it because Tk ignores a widget's own padding for images."""
    lines = [_line(line, pixels, bold) for line in text.split("\n")]
    widths = [int(sum(width for *_, width in line) + 0.5) for line in lines]
    metrics = [font.getmetrics() for line in lines for _, font, _, _ in line]
    metrics.append(_font(bool(_RTL.search(text)), pixels, bold).getmetrics())
    ascent, height = max(a for a, _ in metrics), max(a for a, _ in metrics) + max(d for _, d in metrics)
    # Room for strokes that reach outside their own advance width.
    pad = max(1, pixels // 8)
    image = Image.new("RGBA", (max(widths) + 2 * (pad + margin[0]),
                               height * len(lines) + 2 * margin[1]), color + "00")
    pen = ImageDraw.Draw(image)
    for n, (line, width) in enumerate(zip(lines, widths)):
        spare = max(widths) - width
        x = pad + margin[0] + {"right": spare, "center": spare // 2}.get(justify, 0)
        for piece, font, direction, advance in line:
            pen.text((x, margin[1] + n * height + ascent), piece, font=font, fill=color,
                     direction=direction, anchor="ls")
            x += advance
    return image
