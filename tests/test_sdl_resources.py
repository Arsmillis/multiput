# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""SDL as multiput loads it (sdl_input.load) mustn't leak Windows window objects.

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
print("ALL OK")
