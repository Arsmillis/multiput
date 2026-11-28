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
import tray
from version import HOME_BUTTON_HELP

CAPTURE_TIMEOUT_S = 30
TICK_MS = 33  # ~30 updates a second
TABS = ("buttons", "pause", "connection")
LIT, LIT_PAUSED, LIT_RECORDING = "#2EB84F", "#9AA0A6", "#2F7FE0"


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

    def __init__(self, app, tab=None):
        self.app, self.requests, self.closed = app, queue.Queue(), False
        self.requests.put(tab)
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def show(self, tab=None):
        """Any thread: bring the window to the front, on `tab` if given."""
        self.requests.put(tab)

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
        style = ttk.Style(root)
        style.configure("Title.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("Hint.TLabel", foreground="#5F6368")
        style.configure("Error.TLabel", foreground="#C5221F")
        style.configure("Lit.TLabel", background=LIT, foreground="white")
        style.configure("TNotebook.Tab", padding=(12, 4))
        style.configure("Link.TLabel", foreground="#1A73E8", font=("Segoe UI", 9, "underline"))
        self.capture, self.capture_kind, self.capture_until = None, None, 0
        self.shown_state, self.message_until = None, 0
        self._build()
        self._load()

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
                               bg=root.cget("bg"))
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
                             bg=root.cget("bg"))
        self.pad.pack(pady=(10, 0))
        self._draw_pad()
        self.sent = ttk.Label(outer, style="Hint.TLabel", anchor="center")
        self.sent.pack(fill="x", pady=(2, 8))

        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.tab_frames = {}
        for name, title, build in (("buttons", "Buttons", self._build_buttons),
                                   ("pause", "Pause", self._build_pause),
                                   ("connection", "Connection", self._build_connection)):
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
        ttk.Label(f, text="These open in their own window; multiput reconnects when it closes.",
                  style="Hint.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 6))
        tasks = ttk.Frame(f)
        tasks.grid(row=5, column=0, columnspan=2, sticky="w")
        self.task_buttons = []
        for text, command in (("Update the Pico", tray.UPDATE), ("Speed test", tray.PERF),
                              ("Pico details", tray.STATUS)):
            b = ttk.Button(tasks, text=text, command=lambda cmd=command: self.app.command(cmd))
            b.pack(side="left", padx=(0, 6))
            self.task_buttons.append(b)
        ttk.Button(f, text="Open log", command=lambda: self.app.command(tray.LOG)).grid(
            row=6, column=0, sticky="w", pady=(10, 0))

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
        p, s = self.pad, self._px
        outline, body = "#9AA0A6", "#F1F3F4"
        p.create_polygon([s(x) for x in (70, 40, 330, 40, 372, 70, 392, 150, 352, 166, 302, 122, 98, 122, 48, 166,
                                         8, 150, 28, 70)], smooth=True, fill=body, outline=outline)
        self.items = {}

        def rect(name, x0, y0, x1, y1):
            self.items[name] = p.create_rectangle(s(x0), s(y0), s(x1), s(y1), fill="white", outline=outline)

        def circle(name, x, y, r, label=None):
            self.items[name] = p.create_oval(s(x - r), s(y - r), s(x + r), s(y + r), fill="white", outline=outline)
            if label:
                p.create_text(s(x), s(y), text=label, font=("Segoe UI", 8, "bold"), fill="#3C4043")

        for side, x0 in (("L", 60), ("R", 280)):  # triggers: a bar that fills as you press
            p.create_rectangle(s(x0), s(4), s(x0 + 60), s(16), fill="white", outline=outline)
            self.items[f"{side}T_bar"] = p.create_rectangle(s(x0), s(4), s(x0), s(16), fill=LIT, width=0)
            p.create_text(s(x0 + 30), s(10), text=f"{side}T", font=("Segoe UI", 7), fill="#3C4043")
        rect("LB", 58, 22, 122, 32)
        rect("RB", 278, 22, 342, 32)
        for name, x, y in (("LS", 110, 74), ("RS", 250, 108)):
            circle(name, x, y, 20)
            self.items[f"{name}_dot"] = p.create_oval(s(x - 8), s(y - 8), s(x + 8), s(y + 8), fill="#DADCE0", width=0)
        for name, (x, y) in {"UP": (150, 96), "DOWN": (150, 120), "LEFT": (138, 108), "RIGHT": (162, 108)}.items():
            rect(name, x - 6, y - 6, x + 6, y + 6)
        for name, x, y in (("Y", 290, 54), ("X", 270, 74), ("B", 310, 74), ("A", 290, 94)):
            circle(name, x, y, 10, name)
        rect("VIEW", 176, 70, 190, 78)
        rect("MENU", 210, 70, 224, 78)
        circle("XBOX", 200, 52, 9)
        self.stick_centres = {"LS": (110, 74), "RS": (250, 108)}

    def _update_pad(self, snap):
        p, s = self.pad, self._px
        down = snap["down"] if snap and snap["connected"] else frozenset()
        colour = LIT_RECORDING if self.capture else LIT_PAUSED if snap and snap["paused"] else LIT
        buttons = snap["buttons"] if snap else 0
        dpad = {"UP": c.X_UP, "DOWN": c.X_DOWN, "LEFT": c.X_LEFT, "RIGHT": c.X_RIGHT}
        for name, item in self.items.items():
            if name.endswith(("_bar", "_dot")):
                continue
            on = name in down or (name in dpad and buttons & dpad[name])
            p.itemconfigure(item, fill=colour if on else "white")
        lt, rt = snap["triggers"] if snap else (0, 0)
        for side, x0, value in (("L", 60, lt), ("R", 280, rt)):
            p.coords(self.items[f"{side}T_bar"], s(x0), s(4), s(x0 + 60 * value / 255), s(16))
            p.itemconfigure(self.items[f"{side}T_bar"], fill=colour)
        lx, ly, rx, ry = snap["sticks"] if snap else (0, 0, 0, 0)
        for name, (x, y), (vx, vy) in (("LS", self.stick_centres["LS"], (lx, ly)),
                                       ("RS", self.stick_centres["RS"], (rx, ry))):
            dx, dy = vx / 32768 * 11, -vy / 32768 * 11
            p.coords(self.items[f"{name}_dot"], s(x + dx - 8), s(y + dy - 8), s(x + dx + 8), s(y + dy + 8))

    def _draw_badge(self, letter, rgb):
        b, s = self.badge, self._px
        b.delete("all")
        colour = "#%02X%02X%02X" % rgb
        r, w = s(9), s(40)
        b.create_polygon([0, r, 0, w - r, r, w, w - r, w, w, w - r, w, r, w - r, 0, r, 0], smooth=True, fill=colour)
        b.create_text(w / 2, w / 2, text=letter, fill="white", font=("Segoe UI", 16, "bold"))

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
        shown = (state.badge(), tuple(state.status_lines()), state.paused, bool(self.app.busy))
        if shown != self.shown_state:
            self.shown_state = shown
            (letter, rgb), lines, paused, busy = shown
            self._draw_badge(letter, rgb)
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
        if self.message_until and time.monotonic() > self.message_until:
            self._say("")
        self.root.after(TICK_MS, self._tick)

    def _handle_requests(self):
        while not self.requests.empty():
            tab = self.requests.get_nowait()
            if tab == "close":
                self._close()
                return
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)  # come to the front, even from the tray
            self.root.after(200, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
            if tab in self.tab_frames:
                self.tabs.select(self.tab_frames[tab])
            self._fit_tab()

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

    def _switch_link(self):
        link = self.link.get()
        self._say(f"Switching to {'Bluetooth' if link == 'bt' else 'Wi-Fi'}...")
        threading.Thread(target=self.app.switch_link, args=(link,), daemon=True).start()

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
