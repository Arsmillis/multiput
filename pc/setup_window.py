# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""First-time setup in a window: choose the link (Wi-Fi details, or Bluetooth only), flash
the Pico over USB, pair it for Bluetooth if needed, done. Shown at multiput's first start
(tray.main) and by "Set up again" in the multiput window. `multiput --setup` (setup_wizard)
is the same in a console.

SetupFlow is the logic (tested without Tk); SetupWizard is its pages. Waiting for the Pico's
drive, flashing and finding the Bluetooth port run on threads, so the window never freezes.
"""

import os
import queue
import string
import threading
import time

import firmware
import setup_wizard
import theme
from links import find_bt_port

STILL_WAITING_S = setup_wizard.STILL_WAITING_S  # then explain what to check
POLL_S = 0.5


class SetupFlow:
    """What setup does, step by step. The key is saved only once the Pico has it, and the PC's
    settings only at the end; other saved settings (the button mapping...) are kept."""

    def __init__(self, cfg, store, firmware_dir):
        self.cfg, self.store, self.firmware_dir = cfg, store, firmware_dir
        self.saved = store.load_settings(cfg) or {}
        self.key = store.key_for_setup(cfg)  # the saved one, so re-flashing keeps it; else a new one
        self.use_wifi, self.ssid, self.packed = True, self.saved.get("ssid", ""), None
        self.flashed = self.done = False
        self.find_drive, self.find_port = setup_wizard.find_pico_drive, find_bt_port  # replaceable in tests

    def configure(self, use_wifi, ssid="", password=""):
        """Check and keep the Pico's settings. Raises ValueError with a message for the user."""
        ssid = ssid.strip()
        if use_wifi:
            firmware.check_ssid(ssid)
            self.packed = firmware.pack_settings(self.key, ssid, password)
        else:
            self.packed = firmware.pack_settings(self.key)
        self.use_wifi, self.ssid = use_wifi, ssid

    def flash(self, drive):
        """Write the configured firmware to the Pico's drive (it restarts by itself)."""
        base = (self.firmware_dir / "multiput.uf2").read_bytes()
        setup_wizard.flash(drive, firmware.patch_uf2(base, self.packed))
        self.store.save_key(self.cfg, self.key)  # only now does the Pico have this key
        self.flashed = True

    def finish(self, port=None):
        """Save the PC's settings: Wi-Fi if the Pico has it, else Bluetooth on `port`."""
        pc = dict(self.saved)
        pc["pico_wifi"] = self.use_wifi
        if self.use_wifi:
            pc.update(link="wifi", ssid=self.ssid, host=pc.get("host") or "multiput.local")
        else:
            pc["link"] = "bt"
            pc.pop("host", None)
        if port:
            pc["port"] = port
        self.store.save_settings(self.cfg, pc)
        self.done = True


def bluetooth_ports():
    """[(device, description)] of the Bluetooth COM ports, for choosing one by hand."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [(p.device, p.description or "") for p in list_ports.comports()
            if "bluetooth" in (p.description or "").lower() or "BTHENUM" in (p.hwid or "").upper()]


def drives_seen():
    return " ".join(f"{c}:" for c in string.ascii_uppercase if os.path.exists(f"{c}:/")) or "none"


class SetupWizard:
    """The pages, built into `master` (a Tk root or a Toplevel). on_done(finished) runs on the
    Tk thread when setup finishes (True) or is cancelled (False)."""

    def __init__(self, master, flow, on_done):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk, self.master, self.flow, self.on_done = tk, ttk, master, flow, on_done
        self.events = queue.Queue()  # (kind, data) from the background threads
        self.stop = threading.Event()  # ends those threads when the page changes or setup closes
        self.scale = master.winfo_fpixels("1i") / 96
        master.title("Set up multiput")
        master.resizable(False, False)
        master.protocol("WM_DELETE_WINDOW", self.cancel)
        look = theme.resolve(flow.saved)  # light or dark, like the multiput window
        theme.apply(master, look)
        ttk.Style(master).configure("Title.TLabel", font=("Segoe UI", 12, "bold"))
        theme.dark_title_bar(master, look.dark)
        self.body = ttk.Frame(master, padding=16)
        self.body.pack(fill="both", expand=True)
        self.buttons = ttk.Frame(master, padding=(16, 0, 16, 16))
        self.buttons.pack(fill="x")
        self.page, self.timers, self.progress = None, set(), None
        self.show_connection()
        self._after(100, self._poll)

    def _after(self, ms, fn):
        """master.after, remembered so closing can cancel what's still pending."""
        def run():
            self.timers.discard(timer)
            fn()
        timer = self.master.after(ms, run)
        self.timers.add(timer)

    def _close(self, finished):
        """Stop the background threads, the progress bar and pending timers, then report."""
        self.stop.set()
        if self.progress is not None:
            try:
                self.progress.stop()
            except self.tk.TclError:
                pass
        for timer in self.timers:
            self.master.after_cancel(timer)
        self.timers.clear()
        self.on_done(finished)

    # ---- page plumbing ----------------------------------------------------------------

    def _page(self, name, title, text):
        self.stop.set()  # whatever the last page was waiting for
        self.stop = threading.Event()
        if self.progress is not None:
            self.progress.stop()
            self.progress = None
        for w in self.body.winfo_children() + self.buttons.winfo_children():
            w.destroy()
        self.page = name
        self.ttk.Label(self.body, text=title, style="Title.TLabel").pack(anchor="w")
        self.ttk.Label(self.body, text=text, wraplength=int(420 * self.scale), justify="left").pack(
            anchor="w", pady=(6, 10))

    def _button(self, text, command, side="right", default=False):
        b = self.ttk.Button(self.buttons, text=text, command=command, default="active" if default else "normal")
        b.pack(side=side, padx=(6, 0) if side == "right" else (0, 6))
        return b

    def _background(self, work):
        """Run work(stop) on a thread; it reports through self.events."""
        threading.Thread(target=work, args=(self.stop,), daemon=True).start()

    def _poll(self):
        while not self.events.empty():
            kind, data = self.events.get_nowait()
            handler = getattr(self, f"_on_{kind}", None)
            if handler:
                handler(data)
        self._after(100, self._poll)

    def cancel(self):
        self._close(self.flow.done)

    # ---- 1. how to reach the Pico -------------------------------------------------------

    def show_connection(self):
        tk, ttk = self.tk, self.ttk
        self._page("connection", "Set up multiput",
                   "multiput sends your controller to the console through a Raspberry Pi Pico W. First, "
                   "how should multiput reach it? Wi-Fi is usually faster and steadier; you can switch later.")
        self.wifi = tk.BooleanVar(value=self.flow.use_wifi)
        form = ttk.Frame(self.body)
        ttk.Radiobutton(self.body, text="Wi-Fi (recommended)", value=True, variable=self.wifi,
                        command=lambda: self._wifi_form(form)).pack(anchor="w")
        form.pack(anchor="w", padx=(22, 0), pady=(4, 6))
        ttk.Radiobutton(self.body, text="Bluetooth only", value=False, variable=self.wifi,
                        command=lambda: self._wifi_form(form)).pack(anchor="w")
        self.ssid, self.password, self.show_password = tk.StringVar(value=self.flow.ssid), tk.StringVar(), tk.BooleanVar()
        ttk.Label(form, text="Network name").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(form, textvariable=self.ssid, width=28).grid(row=0, column=1, sticky="w")
        ttk.Label(form, text="Password").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(4, 0))
        self.password_entry = ttk.Entry(form, textvariable=self.password, width=28, show="•")
        self.password_entry.grid(row=1, column=1, sticky="w", pady=(4, 0))
        self.password_entry.bind("<Return>", lambda e: self.next_from_connection())
        ttk.Checkbutton(form, text="Show", variable=self.show_password,
                        command=lambda: self.password_entry.configure(show="" if self.show_password.get() else "•")
                        ).grid(row=1, column=2, padx=(6, 0), pady=(4, 0))
        ttk.Label(form, text="The Pico needs a 2.4 GHz network. This PC can be on 5 GHz or wired,\n"
                             "as long as it's the same network. Leave the password empty for an open one.",
                  style="Hint.TLabel").grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.error = ttk.Label(self.body, style="Error.TLabel", wraplength=int(420 * self.scale))
        self.error.pack(anchor="w", pady=(6, 0))
        self._wifi_form(form)
        self._button("Next", self.next_from_connection, default=True)
        self._button("Cancel", self.cancel)

    def _wifi_form(self, form):
        for w in form.winfo_children():
            if isinstance(w, (self.ttk.Entry, self.ttk.Checkbutton)):
                w.configure(state="normal" if self.wifi.get() else "disabled")

    def next_from_connection(self):
        try:
            self.flow.configure(self.wifi.get(), self.ssid.get(), self.password.get())
        except ValueError as e:
            text = str(e)
            self.error.configure(text=f"{text[:1].upper()}{text[1:]}.")
            return
        self.password.set("")
        self.show_flash()

    # ---- 2. flash the Pico over USB -----------------------------------------------------

    def show_flash(self):
        ttk = self.ttk
        self._page("flash", "Connect the Pico",
                   "1. Hold the BOOTSEL button on the Pico (the small white button).\n"
                   "2. Plug it into this PC with a USB data cable.\n"
                   "3. Let go of the button.\n\n"
                   "multiput finds it and sets it up. It doesn't need to be in the dock yet.")
        self.progress = ttk.Progressbar(self.body, mode="indeterminate", length=int(420 * self.scale))
        self.progress.pack(anchor="w")
        self.progress.start(12)
        self.status = ttk.Label(self.body, text="Waiting for the Pico...")
        self.status.pack(anchor="w", pady=(6, 0))
        self.hint = ttk.Label(self.body, style="Hint.TLabel", wraplength=int(420 * self.scale), justify="left")
        self.hint.pack(anchor="w", pady=(4, 0))
        self._button("Cancel", self.cancel)
        self._button("Back", self.show_connection, side="left")
        self._background(self._wait_and_flash)

    def _wait_and_flash(self, stop):
        start, hinted = time.monotonic(), False
        while not stop.is_set():
            drive = self.flow.find_drive()
            if drive:
                self.events.put(("found", drive))
                try:
                    self.flow.flash(drive)
                    self.events.put(("flashed", None))
                except OSError as e:
                    self.events.put(("flash_failed", str(e)))
                return
            if not hinted and time.monotonic() - start > STILL_WAITING_S:
                self.events.put(("hint", drives_seen()))
                hinted = True
            stop.wait(POLL_S)

    def _on_found(self, drive):
        if self.page == "flash":
            self.status.configure(text=f"Found the Pico at {drive}. Setting it up...")
            for w in self.buttons.winfo_children():
                w.configure(state="disabled")  # no going back while it writes

    def _on_hint(self, drives):
        if self.page == "flash":
            self.hint.configure(text="Not showing up? Unplug it, hold BOOTSEL, and plug it in again. Use a data "
                                     "cable: charge-only cables don't work. Still nothing, or an \"Unknown USB "
                                     "device\"? Try another USB port, ideally one on the back of the PC: some "
                                     "front-panel ports and hubs don't work with the Pico. A drive named RPI-RP2 "
                                     f"should appear (drives seen now: {drives}).")

    def _on_flashed(self, _):
        if self.page == "flash":
            self.progress.stop()
            self.status.configure(text="Done: the Pico restarts by itself.")
            self._after(800, self.show_pairing if not self.flow.use_wifi else self.show_done)

    def _on_flash_failed(self, error):
        if self.page == "flash":
            self.progress.stop()
            self.status.configure(text="Couldn't write to the Pico.", style="Error.TLabel")
            self.hint.configure(text=f"{error}\nUnplug it and try again.")
            for w in self.buttons.winfo_children():
                w.configure(state="normal")
            self._button("Try again", self.show_flash, default=True)

    # ---- 3. Bluetooth pairing (Bluetooth only) ---------------------------------------------

    def show_pairing(self):
        tk, ttk = self.tk, self.ttk
        self._page("pairing", "Pair the Pico with Windows",
                   "Keep the Pico plugged into this PC. In Windows' Bluetooth settings, choose Add device, "
                   "then Bluetooth, and pick \"multiput\".")
        ttk.Button(self.body, text="Open Bluetooth settings",
                   command=lambda: os.startfile("ms-settings:bluetooth")).pack(anchor="w")
        self.status = ttk.Label(self.body, text="Waiting for the pairing...")
        self.status.pack(anchor="w", pady=(10, 0))
        self.port = tk.StringVar()
        self.manual = ttk.Frame(self.body)  # if it isn't found by itself: pick the port
        self.next_button = self._button("Next", self.next_from_pairing, default=True)
        self.next_button.configure(state="disabled")
        self._button("Cancel", self.cancel)
        self._background(self._wait_for_port)

    def _wait_for_port(self, stop):
        start, offered = time.monotonic(), False
        while not stop.is_set():
            port = self.flow.find_port()
            if port:
                self.events.put(("port", port))
                return
            if not offered and time.monotonic() - start > 2 * STILL_WAITING_S:
                self.events.put(("ports", bluetooth_ports()))
                offered = True
            stop.wait(1.0)

    def _on_port(self, port):
        if self.page == "pairing":
            self.port.set(port)
            self.status.configure(text=f"Paired: the Pico is on {port}.")
            self.next_button.configure(state="normal")

    def _on_ports(self, ports):
        if self.page != "pairing" or not ports:
            return
        self.manual.pack(anchor="w", pady=(10, 0))
        self.ttk.Label(self.manual, text="Paired, but not found? Pick the Pico's port (Windows makes two; "
                                         "it's the \"Outgoing\" one):", style="Hint.TLabel").pack(anchor="w")
        box = self.ttk.Combobox(self.manual, textvariable=self.port, state="readonly", width=40,
                                values=[f"{device}  {description}" for device, description in ports])
        box.pack(anchor="w", pady=(4, 0))
        box.bind("<<ComboboxSelected>>", lambda e: self.next_button.configure(state="normal"))

    def next_from_pairing(self):
        self.chosen_port = self.port.get().split()[0]
        self.show_done()

    # ---- 4. done --------------------------------------------------------------------------

    def show_done(self):
        self._page("done", "multiput is ready",
                   "Plug the Pico into a USB port on the console's dock. multiput runs in the system tray, "
                   "next to the clock: click its icon to see what it's doing and to change the buttons.")
        self._button("Finish", self.finish, default=True)

    def finish(self):
        self.flow.finish(getattr(self, "chosen_port", None))
        self._close(True)


def run_first_setup(cfg, store, firmware_dir):
    """multiput's first start: the setup window on its own. True if setup finished."""
    import tkinter as tk
    import window
    window.use_system_dpi()
    root = tk.Tk()
    flow = SetupFlow(cfg, store, firmware_dir)
    SetupWizard(root, flow, lambda finished: root.destroy())
    root.mainloop()
    return flow.done
