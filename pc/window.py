# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""The multiput window (Tk, native Windows theme), opened from the tray icon.

It shows what multiput is doing (status, the controller in use, the buttons pressed and
what reaches the console) and changes the settings: button mapping, sticky/turbo, pause
combos, the keyboard shortcut, the beep and the link. Changes are saved through
multiput.update_mapping, the same validation as `multiput --remap`, and the running loop
picks them up at once (its "reload" command).

Tk runs on the window's own thread, and every Tk call stays there: other threads only
call Window.show(). The window reads the tray's state and the loop's LiveInput snapshot
on a timer.

The functions above the Window class are plain logic, tested without Tk.
"""

import ctypes
import gc
import queue
import sys
import threading
import time
import webbrowser

import controller as c
import firmware
import perf
import theme
import tray
import updater
from version import HOME_BUTTON_HELP, VERSION

CAPTURE_TIMEOUT_S = 30
TICK_MS = 33  # ~30 updates a second
TABS = ("buttons", "pause", "connection", "look")


def mapping_rows(saved, mp):
    """[(xbox, switch, sticky, turbo)] for every remappable Xbox button."""
    names = c.button_names(saved.get("buttons", {}))
    sticky, turbo = set(mp.setting(saved, "sticky")), set(mp.setting(saved, "turbo"))
    return [(x, names[x], x in sticky, x in turbo) for x in c.XBOX_BUTTONS]


def mode_tokens(saved, mp, xbox, mode, on):
    """Tokens that turn `mode` ("sticky" or "turbo") on or off for one button. A button
    can't be both, so turning one on turns the other off."""
    modes = {m: [b for b in mp.setting(saved, m) if b != xbox] for m in ("sticky", "turbo")}
    if on:
        modes[mode].append(xbox)
    ordered = lambda m: [b for b in c.XBOX_BUTTONS if b in modes[m]]
    return [f"{m.upper()}={','.join(ordered(m)) or 'NONE'}" for m in ("sticky", "turbo")]


def pause_token(combos):
    """combos (tuples of Xbox names) -> the PAUSE= token."""
    return "PAUSE=" + (",".join("+".join(combo) for combo in combos) or "NONE")


def sent_text(snapshot):
    """One line on what reaches the console right now."""
    if snapshot is None or not snapshot["connected"]:
        return "No controller connected"
    if snapshot["paused"]:
        return "Paused: the console gets nothing"
    names = c.report_buttons(snapshot["report"])
    return "To the console: " + "  ".join(names) if names else "Nothing pressed"


def update_work(image, report):
    """work(link, key, saved) for TrayApp.run_task: install `image` on the Pico."""
    def work(link, key, saved):
        session = updater.reach(link, key)
        updater.check_in_place(session)
        report("say", f"Sending firmware {VERSION} (the Pico has {session.firmware_version})...")
        session = updater.install_firmware(link, key, session, image,
                                           progress=lambda done, total: report("progress", (done, total)),
                                           say=lambda text: report("wait", text))
        return f"Done: the Pico runs firmware {session.firmware_version}."
    return work


def wifi_work(ssid, password, store, cfg, report):
    """work for TrayApp.run_task: move the Pico to another Wi-Fi network."""
    def work(link, key, saved):
        session = updater.reach(link, key)
        report("wait", "Sending the new network to the Pico...")
        updater.change_wifi(link, key, session, ssid, password, saved, store, cfg)
        note = (" multiput reaches it over Wi-Fi, so this PC must be on that network too (or switch to Bluetooth)."
                if saved.get("link") == "wifi" else "")
        return f"Done: the Pico is restarting on '{ssid}'.{note}"
    return work


def speed_work(report):
    """work for TrayApp.run_task: measure the round trip on the current link."""
    def work(link, key, saved):
        report("say", f"Measuring the round trip over {link.name} (about {perf.PROBES * perf.PROBE_INTERVAL_S:.0f} s)...")
        result = perf.measure(link, key, probes=perf.PROBES, interval=perf.PROBE_INTERVAL_S,
                              progress=lambda done, total: report("progress", (done, total)))
        if result is None:
            raise updater.UpdateError(f"The Pico didn't answer over {link.name}.")
        return speed_text(link.name, perf.summarize(*result))
    return work


def speed_text(link_name, stats):
    """perf.summarize's numbers, as sentences."""
    if "median" not in stats:
        return f"{link_name}: no replies ({stats['replies']})."
    return (f"{link_name}: {stats['median']} ms round trip, so a press reaches the Pico in about "
            f"{stats['oneway'].lstrip('~')} ms.\n99% of round trips within {stats['p99']} ms; slowest {stats['max']} ms; "
            f"lost {stats['lost']} of {stats['replies'].split('/')[1]}.")


def details_work(report):
    """work for TrayApp.run_task: the Pico's diagnostics."""
    def work(link, key, saved):
        session = updater.reach(link, key)
        status = updater.pico_status(link) or "not reported (firmware older than 0.3.1)"
        return f"Firmware {session.firmware_version} over {link.name}.\n{status}"
    return work


def firmware_text(firmware):
    """The Connection tab's firmware line."""
    if not firmware:
        return "Firmware: not known yet (multiput asks when it connects)"
    if firmware == VERSION:
        return f"Firmware {firmware}: up to date"
    return f"Firmware {firmware}: {VERSION} is available with this multiput"


def describe_combo(combo):
    return " + ".join(combo)


def use_system_dpi():
    """Sharp text on scaled displays, for this thread's windows only (the tray icon on
    the other thread sizes itself already). Windows 10 1607 or later; ignored before."""
    try:
        user32 = ctypes.WinDLL("user32")
        user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-2))  # DPI_AWARENESS_CONTEXT_SYSTEM_AWARE
    except (AttributeError, OSError):
        pass


class Window:
    """One window at a time; TrayApp.open_window() makes it or brings it to the front."""

    def __init__(self, app, tab=None, action=None):
        self.app, self.requests, self.closed = app, queue.Queue(), False
        self.tasks = queue.Queue()  # (kind, data) from a task's thread, shown by _tick
        self.requests.put((tab, action))
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def show(self, tab=None, action=None):
        """Any thread: bring the window to the front, on `tab` if given, and start `action`
        ("update", "speed", "details") there."""
        self.requests.put((tab, action))

    def close(self):
        """Any thread."""
        self.requests.put("close")

    # ---- the Tk thread -----------------------------------------------------------------

    def _run(self):
        self._setup()
        self.root.after(0, self._tick)
        self.root.mainloop()
        self.closed = True
        self.app.live.capturing = False
        self._release()

    def _release(self):
        """Drop every Tk object (widgets, variables, the interpreter) and free them here, on
        the Tk thread. A tkinter variable freed later on another thread calls into a Tk
        whose thread has ended, and that call never returns."""
        for name in list(vars(self)):
            if name not in ("app", "requests", "closed", "thread"):
                delattr(self, name)
        gc.collect()

    def _setup(self):
        """Make the window (hidden until the first show request is handled)."""
        if sys.platform == "win32":
            use_system_dpi()
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        root = self.root = tk.Tk()
        root.withdraw()
        root.title("multiput")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.bind("<Escape>", lambda e: self._cancel_capture())
        self.scale = root.winfo_fpixels("1i") / 96  # canvas drawings are in pixels
        self.look = theme.resolve(self.app.store.load_settings(self.app.cfg))
        theme.apply(root, self.look)
        self.checked_system_dark = 0.0  # when "Follow Windows" last looked at Windows' setting
        self.capture, self.capture_kind, self.capture_until = None, None, 0
        self.shown_state, self.message_until = None, 0
        self._build()
        self._load()
        theme.dark_title_bar(root, self.look.dark)

    def _close(self):
        self.closed = True
        self.app.live.capturing = False
        self.root.destroy()

    # ---- layout --------------------------------------------------------------------------

    def _build(self):
        tk, ttk, root = self.tk, self.ttk, self.root
        outer = ttk.Frame(root, padding=12)
        outer.pack(fill="both", expand=True)

        head = ttk.Frame(outer)
        head.pack(fill="x")
        self.badge = tk.Canvas(head, width=self._px(40), height=self._px(40), highlightthickness=0,
                               bg=self.look.ui["bg"])
        self.badge.pack(side="left")
        text = ttk.Frame(head, padding=(10, 0))
        text.pack(side="left", fill="x", expand=True)
        self.status = ttk.Label(text, style="Title.TLabel")
        self.status.pack(anchor="w")
        self.detail = ttk.Label(text, style="Hint.TLabel")
        self.detail.pack(anchor="w")
        self.pause_button = ttk.Button(head, text="Pause", width=10, command=self._pause)
        self.pause_button.pack(side="right")

        self.pad = tk.Canvas(outer, width=self._px(400), height=self._px(170), highlightthickness=0,
                             bg=self.look.ui["bg"])
        self.pad.pack(pady=(10, 0))
        self._draw_pad()
        self.sent = ttk.Label(outer, style="Hint.TLabel", anchor="center")
        self.sent.pack(fill="x", pady=(2, 8))

        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.tab_frames = {}
        for name, title, build in (("buttons", "Buttons", self._build_buttons),
                                   ("pause", "Pause", self._build_pause),
                                   ("connection", "Connection", self._build_connection),
                                   ("look", "Look", self._build_look)):
            frame = ttk.Frame(self.tabs, padding=10)
            self.tabs.add(frame, text=title)
            self.tab_frames[name] = frame
            build(frame)
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._fit_tab())

        self.message = ttk.Label(outer, style="Hint.TLabel", wraplength=self._px(400))
        self.message.pack(fill="x", pady=(8, 0))

    def _build_buttons(self, f):
        tk, ttk = self.tk, self.ttk
        top = ttk.Frame(f)
        top.grid(row=0, column=0, columnspan=4, sticky="we", pady=(0, 8))
        self.find_button = ttk.Button(top, text="Find a button by pressing it", command=self._find_button)
        self.find_button.pack(side="left")
        ttk.Button(top, text="Reset all", command=self._reset).pack(side="right")
        for col, title in enumerate(("Controller", "Sends on the console", "Sticky", "Turbo")):
            ttk.Label(f, text=title, style="Hint.TLabel").grid(row=1, column=col, sticky="w", padx=(0, 12))
        self.rows = {}
        for i, xbox in enumerate(c.XBOX_BUTTONS, start=2):
            label = ttk.Label(f, text=f" {xbox} ", width=7)
            label.grid(row=i, column=0, sticky="w", pady=1)
            switch = tk.StringVar()
            combo = ttk.Combobox(f, textvariable=switch, values=list(c.SWITCH_BUTTONS), state="readonly", width=12)
            combo.grid(row=i, column=1, sticky="w", padx=(0, 12))
            combo.bind("<<ComboboxSelected>>", lambda e, x=xbox, v=switch: self._apply([f"{x}={v.get()}"]))
            sticky, turbo = tk.BooleanVar(), tk.BooleanVar()
            for col, (var, mode) in enumerate(((sticky, "sticky"), (turbo, "turbo")), start=2):
                ttk.Checkbutton(f, variable=var, command=lambda x=xbox, m=mode, v=var: self._set_mode(x, m, v.get())
                                ).grid(row=i, column=col)
            self.rows[xbox] = (label, switch, combo, sticky, turbo)

        # Where people look when the Guide button also brings up Steam or Game Bar on the PC.
        home = ttk.Frame(f, padding=(0, 10, 0, 0))
        home.grid(row=len(c.XBOX_BUTTONS) + 2, column=0, columnspan=4, sticky="we")
        ttk.Label(home, wraplength=self._px(390), style="Hint.TLabel", justify="left",
                  text="The Guide button (Xbox, PS or Home) also opens Steam or Game Bar on the PC? Turn that "
                       "off on the PC: in Steam, Settings > Controller > Advanced Settings > Guide Button Focuses "
                       "Steam; in Windows, Settings > Gaming > Xbox Game Bar. Or set XBOX to NONE and give HOME "
                       "to another button."
                  ).pack(anchor="w")
        self.home_help = ttk.Label(home, text="How to fix it", style="Link.TLabel", cursor="hand2")
        self.home_help.pack(anchor="w", pady=(2, 0))
        self.home_help.bind("<Button-1>", lambda e: webbrowser.open(HOME_BUTTON_HELP))

    def _build_pause(self, f):
        tk, ttk = self.tk, self.ttk
        ttk.Label(f, text="Pausing stops input to the console; your PC keeps getting it.",
                  style="Hint.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(f, text="Button combos").grid(row=1, column=0, sticky="nw", padx=(0, 10))
        self.combos = tk.Listbox(f, height=4, width=24, activestyle="none", exportselection=False,
                                 relief="solid", borderwidth=1, highlightthickness=0, font=("Segoe UI", 9))
        self._colour_listbox()
        self.combos.grid(row=1, column=1, sticky="w", pady=(0, 4))
        side = ttk.Frame(f)
        side.grid(row=1, column=2, sticky="nw", padx=(8, 0))
        self.record_button = ttk.Button(side, text="Record a combo", command=self._record_combo)
        self.record_button.pack(fill="x")
        ttk.Button(side, text="Remove", command=self._remove_combo).pack(fill="x", pady=(4, 0))

        ttk.Label(f, text="Hold for").grid(row=2, column=0, sticky="w", pady=4, padx=(0, 10))
        hold = ttk.Frame(f)
        hold.grid(row=2, column=1, columnspan=2, sticky="w")
        self.hold = tk.StringVar()
        spin = ttk.Spinbox(hold, from_=0, to=c.MAX_PAUSE_HOLD_S, increment=0.5, width=5, textvariable=self.hold,
                           command=self._set_hold)
        spin.pack(side="left")
        spin.bind("<Return>", lambda e: self._set_hold())
        spin.bind("<FocusOut>", lambda e: self._set_hold())
        ttk.Label(hold, text="seconds (0 = a single tap)", style="Hint.TLabel").pack(side="left", padx=(6, 0))

        ttk.Label(f, text="Keyboard").grid(row=3, column=0, sticky="w", pady=4, padx=(0, 10))
        key = ttk.Frame(f)
        key.grid(row=3, column=1, columnspan=2, sticky="w")
        self.key = tk.StringVar()
        entry = ttk.Entry(key, textvariable=self.key, width=16)
        entry.pack(side="left")
        entry.bind("<Return>", lambda e: self._set_key())
        ttk.Button(key, text="Set", width=6, command=self._set_key).pack(side="left", padx=(6, 0))
        ttk.Button(key, text="Off", width=6, command=lambda: self._apply(["PAUSE_KEY=NONE"])).pack(side="left", padx=(4, 0))
        ttk.Label(f, text="e.g. CTRL+ALT+P, F9. Works while a game has focus.", style="Hint.TLabel"
                  ).grid(row=4, column=1, columnspan=2, sticky="w")

        self.beep = tk.BooleanVar()
        ttk.Checkbutton(f, text="Beep when pausing and resuming", variable=self.beep,
                        command=lambda: self._apply([f"BEEP={'ON' if self.beep.get() else 'OFF'}"])
                        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def _build_connection(self, f):
        tk, ttk = self.tk, self.ttk
        ttk.Label(f, text="How multiput reaches the Pico").grid(row=0, column=0, columnspan=2, sticky="w")
        self.link = tk.StringVar()
        self.link_buttons, self.link_details = [], {}
        for i, (value, text) in enumerate((("wifi", "Wi-Fi"), ("bt", "Bluetooth")), start=1):
            b = ttk.Radiobutton(f, text=text, value=value, variable=self.link, command=self._switch_link)
            b.grid(row=i, column=0, sticky="w", padx=(0, 12), pady=1)
            self.link_buttons.append(b)
            self.link_details[value] = ttk.Label(f, style="Hint.TLabel")
            self.link_details[value].grid(row=i, column=1, sticky="w")
        ttk.Separator(f).grid(row=3, column=0, columnspan=2, sticky="we", pady=10)
        self.firmware_line = ttk.Label(f)
        self.firmware_line.grid(row=4, column=0, columnspan=2, sticky="w")
        tasks = ttk.Frame(f)
        tasks.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.task_buttons = []
        for text, command in (("Update firmware", self._update), ("Change Wi-Fi network", self._toggle_wifi),
                              ("Speed test", self._speed), ("Details", self._details)):
            b = ttk.Button(tasks, text=text, command=command)
            b.pack(side="left", padx=(0, 6))
            self.task_buttons.append(b)

        # Change Wi-Fi network: a form here instead of console prompts (the password stays hidden).
        self.wifi_form = ttk.Frame(f, padding=(0, 8, 0, 0))
        self.ssid, self.password = tk.StringVar(), tk.StringVar()
        ttk.Label(self.wifi_form, text="Network (2.4 GHz)").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(self.wifi_form, textvariable=self.ssid, width=24).grid(row=0, column=1, sticky="w")
        ttk.Label(self.wifi_form, text="Password").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(4, 0))
        password = ttk.Entry(self.wifi_form, textvariable=self.password, width=24, show="\u2022")
        password.grid(row=1, column=1, sticky="w", pady=(4, 0))
        password.bind("<Return>", lambda e: self._send_wifi())
        buttons = ttk.Frame(self.wifi_form)
        buttons.grid(row=2, column=1, sticky="w", pady=(6, 0))
        self.wifi_send = ttk.Button(buttons, text="Send to the Pico", command=self._send_wifi)
        self.wifi_send.pack(side="left")
        ttk.Button(buttons, text="Close", command=self._toggle_wifi).pack(side="left", padx=(6, 0))

        # What a task is doing, and its result.
        self.task_panel = ttk.Frame(f, padding=(0, 10, 0, 0))
        self.task_status = ttk.Label(self.task_panel, wraplength=self._px(390), justify="left")
        self.task_status.pack(anchor="w")
        self.task_progress = ttk.Progressbar(self.task_panel, length=self._px(390), mode="determinate")
        self.task_cancel = ttk.Button(self.task_panel, text="Cancel", command=lambda: self.app.cancel_task())
        self.task_result = ttk.Label(self.task_panel, wraplength=self._px(390), justify="left", style="Hint.TLabel")
        self.task_result.pack(anchor="w", pady=(4, 0))
        self.task_panel_row = 7
        bottom = ttk.Frame(f)
        bottom.grid(row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Button(bottom, text="Open log", command=lambda: self.app.command(tray.LOG)).pack(side="left")
        self.setup_button = ttk.Button(bottom, text="Set up again (over USB)", command=self._setup_again)
        self.setup_button.pack(side="left", padx=(6, 0))
        self.task_buttons.append(self.setup_button)

    def _build_look(self, f):
        tk, ttk = self.tk, self.ttk
        ttk.Label(f, text="Theme").grid(row=0, column=0, sticky="nw", padx=(0, 12))
        self.theme_choice = tk.StringVar()
        themes = ttk.Frame(f)
        themes.grid(row=0, column=1, columnspan=3, sticky="w")
        for value, text in theme.THEMES.items():
            ttk.Radiobutton(themes, text=text, value=value, variable=self.theme_choice,
                            command=self._save_look).pack(side="left", padx=(0, 10))
        ttk.Label(f, text="Colours").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=(10, 4))
        self.scheme_choice = tk.StringVar()
        self.scheme_names = {name: key for key, (name, _colours, _dark) in theme.SCHEMES.items()}
        schemes = ttk.Combobox(f, textvariable=self.scheme_choice, values=list(self.scheme_names), state="readonly",
                               width=32)
        schemes.grid(row=1, column=1, columnspan=3, sticky="w", pady=(10, 4))
        schemes.bind("<<ComboboxSelected>>", lambda e: self._save_look())
        self.swatches = {}
        for i, (role, text) in enumerate(theme.ROLES.items(), start=2):
            swatch = tk.Canvas(f, width=self._px(28), height=self._px(16), highlightthickness=1)
            swatch.grid(row=i, column=1, sticky="w", pady=2)
            ttk.Label(f, text=text).grid(row=i, column=2, sticky="w", padx=(8, 12))
            ttk.Button(f, text="Change", width=8, command=lambda r=role: self._pick_colour(r)).grid(
                row=i, column=3, sticky="w")
            self.swatches[role] = swatch
        ttk.Button(f, text="Reset colours", command=self._reset_colours).grid(
            row=len(theme.ROLES) + 2, column=1, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(f, text="Letters (C, W, P, F), thick outlines on pressed buttons and bold rows show the same "
                          "things as the colours, so nothing depends on colour alone.", style="Hint.TLabel",
                  wraplength=self._px(390), justify="left").grid(
            row=len(theme.ROLES) + 3, column=0, columnspan=4, sticky="w", pady=(10, 0))

    def _fit_tab(self):
        """Size the tabs to the one showing, not the tallest (Buttons)."""
        self.root.update_idletasks()  # so the sizes are known, also before the first show
        frame = self.root.nametowidget(self.tabs.select())
        self.tabs.configure(height=frame.winfo_reqheight())

    # ---- the controller picture ----------------------------------------------------------

    def _px(self, v):
        return int(round(v * self.scale))

    def _draw_pad(self):
        """Xbox layout; every controller is shown with it, as the mapping uses its names."""
        p, s, ui = self.pad, self._px, self.look.ui
        p.delete("all")
        p.configure(bg=ui["bg"])
        outline = ui["border"]
        p.create_polygon([s(x) for x in (70, 40, 330, 40, 372, 70, 392, 150, 352, 166, 302, 122, 98, 122, 48, 166,
                                         8, 150, 28, 70)], smooth=True, fill=ui["surface"], outline=outline)
        self.items, self.labels = {}, {}

        def rect(name, x0, y0, x1, y1):
            self.items[name] = p.create_rectangle(s(x0), s(y0), s(x1), s(y1), fill=ui["button"], outline=outline)

        def circle(name, x, y, r, label=None):
            self.items[name] = p.create_oval(s(x - r), s(y - r), s(x + r), s(y + r), fill=ui["button"], outline=outline)
            if label:
                self.labels[name] = p.create_text(s(x), s(y), text=label, font=("Segoe UI", 8, "bold"), fill=ui["text"])

        for side, x0 in (("L", 60), ("R", 280)):  # triggers: a bar that fills as you press
            p.create_rectangle(s(x0), s(4), s(x0 + 60), s(16), fill=ui["button"], outline=outline)
            self.items[f"{side}T_bar"] = p.create_rectangle(s(x0), s(4), s(x0), s(16), width=0)
            self.labels[f"{side}T"] = p.create_text(s(x0 + 30), s(10), text=f"{side}T", font=("Segoe UI", 7),
                                                    fill=ui["text"])
        rect("LB", 58, 22, 122, 32)
        rect("RB", 278, 22, 342, 32)
        for name, x, y in (("LS", 110, 74), ("RS", 250, 108)):
            circle(name, x, y, 20)
            self.items[f"{name}_dot"] = p.create_oval(s(x - 8), s(y - 8), s(x + 8), s(y + 8), fill=ui["dot"], width=0)
        for name, (x, y) in {"UP": (150, 96), "DOWN": (150, 120), "LEFT": (138, 108), "RIGHT": (162, 108)}.items():
            rect(name, x - 6, y - 6, x + 6, y + 6)
        for name, x, y in (("Y", 290, 54), ("X", 270, 74), ("B", 310, 74), ("A", 290, 94)):
            circle(name, x, y, 10, name)
        rect("VIEW", 176, 70, 190, 78)
        rect("MENU", 210, 70, 224, 78)
        circle("XBOX", 200, 52, 9)
        self.stick_centres = {"LS": (110, 74), "RS": (250, 108)}
        self.pad_state = None  # redraw everything on the next update

    def _update_pad(self, snap):
        p, s, ui, colours = self.pad, self._px, self.look.ui, self.look.colours
        down = snap["down"] if snap and snap["connected"] else frozenset()
        colour = colours["recording"] if self.capture else colours["paused"] if snap and snap["paused"] else \
            colours["pressed"]
        buttons = snap["buttons"] if snap else 0
        dpad = {"UP": c.X_UP, "DOWN": c.X_DOWN, "LEFT": c.X_LEFT, "RIGHT": c.X_RIGHT}
        for name, item in self.items.items():
            if name.endswith(("_bar", "_dot")):
                continue
            on = bool(name in down or (name in dpad and buttons & dpad[name]))
            # Pressed: the colour, and a thick outline too, so it doesn't rely on colour alone.
            p.itemconfigure(item, fill=colour if on else ui["button"], width=3 if on else 1,
                            outline=ui["text"] if on else ui["border"])
            if name in self.labels:
                p.itemconfigure(self.labels[name], fill=theme.text_on(colour) if on else ui["text"])
        lt, rt = snap["triggers"] if snap else (0, 0)
        for side, x0, value in (("L", 60, lt), ("R", 280, rt)):
            p.coords(self.items[f"{side}T_bar"], s(x0), s(4), s(x0 + 60 * value / 255), s(16))
            p.itemconfigure(self.items[f"{side}T_bar"], fill=colour)
        lx, ly, rx, ry = snap["sticks"] if snap else (0, 0, 0, 0)
        for name, (x, y), (vx, vy) in (("LS", self.stick_centres["LS"], (lx, ly)),
                                       ("RS", self.stick_centres["RS"], (rx, ry))):
            dx, dy = vx / 32768 * 11, -vy / 32768 * 11
            p.coords(self.items[f"{name}_dot"], s(x + dx - 8), s(y + dy - 8), s(x + dx + 8), s(y + dy + 8))

    def _draw_badge(self, letter, role):
        b, s = self.badge, self._px
        b.delete("all")
        b.configure(bg=self.look.ui["bg"])
        colour = self.look.colours[role]
        r, w = s(9), s(40)
        e = s(1)  # inset, so the black border (as on the tray icon) isn't clipped
        b.create_polygon([e, r, e, w - r, r, w - e, w - r, w - e, w - e, w - r, w - e, r, w - r, e, r, e], smooth=True,
                         fill=colour, outline="#000000", width=max(1, s(1.5)))
        b.create_text(w / 2, w / 2, text=letter, fill=theme.text_on(colour), font=("Segoe UI", 16, "bold"))

    def _colour_listbox(self):
        ui = self.look.ui
        self.combos.configure(background=ui["field"], foreground=ui["text"], selectbackground=ui["select"],
                              selectforeground=ui["text"], highlightbackground=ui["border"])

    # ---- keeping up to date --------------------------------------------------------------

    def _tick(self):
        if self.closed:
            return
        try:
            self._handle_requests()
        except self.tk.TclError:
            return  # closed meanwhile
        if self.closed:
            return
        state = self.app.state
        shown = (state.badge(), tuple(state.status_lines()), state.paused, bool(self.app.busy), state.firmware)
        if shown != self.shown_state:
            self.shown_state = shown
            (letter, role), lines, paused, busy, fw = shown
            if fw or not busy:  # a fresh state during a task doesn't know the firmware yet: keep the line
                self.firmware_line.configure(text=firmware_text(fw))
            self._draw_badge(letter, role)
            self.status.configure(text=lines[0])
            self.detail.configure(text=lines[1] if len(lines) > 1 else "")
            self.pause_button.configure(text="Resume" if paused else "Pause",
                                        state="disabled" if busy else "normal")
            for b in self.task_buttons + self.link_buttons:
                b.configure(state="disabled" if busy else "normal")
        snap = self.app.live.snapshot
        self._update_pad(snap)
        self.sent.configure(text="Recording: press on the controller (Esc to cancel)" if self.capture
                            else sent_text(snap))
        down = snap["down"] if snap and snap["connected"] else frozenset()
        for xbox, (label, *_rest) in self.rows.items():
            want = "Lit.TLabel" if xbox in down else "TLabel"
            if str(label.cget("style")) != want:
                label.configure(style=want)
        self._feed_capture(snap)
        self._feed_tasks()
        if self.theme_choice.get() == "system" and time.monotonic() - self.checked_system_dark > 2:
            self.checked_system_dark = time.monotonic()  # Windows switched light/dark: follow it
            if theme.windows_dark() != self.look.dark:
                self._apply_look()
        if self.message_until and time.monotonic() > self.message_until:
            self._say("")
        self.root.after(TICK_MS, self._tick)

    def _handle_requests(self):
        while not self.requests.empty():
            request = self.requests.get_nowait()
            if request == "close":
                self._close()
                return
            tab, action = request
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)  # come to the front, even from the tray
            self.root.after(200, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
            if tab in self.tab_frames:
                self.tabs.select(self.tab_frames[tab])
            self._fit_tab()
            if action:
                {"update": self._update, "speed": self._speed, "details": self._details}[action]()

    def _load(self):
        """Show the saved settings."""
        mp, saved = self.app.mp, self.app.store.load_settings(self.app.cfg) or {}
        for xbox, switch, sticky, turbo in mapping_rows(saved, mp):
            _label, var, _combo, s, t = self.rows[xbox]
            var.set(switch)
            s.set(sticky)
            t.set(turbo)
        self.combos.delete(0, "end")
        self.combo_list = list(mp.pause_combos(saved))
        for combo in self.combo_list:
            self.combos.insert("end", describe_combo(combo))
        self.hold.set(f"{mp.setting(saved, 'pause_hold'):g}")
        self.key.set(mp.setting(saved, "pause_key"))
        self.beep.set(mp.setting(saved, "beep"))
        self.link.set(saved.get("link", "wifi"))
        self.link_details["wifi"].configure(text=saved.get("host", "multiput.local"))
        self.link_details["bt"].configure(text=saved.get("port") or "COM port found automatically")
        if not self.ssid.get():
            self.ssid.set(saved.get("ssid", ""))
        self.theme_choice.set(saved.get("theme") if saved.get("theme") in theme.THEMES else "system")
        scheme = saved.get("colour_scheme") if saved.get("colour_scheme") in theme.SCHEMES else theme.DEFAULT_SCHEME
        self.scheme_choice.set(theme.SCHEMES[scheme][0])
        self.custom = dict(saved.get("custom_colours") or {})
        for role, swatch in self.swatches.items():
            swatch.configure(bg=self.look.colours[role], highlightbackground=self.look.ui["border"])

    def _say(self, text, error=False):
        self.message.configure(text=text, style="Error.TLabel" if error else "Hint.TLabel")
        self.message_until = time.monotonic() + (8 if error else 3) if text else 0

    # ---- actions ------------------------------------------------------------------------

    def _apply(self, tokens):
        error = self.app.apply_settings(tokens)
        self._load()  # shows what was actually saved (e.g. sticky turned off when turbo goes on)
        self._say(error or "Saved. multiput uses it right away.", error=bool(error))

    def _set_mode(self, xbox, mode, on):
        saved = self.app.store.load_settings(self.app.cfg) or {}
        self._apply(mode_tokens(saved, self.app.mp, xbox, mode, on))

    def _set_hold(self):
        value = self.hold.get().strip()
        saved = self.app.store.load_settings(self.app.cfg) or {}
        if value != f"{self.app.mp.setting(saved, 'pause_hold'):g}":
            self._apply([f"PAUSE_HOLD={value}"])

    def _set_key(self):
        self._apply([f"PAUSE_KEY={self.key.get().strip() or 'NONE'}"])

    def _reset(self):
        self._apply(["reset"])

    def _pause(self):
        self.app.command(tray.PAUSE)

    # ---- the look ----------------------------------------------------------------------

    def _save_look(self):
        self.app.save_look(self.theme_choice.get(), self.scheme_names.get(self.scheme_choice.get()), self.custom)
        self._apply_look()

    def _choose_colour(self, initial, title):
        from tkinter import colorchooser
        return colorchooser.askcolor(initial, title=title, parent=self.root)[1]

    def _pick_colour(self, role):
        chosen = self._choose_colour(self.look.colours[role], f"Colour for: {theme.ROLES[role]}")
        if chosen:
            self.custom[role] = chosen.upper()
            self._save_look()

    def _reset_colours(self):
        self.custom = {}
        self._save_look()

    def _apply_look(self):
        """Restyle everything for the saved theme and colours (or Windows' current mode)."""
        self.look = theme.resolve(self.app.store.load_settings(self.app.cfg))
        theme.apply(self.root, self.look)
        theme.dark_title_bar(self.root, self.look.dark)
        self._draw_pad()
        self._colour_listbox()
        self.shown_state = None  # the badge is redrawn on the next tick
        self._load()

    def _switch_link(self):
        link = self.link.get()
        self._say(f"Switching to {'Bluetooth' if link == 'bt' else 'Wi-Fi'}...")
        threading.Thread(target=self.app.switch_link, args=(link,), daemon=True).start()


    # ---- Pico tasks (the loop pauses for them; see TrayApp.run_task) ----------------------

    def _confirm(self, title, text):
        from tkinter import messagebox
        return messagebox.askyesno(title, text, parent=self.root)

    def _start_task(self, label, work):
        """Run work on the task thread; its reports and result come back through self.tasks."""
        self._show_task(f"{label[0].upper()}{label[1:]}: looking for the Pico...", result="")
        self.task_progress.configure(mode="indeterminate")
        self.task_progress.start(12)
        self.task_cancel.pack(anchor="w", pady=(6, 0))
        if not self.app.run_task(label, work, done=lambda result, error: self.tasks.put(("done", (result, error)))):
            self._task_done(None, "Another task is still running.")

    def _report(self, kind, data):
        """For a task's thread: hand a progress report to the window."""
        self.tasks.put((kind, data))

    def _show_task(self, status, result=None):
        if not self.task_panel.winfo_ismapped():
            self.task_panel.grid(row=self.task_panel_row, column=0, columnspan=2, sticky="we")
        self.task_status.configure(text=status)
        if result is not None:
            self.task_result.configure(text=result)
        if not self.task_progress.winfo_ismapped():
            self.task_progress.pack(anchor="w", pady=(6, 0), before=self.task_result)
        self._fit_tab()

    def _task_done(self, result, error):
        self.task_progress.stop()
        self.task_progress.pack_forget()
        self.task_cancel.pack_forget()
        self.task_status.configure(text="Failed." if error else "Finished.",
                                   style="Error.TLabel" if error else "TLabel")
        self.task_result.configure(text=error or result or "")
        self._fit_tab()

    def _feed_tasks(self):
        while not self.tasks.empty():
            kind, data = self.tasks.get_nowait()
            if kind == "done":
                self._task_done(*data)
                continue
            self.task_cancel.pack_forget()  # the Pico was found: past the point of cancelling
            self.task_status.configure(style="TLabel")
            if kind == "progress":
                done, total = data
                self.task_progress.stop()
                self.task_progress.configure(mode="determinate", maximum=total, value=done)
            elif kind == "say":
                self.task_status.configure(text=data)
            elif kind == "wait":  # no way to tell how long: an animated bar
                self.task_status.configure(text=data)
                self.task_progress.configure(mode="indeterminate")
                self.task_progress.start(12)

    def _update(self):
        image_path = self.app.mp.FIRMWARE_DIR / "multiput.bin"
        try:
            image = image_path.read_bytes()
        except OSError:
            self._show_task("Can't update: the firmware isn't installed with this multiput.", result=str(image_path))
            return
        fw = self.app.state.firmware
        question = (f"The Pico already runs firmware {fw}. Install it again?" if fw == VERSION else
                    f"Install firmware {VERSION} on the Pico (it has {fw or 'an unknown version'})?")
        if self._confirm("Update the Pico", question + "\n\nThe console gets no input for about half a minute "
                         "while the Pico installs it and restarts. If anything goes wrong, it keeps its "
                         "current firmware."):
            self._start_task("updating the Pico", update_work(image, self._report))

    def _toggle_wifi(self):
        if self.wifi_form.winfo_ismapped():
            self.wifi_form.grid_forget()
        else:
            self.wifi_form.grid(row=6, column=0, columnspan=2, sticky="w")
        self._fit_tab()

    def _send_wifi(self):
        ssid, password = self.ssid.get().strip(), self.password.get()
        try:  # check before the loop stops for the task
            firmware.check_ssid(ssid)
            firmware.pack_settings(bytes(32), ssid, password)  # only validates; the key doesn't matter here
        except ValueError as e:
            text = str(e)
            self._show_task("Can't send that network.", result=f"{text[:1].upper()}{text[1:]}.")
            self.task_progress.pack_forget()
            return
        self.password.set("")
        self.wifi_form.grid_forget()
        self._start_task("changing the Pico's Wi-Fi network",
                         wifi_work(ssid, password, self.app.store, self.app.cfg, self._report))

    def _setup_again(self):
        """Re-flash the Pico, or set up a new one: the setup window, as a dialog over this one.
        The loop stops meanwhile and restarts with the new settings when it closes."""
        import setup_window
        closed = threading.Event()
        flow = setup_window.SetupFlow(self.app.cfg, self.app.store, self.app.mp.FIRMWARE_DIR)

        def work(link, key, saved):
            closed.wait()
            return "Set up again." if flow.done else "Setup closed; nothing changed." if not flow.flashed else \
                "The Pico was flashed, but setup wasn't finished."

        if not self.app.run_task("setting up the Pico", work, needs_link=False,
                                 done=lambda result, error: self.tasks.put(("done", (result, error)))):
            self._show_task("Another task is still running.")
            return
        self._show_task("Setting up the Pico: follow the setup window.", result="")
        dialog = self.tk.Toplevel(self.root)
        dialog.transient(self.root)

        def finished(_):
            dialog.destroy()
            closed.set()
            self._load()  # the link and Wi-Fi may have changed

        self.setup_wizard = setup_window.SetupWizard(dialog, flow, finished)
        dialog.grab_set()

    def _speed(self):
        self._start_task("testing the speed", speed_work(self._report))

    def _details(self):
        self._start_task("asking the Pico for its details", details_work(self._report))

    def _remove_combo(self):
        picked = self.combos.curselection()
        if not picked:
            self._say("Pick a combo in the list first.", error=True)
            return
        combos = [combo for i, combo in enumerate(self.combo_list) if i != picked[0]]
        self._apply([pause_token(combos)])

    # ---- recording presses ----------------------------------------------------------------

    def _start_capture(self, kind):
        snap = self.app.live.snapshot
        if not (snap and snap["connected"]):
            self._say("Connect a controller first.", error=True)
            return
        self.capture = c.ButtonCapture() if kind == "button" else c.ComboCapture()
        self.capture_kind, self.capture_until = kind, time.monotonic() + CAPTURE_TIMEOUT_S
        self.app.live.capturing = True  # the console gets nothing meanwhile
        self._say("The console gets no input while you press." if kind == "button"
                  else "Hold the combo's buttons together, then let go. The console gets no input meanwhile.")

    def _find_button(self):
        self._start_capture("button")

    def _record_combo(self):
        self._start_capture("combo")

    def _cancel_capture(self, text="Cancelled."):
        if self.capture:
            self.capture = None
            self.app.live.capturing = False
            self._say(text)

    def _feed_capture(self, snap):
        if not self.capture:
            return
        if time.monotonic() > self.capture_until:
            self._cancel_capture("Nothing was pressed; stopped waiting.")
            return
        result = self.capture.feed(snap["down"] if snap and snap["connected"] else set())
        if not result:
            return
        kind = self.capture_kind
        self.capture = None
        self.app.live.capturing = False
        if kind == "button":
            self.tabs.select(self.tab_frames["buttons"])
            combo = self.rows[result][2]
            combo.focus_set()
            self._say(f"{result}: pick what it sends on the console.")
            self.root.after(50, lambda: combo.event_generate("<Down>"))  # opens the list
        elif tuple(result) in self.combo_list:
            self._say(f"{describe_combo(result)} is already a pause combo.")
        else:
            self._apply([pause_token(self.combo_list + [tuple(result)])])
