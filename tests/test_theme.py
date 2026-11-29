# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""multiput's look (pc/theme.py): light, dark or following Windows; colour schemes and custom
colours; and the contrast every scheme must keep, so status and presses stay readable.

Run: python3 tests/test_theme.py
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pc"))
import theme  # noqa: E402

light, dark = (lambda: False), (lambda: True)

# Defaults: follow Windows, the standard colours.
look = theme.resolve(None, light)
assert not look.dark and look.colours == theme.SCHEMES["standard"][1] and look.ui is theme.PALETTES[False]
assert theme.resolve({}, dark).dark                                            # Windows in dark mode: dark
assert not theme.resolve({"theme": "light"}, dark).dark                        # chosen: whatever Windows does
assert theme.resolve({"theme": "dark"}, light).dark
asked = []
theme.resolve({"theme": "light"}, lambda: asked.append(1))
assert not asked                                                               # Windows is only asked when followed
# Schemes, with their dark-mode colours; unknown values fall back to the defaults.
cb = theme.resolve({"colour_scheme": "colourblind"}, light)
assert cb.colours["connected"] == "#0072B2" and cb.colours["pressed"] == "#0072B2"
assert theme.resolve({"colour_scheme": "colourblind", "theme": "dark"}).colours["pressed"] == "#56B4E9"
assert theme.resolve({"theme": "purple", "colour_scheme": "rainbow"}, light).colours == look.colours
# Custom colours override one role each; anything malformed is ignored.
custom = theme.resolve({"custom_colours": {"connected": "#123abc", "failed": "red", "nonsense": "#000000",
                                            "paused": 7}}, light)
assert custom.colours["connected"] == "#123ABC" and custom.colours["failed"] == look.colours["failed"]
assert "nonsense" not in custom.colours and custom.colours["paused"] == look.colours["paused"]
assert custom.rgb("connected") == (0x12, 0x3A, 0xBC)
print("resolve ok")

# Contrast (WCAG) and the readable letter colour on any background.
assert round(theme.contrast("#000000", "#FFFFFF"), 1) == 21.0 and theme.contrast("#777777", "#777777") == 1.0
assert theme.text_on("#FFD60A") == "#000000" and theme.text_on("#0072B2") == "#FFFFFF"
# What every scheme must keep, in light and in dark:
# - the badge letters (C, W, P, F) readable: at least 4.5:1, like normal text;
# - pressed and recording told apart from an unpressed button: at least 3:1 in the
#   accessibility schemes (colour-blind safe, high contrast); 2.5:1 in Standard, today's
#   look, where the thick outline also marks a press.
for key in theme.SCHEMES:
    for mode in (False, True):
        c = theme.resolve({"colour_scheme": key, "theme": "dark" if mode else "light"}).colours
        button = theme.PALETTES[mode]["button"]
        for role in ("connected", "waiting", "paused", "failed"):
            ratio = theme.contrast(c[role], theme.text_on(c[role]))
            assert ratio >= 4.5, (key, mode, role, ratio)
        need = 2.5 if key == "standard" else 3.0
        for role in ("pressed", "recording"):
            ratio = theme.contrast(c[role], button)
            assert ratio >= need, (key, mode, role, ratio)
print("contrast ok")
print("ALL OK")
