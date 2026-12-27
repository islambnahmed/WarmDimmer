"""Text that Tk cannot draw itself on this system, as pictures for its widgets."""
from tkinter import font as tkfont

from . import i18n


def _pixels(widget, font):
    actual = tkfont.Font(root=widget, font=font).actual()
    size, bold = actual["size"], actual["weight"] == "bold"
    scaling = float(widget.tk.call("tk", "scaling"))
    return max(6, int(round(size * scaling if size > 0 else -size))), bold


def measure(widget, text, font):
    if i18n.needs_drawing(text):
        from . import shaping
        return shaping.measure(text, *_pixels(widget, font))
    return tkfont.Font(root=widget, font=font).measure(text)


def picture(widget, text, font, color, justify="left", margin=(0, 0)):
    """A Tk image of the text, or None when Tk can draw it."""
    if not i18n.needs_drawing(text):
        return None
    from PIL import ImageTk
    from . import shaping
    color = "#%02x%02x%02x" % tuple(c >> 8 for c in widget.winfo_rgb(color))
    return ImageTk.PhotoImage(shaping.draw(text, *_pixels(widget, font), color, justify, margin),
                              master=widget)


def menu_label(menu, text, font, color):
    """The options that give a menu entry its text."""
    image = picture(menu, text, font, color)
    if image is None:
        return {"label": i18n.embed(text)}
    menu.pictures = getattr(menu, "pictures", []) + [image]      # Tk does not keep it
    return {"image": image}


class CanvasText:
    """A centred line of text on a canvas."""

    def __init__(self, canvas, x, y, text, font, fill):
        self.canvas, self.font, self.text, self.color = canvas, font, None, fill
        self.words = canvas.create_text(x, y, text="", fill=fill, font=font)
        self.image = canvas.create_image(x, y)
        self.items = (self.words, self.image)
        self.set(text)

    @classmethod
    def keep(cls, canvas, *args):
        """One that nobody will change, held by the canvas it is on."""
        made = cls(canvas, *args)
        canvas.texts = getattr(canvas, "texts", []) + [made]
        return made

    def set(self, text):
        if text != self.text:
            self.text = text
            self._draw()

    def fill(self, color):
        self.color = color
        self._draw()

    def _draw(self):
        self._kept = picture(self.canvas, self.text, self.font, self.color)
        self.canvas.itemconfigure(self.image, image=self._kept or "")
        self.canvas.itemconfigure(self.words, fill=self.color,
                                  text="" if self._kept else i18n.embed(self.text))
