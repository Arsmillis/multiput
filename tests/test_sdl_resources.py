# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""SDL as multiput loads it (sdl_input.load) mustn't leak Windows window objects, and must keep
detecting controllers after the tray restarts its loop on a new thread.

Found in 0.7.x: SDL's RawInput driver expects the app to pump SDL's events, which multiput
never does, and leaked ~100 USER objects a second. At Windows' limit of 10,000 per process
the tray menu could no longer be created, so the tray stopped answering clicks while the
loop kept sending. sdl_input now has SDL handle those messages on its own thread.

Needs Windows Python with pysdl2 (tools\\build.bat runs it with the build venv); skipped elsewhere.
Run: py tests\\test_sdl_resources.py
"""
import ctypes
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pc"))
import controller  # noqa: E402
import sdl_input  # noqa: E402

if sys.platform != "win32" or sdl_input.load() is None:
    print("SDL resources: skipped (needs Windows Python with pysdl2); runs in tools\\build.bat")
    print("ALL OK")
    sys.exit(0)

kernel32, user32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
user32.GetGuiResources.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user_objects = lambda: user32.GetGuiResources(kernel32.GetCurrentProcess(), 1)  # GR_USEROBJECTS

pads, state = sdl_input.SdlPads(sdl_input.load()), controller.XINPUT_STATE()
time.sleep(0.5)  # let SDL finish starting up
before, start = user_objects(), time.monotonic()
while time.monotonic() - start < 3:  # polling as the loop does when no Xbox controller is in use
    pads.read(state, time.monotonic())
    time.sleep(0.001)
grown = user_objects() - before
assert grown <= 3, f"SDL leaked {grown} window objects in 3 s (the leak was ~300)"
print(f"SDL resources ok ({before} -> {before + grown} USER objects over 3 s)")

# Found in 0.7.2: SDL's helper windows, device detection among them, belong to the thread that
# started SDL. The tray restarts its loop on a new thread (after Button mapping, an update...),
# so once the first loop's thread ended, a controller that dropped and came back (a DualSense
# after a console editor was closed) was never seen again. Each loop now shuts SDL down at its
# end (Controllers.close), and the next one starts it on its own thread.
import threading  # noqa: E402
from ctypes import wintypes  # noqa: E402

user32.FindWindowExW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
pid = kernel32.GetCurrentProcessId()


def detection_window_threads():
    """Threads owning an SDL device-detection window in this process."""
    threads, hwnd = set(), None
    while True:
        hwnd = user32.FindWindowExW(wintypes.HWND(-3), hwnd, "SDL_HIDAPI_DEVICE_DETECTION", None)  # message-only
        if not hwnd:
            return threads
        owner = wintypes.DWORD()
        tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            threads.add(tid)


pads.close()  # this thread's SDL, from the leak check above
seen = {}


def loop(name):  # what each tray loop does with SDL: open, read, close at the end
    ctl = controller.Controllers(controller.ControllerSlot(lambda slot, ptr: 1167), sdl_input.open_pads())
    ctl.read(state, time.monotonic())
    seen[name] = (kernel32.GetCurrentThreadId(), detection_window_threads())
    ctl.close()


for name in ("first loop", "after a restart"):
    t = threading.Thread(target=loop, args=(name,))
    t.start()
    t.join(10)
for name, (tid, owners) in seen.items():
    assert tid in owners, f"{name}: no SDL device detection on its thread (owners {owners}, loop {tid})"
assert not detection_window_threads(), "SDL left running after the loop ended"
print("SDL restarts with the loop ok")
print("ALL OK")
