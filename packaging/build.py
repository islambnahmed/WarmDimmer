"""
Builds the download for the system this runs on, into dist/:

  Windows  WarmDimmer.exe
  macOS    WarmDimmer-mac-<arm64|x86_64>.dmg
  Linux    WarmDimmer-linux.deb and WarmDimmer-linux.tar.gz

Needs:  pip install -r requirements.txt pyinstaller
"""
import os
import platform
import plistlib
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from warmdimmer import __version__  # noqa: E402

COMMENT = "Screen warmth, brightness and break reminders"


def run(*command):
    print("+", *command, flush=True)
    subprocess.run(command, check=True)


def pyinstaller(name, *options):
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", name, "--add-data", "warmdimmer/locales:warmdimmer/locales",
        # Pillow loads this by name when it hands an image to Tk
        "--hidden-import", "PIL._tkinter_finder",
        *options, "WarmDimmer.pyw")


def icon(path, size=512):
    """The tray's glowing disc on a dark rounded tile."""
    from PIL import Image, ImageDraw
    from warmdimmer.tray import make_icon_image
    big = 1024
    tile = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(tile).rounded_rectangle([100, 100, big - 100, big - 100], 185, fill="#1b1e26")
    disc = make_icon_image(3400, 100, True, 620)
    tile.alpha_composite(disc, ((big - 620) // 2,) * 2)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tile.resize((size, size), Image.LANCZOS).save(path)
    return path


def windows():
    # No --icon: an exe with one was reported by Defender, falsely.
    pyinstaller("WarmDimmer", "--onefile")


def mac():
    pyinstaller("Warm Dimmer", "--onedir", "--icon", icon("build/icon.png", 1024),
                "--osx-bundle-identifier", "com.warmdimmer.app")
    app = "dist/Warm Dimmer.app"
    info = app + "/Contents/Info.plist"
    with open(info, "rb") as f:
        plist = plistlib.load(f)
    plist.update(CFBundleShortVersionString=__version__, CFBundleVersion=__version__)
    with open(info, "wb") as f:
        plistlib.dump(plist, f)
    # Not a paid signature: it only seals the bundle after the change above,
    # without which Apple silicon refuses to start it.
    run("codesign", "--force", "--deep", "--sign", "-", app)
    folder = "build/dmg"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    run("cp", "-R", app, folder)
    os.symlink("/Applications", folder + "/Applications")
    run("hdiutil", "create", "-volname", "Warm Dimmer", "-srcfolder", folder, "-ov",
        "-format", "UDZO", f"dist/WarmDimmer-mac-{platform.machine()}.dmg")


def linux():
    pyinstaller("warmdimmer", "--onedir")
    run("tar", "-czf", "dist/WarmDimmer-linux.tar.gz", "-C", "dist", "warmdimmer")

    deb = "build/deb"
    shutil.rmtree(deb, ignore_errors=True)
    shutil.copytree("dist/warmdimmer", deb + "/opt/warmdimmer", symlinks=True)
    for folder in ("usr/bin", "usr/share/applications", "DEBIAN"):
        os.makedirs(f"{deb}/{folder}")
    os.symlink("/opt/warmdimmer/warmdimmer", deb + "/usr/bin/warmdimmer")
    icon(deb + "/usr/share/icons/hicolor/256x256/apps/warmdimmer.png", 256)
    with open(deb + "/usr/share/applications/warmdimmer.desktop", "w") as f:
        f.write(f"[Desktop Entry]\nType=Application\nName=Warm Dimmer\nComment={COMMENT}\n"
                "Exec=warmdimmer\nIcon=warmdimmer\nCategories=Utility;Accessibility;\n"
                "StartupWMClass=WarmDimmer\n")
    size = sum(os.path.getsize(os.path.join(d, name)) for d, _, names in os.walk(deb)
               for name in names if not os.path.islink(os.path.join(d, name))) // 1024
    with open(deb + "/DEBIAN/control", "w") as f:
        f.write(f"Package: warmdimmer\nVersion: {__version__}\nArchitecture: amd64\n"
                "Maintainer: Warm Dimmer <noreply@github.com>\nSection: utils\nPriority: optional\n"
                f"Installed-Size: {size}\n"
                "Depends: libc6 (>= 2.35), libx11-6, fontconfig\n"
                "Recommends: xdg-utils, libfribidi0\n"
                "Homepage: https://github.com/islambnahmed/WarmDimmer\n"
                f"Description: {COMMENT}\n")
    run("dpkg-deb", "--root-owner-group", "--build", deb, "dist/WarmDimmer-linux.deb")


{"win32": windows, "darwin": mac}.get(sys.platform, linux)()
