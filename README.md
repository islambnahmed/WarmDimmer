# Warm Dimmer

A small, free eye-comfort tool for Windows, macOS and Linux. It does four things and tries to do
each of them properly.

**[العربية](README.ar.md)**

The interface speaks 15 languages: English, العربية, Deutsch, Español, Français,
हिन्दी, Bahasa Indonesia, Italiano, 日本語, 한국어, Polski, Português (Brasil),
Русский, Türkçe and 简体中文. It follows the system language, and
**Settings → Language** changes it on the spot.

| | |
|---|---|
| **Warm** | Colour temperature from 6500 K down to 1500 K |
| **Dimmer** | Screen brightness from 100% down to 10%, below what the monitor itself allows |
| **Break** | Eye-rest reminders on the 20-20-20 pattern, with a calm full-screen countdown |
| **Text** (Windows only) | Windows' own text rendering and UI font sizes: ClearType, stroke contrast, per-element sizes |

Warmth and dimming are written straight into the graphics card's gamma ramp, the
same path f.lux and CareUEyes use, so they cover everything on screen including
games, video and full-screen apps, with no overlay and no measurable cost.

![Control tab](docs/control.png)

## Download

| System | Direct download |
|---|---|
| **Windows 10/11** | **[WarmDimmer.exe](https://github.com/islambnahmed/WarmDimmer/releases/latest/download/WarmDimmer.exe)** (31 MB, one file, no Python needed) |
| **Mac, Apple silicon** (M1 and later) | **[WarmDimmer-mac-arm64.dmg](https://github.com/islambnahmed/WarmDimmer/releases/latest/download/WarmDimmer-mac-arm64.dmg)** |
| **Mac, Intel** | **[WarmDimmer-mac-x86_64.dmg](https://github.com/islambnahmed/WarmDimmer/releases/latest/download/WarmDimmer-mac-x86_64.dmg)** |
| **Ubuntu 22.04+, Debian 12+, Mint 21+** | **[WarmDimmer-linux.deb](https://github.com/islambnahmed/WarmDimmer/releases/latest/download/WarmDimmer-linux.deb)** |
| **Other 64-bit Linux** | **[WarmDimmer-linux.tar.gz](https://github.com/islambnahmed/WarmDimmer/releases/latest/download/WarmDimmer-linux.tar.gz)** (unpack, run `warmdimmer`) |

The links always fetch the newest release. Older versions and release
notes are on the [releases page](https://github.com/islambnahmed/WarmDimmer/releases).

The downloads are not signed with a paid certificate, so the first start needs a
word from you:

- **Windows** — SmartScreen may show a warning: *More info*, then *Run anyway*.
- **macOS** — drag the app into Applications and open it once. When macOS stops
  it, go to System Settings → Privacy & Security and choose **Open Anyway**.

## What works where

| | Warmth and dimming | Hotkeys | Tray icon | Text tab |
|---|---|---|---|---|
| **Windows 10/11** | yes | yes | yes | yes |
| **macOS** | yes ¹ | yes | yes, in the menu bar | no |
| **Linux, X11** | yes | yes | yes ² | no |
| **Linux, GNOME on Wayland** | yes | through the system ³ | yes ² | no |
| **Linux, KDE on Wayland** | approximate ⁴ | through the system ³ | yes | no |
| **Linux, other Wayland** (Sway, Hyprland...) | no | through the system ³ | yes ² | no |

¹ On M5 Pro and M5 Max MacBooks the built-in screen ignores colour changes, so it
gets the approximate version ⁴; external screens are not affected.\
² GNOME outside Ubuntu needs the *AppIndicator* extension to show tray icons.
Without one, hiding the window minimises it instead.\
³ Wayland does not let an app listen for keys. In your desktop's keyboard
settings, add shortcuts that run `warmdimmer warmer`, `cooler`, `brighter`,
`dimmer`, `toggle`, `show` or `break`.\
⁴ A tinted transparent layer over the screen. Dimming is right, but warmth is
weaker and dark areas take on a brown tint.

## Run from source

Python 3.8 or newer, with Tk (on Ubuntu: `sudo apt install python3-tk`).

```
pip install -r requirements.txt
```

On Windows, double-click `WarmDimmer.pyw`; it starts with no console window. If
something goes wrong, run `WarmDimmer-debug.bat` to see the error. On macOS and
Linux, run `python3 WarmDimmer.pyw`.

`python packaging/build.py` makes the download for the system it runs on, in
`dist/` (it needs `pip install pyinstaller`). GitHub does the same for all of
them on every push. A tag such as `v1.2.0` also puts them in a **draft** release,
which nobody sees until you publish it.

## Every function has its own switch

Each section carries its own toggle, because they do unrelated jobs and one
master switch for all of them is a blunt instrument.

| Switch | When it is off |
|---|---|
| **Warmth** | Colour returns to neutral, dimming keeps working |
| **Dimmer** | Brightness returns to 100%, warmth keeps working |
| **Eye rest reminder** | Reminders stop, nothing else changes |
| **Rendering** (Text tab) | Windows' own font rendering comes back |
| **Size** (Text tab) | Windows' own text sizes come back |
| **ON** in the header | Pauses warmth and dimming together |

The two Text sections start **off**, so the app does not touch a single Windows
setting until you ask it to. While a section is off you can still set everything
up inside it: values are remembered and applied the moment you flip the switch.

## Break reminders

![Break tab](docs/break.png)

Based on the 20-20-20 habit: every 20 minutes, look at something far away for 20
seconds. Both numbers are yours to change.

![Break screen](docs/break-screen.png)

Two decisions separate a useful reminder from an irritating one:

**It does not count time you were not there.** The system reports how long the
keyboard and mouse have been idle, so stepping away counts as a break already
taken. You will not sit back down to a reminder that was waiting for you.

**It never covers a full-screen app.** A video call, a game or a film is left
alone; the reminder waits and appears the moment you are out of it. This matters
most when you are sharing your screen in a meeting. You can turn that off if you
would rather always be interrupted.

Every break can be skipped or postponed, and `Esc` skips. **Take a break now**
works from the tray whenever you want one.

## Text clarity and size

![Text tab](docs/text.png)

This tab reaches what gamma cannot: the shape and size of Windows' own text. All
of it is ordinary per-user settings, no administrator rights, applied instantly.

**Rendering** — ClearType on or off, subpixel or greyscale smoothing, subpixel
order, and a **contrast** slider from 1000 to 2200. Contrast is the one that
actually changes how heavy and how crisp the letter shapes are. A live preview
line follows your changes.

**Size** — the Windows 11 accessibility text scale, plus per-element point sizes
for the title bar, menus, dialogs, tooltips, small captions and icon labels.
Windows removed the interface for those years ago; they still work. Bold is
available for all six, and there is a desktop icon spacing slider.

**Restoring.** The first time you switch either section on, your original Windows
values are saved to `%APPDATA%\WarmDimmer\windows_text_backup.json`. **Restore
Windows defaults** puts every value back exactly and switches both sections off.
That file is never overwritten, so the original survives however much you change.

A note on MacType: MacType replaces the whole Windows font rasteriser by
injecting a library into every running process. This tool does not do that and
should not. It tunes Windows' own rasteriser instead, and the contrast slider in
particular gives a real part of the same crispness with nothing injected.

## Controls

| Action | How |
|---|---|
| Adjust | Drag a slider, scroll the wheel over it, or use the arrow keys |
| Presets | One click. Right-click one to overwrite, rename, reorder or delete |
| Save current values | **+ Save current** |
| Hide | `Esc`, or **Hide to tray**. It keeps running in the tray |

Default hotkeys, all editable in Settings:

| Windows and macOS | Linux | Action |
|---|---|---|
| `Ctrl+Alt+Left` / `Right` | `Ctrl+Alt+,` / `.` | Warmer / cooler |
| `Ctrl+Alt+Up` / `Down` | `Ctrl+Alt+=` / `-` | Brighter / dimmer |
| `Ctrl+Alt+P` | `Ctrl+Alt+P` | Pause / resume |
| `Ctrl+Alt+W` | `Ctrl+Alt+W` | Show / hide the window |

On a Mac, `alt` is the Option key and `cmd` works too. Format is
`ctrl+alt+shift+win` plus one key: a letter, a digit, `f1`–`f24`,
arrows, `home`, `end`, `pageup`, `pagedown`, `numpad0`–`numpad9`, punctuation.

## Settings

![Settings tab](docs/settings.png)

- **Language** — follow the system or pick one; Arabic lays the window out from
  right to left.
- **Steps & ranges** — hotkey step size for warmth and brightness, the warmest
  and coolest limits, the darkest level, and the fade duration.
- **Behaviour** — start when you log in, start minimised, close button hides.
- **Displays** — choose which screens the app acts on.
- **Unlock full gamma range** (Windows) — Windows limits how far the gamma ramp may move.
  This writes `GdiIcmGammaRange=256` to the registry, which needs administrator
  rights and a sign-out. Until then the app covers the missing dimming with a
  transparent overlay automatically.
- **Reset display** — return the screen to normal immediately.

Settings live in `config.json`, in `%APPDATA%\WarmDimmer` on Windows,
`~/Library/Application Support/WarmDimmer` on macOS and `~/.config/WarmDimmer` on
Linux. **Config folder** opens it. You can edit it by hand; a
value that does not make sense is repaired at startup rather than stopping the
app from opening.

## Translating

Each language is one file in [`warmdimmer/locales`](warmdimmer/locales). To fix a
wording, edit the text on the right of the colon and leave the `{names}` in
braces as they are. To add a language, copy `en.json`, translate it, and add a
line to `LANGUAGES` in `warmdimmer/i18n.py`. Then check it with:

```
python -m unittest discover tests
```

## Deliberately not included

**Display scaling.** The API for it is undocumented, could not be confirmed to
work reliably, and a bad value can leave the desktop at the wrong size until you
sign out. Use Settings → System → Display → Scale.

**Backlight dimming.** It was built and measured: at 80% it keeps all 256 shades
per channel instead of about 205, and cuts real emitted light rather than
compressing the signal. It was removed again after testing, because lowering the
backlight widens the gap between the screen and the lit room, and that gap is
what tires the eyes. Signal dimming turned out to be the more comfortable of the
two in practice.

## Notes

- Only one instance runs. Starting it again brings the running window forward.
- The setting is re-applied every two seconds, because some apps and drivers
  reset the gamma ramp behind your back.
- Everything is returned to normal on exit.

## Licence

MIT. See [LICENSE](LICENSE).
