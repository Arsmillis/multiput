# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""multiput's look: light or dark (or following Windows), and the colour scheme for the status
badge (C connected, W waiting, P paused, F failed) and the controller picture (pressed,
recording). The window, the setup window and the tray icon take their colours from here.

The schemes include one that's safe for colour vision deficiencies (Okabe-Ito colours), and
any role can be given a colour of its own. Nothing relies on colour alone: the badge has its
letter, a pressed button also gets a thick outline, and a held button's row turns bold.

Saved settings: "theme" ("system", "light" or "dark"), "colour_scheme" (a SCHEMES key) and
"custom_colours" ({role: "#RRGGBB"}). Anything unknown falls back to the default.
"""

import re

THEMES = {"system": "Follow Windows", "light": "Light", "dark": "Dark"}
ROLES = {"connected": "Connected (C)", "waiting": "Waiting (W)", "paused": "Paused (P)", "failed": "Failed (F)",
         "pressed": "Pressed button", "recording": "Recording a press"}
# name, colours, and overrides in dark mode (the picture's buttons are dark there, so pressed
# and recording need colours that stand out from dark rather than from white).
SCHEMES = {
    "standard": ("Standard", {"connected": "#2EB84F", "waiting": "#F08C00", "paused": "#808080",
                              "failed": "#D93025", "pressed": "#2EB84F", "recording": "#2F7FE0"}, {}),
    # Okabe & Ito's palette: told apart with any common colour vision deficiency.
    "colourblind": ("Colour-blind safe (blue / orange)", {"connected": "#0072B2", "waiting": "#E69F00",
                                                          "paused": "#808080", "failed": "#D55E00",
                                                          "pressed": "#0072B2", "recording": "#CC79A7"},
                    {"pressed": "#56B4E9"}),
    "contrast": ("High contrast", {"connected": "#006B2E", "waiting": "#8A4B00", "paused": "#3D3D3D",
                                   "failed": "#B00020", "pressed": "#111111", "recording": "#0047AB"},
                 {"pressed": "#FFD60A", "recording": "#00B7FF"}),
}
DEFAULT_SCHEME = "standard"

# The window's own colours. Light keeps Windows' native look; dark styles every widget.
PALETTES = {
    False: {"bg": "#F0F0F0", "surface": "#F1F3F4", "field": "#FFFFFF", "text": "#202124", "hint": "#5F6368",
            "error": "#C5221F", "link": "#1A73E8", "border": "#9AA0A6", "button": "#FFFFFF", "dot": "#DADCE0",
            "select": "#CCE4F7", "tab": "#DCDFE3", "tab_hover": "#E8EAED"},
    True: {"bg": "#202020", "surface": "#2B2B2B", "field": "#2D2D2D", "text": "#E8EAED", "hint": "#9AA0A6",
           "error": "#F28B82", "link": "#8AB4F8", "border": "#6B6F73", "button": "#3C4043", "dot": "#5F6368",
           "select": "#3D5A80", "tab": "#2B2B2B", "tab_hover": "#353535"},
}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def windows_dark():
    """True if Windows' apps are set to dark mode (Settings > Personalisation > Colours)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False


class Look:
    """The resolved look: dark or not, the UI palette, and a colour per role."""

    def __init__(self, dark, colours):
        self.dark, self.colours, self.ui = dark, colours, PALETTES[dark]

    def rgb(self, role):
        return rgb(self.colours[role])


def resolve(saved, system_dark=None):
    """The Look for these saved settings. system_dark() (windows_dark by default) is asked only
    when following Windows."""
    saved = saved or {}
    theme = saved.get("theme") if saved.get("theme") in THEMES else "system"
    dark = theme == "dark" or (theme == "system" and (system_dark or windows_dark)())
    scheme = saved.get("colour_scheme") if saved.get("colour_scheme") in SCHEMES else DEFAULT_SCHEME
    colours = dict(SCHEMES[scheme][1])
    if dark:
        colours.update(SCHEMES[scheme][2])
    for role, value in (saved.get("custom_colours") or {}).items():
        if role in ROLES and isinstance(value, str) and HEX.match(value):
            colours[role] = value.upper()
    return Look(dark, colours)


def rgb(colour):
    """"#RRGGBB" -> (r, g, b)."""
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def luminance(colour):
    """Relative luminance (WCAG 2)."""
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(colour)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a, b):
    """WCAG contrast ratio between two colours (1 to 21)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def text_on(colour):
    """White or black, whichever reads better on `colour` (letters on badges, labels on buttons)."""
    return "#FFFFFF" if contrast(colour, "#FFFFFF") >= contrast(colour, "#000000") else "#000000"


def apply(root, look):
    """Style a Tk window (root or Toplevel's root) for `look`: the ttk theme and multiput's
    own styles. tk (non-ttk) widgets such as Canvas and Listbox are coloured by their owner."""
    from tkinter import ttk
    style = ttk.Style(root)
    ui = look.ui
    if look.dark:
        style.theme_use("clam")  # Windows' native theme has no dark variant
        style.configure(".", background=ui["bg"], foreground=ui["text"], fieldbackground=ui["field"],
                        bordercolor=ui["border"], darkcolor=ui["surface"], lightcolor=ui["surface"],
                        troughcolor=ui["surface"], selectbackground=ui["select"], selectforeground=ui["text"],
                        insertcolor=ui["text"], arrowcolor=ui["text"])
        style.configure("TButton", background=ui["button"], padding=(10, 3))
        style.map("TButton", background=[("active", ui["border"]), ("disabled", ui["surface"])],
                  foreground=[("disabled", ui["hint"])])
        # Clam's indicators: an empty box/circle when off, filled with the accent (and a mark) when on,
        # sized for the display's scaling (its default is 10 px whatever the scaling).
        size = round(13 * root.winfo_fpixels("1i") / 96)
        for widget in ("TCheckbutton", "TRadiobutton"):
            style.configure(widget, indicatorsize=size, indicatormargin=(0, 0, 6, 0),
                            indicatorbackground=ui["field"], indicatorforeground=text_on(ui["link"]),
                            upperbordercolor=ui["border"], lowerbordercolor=ui["border"])
            style.map(widget, background=[("active", ui["bg"])],
                      indicatorbackground=[("selected", ui["link"]), ("active", ui["surface"])],
                      indicatorforeground=[("selected", text_on(ui["link"]))])
        style.map("TCombobox", fieldbackground=[("readonly", ui["field"])], foreground=[("readonly", ui["text"])])
        style.configure("TNotebook", background=ui["bg"], bordercolor=ui["border"])
        style.configure("Horizontal.TProgressbar", background=ui["link"])
        root.option_add("*TCombobox*Listbox.background", ui["field"])
        root.option_add("*TCombobox*Listbox.foreground", ui["text"])
        root.option_add("*TCombobox*Listbox.selectBackground", ui["select"])
    else:
        style.theme_use("vista" if "vista" in style.theme_names() else "clam")
        # Windows' native tabs ignore colours, and the selected one barely stands out in light
        # mode. Keep the native look elsewhere, but draw the tabs with clam's (colourable) element.
        if "Plain.tab" not in style.element_names():
            style.element_create("Plain.tab", "from", "clam", "Notebook.tab")
        style.layout("TNotebook.Tab", [("Plain.tab", {"sticky": "nswe", "children": [
            ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
                ("Notebook.focus", {"side": "top", "sticky": "nswe", "children": [
                    ("Notebook.label", {"side": "top", "sticky": ""})]})]})]})])
        root.option_add("*TCombobox*Listbox.background", ui["field"])
        root.option_add("*TCombobox*Listbox.foreground", ui["text"])
        root.option_add("*TCombobox*Listbox.selectBackground", ui["select"])
    style.configure("Title.TLabel", font=("Segoe UI", 11, "bold"))
    style.configure("Hint.TLabel", foreground=ui["hint"])
    style.configure("Error.TLabel", foreground=ui["error"])
    style.configure("Link.TLabel", foreground=ui["link"], font=("Segoe UI", 9, "underline"))
    style.configure("Lit.TLabel", background=look.colours["pressed"], foreground=text_on(look.colours["pressed"]),
                    font=("Segoe UI", 9, "bold"))  # bold too: not colour alone
    # Tabs: unselected ones muted on grey; the selected one joins the page below (its colour),
    # with dark text and an accent line along its top (clam draws "lightcolor" there).
    page = ui["bg"] if look.dark else ui["field"]
    style.configure("TNotebook.Tab", padding=(12, 4), background=ui["tab"], foreground=ui["hint"],
                    bordercolor=ui["border"], lightcolor=ui["tab"], darkcolor=ui["tab"])
    style.map("TNotebook.Tab", background=[("selected", page), ("active", ui["tab_hover"])],
              foreground=[("selected", ui["text"]), ("active", ui["text"])],
              lightcolor=[("selected", ui["link"])], darkcolor=[("selected", page)],
              expand=[("selected", (1, 2, 1, 0))])  # and it stands 2 px taller than the others
    root.configure(background=ui["bg"])


def dark_title_bar(toplevel, dark):
    """Windows 10 2004+ and 11: a dark title bar to match (no effect elsewhere)."""
    try:
        import ctypes
        toplevel.update_idletasks()
        hwnd = int(toplevel.wm_frame(), 16)
        value = ctypes.c_int(1 if dark else 0)
        ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except (AttributeError, OSError, ValueError):
        pass
