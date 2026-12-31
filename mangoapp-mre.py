#!/usr/bin/env python3
"""Run on a fresh X server: xvfb-run -a python3 mangoapp-mre.py /path/to/mangoapp"""

import ctypes as c
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time


def checked(result):
    if result == -1:
        err = c.get_errno()
        raise OSError(err, os.strerror(err))
    return result


def rss_kib(app):
    if app.poll() is not None:
        raise RuntimeError(f"MangoApp exited with status {app.returncode}")
    for line in Path(f"/proc/{app.pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    raise RuntimeError("VmRSS unavailable")


def exercise(app, queue):
    # Gamescope v1 frame message, through outputHeight. SysV excludes the leading long.
    payload = struct.pack("=IIQBBQQII", 1, 0, 16666667, 0, 0, 16666667, 0, 1280, 800)
    frame = struct.pack("@l", 1) + payload
    prop = x.XInternAtom(display, b"_MANGOAPP_QUEUE_REPRO", False)
    sent = 0
    for batch in (0, 1000, 1000, 1000, 0):
        for _ in range(200):
            for _ in range(batch):
                x.XChangeProperty(display, root, prop, 31, 8, 0, b"x", 1)
            x.XSync(display, False)
            checked(libc.msgsnd(queue, frame, len(payload), 0o4000))  # IPC_NOWAIT
            time.sleep(0.005)
        sent += 200 * batch
        time.sleep(0.6)
        print(f"{sent:6} property changes   RSS {rss_kib(app):7} KiB", flush=True)


if len(sys.argv) != 2:
    sys.exit(__doc__)
binary = Path(sys.argv[1]).resolve(strict=True)
libc = c.CDLL(None, use_errno=True)
x = c.CDLL("libX11.so.6")
x.XOpenDisplay.restype = c.c_void_p
display = c.c_void_p(x.XOpenDisplay(None))
if not display:
    sys.exit(__doc__)
root = x.XDefaultRootWindow(display)
children, count = c.c_void_p(), c.c_uint()
if not x.XQueryTree(display, root, c.byref(c.c_ulong()), c.byref(c.c_ulong()),
                    c.byref(children), c.byref(count)) or count.value:
    sys.exit("Use a fresh, empty X display. " + __doc__)

with tempfile.TemporaryDirectory() as work:
    # Match MangoApp's ftok("mangoapp", 65) without touching the user's queue.
    marker = Path(work, "mangoapp")
    marker.touch()
    key = checked(libc.ftok(os.fsencode(marker), 65))
    queue = checked(libc.msgget(key, 0o3600))  # IPC_CREAT | IPC_EXCL | 0600
    try:
        env = dict(os.environ, HOME=work, XDG_CONFIG_HOME=work, XDG_SESSION_TYPE="x11",
                   MANGOHUD_CONFIG="no_display", MANGOAPP_MSG_TYPE="1", LIBGL_ALWAYS_SOFTWARE="1")
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("MANGOHUD_CONFIGFILE", None)
        with subprocess.Popen([binary], cwd=work, env=env) as app:
            try:
                exercise(app, queue)
            finally:
                app.terminate()
    finally:
        checked(libc.msgctl(queue, 0, None))  # IPC_RMID
