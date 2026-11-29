# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""The multiput window (pc/window.py) and the tray's settings path (TrayApp.apply_settings).

The logic part runs anywhere. The Tk part builds the real window and drives it (clicks,
dropdowns, recording presses); it needs Tk, so it runs when Python has tkinter and a
display: Windows Python (tools\\build.bat runs it), not WSL's.

Run: python3 tests/test_window.py   (or on Windows: py tests\\test_window.py)
"""
import pathlib
import queue
import struct
import sys
import tempfile
import time
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pc"))
import controller as c  # noqa: E402
import multiput as mp  # noqa: E402
import settings_store as store  # noqa: E402
import tray  # noqa: E402
import window  # noqa: E402

# ---- logic ------------------------------------------------------------------------------
saved = {"buttons": {"LB": "ZL"}, "sticky": ["A"], "turbo": ["B"]}
rows = {x: rest for x, *rest in window.mapping_rows(saved, mp)}
assert rows["LB"] == ["ZL", False, False] and rows["A"] == ["A", True, False] and rows["B"] == ["B", False, True]
assert len(rows) == len(c.XBOX_BUTTONS)
# Sticky and turbo exclude each other: turning one on turns the other off for that button.
assert window.mode_tokens(saved, mp, "B", "sticky", True) == ["STICKY=A,B", "TURBO=NONE"]
assert window.mode_tokens(saved, mp, "A", "sticky", False) == ["STICKY=NONE", "TURBO=B"]
assert window.mode_tokens(saved, mp, "LT", "turbo", True) == ["STICKY=A", "TURBO=B,LT"]
assert window.pause_token([("VIEW", "MENU"), ("XBOX",)]) == "PAUSE=VIEW+MENU,XBOX"
assert window.pause_token([]) == "PAUSE=NONE"
report = struct.pack("<HBBBBBB", c.S_A | c.S_ZL, 2, 128, 128, 128, 128, 0)  # hat 2 = right
assert c.report_buttons(report) == ["A", "ZL", "RIGHT"] and c.report_buttons(c.NEUTRAL_REPORT) == []
live = mp.LiveInput()
assert window.sent_text(live.snapshot) == "No controller connected"
live.publish(True, c.XINPUT_GAMEPAD(), {"A"}, report)
assert window.sent_text(live.snapshot) == "To the console: A  ZL  RIGHT"
live.publish(True, c.XINPUT_GAMEPAD(), {"A"}, c.NEUTRAL_REPORT, paused=True)
assert window.sent_text(live.snapshot) == "Paused: the console gets nothing"
live.publish(True, c.XINPUT_GAMEPAD())
assert window.sent_text(live.snapshot) == "Nothing pressed"
print("window logic ok")

# TrayApp.apply_settings: validated like `multiput --remap`, saved, and the loop told to reload.
app = object.__new__(tray.TrayApp)
app.cfg, app.store, app.mp, app.commands = pathlib.Path(tempfile.mkdtemp()), store, mp, queue.Queue()
store.save_settings(app.cfg, {"link": "wifi"})
assert app.apply_settings(["LB=ZL", "STICKY=A"]) is None
assert store.load_settings(app.cfg) == {"link": "wifi", "buttons": {"LB": "ZL"}, "sticky": ["A"]}
assert app.commands.get_nowait() == "reload"
error = app.apply_settings(["LB=JUMP"])
assert "unknown Switch button" in error and app.commands.empty()          # nothing saved, nothing reloaded
assert store.load_settings(app.cfg)["buttons"] == {"LB": "ZL"}
print("apply settings ok")

# ---- the real window (Tk) -----------------------------------------------------------------
try:
    import tkinter
    tkinter.Tk().destroy()
except Exception as e:  # no tkinter (WSL's Python) or no display
    print(f"Tk window: skipped ({type(e).__name__}); runs with Windows Python in tools\\build.bat")
    print("ALL OK")
    sys.exit(0)

import faulthandler  # noqa: E402
faulthandler.dump_traceback_later(60, exit=True)  # a hang (see the thread test below) fails the build instead
store.save_settings(app.cfg, {"link": "wifi", "host": "multiput.local"})
app.state, app.live, app.busy, app.window = tray.TrayState("Wi-Fi"), mp.LiveInput(), None, None
app.state.on_event("Pico session started.", "pico_up")
app.state.on_event("Controller connected.", "controller_up", "DualSense Wireless Controller")
theme_module = window.theme
theme_module.windows_dark = lambda: False      # "Follow Windows" in these tests: light, whatever this PC uses
app.icon = types.SimpleNamespace(refresh=lambda *args: None)
app.look = theme_module.resolve({})
switched, commanded = [], []
app.switch_link = switched.append
app.command = commanded.append
w = window.Window(app, "pause")
w._setup()
root = w.root


def tick():
    w._tick()
    root.update()


def saved_now():
    return store.load_settings(app.cfg)


def drain():
    while not app.commands.empty():
        app.commands.get_nowait()


tick()
assert root.state() == "normal" and w.tabs.index("current") == 1                  # shown, on the Pause tab
assert w.status.cget("text") == "Sending to the console over Wi-Fi"
assert w.detail.cget("text") == "DualSense Wireless Controller"
assert w.sent.cget("text") == "No controller connected"

# Live view: held buttons light up their row, and the line says what reaches the console.
app.live.publish(True, c.XINPUT_GAMEPAD(wButtons=c.X_A), {"A"}, struct.pack("<HBBBBBB", c.S_A, 8, 128, 128, 128, 128, 0))
tick()
assert w.sent.cget("text") == "To the console: A"
assert str(w.rows["A"][0].cget("style")) == "Lit.TLabel" and str(w.rows["B"][0].cget("style")) == "TLabel"
assert w.pad.itemcget(w.items["A"], "fill") == w.look.colours["pressed"]
assert w.pad.itemcget(w.items["B"], "fill") == w.look.ui["button"]
assert w.pad.itemcget(w.items["A"], "width") == "3.0" and w.pad.itemcget(w.items["B"], "width") == "1.0"  # not colour alone
print("window live view ok")

# Buttons tab: a dropdown change and the sticky/turbo boxes save at once and reload the loop.
label, var, combo, sticky, turbo = w.rows["LB"]
combo.set("ZL")
combo.event_generate("<<ComboboxSelected>>")
root.update()
assert saved_now()["buttons"] == {"LB": "ZL"} and app.commands.get_nowait() == "reload"
w.rows["A"][3].set(True)
w._set_mode("A", "sticky", True)
assert saved_now()["sticky"] == ["A"]
w._set_mode("A", "turbo", True)                                                   # turbo on: sticky goes off
assert saved_now()["turbo"] == ["A"] and "sticky" not in saved_now()
assert w.rows["A"][3].get() is False and w.rows["A"][4].get() is True             # the boxes show it
w._reset()
assert saved_now() == {"link": "wifi", "host": "multiput.local"}
assert w.rows["LB"][1].get() == "L" and w.rows["A"][4].get() is False              # back to the defaults
drain()
# The Buttons tab explains the Guide button opening Steam or Game Bar, and links to the fix.
opened_urls = []
window.webbrowser.open = opened_urls.append
w.home_help.event_generate("<Button-1>")
root.update()
assert opened_urls == [window.HOME_BUTTON_HELP] and window.HOME_BUTTON_HELP.endswith(
    "#the-guide-button-xbox-ps-and-home-buttons")
print("window buttons tab ok")

# Find a button by pressing it: the console gets nothing meanwhile; the row's dropdown gets focus.
app.live.publish(True, c.XINPUT_GAMEPAD())
w.find_button.invoke()
tick()                                                                            # nothing held: listening
assert app.live.capturing and w.sent.cget("text").startswith("Recording")
app.live.publish(True, c.XINPUT_GAMEPAD(), {"RB"})
tick()
assert not app.live.capturing and w.message.cget("text") == "RB: pick what it sends on the console."
assert w.tabs.index("current") == 0                                               # on the Buttons tab
# With no controller connected it says so instead of waiting.
app.live.publish(False)
w.find_button.invoke()
assert not app.live.capturing and "Connect a controller" in w.message.cget("text")
# Esc cancels; a recording that waits too long stops by itself.
app.live.publish(True, c.XINPUT_GAMEPAD())
w.find_button.invoke()
w._cancel_capture()
assert not app.live.capturing
window.CAPTURE_TIMEOUT_S = 0
w.find_button.invoke()
time.sleep(0.01)
tick()
assert not app.live.capturing and "stopped waiting" in w.message.cget("text")
window.CAPTURE_TIMEOUT_S = 30
print("window find by pressing ok")

# Pause tab: record a combo (added to the list), remove one, hold time, keyboard, beep.
w.record_button.invoke()
for held in (set(), {"LS"}, {"LS", "RS"}, set()):
    app.live.publish(True, c.XINPUT_GAMEPAD(), held)
    tick()
assert saved_now()["pause"] == [["VIEW", "MENU"], ["LS", "RS"]] and w.combos.get(1) == "LS + RS"
w.combos.selection_set(0)
w._remove_combo()
assert saved_now()["pause"] == [["LS", "RS"]]
w.hold.set("0.5")
w._set_hold()
assert saved_now()["pause_hold"] == 0.5
w.key.set("Q")                                                                    # a bare letter: refused, explained
w._set_key()
assert "pause_key" not in saved_now() and "CTRL, ALT or WIN" in w.message.cget("text")
assert str(w.message.cget("style")) == "Error.TLabel"
w.key.set("ctrl+shift+f9")
w._set_key()
assert saved_now()["pause_key"] == "CTRL+SHIFT+F9" and w.key.get() == "CTRL+SHIFT+F9"
w.beep.set(False)
w._apply(["BEEP=OFF"])
assert saved_now()["beep"] is False
print("window pause tab ok")

# Connection tab and header: link switch, the Pico tasks, Pause; greyed out while a task has the Pico.
w.link.set("bt")
w._switch_link()
time.sleep(0.05)
assert switched == ["bt"]
w.pause_button.invoke()
assert commanded == [tray.PAUSE]
app.busy = "updating the Pico"
tick()
assert str(w.pause_button.cget("state")) == "disabled" and str(w.task_buttons[0].cget("state")) == "disabled"
app.busy = None
tick()
assert str(w.pause_button.cget("state")) == "normal"

# The firmware line follows the version the Pico reported.
app.state.firmware = "0.3.1"
tick()
assert w.firmware_line.cget("text") == f"Firmware 0.3.1: {window.VERSION} is available with this multiput"

# Tasks run through app.run_task (here: captured, and played back as the task thread would).
started = []
app.run_task = lambda label, work, done=None, needs_link=True: started.append((label, work, done)) or \
    links_needed.append(needs_link) or True
links_needed = []
app.cancel_task = lambda: started.append("cancel")
w.tabs.select(w.tab_frames["connection"])
# Update firmware: asks first; no firmware file -> explained, nothing started.
mp.FIRMWARE_DIR = pathlib.Path(tempfile.mkdtemp())
w._update()
assert not started and "firmware isn't installed" in w.task_status.cget("text")
(mp.FIRMWARE_DIR / "multiput.bin").write_bytes(b"image")
asked = []
w._confirm = lambda title, text: asked.append(text) or False
w._update()
assert not started and f"Install firmware {window.VERSION} on the Pico (it has 0.3.1)?" in asked[0]   # declined
w._confirm = lambda title, text: True
w._update()
label, work, done = started.pop()
assert label == "updating the Pico" and "looking for the Pico" in w.task_status.cget("text")
w._report("say", "Sending firmware...")
w._report("progress", (25, 100))
tick()
assert w.task_status.cget("text") == "Sending firmware..." and float(w.task_progress.cget("value")) == 25
done("Done: the Pico runs firmware 0.9.0.", None)
tick()
assert w.task_status.cget("text") == "Finished." and w.task_result.cget("text") == "Done: the Pico runs firmware 0.9.0."
assert not w.task_progress.winfo_ismapped()
# A failure is shown as such.
w._details()
label, work, done = started.pop()
done(None, "Couldn't reach the Pico over multiput.local.")
tick()
assert w.task_status.cget("text") == "Failed." and "Couldn't reach" in w.task_result.cget("text")
assert str(w.task_status.cget("style")) == "Error.TLabel"
# Change Wi-Fi network: checked before anything stops; the password is cleared once sent.
w._toggle_wifi()
w.ssid.set("")
w._send_wifi()
assert not started and w.task_result.cget("text") == "A Wi-Fi name is required."
w.ssid.set("HomeNet")
w.password.set("short")                                                            # not a valid WPA2 password
w._send_wifi()
assert not started and "8" in w.task_result.cget("text")
w.password.set("correct horse")
w._send_wifi()
assert started.pop()[0] == "changing the Pico's Wi-Fi network" and w.password.get() == ""
# Speed test, and Cancel while looking for the Pico.
w._speed()
assert started[-1][0] == "testing the speed"
w.task_cancel.invoke()
assert started[-1] == "cancel"
started.clear()
# Set up again (over USB): the loop stops (no link needed: it's USB), the setup window opens
# over this one, and closing it ends the task.
mp.FIRMWARE_DIR.joinpath("multiput.uf2").write_bytes(b"uf2")
w._setup_again()
label, work, done = started.pop()
assert label == "setting up the Pico" and links_needed[-1] is False and w.setup_wizard.page == "connection"
w.setup_wizard.cancel()                                                            # closed without setting up
assert work(None, None, {}) == "Setup closed; nothing changed."
# The tray menu's Update / Speed test / Details open this tab and start the task.
w.show("connection", "details")
tick()
assert started and started[-1][0] == "asking the Pico for its details" and w.tabs.index("current") == 2
started.clear()
print("window connection tab ok")

# Look tab: theme and colours, saved and applied at once (the tray icon follows too).
w.tabs.select(w.tab_frames["look"])
tick()
assert w.theme_choice.get() == "system" and not w.look.dark, (w.theme_choice.get(), w.look.dark, store.load_settings(app.cfg))
w.theme_choice.set("dark")
w._save_look()
tick()
assert saved_now()["theme"] == "dark" and w.look.dark and str(w.root.tk.call("ttk::style", "theme", "use")) == "clam"
assert w.pad.cget("bg") == theme_module.PALETTES[True]["bg"]
w.scheme_choice.set(theme_module.SCHEMES["colourblind"][0])
w._save_look()
tick()
assert saved_now()["colour_scheme"] == "colourblind" and app.look.colours["connected"] == "#0072B2"
assert w.swatches["connected"].cget("bg") == "#0072B2"
assert w.badge.itemcget(w.badge.find_all()[0], "fill") == app.look.colours[app.state.badge()[1]]
w._choose_colour = lambda initial, title: "#123456"                                # a colour of your own
w._pick_colour("connected")
assert saved_now()["custom_colours"] == {"connected": "#123456"} and w.look.colours["connected"] == "#123456"
w._reset_colours()
assert "custom_colours" not in saved_now() and w.look.colours["connected"] == "#0072B2"
# Follow Windows: switching Windows to dark (or back) restyles the window by itself.
w.theme_choice.set("system")
w._save_look()
theme_module.windows_dark = lambda: True
w.checked_system_dark = 0
tick()
assert w.look.dark and "theme" not in saved_now()
theme_module.windows_dark = lambda: False
w.checked_system_dark = 0
tick()
assert not w.look.dark and str(w.root.tk.call("ttk::style", "theme", "use")) == "vista"
w.scheme_choice.set(theme_module.SCHEMES["standard"][0])
w._save_look()
# The selected tab stands out from the others in both modes (light mode's native tabs didn't):
# its own background, an accent line, and a little taller.
for mode in ("light", "dark"):
    w.theme_choice.set(mode)
    w._save_look()
    tab_style = w.ttk.Style(w.root)
    looks = theme_module.PALETTES[mode == "dark"]
    assert tab_style.lookup("TNotebook.Tab", "background") == looks["tab"]
    assert tab_style.lookup("TNotebook.Tab", "background", ["selected"]) == (looks["bg"] if mode == "dark" else looks["field"])
    assert tab_style.lookup("TNotebook.Tab", "lightcolor", ["selected"]) == looks["link"]
    assert str(tab_style.lookup("TNotebook.Tab", "expand", ["selected"])) in ("1 2 1 0", "(1, 2, 1, 0)")
w.theme_choice.set("system")
w._save_look()
print("window look tab ok")

# Bring to front on another tab, and close.
w.show("buttons")
tick()
assert w.tabs.index("current") == 0
w.close()
w._tick()
assert w.closed and not app.live.capturing
print("window show and close ok")

# The setup window (setup_window.SetupWizard), as at the first start: Wi-Fi, then Bluetooth only.
import setup_window  # noqa: E402
import firmware  # noqa: E402


def tiny_uf2():
    """A UF2 holding just a blank settings block (enough for setup to patch)."""
    data = firmware.SETTINGS_MAGIC + bytes(struct.calcsize(firmware.SETTINGS_FORMAT) - 16)
    head = struct.pack("<8I", *firmware.UF2_MAGICS, 0x2000, 0x10000000, len(data), 0, 1, 0xE48BFF56)
    return head + data.ljust(476, b"\0") + struct.pack("<I", firmware.UF2_MAGIC_END)


def pump(wizard, until, seconds=5):
    deadline = time.monotonic() + seconds
    while not until() and time.monotonic() < deadline:
        wizard.master.update()
        time.sleep(0.02)
    assert until(), f"stuck on page {wizard.page}"


setup_cfg, fw_dir, drive = (pathlib.Path(tempfile.mkdtemp()) for _ in range(3))
(fw_dir / "multiput.uf2").write_bytes(tiny_uf2())
results = []
r = tkinter.Tk()
flow = setup_window.SetupFlow(setup_cfg, store, fw_dir)
plugged = []
flow.find_drive = lambda: drive if plugged else None
wiz = setup_window.SetupWizard(r, flow, results.append)
assert wiz.page == "connection" and str(r.title()) == "Set up multiput"
wiz.ssid.set("")
wiz.next_from_connection()
assert wiz.page == "connection" and wiz.error.cget("text") == "A Wi-Fi name is required."
wiz.ssid.set("HomeNet")
wiz.password.set("correct horse")
wiz.next_from_connection()
assert wiz.page == "flash" and wiz.password.get() == ""
pump(wiz, lambda: True, 0.3)
assert not (setup_cfg / "multiput.key").exists()                                 # nothing yet: no Pico
plugged.append(1)                                                                # the Pico shows up
pump(wiz, lambda: wiz.page == "done")                                            # flashed, then done (Wi-Fi)
assert (drive / "multiput.uf2").exists() and store.load_key(setup_cfg) == flow.key
wiz.finish()
assert results == [True] and store.load_settings(setup_cfg)["link"] == "wifi"
r.destroy()
# Bluetooth only: after flashing, the pairing page finds the port.
r = tkinter.Tk()
flow = setup_window.SetupFlow(setup_cfg, store, fw_dir)
flow.find_drive, ports = (lambda: drive), []
flow.find_port = lambda: ports[0] if ports else None
results.clear()
wiz = setup_window.SetupWizard(r, flow, results.append)
wiz.wifi.set(False)
wiz.next_from_connection()
pump(wiz, lambda: wiz.page == "pairing")
assert str(wiz.next_button.cget("state")) == "disabled"
ports.append("COM7")                                                             # paired in Windows
pump(wiz, lambda: str(wiz.next_button.cget("state")) == "normal")
assert "COM7" in wiz.status.cget("text")
wiz.next_from_pairing()
wiz.finish()
saved = store.load_settings(setup_cfg)
assert results == [True] and saved["link"] == "bt" and saved["port"] == "COM7" and saved["pico_wifi"] is False
r.destroy()
# Not showing up: a hint after a while. Cancel ends it, reporting "not finished".
setup_window.STILL_WAITING_S = 0.2
r = tkinter.Tk()
flow = setup_window.SetupFlow(pathlib.Path(tempfile.mkdtemp()), store, fw_dir)
flow.find_drive = lambda: None
results.clear()
wiz = setup_window.SetupWizard(r, flow, results.append)
wiz.wifi.set(False)
wiz.next_from_connection()
pump(wiz, lambda: "Not showing up?" in wiz.hint.cget("text"))
wiz.cancel()
assert results == [False]
r.destroy()
setup_window.STILL_WAITING_S = 20
print("setup window ok")

# As the tray runs it: the window on its own thread, opened, reused, closed and reopened from
# other threads. Its Tk objects must be freed on its own thread when it closes: a tkinter
# variable freed later on another thread blocks forever (found while building this window).
import gc  # noqa: E402
import threading  # noqa: E402
app.window = None
app.open_window()
first = app.window
deadline = time.monotonic() + 5
while not hasattr(first, "root") and time.monotonic() < deadline:
    time.sleep(0.05)
app.open_window("pause")
assert app.window is first and first.thread.is_alive()
first.close()
first.thread.join(5)
assert not first.thread.is_alive()
done = threading.Event()
threading.Thread(target=lambda: (gc.collect(), done.set()), daemon=True).start()
assert done.wait(5), "freeing the closed window's objects blocked"
app.open_window()
assert app.window is not first
app.window.close()
app.window.thread.join(5)
print("window thread model ok")
print("ALL OK")
