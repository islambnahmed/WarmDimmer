"""Shared by macOS and Linux: one running copy, and commands sent to it."""
import fcntl
import os
import socket
import sys
import threading
import zlib

COMMANDS = ("show", "toggle", "warmer", "cooler", "brighter", "dimmer", "break", "quit")


def requested_command():
    """`warmdimmer warmer` tells the running copy to do it; plain is 'show'."""
    word = sys.argv[1].lstrip("-") if len(sys.argv) > 1 else ""
    return word if word in COMMANDS else "show"


def launch_command():
    """The argv that starts this copy of the app again."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    here = os.path.dirname(os.path.abspath(__file__))
    return [sys.executable, os.path.abspath(os.path.join(here, "..", "..", "WarmDimmer.pyw"))]


def _socket_path(folder):
    path = os.path.join(folder, "running.sock")
    if len(os.fsencode(path)) < 100:
        return path
    # Socket addresses are limited to about 104 bytes; a long home folder
    # name gets a short stand-in.
    return f"/tmp/warmdimmer-{os.getuid()}-{zlib.crc32(os.fsencode(folder)):08x}.sock"


def acquire_single_instance(folder):
    """A lock held for the life of the process, or None after passing the
    request on to the copy that already holds it."""
    os.makedirs(folder, exist_ok=True)
    lock = open(os.path.join(folder, "running.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock
    except OSError:
        lock.close()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(_socket_path(folder))
            s.sendall(requested_command().encode())
    except OSError:
        pass
    return None


def start_show_listener(folder, on_command, stopping):
    path = _socket_path(folder)
    try:
        if os.path.exists(path):
            os.unlink(path)              # we hold the lock, so it is a leftover
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        os.chmod(path, 0o600)
        server.listen(4)
        server.settimeout(0.5)
    except OSError:
        return

    def run():
        while not stopping():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    conn.settimeout(1)
                    word = conn.recv(32).decode("ascii", "ignore")
                except OSError:
                    continue
            if word in COMMANDS:
                on_command(word)
        server.close()

    threading.Thread(target=run, name="show-listener", daemon=True).start()
