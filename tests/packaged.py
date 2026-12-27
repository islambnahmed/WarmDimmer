"""Starts a built app and checks it stays up:  python tests/packaged.py OUT.png PROGRAM"""
import os
import subprocess
import sys
import tempfile
import time

from PIL import ImageGrab

out, program = sys.argv[1], os.path.abspath(sys.argv[2])
home = tempfile.mkdtemp()
env = dict(os.environ, HOME=home, APPDATA=home, XDG_CONFIG_HOME=home)
app = subprocess.Popen([program], env=env)
time.sleep(12)
alive = app.poll() is None
print("still running after 12 s:", alive)
try:
    ImageGrab.grab().save(out)
except Exception as e:
    print("no screenshot:", repr(e))
closed = alive
if alive and sys.platform != "win32":
    print("second copy:", subprocess.run([program, "quit"], env=env, timeout=30).returncode)
    try:
        print("quit on request:", app.wait(15))
        closed = app.returncode == 0
    except subprocess.TimeoutExpired:
        closed = False
        print("did not quit on request")
if app.poll() is None:
    app.kill()
sys.exit(0 if alive and closed else 1)
