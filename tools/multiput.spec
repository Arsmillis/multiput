# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""PyInstaller build of multiput: one folder, two programs sharing one copy of Python and the
libraries (Tk, SDL, pyserial) in _internal\\:
  multiput.exe   console: the command line, setup, and the tasks the tray opens in a console
  multiputw.exe  no console: the tray and the multiput window
Windows decides at start-up whether a program gets a console, from the exe itself, hence two.
Sharing the folder keeps one copy of everything else, and nothing is unpacked at start-up.

Run by tools\\build_installer.bat:
  python -m PyInstaller tools\\multiput.spec --distpath build\\dist --workpath build\\work
Output: build\\dist\\multiput\\ (the installer copies that folder as it is).
"""
import importlib.util
from pathlib import Path

ROOT = Path(SPECPATH).parent  # noqa: F821 (SPECPATH: the folder of this file, set by PyInstaller)
# Other controllers: just SDL2.dll from pysdl2-dll; it also ships SDL_image, _mixer, _ttf...,
# which multiput doesn't use. Located without importing the package (its import has side effects).
SDL_DLL = Path(importlib.util.find_spec("sdl2dll").origin).parent / "dll" / "SDL2.dll"

a = Analysis(  # noqa: F821
    [str(ROOT / "pc" / "multiput.py")],
    pathex=[str(ROOT / "pc")],
    datas=[(str(ROOT / "VERSION"), ".")],
    binaries=[(str(SDL_DLL), "sdl2dll/dll")],
    hiddenimports=["sdl2dll"],
    # pysdl2-dll's import check also imports pip (optional), which would drag pip and setuptools in.
    # ssl (OpenSSL's TLS part, ~1 MB) only comes in through pathlib -> urllib.request, for URL
    # helpers multiput never calls; the standard library imports it optionally (try/except
    # ImportError). multiput sends over UDP and serial, never TLS. libcrypto stays: hashlib and
    # hmac use it, and they sign every packet.
    excludes=["pip", "setuptools", "ssl", "_ssl"],
)
pyz = PYZ(a.pure)  # noqa: F821


def program(name, console):
    return EXE(pyz, a.scripts, [], exclude_binaries=True, name=name, console=console, upx=False)  # noqa: F821


COLLECT(program("multiput", True), program("multiputw", False), a.binaries, a.datas,  # noqa: F821
        name="multiput", upx=False)
