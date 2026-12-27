"""Tkinter main window: dark, compact, two controls, presets, settings."""
import copy
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import ImageTk

from . import APP_NAME, __version__, i18n, textdraw
from .breaks import DUE, format_left
from .config import APP_DIR
from .gamma import temperature_hex
from .i18n import t
from .platforms import system
from .tray import make_icon_image

if system.HAS_TEXT_TAB:
    from . import textclarity as tc

# ------------------------------------------------------------------ theme
BG = "#121419"
PANEL = "#1b1e26"
PANEL2 = "#252a35"
PANEL3 = "#303645"
BORDER = "#2b303c"
TEXT = "#eceef2"
MUTED = "#8d93a1"
ACCENT = "#ffa94d"
BRIGHT = "#e9ecf3"
GOOD = "#5ad19a"
WARN = "#f2c94c"
DANGER = "#ff6b6b"



def apply_language():
    """
    Set the fonts and the reading direction for the current language.  Widgets
    read these when they are created, so the window is rebuilt after a change.
    START is the side a line of text begins on: left, or right in Arabic.
    """
    global FAMILY, FONT, FONT_S, FONT_B, FONT_H, FONT_T, FONT_BIG
    global START, END, W, E
    FAMILY = i18n.font_family()
    FONT = (FAMILY, 10)
    FONT_S = (FAMILY, 9)
    FONT_B = (FAMILY, 10, "bold")
    FONT_H = (FAMILY, 8, "bold")
    FONT_T = (FAMILY, 14, "bold")
    FONT_BIG = (FAMILY, 20, "bold")
    START, END = ("right", "left") if i18n.is_rtl() else ("left", "right")
    W, E = ("e", "w") if i18n.is_rtl() else ("w", "e")


apply_language()


def gap(start, end):
    """A padx pair given in reading order."""
    return (end, start) if i18n.is_rtl() else (start, end)


S = system.ui_scale()
ON_WINDOWS = system.NAME == "windows"
RIGHT_CLICK = ("<Button-2>", "<Control-Button-1>") if system.NAME == "mac" else ("<Button-3>",)


def px(n):
    return int(round(n * S))


BODY_WIDTH = px(364)      # room inside a card on the scrolling tabs


# ------------------------------------------------------------------ widgets
class _Localised:
    """Passes text through i18n.layout, so right-to-left and unspaced scripts
    are ordered and wrapped properly wherever the text is set."""

    def __init__(self, master=None, **kw):
        self._raw, self._picture = kw.pop("text", ""), None
        super().__init__(master, **kw)
        self.configure(text=self._raw)

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self._raw = kw["text"]
        redraw = kw.keys() & {"text", "font", "wraplength"}
        if redraw or (self._picture and kw.keys() & {"fg", "state", "disabledforeground"}):
            def now(option):
                return kw.get(option, self.cget(option))
            font = now("font")
            text = i18n.layout(self._raw, lambda s: textdraw.measure(self, s, font),
                               int(str(now("wraplength"))))
            color = now("disabledforeground" if str(now("state")) == "disabled" else "fg")
            before = self._picture
            self._picture = textdraw.picture(self, text, font, str(color) or MUTED,
                                             str(now("justify")),
                                             tuple(int(self.winfo_fpixels(now(side))) for side in ("padx", "pady")))
            kw["text"] = "" if self._picture else text
            if self._picture or before:
                kw["image"] = self._picture or ""
        return super().configure(cnf, **kw)

    config = configure


class Label(_Localised, tk.Label):
    pass


class _NativeButton(_Localised, tk.Button):
    if system.NAME == "linux":
        def __init__(self, master=None, **kw):      # no light frame around each one
            super().__init__(master, highlightthickness=0, **kw)


class _LabelButton(Label):
    """macOS paints its own button over whatever colours it is given."""

    def __init__(self, master=None, command=None, **kw):
        self._command = command
        super().__init__(master, **kw)
        self.bind("<Enter>", lambda e: self._hover("active"))
        self.bind("<Leave>", lambda e: self._hover("normal"))
        self.bind("<ButtonRelease-1>", self._released)

    def configure(self, cnf=None, **kw):
        if "command" in kw:
            self._command = kw.pop("command")
        return super().configure(cnf, **kw)

    config = configure

    def _hover(self, state):
        if str(self.cget("state")) != "disabled":
            self.configure(state=state)

    def _released(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        if self._command and str(self.cget("state")) != "disabled":
            self._command()


Button = _LabelButton if system.NAME == "mac" else _NativeButton


class Checkbutton(_Localised, tk.Checkbutton):
    pass


def os_text(windows, elsewhere, **values):
    """For the few strings that name Windows or describe its tray."""
    return t(windows if ON_WINDOWS else elsewhere, **values)


def on_wheel(bind, turn):
    """bind is widget.bind or bind_all; turn gets +1 per notch up, -1 down."""
    if system.NAME == "linux":
        bind("<Button-4>", lambda e: turn(1))
        bind("<Button-5>", lambda e: turn(-1))
    else:
        bind("<MouseWheel>", lambda e: turn(1 if e.delta > 0 else -1))


def off_wheel(unbind_all):
    for event in ("<MouseWheel>",) + (("<Button-4>", "<Button-5>") if system.NAME == "linux" else ()):
        unbind_all(event)


class Slider(tk.Canvas):
    """Flat slider. Supports reversed ranges (from_ > to)."""

    def __init__(self, master, from_, to, value=None, step=1, command=None,
                 fill=ACCENT, track=PANEL3, knob="#f7f7f9", **kw):
        super().__init__(master, height=px(30), bg=kw.pop("bg", PANEL),
                         highlightthickness=0, cursor="hand2", **kw)
        self.from_, self.to, self.step = from_, to, step
        self.command = command
        self.fill, self.track, self.knob = fill, track, knob
        self.value = from_ if value is None else value
        self.pad = px(12)
        self._dragging = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_dragging", False))
        on_wheel(self.bind, self._nudge)
        self.rtl = i18n.is_rtl()         # runs from the right, like the text
        self.bind("<Left>", lambda e: self._nudge(+1 if self.rtl else -1))
        self.bind("<Right>", lambda e: self._nudge(-1 if self.rtl else +1))

    # geometry helpers
    def _lo_hi(self):
        return min(self.from_, self.to), max(self.from_, self.to)

    def _frac(self):
        span = self.to - self.from_
        return 0.0 if span == 0 else (self.value - self.from_) / span

    def _x_range(self):
        """Pixel positions of from_ and to."""
        lo, hi = self.pad, max(self.pad + 1, self.winfo_width() - self.pad)
        return (hi, lo) if self.rtl else (lo, hi)

    def _draw(self):
        self.delete("all")
        h = self.winfo_height()
        y = h / 2
        x0, x1 = self._x_range()
        w = px(6)
        self.create_line(x0, y, x1, y, width=w, fill=self.track, capstyle="round")
        xk = x0 + (x1 - x0) * self._frac()
        if abs(xk - x0) > 1:
            self.create_line(x0, y, xk, y, width=w, fill=self.fill, capstyle="round")
        r = px(9)
        self.create_oval(xk - r, y - r, xk + r, y + r, fill=self.knob, outline=self.fill, width=px(2))

    def _value_from_x(self, x):
        x0, x1 = self._x_range()
        frac = max(0.0, min(1.0, (x - x0) / (x1 - x0)))
        v = self.from_ + frac * (self.to - self.from_)
        v = self.from_ + round((v - self.from_) / self.step) * self.step
        lo, hi = self._lo_hi()
        return int(max(lo, min(hi, v)))

    def _press(self, e):
        self.focus_set()
        self._dragging = True
        self.set(self._value_from_x(e.x), fire=True)

    def _drag(self, e):
        if self._dragging:
            self.set(self._value_from_x(e.x), fire=True)

    def _nudge(self, d):
        sign = 1 if self.to >= self.from_ else -1
        lo, hi = self._lo_hi()
        self.set(int(max(lo, min(hi, self.value + d * sign * self.step))), fire=True)

    def set(self, value, fire=False):
        lo, hi = self._lo_hi()
        value = int(max(lo, min(hi, value)))
        changed = value != self.value
        self.value = value
        self._draw()
        if fire and changed and self.command:
            self.command(value)

    def set_range(self, from_, to):
        self.from_, self.to = from_, to
        self.set(self.value)

    def set_fill(self, color):
        self.fill = color
        self._draw()


class Toggle(tk.Canvas):
    def __init__(self, master, value=True, command=None, small=False, **kw):
        self.w, self.h = (px(36), px(18)) if small else (px(48), px(24))
        super().__init__(master, width=self.w, height=self.h, bg=kw.pop("bg", BG),
                         highlightthickness=0, cursor="hand2", **kw)
        self.value = value
        self.command = command
        self.bind("<Button-1>", lambda e: self.set(not self.value, fire=True))
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.w, self.h
        r = h / 2
        color = ACCENT if self.value else PANEL3
        self.create_oval(0, 0, h, h, fill=color, outline=color)
        self.create_oval(w - h, 0, w, h, fill=color, outline=color)
        self.create_rectangle(r, 0, w - r, h, fill=color, outline=color)
        pad = max(2, h // 8)
        k = h - 2 * pad
        x = (w - h + pad) if self.value != i18n.is_rtl() else pad
        self.create_oval(x, pad, x + k, pad + k, fill="#ffffff", outline="#ffffff")

    def set(self, value, fire=False):
        self.value = bool(value)
        self._draw()
        if fire and self.command:
            self.command(self.value)


class Segmented(tk.Frame):
    """A row of mutually exclusive flat buttons."""

    def __init__(self, master, options, index=0, command=None, width=None, **kw):
        super().__init__(master, bg=kw.pop("bg", PANEL), **kw)
        self.command = command
        self.index = index
        self.enabled = True     # False = the choice is meaningless right now
        self.muted = False      # True = still choosable, just not being applied
        self.buttons = []
        for i, text in enumerate(options):
            b = Label(self, text=text, font=FONT_S, cursor="hand2",
                      padx=px(6), pady=px(5))
            col = len(options) - 1 - i if i18n.is_rtl() else i
            b.grid(row=0, column=col, sticky="ew", padx=gap(0 if i == 0 else px(3), 0))
            self.grid_columnconfigure(col, weight=1, minsize=(width // len(options)) if width else 0)
            b.bind("<Button-1>", lambda e, i=i: self._click(i))
            self.buttons.append(b)
        self._paint()

    def _click(self, i):
        if not self.enabled or i == self.index:
            return
        self.index = i
        self._paint()
        if self.command:
            self.command(i)

    def set(self, index):
        self.index = max(0, min(len(self.buttons) - 1, int(index)))
        self._paint()

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        self._paint()

    def set_muted(self, muted):
        """Grey it out but keep it clickable: a switched-off section can still
        be configured, and the choice is applied when the switch goes on."""
        self.muted = bool(muted)
        self._paint()

    def _paint(self):
        for i, b in enumerate(self.buttons):
            on = (i == self.index)
            if not self.enabled:
                b.configure(bg=PANEL2, fg=BORDER, cursor="arrow")
            elif self.muted:
                b.configure(bg=PANEL3 if on else PANEL2, fg=MUTED, cursor="hand2")
            else:
                b.configure(bg=ACCENT if on else PANEL2,
                            fg="#1a1206" if on else TEXT, cursor="hand2")


class ScrollFrame(tk.Frame):
    """Vertical scroll container; put content in .inner"""

    def __init__(self, master):
        super().__init__(master, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Dark.Vertical.TScrollbar", gripcount=0, background=PANEL3, troughcolor=BG,
                        bordercolor=BG, lightcolor=PANEL3, darkcolor=PANEL3, arrowcolor=MUTED,
                        arrowsize=px(10), width=px(8))
        style.map("Dark.Vertical.TScrollbar", background=[("active", ACCENT)])
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                  style="Dark.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=BG)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side=END, fill="y")
        self.canvas.pack(side=START, fill="both", expand=True)
        self.canvas.bind("<Enter>", lambda e: on_wheel(self.canvas.bind_all, self._wheel))
        self.canvas.bind("<Leave>", lambda e: off_wheel(self.canvas.unbind_all))

    def _wheel(self, notches):
        self.canvas.yview_scroll(-notches, "units")


def field_grid(master, labels, field_chars, spin=True):
    """
    A grid of label + field pairs, filled column by column.  Two pairs sit side
    by side when every label fits next to its field, one pair per row when the
    language needs more room.  Returns (grid, place, wraplength), where
    place(n) gives the grid options for the n-th label and the n-th field.
    """
    grid = tk.Frame(master, bg=PANEL)
    grid.pack(fill="x")
    field = tkfont.Font(root=master, font=FONT).measure("0") * field_chars + px(20 if spin else 4)
    widest = max(textdraw.measure(master, text, FONT_S) for text in labels) + px(4)
    pairs = 2 if 2 * (widest + field + px(10)) <= BODY_WIDTH else 1
    per_column = -(-len(labels) // pairs)
    order = list(range(pairs * 2))
    if i18n.is_rtl():
        order.reverse()
    # Spare width goes between the pairs, or after the only one.
    for n in ((0, 2) if pairs == 2 else (1,)):
        grid.grid_columnconfigure(order[n], weight=1)

    def place(n):
        row, col = n % per_column, (n // per_column) * 2
        return (dict(row=row, column=order[col], sticky=W, pady=px(2)),
                dict(row=row, column=order[col + 1], sticky=W, padx=gap(px(4), px(6)), pady=px(2)))

    return grid, place, 0 if pairs == 2 else BODY_WIDTH - field - px(24)


def button_flow(master, buttons, pady=0):
    """Lay buttons out in reading order, starting a new row when one is full."""
    row, used = None, 0
    for b in buttons:
        b.update_idletasks()
        need = b.winfo_reqwidth()
        first = row is None or used + px(6) + need > BODY_WIDTH
        if first:
            top = pady if row is None else px(6)
            row, used = tk.Frame(master, bg=PANEL), 0
            row.pack(fill="x", pady=(top, 0))
        b.pack(in_=row, side=START, padx=gap(0 if first else px(6), 0))
        b.lift(row)
        used += need + (0 if first else px(6))


def flat_button(master, text, command, primary=False, small=False, **kw):
    bg = ACCENT if primary else PANEL2
    fg = "#1a1206" if primary else TEXT
    b = Button(master, text=text, command=command, bg=bg, fg=fg,
                  activebackground=("#ffbf74" if primary else PANEL3), activeforeground=fg,
                  relief="flat", bd=0, cursor="hand2",
                  font=(FONT_S if small else FONT_B),
                  padx=px(10 if small else 14), pady=px(3 if small else 6), **kw)
    return b


def card(parent, title, right_widget_factory=None, toggle_command=None, toggle_value=True):
    """
    A titled panel.  Pass toggle_command to give the section its own switch:
    each function on a tab is independent, so warmth can be on while dimming
    is off, and the text settings stay untouched until their own switch is on.
    Returns (outer, body) or (outer, body, toggle).
    """
    outer = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
    head = tk.Frame(outer, bg=PANEL)
    head.pack(fill="x", padx=px(14), pady=(px(10), 0))
    Label(head, text=i18n.upper(title), bg=PANEL, fg=MUTED, font=FONT_H).pack(side=START)
    toggle = None
    if toggle_command is not None:
        toggle = Toggle(head, value=toggle_value, command=toggle_command, small=True, bg=PANEL)
        toggle.pack(side=END)
    if right_widget_factory:
        right_widget_factory(head).pack(side=END, padx=gap(0, px(8) if toggle else 0))
    body = tk.Frame(outer, bg=PANEL)
    body.pack(fill="both", expand=True, padx=px(14), pady=(px(6), px(12)))
    return (outer, body, toggle) if toggle_command is not None else (outer, body)


def dark_entry(master, textvariable=None, width=18, prose=False):
    """prose is for words in the user's language, as opposed to key names."""
    entry = tk.Entry(master, textvariable=textvariable, width=width,
                     justify=START if prose else "left", bg=PANEL2, fg=TEXT,
                     insertbackground=TEXT, relief="flat", font=FONT,
                     highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
    if prose and system.DRAWS_OWN_TEXT:
        _show_drawn(entry, textvariable)
    return entry


def _show_drawn(entry, variable):
    """Cover the box with properly drawn text whenever it is not being edited."""
    cover = Label(entry, bg=PANEL2, fg=TEXT, font=FONT, anchor=W, cursor="xterm")

    def refresh(*_):
        if not entry.winfo_exists():
            return
        if i18n.needs_drawing(variable.get()) and entry.focus_get() is not entry:
            cover.configure(text=variable.get())
            cover.place(relwidth=1, relheight=1)
        else:
            cover.place_forget()

    cover.bind("<Button-1>", lambda e: entry.focus_set())
    entry.bind("<FocusIn>", lambda e: cover.place_forget())
    entry.bind("<FocusOut>", lambda e: entry.after_idle(refresh))
    trace = variable.trace_add("write", refresh)
    entry.bind("<Destroy>", lambda e: variable.trace_remove("write", trace) if e.widget is entry else None)
    refresh()


def dark_spin(master, textvariable, from_, to, inc=1, width=7):
    return tk.Spinbox(master, textvariable=textvariable, from_=from_, to=to, increment=inc,
                      width=width, bg=PANEL2, fg=TEXT, buttonbackground=PANEL3,
                      insertbackground=TEXT, relief="flat", font=FONT,
                      highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)


def dark_check(master, text, variable, command=None, wrap=330):
    look = dict(bg=PANEL, fg=TEXT, font=FONT, cursor="hand2",
                wraplength=px(wrap), justify=START)
    box = dict(variable=variable, command=command, selectcolor=PANEL2,
               activebackground=PANEL, activeforeground=TEXT, relief="flat", bd=0,
               highlightthickness=0)
    if not i18n.is_rtl():
        return Checkbutton(master, text=text, anchor=W, **look, **box)
    # Tk can only draw the box to the left of its text.
    row = tk.Frame(master, bg=PANEL)
    check = Checkbutton(row, **look, **box)
    check.pack(side=START)
    label = Label(row, text=text, **look)
    label.pack(side=START)
    label.bind("<Button-1>", lambda e: check.invoke())
    return row


class TextPrompt(tk.Toplevel):
    """Small dark prompt returning a string (or None)."""

    def __init__(self, master, title, label, initial=""):
        super().__init__(master, bg=PANEL)
        self.result = None
        self.title(title)
        self.resizable(False, False)
        self.transient(master)
        self.configure(highlightbackground=BORDER, highlightthickness=1)
        Label(self, text=label, bg=PANEL, fg=TEXT, font=FONT).pack(padx=px(16), pady=(px(14), px(6)), anchor=W)
        self.var = tk.StringVar(value=initial)
        e = dark_entry(self, self.var, width=26, prose=True)
        e.pack(padx=px(16), fill="x")
        e.icursor("end")
        e.select_range(0, "end")
        row = tk.Frame(self, bg=PANEL)
        row.pack(padx=px(16), pady=px(12), fill="x")
        flat_button(row, t("ok"), self._ok, primary=True, small=True).pack(side=END)
        flat_button(row, t("cancel"), self.destroy, small=True).pack(side=END, padx=gap(0, px(8)))
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        system.dark_title_bar(self)
        mx, my = master.winfo_rootx(), master.winfo_rooty()
        self.geometry(f"+{mx + px(60)}+{my + px(160)}")
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _ok(self):
        self.result = self.var.get()
        self.destroy()


# ------------------------------------------------------------------ window
class MainWindow:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.cfg = app.cfg
        root = self.root

        root.title(APP_NAME)
        root.configure(bg=BG)
        root.resizable(False, False)
        root.geometry(f"{px(440)}x{px(672)}")
        root.protocol("WM_DELETE_WINDOW", app.on_close_request)
        root.bind("<Escape>", lambda e: app.hide_window())
        try:
            root.tk.call("tk", "scaling", S * 96 / 72)
        except Exception:
            pass
        self._icon_img = ImageTk.PhotoImage(make_icon_image(app.temperature, app.brightness, True, 64))
        root.iconphoto(True, self._icon_img)

        self._text_jobs = {"rendering": None, "size": None}
        self._text_busy = {}
        self.text_error = None      # (translation key, values, technical detail)
        self._build("control")
        if system.HAS_TEXT_TAB:
            self._resync_enabled_sections(tc.read_state())
        system.dark_title_bar(root)
        app.add_listener(self.on_event)

    def _build(self, tab):
        apply_language()
        self.page = tk.Frame(self.root, bg=BG)
        self.page.pack(fill="both", expand=True)
        self._build_header()
        self._build_tabs()
        self._build_control_tab()
        self._build_break_tab()
        if system.HAS_TEXT_TAB:
            self._build_text_tab()
        self._build_settings_tab()
        self._show_tab(tab)
        self.on_event("state")
        self.on_event("limited")
        self.on_event("settings")
        self._fit_height()

    def rebuild(self):
        """Draw everything again after a language change, on the same tab."""
        for section, job in self._text_jobs.items():
            if job is not None:           # an edit still waiting for its delay
                self.root.after_cancel(job[0])
                self._text_apply(job[1])
        self.page.destroy()
        self._build(self.tab)

    # ---------------------------------------------------------- header
    def _build_header(self):
        h = tk.Frame(self.page, bg=BG)
        h.pack(fill="x", padx=px(18), pady=(px(16), px(8)))
        Label(h, text=APP_NAME, bg=BG, fg=TEXT, font=FONT_T).pack(side=START)
        Label(h, text=f"v{__version__}", bg=BG, fg=MUTED, font=FONT_S).pack(side=START, padx=gap(px(8), 0), pady=(px(5), 0))
        self.toggle = Toggle(h, value=self.app.enabled, command=lambda v: self.app.toggle(v))
        self.toggle.pack(side=END)
        self.toggle_label = Label(h, text=t("on"), bg=BG, fg=ACCENT, font=FONT_B)
        self.toggle_label.pack(side=END, padx=gap(0, px(10)))

    def _build_tabs(self):
        bar = tk.Frame(self.page, bg=BG)
        bar.pack(fill="x", padx=px(18))
        self.tab_buttons = {}
        tabs = ("control", "break", "text", "settings") if system.HAS_TEXT_TAB else \
            ("control", "break", "settings")
        for key in tabs:
            b = Label(bar, text=t("tab." + key), bg=BG, fg=MUTED, font=FONT_B, cursor="hand2",
                         padx=px(4), pady=px(6))
            b.pack(side=START, padx=gap(0, px(16)))
            b.bind("<Button-1>", lambda e, k=key: self._show_tab(k))
            self.tab_buttons[key] = b
        self.tab_frames = {}
        self.tab_area = tk.Frame(self.page, bg=BG)
        self.tab_area.pack(fill="both", expand=True)
        self.tab_frames["control"] = tk.Frame(self.tab_area, bg=BG)
        self.break_scroll = ScrollFrame(self.tab_area)
        self.tab_frames["break"] = self.break_scroll
        if system.HAS_TEXT_TAB:
            self.text_scroll = ScrollFrame(self.tab_area)
            self.tab_frames["text"] = self.text_scroll
        self.settings_scroll = ScrollFrame(self.tab_area)
        self.tab_frames["settings"] = self.settings_scroll

    def _show_tab(self, key):
        self.tab = key
        # ScrollFrame grabs the wheel with bind_all; drop it before switching
        # so the hidden tab does not keep stealing scroll events.
        try:
            off_wheel(self.root.unbind_all)
        except Exception:
            pass
        for k, f in self.tab_frames.items():
            if k != key:
                f.pack_forget()
            self.tab_buttons[k].configure(fg=MUTED)
        # Taking the visible tab out and putting it back leaves it blank on macOS.
        if not self.tab_frames[key].winfo_manager():
            self.tab_frames[key].pack(fill="both", expand=True)
        self.tab_buttons[key].configure(fg=TEXT)
        if key == "settings":
            self._refresh_monitor_list()
        elif key == "text":
            self._reload_text_state()
        elif key == "break":
            self._refresh_break()

    # ---------------------------------------------------------- control tab
    def _build_control_tab(self):
        f = self.tab_frames["control"]
        pad = dict(padx=px(18), pady=(px(8), 0))
        cfg = self.cfg

        # warmth
        c, body, self.warmth_toggle = card(
            f, t("warmth.title"), toggle_value=cfg["warmth_enabled"],
            toggle_command=lambda v: self.app.set_section_enabled("warmth", v))
        c.pack(fill="x", **pad)
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x")
        Label(row, text=t("warmth.label"), bg=PANEL, fg=TEXT, font=FONT).pack(side=START, anchor="s", pady=(0, px(4)))
        self.temp_value = Label(row, text="", bg=PANEL, fg=ACCENT, font=FONT_BIG)
        self.temp_value.pack(side=END)
        self.temp_slider = Slider(body, cfg["temperature_max"], cfg["temperature_min"],
                                  value=self.app.temperature, step=50,
                                  command=lambda v: self.app.set_values(temperature=v))
        self.temp_slider.pack(fill="x", pady=(px(2), 0))
        hint = tk.Frame(body, bg=PANEL)
        hint.pack(fill="x")
        Label(hint, text=t("warmth.low"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=START)
        Label(hint, text=t("warmth.high"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=END)

        # dimmer
        c, body, self.dimmer_toggle = card(
            f, t("dimmer.title"), toggle_value=cfg["dimmer_enabled"],
            toggle_command=lambda v: self.app.set_section_enabled("dimmer", v))
        c.pack(fill="x", **pad)
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x")
        Label(row, text=t("dimmer.label"), bg=PANEL, fg=TEXT, font=FONT).pack(side=START, anchor="s", pady=(0, px(4)))
        self.bright_value = Label(row, text="", bg=PANEL, fg=BRIGHT, font=FONT_BIG)
        self.bright_value.pack(side=END)
        self.bright_slider = Slider(body, cfg["brightness_min"], 100, value=self.app.brightness, step=1,
                                    fill=BRIGHT, command=lambda v: self.app.set_values(brightness=v))
        self.bright_slider.pack(fill="x", pady=(px(2), 0))
        hint = tk.Frame(body, bg=PANEL)
        hint.pack(fill="x")
        Label(hint, text=t("dimmer.low"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=START)
        Label(hint, text=t("dimmer.high"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=END)

        # presets
        def add_btn(head):
            return flat_button(head, t("presets.save"), self._add_preset, small=True)

        c, body = card(f, t("presets.title"), add_btn)
        c.pack(fill="x", **pad)
        self.preset_grid = tk.Frame(body, bg=PANEL)
        self.preset_grid.pack(fill="x")
        Label(body, text=t("presets.hint"), bg=PANEL, fg=MUTED, font=FONT_S,
                 wraplength=px(370), justify=START).pack(anchor=W, pady=(px(6), 0))
        self._rebuild_presets()

        # footer
        foot = tk.Frame(f, bg=BG)
        foot.pack(fill="x", side="bottom", padx=px(18), pady=px(14))
        flat_button(foot, os_text("hide_to_tray", "hide_window"), self.app.hide_window, small=True).pack(side=END)
        self.status = Label(foot, text="", bg=BG, fg=MUTED, font=FONT_S, justify=START,
                               anchor=W, wraplength=px(280))
        self.status.pack(side=START, fill="x", expand=True)
        self.status.bind("<Configure>", lambda e: self._fit_status(e.width))

    def _fit_height(self):
        """
        Tall enough for everything on the Control tab, which does not scroll
        and whose text takes more lines in some languages; capped so the
        window still fits on a short screen at high DPI.
        """
        self.root.update_idletasks()
        need = (self.page.winfo_reqheight() - self.tab_area.winfo_reqheight()
                + self.tab_frames["control"].winfo_reqheight())
        height = min(max(px(672), need), self.root.winfo_screenheight() - px(70))
        self.root.geometry(f"{px(440)}x{height}")

    def _fit_status(self, width):
        """Wrap to whatever the button beside it leaves free."""
        wrap = width - px(6)             # the label's own border, and some air
        if wrap > px(60) and int(str(self.status.cget("wraplength"))) != wrap:
            self.status.configure(wraplength=wrap)

    def _rebuild_presets(self):
        for w in self.preset_grid.winfo_children():
            w.destroy()
        cols = 3
        for i in range(cols):
            self.preset_grid.grid_columnconfigure(i, weight=1, uniform="p")
        self.preset_buttons = []
        for i, p in enumerate(self.cfg["presets"]):
            b = Button(self.preset_grid, text=i18n.preset_name(p["name"]), bg=PANEL2, fg=TEXT, relief="flat", bd=0,
                          activebackground=PANEL3, activeforeground=TEXT, font=FONT_B, cursor="hand2",
                          pady=px(7), command=lambda i=i: self.app.apply_preset(i))
            col = cols - 1 - i % cols if i18n.is_rtl() else i % cols
            b.grid(row=i // cols, column=col, sticky="ew", padx=px(3), pady=px(3))
            for click in RIGHT_CLICK:
                b.bind(click, lambda e, i=i: self._preset_menu(e, i))
            self.preset_buttons.append(b)
        self._highlight_presets()

    def _highlight_presets(self):
        live = (self.app.enabled and self.cfg["warmth_enabled"] and self.cfg["dimmer_enabled"])
        for b, p in zip(self.preset_buttons, self.cfg["presets"]):
            active = (live and p["temperature"] == self.app.temperature
                      and p["brightness"] == self.app.brightness)
            b.configure(bg=ACCENT if active else PANEL2, fg="#1a1206" if active else TEXT,
                        activebackground="#ffbf74" if active else PANEL3)

    def _preset_menu(self, e, i):
        m = tk.Menu(self.root, tearoff=0, bg=PANEL2, fg=TEXT, activebackground=ACCENT,
                    activeforeground="#1a1206", relief="flat", bd=0, font=FONT)
        p = self.cfg["presets"][i]

        def add(text, command=None, **kw):
            m.add_command(command=command, **textdraw.menu_label(m, text, FONT, TEXT), **kw)

        add(f"{i18n.preset_name(p['name'])}  ({p['temperature']}K / {p['brightness']}%)",
            state="disabled")
        m.add_separator()
        add(t("presets.overwrite"), lambda: self.app.overwrite_preset(i))
        add(t("presets.rename"), lambda: self._rename_preset(i))
        add(t("presets.move_before"), lambda: self.app.move_preset(i, -1))
        add(t("presets.move_after"), lambda: self.app.move_preset(i, +1))
        m.add_separator()
        add(t("presets.delete"), lambda: self.app.delete_preset(i))
        m.tk_popup(e.x_root, e.y_root)

    def _add_preset(self):
        name = TextPrompt(self.root, t("presets.new_title"), t("presets.new_label"),
                          f"{self.app.temperature}K / {self.app.brightness}%").result
        if name:
            self.app.add_preset(name)

    def _rename_preset(self, i):
        name = TextPrompt(self.root, t("presets.rename_title"), t("presets.rename_label"),
                          i18n.preset_name(self.cfg["presets"][i]["name"])).result
        if name:
            self.app.rename_preset(i, name)

    # ---------------------------------------------------------- break tab
    def _build_break_tab(self):
        f = self.break_scroll.inner
        pad = dict(padx=gap(px(18), px(10)), pady=(px(8), 0))
        cfg = self.cfg

        c, body, self.break_toggle = card(
            f, t("break.title"), toggle_value=cfg["break_enabled"],
            toggle_command=lambda v: self.app.set_break_enabled(v))
        c.pack(fill="x", **pad)

        self.break_countdown = Label(body, text="", bg=PANEL, fg=ACCENT, font=FONT_BIG)
        self.break_countdown.pack(anchor=W)
        self.break_state = Label(body, text="", bg=PANEL, fg=MUTED, font=FONT_S,
                                    anchor=W, wraplength=px(340), justify=START)
        self.break_state.pack(fill="x")

        button_flow(body, [
            flat_button(body, t("break.now"), self.app.take_break_now, primary=True, small=True),
            flat_button(body, t("break.postpone"), self.app._postpone_break, small=True),
        ], pady=px(10))

        c, body = card(f, t("break.timing"))
        c.pack(fill="x", **pad)
        self.break_vars = {}
        fields = [
            ("break_interval_min", t("break.every"), 1, 240, 1),
            ("break_duration_s", t("break.rest_for"), 5, 900, 5),
            ("break_idle_reset_s", t("break.away"), 30, 3600, 30),
            ("break_notify_before_s", t("break.warn"), 0, 300, 5),
        ]
        grid = tk.Frame(body, bg=PANEL)
        grid.pack(fill="x")
        grid.grid_columnconfigure(1 if i18n.is_rtl() else 0, minsize=px(186))
        if i18n.is_rtl():
            grid.grid_columnconfigure(0, weight=1)
        for n, (key, label, lo, hi, inc) in enumerate(fields):
            Label(grid, text=label, bg=PANEL, fg=MUTED, font=FONT_S, wraplength=px(270),
                  justify=START).grid(row=n, column=1 if i18n.is_rtl() else 0, sticky=W,
                                      padx=gap(0, px(8)), pady=px(2))
            var = tk.StringVar(value=str(cfg[key]))
            self.break_vars[key] = var
            dark_spin(grid, var, lo, hi, inc, width=6).grid(
                row=n, column=0 if i18n.is_rtl() else 1, sticky=W, pady=px(2))
        Label(body, text=t("break.habit"),
                 bg=PANEL, fg=MUTED, font=FONT_S, anchor=W,
                 wraplength=px(340), justify=START).pack(fill="x", pady=(px(6), 0))

        self.var_skip_fullscreen = tk.BooleanVar(value=bool(cfg.get("break_skip_fullscreen", True)))
        dark_check(body, t("break.wait_fullscreen"), self.var_skip_fullscreen,
                   lambda: self.app.update_settings(
                       break_skip_fullscreen=self.var_skip_fullscreen.get())).pack(anchor=W,
                                                                                   pady=(px(6), 0))
        Label(body, text=t("break.wait_fullscreen_hint"),
                 bg=PANEL, fg=MUTED, font=FONT_S, anchor=W,
                 wraplength=px(340), justify=START).pack(fill="x")

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(8), 0))
        Label(row, text=t("break.message"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=START)
        self.break_msg = tk.StringVar(value=i18n.break_message(cfg.get("break_message", "")))
        flat_button(row, t("apply"), self._apply_break_settings, small=True).pack(side=END)
        dark_entry(row, self.break_msg, width=24, prose=True).pack(
            side=START, fill="x", expand=True, padx=px(8))

        c, body = card(f, t("break.so_far"))
        c.pack(fill="x", **pad)
        self.break_stats = Label(body, text="", bg=PANEL, fg=MUTED, font=FONT_S, anchor=W)
        self.break_stats.pack(fill="x")
        tk.Frame(f, bg=BG, height=px(12)).pack()
        self._refresh_break()

    def _apply_break_settings(self):
        vals = {}
        for k, var in self.break_vars.items():
            try:
                vals[k] = int(float(var.get()))
            except ValueError:
                pass
        vals["break_message"] = i18n.store_break_message(self.break_msg.get()[:80])
        self.app.update_settings(**vals)
        for k, var in self.break_vars.items():
            var.set(str(self.cfg[k]))
        self.break_msg.set(i18n.break_message(self.cfg["break_message"]))
        self.app.breaks.reset()
        self._refresh_break()

    def _refresh_break(self):
        b = self.app.breaks
        self.break_toggle.set(self.cfg["break_enabled"])
        if not b.enabled:
            self.break_countdown.configure(text=t("off"), fg=MUTED)
            self.break_state.configure(
                text=t("break.off_hint"))
        elif b.state == DUE:
            self.break_countdown.configure(text=format_left(b.seconds_left()), fg=ACCENT)
            self.break_state.configure(text=t("break.resting"))
        elif b.deferred:
            self.break_countdown.configure(text=t("break.waiting"), fg=WARN)
            self.break_state.configure(
                text=t("break.waiting_hint"))
        else:
            self.break_countdown.configure(text=format_left(b.seconds_left()), fg=ACCENT)
            self.break_state.configure(
                text=t("break.counting"))
        self.break_stats.configure(text=t("break.stats", taken=b.taken, skipped=b.skipped))

    # ---------------------------------------------------------- text tab
    def _build_text_tab(self):
        f = self.text_scroll.inner
        pad = dict(padx=gap(px(18), px(10)), pady=(px(8), 0))
        self._text_loading = False
        st = tc.read_state()

        # Seed the saved values from the live system the first time only, so a
        # fresh install shows what Windows is doing rather than our guesses.
        if not self.cfg.get("text_rendering"):
            self.cfg["text_rendering"] = tc.rendering_of(st)
        if not self.cfg.get("text_size"):
            self.cfg["text_size"] = tc.size_of(st)

        # --- rendering ---------------------------------------------------
        c, body, self.rendering_toggle = card(
            f, t("text.rendering"), toggle_value=self.cfg["text_rendering_enabled"],
            toggle_command=lambda v: self._text_section_toggle("rendering", v))
        c.pack(fill="x", **pad)

        Label(body, text=t("text.smoothing"), bg=PANEL, fg=MUTED, font=FONT_S,
                 anchor=W).pack(fill="x")
        self.smoothing_seg = Segmented(
            body, [t("off"), t("text.greyscale"), "ClearType"],
            command=lambda i: self._text_change("smoothing"))
        self.smoothing_seg.pack(fill="x", pady=(px(3), px(10)))

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x")
        Label(row, text=t("text.contrast"), bg=PANEL, fg=TEXT, font=FONT).pack(side=START)
        self.contrast_value = Label(row, text="", bg=PANEL, fg=ACCENT, font=FONT_B)
        self.contrast_value.pack(side=END)
        self.contrast_slider = Slider(
            body, tc.CONTRAST_MIN, tc.CONTRAST_MAX, value=st["contrast"], step=50,
            command=lambda v: self._text_change("contrast"))
        self.contrast_slider.pack(fill="x")
        hint = tk.Frame(body, bg=PANEL)
        hint.pack(fill="x")
        Label(hint, text=t("text.contrast_low"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=START)
        Label(hint, text=t("text.contrast_high"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=END)

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(10), 0))
        Label(row, text=t("text.subpixel"), bg=PANEL, fg=MUTED, font=FONT_S).pack(side=START)
        self.orient_seg = Segmented(row, ["RGB", "BGR"], width=px(120),
                                    command=lambda i: self._text_change("orientation"))
        self.orient_seg.pack(side=END)

        self.preview = Label(
            body, text=t("text.preview"),
            bg=PANEL2, fg=TEXT, font=(FAMILY, 11), pady=px(10), padx=px(10),
            anchor=W, wraplength=px(330), justify=START)
        self.preview.pack(fill="x", pady=(px(10), 0))
        Label(body, text=t("text.rendering_hint"),
                 bg=PANEL, fg=MUTED, font=FONT_S, anchor=W,
                 wraplength=px(340), justify=START).pack(fill="x", pady=(px(6), 0))

        # --- size --------------------------------------------------------
        c, body, self.size_toggle = card(
            f, t("text.size"), toggle_value=self.cfg["text_size_enabled"],
            toggle_command=lambda v: self._text_section_toggle("size", v))
        c.pack(fill="x", **pad)

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x")
        Label(row, text=t("text.scale"), bg=PANEL, fg=TEXT, font=FONT).pack(side=START)
        self.scale_value = Label(row, text="", bg=PANEL, fg=ACCENT, font=FONT_B)
        self.scale_value.pack(side=END)
        self.scale_slider = Slider(
            body, tc.SCALE_MIN, tc.SCALE_MAX, value=st["text_scale"], step=5,
            command=lambda v: self._text_change("scale"))
        self.scale_slider.pack(fill="x")

        Label(body, text=t("text.elements"), bg=PANEL, fg=MUTED,
                 font=FONT_S, anchor=W).pack(fill="x", pady=(px(12), px(4)))
        labels = [t("text.font." + key) for key in tc.FONT_KEYS]
        grid, place, wrap = field_grid(body, labels, 6)
        self.font_vars = {}
        for n, (key, label) in enumerate(zip(tc.FONT_KEYS, labels)):
            at_label, at_field = place(n)
            Label(grid, text=label, bg=PANEL, fg=MUTED, font=FONT_S,
                  wraplength=wrap, justify=START).grid(**at_label)
            var = tk.StringVar(value=str(st["fonts"][key]))
            self.font_vars[key] = var
            sp = dark_spin(grid, var, tc.PT_MIN, tc.PT_MAX, 0.5, width=5)
            sp.grid(**at_field)
            sp.configure(command=lambda: self._text_change("fonts"))
            var.trace_add("write", lambda *a: self._text_change("fonts"))

        self.var_bold = tk.BooleanVar(value=max(st["weights"].values()) >= 600)
        button_flow(body, [
            dark_check(body, t("text.bold"), self.var_bold, lambda: self._text_change("fonts")),
            flat_button(body, t("text.bump"), lambda: self._bump_fonts(1.0), small=True),
            flat_button(body, t("text.set_all"), lambda: self._set_all_fonts(9.0), small=True),
        ], pady=px(8))

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(12), 0))
        Label(row, text=t("text.spacing"), bg=PANEL, fg=TEXT, font=FONT).pack(side=START)
        self.spacing_value = Label(row, text="", bg=PANEL, fg=ACCENT, font=FONT_B)
        self.spacing_value.pack(side=END)
        self.spacing_slider = Slider(
            body, tc.SPACING_MIN, tc.SPACING_MAX, value=st["icon_spacing"], step=1,
            command=lambda v: self._text_change("spacing"))
        self.spacing_slider.pack(fill="x")
        Label(body, text=t("text.size_hint"),
                 bg=PANEL, fg=MUTED, font=FONT_S, anchor=W,
                 wraplength=px(340), justify=START).pack(fill="x", pady=(px(6), 0))

        # --- restore -----------------------------------------------------
        c, body = card(f, t("text.original"))
        c.pack(fill="x", **pad)
        self.text_backup_label = Label(body, text="", bg=PANEL, fg=MUTED, font=FONT_S,
                                          anchor=W, wraplength=px(340), justify=START)
        self.text_backup_label.pack(fill="x")
        button_flow(body, [
            flat_button(body, t("text.restore"), self._text_restore, primary=True, small=True),
            flat_button(body, t("text.reread"), lambda: self._reload_text_state(True), small=True),
        ], pady=px(8))
        tk.Frame(f, bg=BG, height=px(12)).pack()

        self._reload_text_state()

    @staticmethod
    def _size_matches(a, b):
        """Windows stores font height as a whole number, so a saved 11.0 pt can
        read back as 10.8. Compare with that quantisation in mind."""
        if (bool(a.get("bold")) != bool(b.get("bold"))
                or a.get("text_scale") != b.get("text_scale")
                or a.get("icon_spacing") != b.get("icon_spacing")):
            return False
        fa, fb = a.get("fonts") or {}, b.get("fonts") or {}
        for key in set(fa) | set(fb):
            if abs(float(fa.get(key, 0)) - float(fb.get(key, 0))) > 0.5:
                return False
        return True

    def _resync_enabled_sections(self, live):
        """
        A switch that reads 'on' has to mean Windows really holds those values.
        Windows keeps them across a restart, so normally there is nothing to do;
        this only fires when something changed them while the app was closed.
        """
        if not (self.cfg["text_rendering_enabled"] or self.cfg["text_size_enabled"]):
            return
        if not tc.backup_exists():
            # Re-applying now would let ensure_backup() record the current,
            # possibly already-altered state as the user's original.
            self.text_error = ("text.err_backup_missing", {}, "")
            self._sync_text_labels()
            return
        if self.cfg["text_rendering_enabled"]:
            want = dict(self.cfg["text_rendering"])
            if tc.rendering_of(live) != want:
                self._submit_text("rendering", "restart", lambda: tc.apply_rendering(**want))
        if self.cfg["text_size_enabled"]:
            want = copy.deepcopy(self.cfg["text_size"])
            if not self._size_matches(tc.size_of(live), want):
                self._submit_text("size", "restart", lambda: tc.apply_size(want))

    # -- text tab behaviour ----------------------------------------------
    def _reload_text_state(self, from_windows=False):
        """
        Fill the widgets.  Normally from the values this app has saved, so a
        section that is switched off still shows what it would apply; pass
        from_windows to resync with whatever Windows currently has instead.
        """
        if from_windows:
            st = tc.read_state()
            self.cfg["text_rendering"] = tc.rendering_of(st)
            self.cfg["text_size"] = tc.size_of(st)
            self.app.schedule_save()
        r = self.cfg["text_rendering"]
        s = self.cfg["text_size"]
        self._text_loading = True
        try:
            if not r["cleartype"]:
                self.smoothing_seg.set(0)
            else:
                self.smoothing_seg.set(2 if r["smoothing_type"] == tc.SMOOTHING_CLEARTYPE else 1)
            self.contrast_slider.set(r["contrast"])
            self.orient_seg.set(0 if r["orientation"] == tc.ORIENTATION_RGB else 1)
            self.scale_slider.set(s["text_scale"])
            self.spacing_slider.set(s["icon_spacing"])
            for key in tc.FONT_KEYS:
                if key in s["fonts"]:
                    self.font_vars[key].set(str(s["fonts"][key]))
            self.var_bold.set(bool(s["bold"]))
            self.rendering_toggle.set(self.cfg["text_rendering_enabled"])
            self.size_toggle.set(self.cfg["text_size_enabled"])
        finally:
            self._text_loading = False
        self._sync_text_labels()

    def _sync_text_labels(self):
        self.contrast_value.configure(text=str(self.contrast_slider.value))
        self.scale_value.configure(text=f"{self.scale_slider.value} %")
        self.spacing_value.configure(text=str(self.spacing_slider.value))
        r_on = self.cfg["text_rendering_enabled"]
        s_on = self.cfg["text_size_enabled"]
        # Subpixel order is only meaningful in ClearType mode, so that one is
        # genuinely disabled.  Everything else stays usable while the section
        # is off; it just reads as inactive until the switch goes on.
        self.orient_seg.set_enabled(self.smoothing_seg.index == 2)
        self.orient_seg.set_muted(not r_on)
        self.smoothing_seg.set_muted(not r_on)
        try:
            size = max(7, min(16, int(round(float(self.font_vars["message"].get() or 9)))))
        except ValueError:
            size = 9
        self.preview.configure(
            font=(FAMILY, size, "bold" if self.var_bold.get() else "normal"),
            fg=TEXT if (r_on and self.smoothing_seg.index > 0) else MUTED)
        self.contrast_value.configure(fg=ACCENT if r_on else MUTED)
        self.contrast_slider.set_fill(ACCENT if r_on else PANEL3)
        for lbl in (self.scale_value, self.spacing_value):
            lbl.configure(fg=ACCENT if s_on else MUTED)
        for sl in (self.scale_slider, self.spacing_slider):
            sl.set_fill(ACCENT if s_on else PANEL3)
        self.rendering_toggle.set(r_on)
        self.size_toggle.set(s_on)
        if self._text_busy:
            self.text_backup_label.configure(
                text=t("text.applying"), fg=WARN)
        elif self.text_error:
            key, values, detail = self.text_error
            if "section" in values:
                values = dict(values, section=t(values["section"]))
            self.text_backup_label.configure(
                text=(t(key, **values) + " " + detail).rstrip(), fg=DANGER)
        elif tc.backup_exists():
            live = [t(k) for k, o in (("text.rendering", r_on), ("text.size", s_on)) if o]
            state = t("text.active", sections=" + ".join(live)) if live else t("text.inactive")
            self.text_backup_label.configure(text=state + " " + t("text.backup_saved"),
                                             fg=GOOD if live else MUTED)
        else:
            self.text_backup_label.configure(
                text=t("text.backup_none"), fg=MUTED)

    def _set_all_fonts(self, pt):
        self._text_loading = True
        for key in tc.FONT_KEYS:
            self.font_vars[key].set(str(pt))
        self._text_loading = False
        self._text_change("fonts")

    def _bump_fonts(self, delta):
        self._text_loading = True
        for key in tc.FONT_KEYS:
            try:
                cur = float(self.font_vars[key].get())
            except ValueError:
                cur = 9.0
            self.font_vars[key].set(str(round(max(tc.PT_MIN, min(tc.PT_MAX, cur + delta)), 1)))
        self._text_loading = False
        self._text_change("fonts")

    # -- per-section switches ---------------------------------------------
    RENDER_KINDS = ("smoothing", "contrast", "orientation")

    def _collect_rendering(self):
        idx = self.smoothing_seg.index
        return {
            "cleartype": idx > 0,
            "smoothing_type": tc.SMOOTHING_CLEARTYPE if idx == 2 else tc.SMOOTHING_STANDARD,
            "contrast": self.contrast_slider.value,
            "orientation": tc.ORIENTATION_RGB if self.orient_seg.index == 0 else tc.ORIENTATION_BGR,
        }

    def _collect_size(self):
        fonts = {}
        for key in tc.FONT_KEYS:
            try:
                fonts[key] = float(self.font_vars[key].get())
            except ValueError:
                pass
        return {"fonts": fonts, "bold": self.var_bold.get(),
                "text_scale": self.scale_slider.value,
                "icon_spacing": self.spacing_slider.value}

    def _submit_text(self, section, label, fn):
        """Hand a Windows call to the worker thread and return at once."""
        self._text_busy[section] = label
        self.app.text_worker.submit(section, label, fn)
        self._sync_text_labels()

    def on_text_result(self, section, label, ok, err):
        """Called on the UI thread once the worker finishes a job."""
        if self._text_busy.get(section) == label:
            self._text_busy.pop(section, None)
        if not ok and not err and label == "switch" and section != "all":
            self.text_error = ("text.err_no_backup", {}, "")
        elif err or not ok:
            name = "text.original" if section == "all" else "text." + section
            self.text_error = ("text.err_refused", {"section": name}, err or "")
        if label == "restore" and ok:
            self._reload_text_state(True)
        else:
            self._sync_text_labels()

    def _text_section_toggle(self, section, on):
        """On applies this section's saved values; off puts Windows' own back."""
        pending = self._text_jobs.get(section)
        if pending is not None:      # the switch supersedes a queued edit
            self.root.after_cancel(pending[0])
            self._text_jobs[section] = None
        self.cfg[f"text_{section}_enabled"] = bool(on)
        self.text_error = None
        if section == "rendering":
            if on:
                values = self._collect_rendering()
                self.cfg["text_rendering"] = values
                job = lambda: tc.apply_rendering(**values)
            else:
                job = tc.restore_rendering
        else:
            if on:
                values = self._collect_size()
                self.cfg["text_size"] = values
                job = lambda: tc.apply_size(values)
            else:
                job = tc.restore_size
        self.app.schedule_save()
        self._submit_text(section, "switch", job)

    def _text_change(self, what):
        """
        Debounce: a system-wide font change repaints every window, so it must
        not fire on each slider pixel or each spinbox keystroke.

        Rendering and size get their own pending slot.  With one shared slot a
        font tweak right after a contrast tweak cancelled the contrast before
        it was ever recorded.
        """
        if self._text_loading:
            return
        self._sync_text_labels()
        section = "rendering" if what in self.RENDER_KINDS else "size"
        pending = self._text_jobs.get(section)
        if pending is not None:
            self.root.after_cancel(pending[0])
        delay = 500 if what == "fonts" else 250
        self._text_jobs[section] = (self.root.after(delay, lambda: self._text_apply(what)), what)

    def _text_apply(self, what):
        """
        Moving a control always records the value.  It only reaches Windows
        when that section's own switch is on, so the two halves of this tab
        never touch each other's settings.
        """
        rendering = what in self.RENDER_KINDS
        section = "rendering" if rendering else "size"
        self._text_jobs[section] = None
        self.text_error = None

        if rendering:
            values = self._collect_rendering()
            self.cfg["text_rendering"] = values
        else:
            values = self._collect_size()
            self.cfg["text_size"] = values
        self.app.schedule_save()

        if not self.cfg[f"text_{section}_enabled"]:
            self._sync_text_labels()       # recorded, deliberately not applied
            return

        if rendering:
            job = lambda: tc.apply_rendering(**values)
        elif what == "fonts":
            job = lambda: tc.apply_fonts(values["fonts"], bold=values["bold"]) \
                if values["fonts"] else True
        elif what == "scale":
            job = lambda: tc.apply_text_scale(values["text_scale"])
        elif what == "spacing":
            job = lambda: tc.apply_icon_spacing(values["icon_spacing"])
        else:
            self._sync_text_labels()
            return
        self._submit_text(section, what, job)

    def _text_restore(self):
        for section, job in list(self._text_jobs.items()):
            if job is not None:
                self.root.after_cancel(job[0])
                self._text_jobs[section] = None
        if not tc.backup_exists():
            self.text_backup_label.configure(
                text=t("text.no_copy"), fg=WARN)
            return
        # Restoring means "stop managing this", so both switches go off.
        self.cfg["text_rendering_enabled"] = False
        self.cfg["text_size_enabled"] = False
        self.app.schedule_save()
        self._text_busy.clear()
        self._submit_text("all", "restore", tc.restore)

    # ---------------------------------------------------------- settings tab
    def _build_settings_tab(self):
        f = self.settings_scroll.inner
        pad = dict(padx=gap(px(18), px(10)), pady=(px(8), 0))
        cfg = self.cfg

        self._build_language_card(f, pad)

        # hotkeys
        c, body = card(f, t("hotkeys.title"))
        c.pack(fill="x", **pad)
        self.hotkey_vars = {}
        names = ("warmer", "cooler", "brighter", "dimmer", "toggle", "show")
        labels = [t("hotkeys." + key) for key in names]
        grid, place, wrap = field_grid(body, labels, 14, spin=False)
        for n, (key, label) in enumerate(zip(names, labels)):
            at_label, at_field = place(n)
            Label(grid, text=label, bg=PANEL, fg=MUTED, font=FONT_S,
                  wraplength=wrap, justify=START).grid(**at_label)
            var = tk.StringVar(value=cfg["hotkeys"].get(key, ""))
            self.hotkey_vars[key] = var
            dark_entry(grid, var, width=14).grid(**at_field)
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(6), 0))
        flat_button(row, t("hotkeys.apply"), self._apply_hotkeys, small=True).pack(side=END)
        self.hotkey_status = Label(row, text="", bg=PANEL, fg=MUTED, font=FONT_S, anchor=W, wraplength=px(200), justify=START)
        self.hotkey_status.pack(side=START, fill="x", expand=True)

        # steps and ranges
        c, body = card(f, t("ranges.title"))
        c.pack(fill="x", **pad)
        self.setting_vars = {}
        fields = [
            ("step_temperature", 10, 1000, 10),
            ("step_brightness", 1, 50, 1),
            ("temperature_min", 1000, 6400, 100),
            ("temperature_max", 1500, 10000, 100),
            ("brightness_min", 1, 90, 1),
            ("transition_ms", 0, 3000, 50),
        ]
        labels = [t("ranges." + key) for key, *_ in fields]
        grid, place, wrap = field_grid(body, labels, 6)
        for n, ((key, lo, hi, inc), label) in enumerate(zip(fields, labels)):
            at_label, at_field = place(n)
            Label(grid, text=label, bg=PANEL, fg=MUTED, font=FONT_S,
                  wraplength=wrap, justify=START).grid(**at_label)
            var = tk.StringVar(value=str(cfg[key]))
            self.setting_vars[key] = var
            dark_spin(grid, var, lo, hi, inc, width=6).grid(**at_field)
        flat_button(body, t("apply"), self._apply_settings, small=True).pack(anchor=E, pady=(px(6), 0))

        # behaviour
        c, body = card(f, t("behaviour.title"))
        c.pack(fill="x", **pad)
        self.var_autostart = tk.BooleanVar(value=system.get_autostart())
        self.var_minimized = tk.BooleanVar(value=cfg["start_minimized"])
        self.var_close_tray = tk.BooleanVar(value=cfg["close_to_tray"])
        dark_check(body, os_text("behaviour.autostart", "behaviour.autostart_login"),
                   self.var_autostart, self._apply_autostart).pack(anchor=W)
        dark_check(body, os_text("behaviour.minimized", "behaviour.start_hidden"), self.var_minimized,
                   lambda: self.app.update_settings(start_minimized=self.var_minimized.get())).pack(anchor=W)
        dark_check(body, os_text("behaviour.close_to_tray", "behaviour.close_hides"), self.var_close_tray,
                   lambda: self.app.update_settings(close_to_tray=self.var_close_tray.get())).pack(anchor=W)

        # displays + advanced
        c, body = card(f, t("displays.title"))
        c.pack(fill="x", **pad)
        self.monitor_box = tk.Frame(body, bg=PANEL)
        self.monitor_box.pack(fill="x")
        self.unlock_btn = flat_button(body, t("displays.unlock"), self._unlock, small=True)
        button_flow(body, ([self.unlock_btn] if system.HAS_RANGE_LOCK else []) + [
            flat_button(body, t("displays.reset"), self.app.reset_display, small=True),
            flat_button(body, t("displays.config_folder"), lambda: system.open_folder(APP_DIR), small=True),
        ], pady=px(8))
        self.advanced_status = Label(body, text="", bg=PANEL, fg=MUTED, font=FONT_S, anchor=W,
                                        wraplength=px(380), justify=START)
        self.advanced_status.pack(fill="x", pady=(px(6), 0))
        tk.Frame(f, bg=BG, height=px(12)).pack()

    def _build_language_card(self, f, pad):
        # The word "Language" stays visible in English too, for anyone who
        # lands in a language they cannot read.
        title = t("language.title")
        c, body = card(f, title if title == "Language" else f"{title} · Language")
        c.pack(fill="x", **pad)
        auto = os_text("language.auto", "language.auto_system", name=i18n.LANGUAGES[i18n.system_language()])
        names = {i18n.AUTO: auto, **i18n.LANGUAGES}
        var = tk.StringVar(value=self.cfg["language"])
        self.language_button = flat_button(
            body, names[self.cfg["language"]] + "  ▾", None, small=True)
        self.language_button.pack(anchor=W)
        menu = tk.Menu(self.language_button, tearoff=0, bg=PANEL2, fg=TEXT,
                       activebackground=ACCENT, activeforeground="#1a1206", selectcolor=ACCENT,
                       relief="flat", bd=0, font=FONT)
        for code, name in names.items():
            # after_idle: the menu must finish closing before the rebuild
            # destroys the widgets it belongs to
            menu.add_radiobutton(
                value=code, variable=var, **textdraw.menu_label(menu, name, FONT, TEXT),
                command=lambda c=code: self.root.after_idle(self.app.set_language, c))
        self.language_var = var          # Tk only keeps a weak hold on it

        def popup():
            b = self.language_button
            menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

        self.language_button.configure(command=popup)

    def _refresh_monitor_list(self):
        for w in self.monitor_box.winfo_children():
            w.destroy()
        self.monitor_vars = {}
        for m in self.app.gamma.monitors:
            var = tk.BooleanVar(value=m.device in self.app.gamma.enabled_devices)
            self.monitor_vars[m.device] = var
            w, h = m.rect[2], m.rect[3]
            dark_check(self.monitor_box, t("displays.primary" if m.primary else "displays.name", n=m.number) + f"  {w}x{h}", var,
                       lambda d=m.device, v=var: self.app.set_monitor_enabled(d, v.get())).pack(anchor=W)

    def _apply_hotkeys(self):
        failures = self.app.update_hotkeys({k: v.get().strip() for k, v in self.hotkey_vars.items()})
        self._show_hotkey_status(failures)

    def _show_hotkey_status(self, failures):
        if failures:
            reasons = ", ".join(f"{t('hotkeys.' + name)} ({t(e.key, **e.values)})"
                                for name, e in failures.items())
            self.hotkey_status.configure(text=t("hotkeys.failed", list=reasons), fg=DANGER)
        else:
            self.hotkey_status.configure(text=t("hotkeys.active"), fg=GOOD)

    def _apply_autostart(self):
        self.app.update_settings(autostart=self.var_autostart.get())
        self.var_autostart.set(system.get_autostart())      # what really happened

    def _apply_settings(self):
        vals = {}
        for k, var in self.setting_vars.items():
            try:
                vals[k] = int(float(var.get()))
            except ValueError:
                pass
        self.app.update_settings(**vals)
        for k, var in self.setting_vars.items():
            var.set(str(self.cfg[k]))

    def _unlock(self):
        ok = self.app.unlock_gamma_range()
        if ok:
            self.advanced_status.configure(
                text=t("displays.unlock_done"), fg=WARN)
        else:
            self.advanced_status.configure(text=t("displays.unlock_cancelled"), fg=DANGER)

    # ---------------------------------------------------------- events
    def on_event(self, kind):
        app = self.app
        if kind == "state":
            warm_on = app.enabled and self.cfg["warmth_enabled"]
            dim_on = app.enabled and self.cfg["dimmer_enabled"]
            self.temp_value.configure(text=f"{app.temperature} K",
                                      fg=temperature_hex(app.temperature) if warm_on else MUTED)
            self.bright_value.configure(text=f"{app.brightness} %", fg=BRIGHT if dim_on else MUTED)
            self.temp_slider.set(app.temperature)
            self.temp_slider.set_fill(temperature_hex(app.temperature) if warm_on else PANEL3)
            self.bright_slider.set(app.brightness)
            self.bright_slider.set_fill(BRIGHT if dim_on else PANEL3)
            self.warmth_toggle.set(self.cfg["warmth_enabled"])
            self.dimmer_toggle.set(self.cfg["dimmer_enabled"])
            self.toggle.set(app.enabled)
            self.toggle_label.configure(text=t("on" if app.enabled else "paused"), fg=ACCENT if app.enabled else MUTED)
            self._highlight_presets()
            self._update_status()
        elif kind == "presets":
            self._rebuild_presets()
            self._fit_height()
        elif kind == "monitors":
            self._refresh_monitor_list()
            self._update_status()
        elif kind == "limited":
            self._update_status()
            self._update_unlock_button()
            self._fit_height()
        elif kind in ("break", "break_tick"):
            if hasattr(self, "break_countdown"):
                self._refresh_break()
        elif kind == "settings":
            self.temp_slider.set_range(self.cfg["temperature_max"], self.cfg["temperature_min"])
            self.bright_slider.set_range(self.cfg["brightness_min"], 100)
            self._show_hotkey_status(app.hotkey_failures)
            self._update_unlock_button()
            self._update_status()

    def _update_unlock_button(self):
        if self.app.gamma_unlocked:
            self.unlock_btn.configure(text=t("displays.unlocked"), state="disabled",
                                      disabledforeground=GOOD)
        else:
            self.unlock_btn.configure(text=t("displays.unlock"), state="normal")

    def _update_status(self):
        app = self.app
        n = len(app.gamma.monitors)
        active = len(app.gamma.enabled_devices)
        parts = [t("status.displays", active=active, total=n)]
        if not app.enabled:
            parts.append(t("status.paused"))
        if app.limited:
            parts.append(t("status.limited"))
        if app.refused:
            parts.append(t("status.overlay" if system.overlay_supported() else "status.unsupported"))
        if app.hotkey_failures:
            parts.append(t("status.hotkeys"))
        self.status.configure(text=" · ".join(parts), fg=WARN if (app.limited or app.refused or app.hotkey_failures) else MUTED)
