# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""The tray app's status logic (tray.TrayState): events -> icon colour, tooltip, notifications.
The Win32 icon itself needs Windows; this part runs anywhere.

Run: python3 tests/test_tray.py
"""
import itertools
import pathlib
import sys
import time
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pc"))
import events  # noqa: E402
import links  # noqa: E402
import tray  # noqa: E402

s = tray.TrayState("Wi-Fi")
assert s.badge() == ("W", "waiting") and "Looking for the Pico over Wi-Fi" in s.tooltip()
# Routine start-up: no notifications.
assert s.on_event("Waiting for the Pico...", events.INFO) is None
assert s.on_event("Pico session started.", events.PICO_UP) is None
assert s.on_event("Pico firmware 0.5.0 (up to date).", events.FIRMWARE_OK) is None
assert s.badge() == ("W", "waiting") and "Waiting for a controller" in s.tooltip()
assert s.on_event("Controller connected: DualSense Wireless Controller.", events.CONTROLLER_UP,
                  "DualSense Wireless Controller") is None
# The tooltip: multiput, the status, and the controller in use, on separate lines.
assert s.badge() == ("C", "connected")
assert s.tooltip() == "multiput\nSending to the console over Wi-Fi\nDualSense Wireless Controller", s.tooltip()
# The menu shows the same status, one item per line (menu items can't break lines), without "multiput".
app = object.__new__(tray.TrayApp)
app.state, app.busy = s, None
app.store, app.cfg = types.SimpleNamespace(load_settings=lambda cfg: {"link": "wifi"}), None
header = list(itertools.takewhile(lambda item: item is not None, app.menu()))
assert header == [(0, "Sending to the console over Wi-Fi", tray.MF_GRAYED), (0, "DualSense Wireless Controller", tray.MF_GRAYED)], header
print("start-up ok")

# Things worth a notification.
title, text, warning = s.on_event("Paused: ...", events.PAUSED)
assert title == "Paused" and not warning and s.badge() == ("P", "paused") and s.tooltip().split("\n")[1:] == ["Paused: the console gets no input", "DualSense Wireless Controller"]
assert s.on_event("Resumed: ...", events.RESUMED)[0] == "Resumed" and s.badge() == ("C", "connected")
title, _, warning = s.on_event("Lost contact with the Pico; ...", events.PICO_LOST)
assert title == "Lost contact with the Pico" and warning and s.badge() == ("W", "waiting") and "Reconnecting" in s.tooltip()
assert s.on_event("Reconnected to the Pico.", events.PICO_UP)[0] == "Reconnected" and s.badge() == ("C", "connected")
assert s.on_event("Controller not connected; waiting...", events.CONTROLLER_LOST)[0] == "Controller disconnected"
assert s.on_event("Controller not connected; waiting...", events.CONTROLLER_LOST) is None  # only once
assert s.on_event("Pico firmware 0.4.0 is older ...", events.FIRMWARE_UPDATE)[0] == "Pico firmware"
assert s.on_event("Keyboard shortcut not available: ...", events.WARNING)[2] is True
print("notifications ok")

s.fail("Couldn't find the Pico's Bluetooth COM port.")
assert s.badge() == ("F", "failed") and s.tooltip().startswith("multiput\nStopped: Couldn't find")   # failed: red F
assert len(tray.TrayState("x" * 200).tooltip()) <= 127                       # Windows' tooltip limit
print("errors and tooltip limit ok")

# Through TrayApp.on_event (what the icon is actually told): the icon must show the state
# *after* the event. A 0.5.0 pre-release read the state before applying the event, so
# pause showed green and resume showed grey (one step behind).
class FakeIcon:
    def __init__(self):
        self.shown = []
    def refresh(self, *args):
        self.shown.append(args)
app = object.__new__(tray.TrayApp)
app.state, app.icon = tray.TrayState("Wi-Fi"), FakeIcon()
app.log_format, app.look = tray.LogFormat(), tray.theme.resolve({}, lambda: False)
for text, kind in [("Pico session started.", events.PICO_UP), ("Controller connected: Xbox-compatible controller (slot 0).", events.CONTROLLER_UP),
                   ("Paused: ...", events.PAUSED), ("Resumed: ...", events.RESUMED)]:
    app.on_event(text, kind)
shown = [args[0] for args in app.icon.shown]
look = app.look
assert shown[1:] == [("C", look.rgb("connected")), ("P", look.rgb("paused")), ("C", look.rgb("connected"))], shown
print("icon follows events ok")

busy = tray.TrayState("Wi-Fi")
busy.busy = "updating the Pico"                   # a task has the Pico
assert busy.badge() == ("W", "waiting") and busy.tooltip() == "multiput\nBusy: updating the Pico"
# The Pico's firmware version comes with its event (shown in the window's Connection tab).
fw = tray.TrayState("Wi-Fi")
assert fw.on_event("Pico firmware 0.8.0 (up to date).", events.FIRMWARE_OK, "0.8.0") is None and fw.firmware == "0.8.0"
assert fw.on_event("Pico firmware 0.3.1 is older ...", events.FIRMWARE_UPDATE, "0.3.1")[0] == "Pico firmware"
assert fw.firmware == "0.3.1"
# The icon's rounded square: solid inside, clear in the corners, smoothed at the edge.
assert tray.rounded_square(8, 8, 16) == 1.0 and tray.rounded_square(0, 0, 16) < 0.3
assert any(0 < tray.rounded_square(x, y, 16) < 1 for y in range(16) for x in range(16))  # soft edge pixels
# The badge's black border: a ring of black pixels at the edge, the fill inside, transparent corners.
fill = (0x2E, 0xB8, 0x4F)
for size in (16, 32):
    edge = tray.badge_pixel(size // 2, 0, size, fill)                      # top middle: the border
    centre = tray.badge_pixel(size // 2, size // 2, size, fill)
    corner = tray.badge_pixel(0, 0, size, fill)
    assert edge[0] == 1.0 and max(edge[1]) <= 8, (size, edge)               # opaque and (near) black
    assert centre == (1.0, fill) and corner[0] < 0.3, (size, centre, corner)
    inside = tray.badge_pixel(size // 2, int(tray.border_width(size)) + 1, size, fill)
    assert inside[1] == fill                                                 # just inside the border: the fill
assert tray.border_width(16) == 1.0 and tray.border_width(32) == 2.0
print("badges ok")

# run_task: a task (update, speed test, details) gets the Pico to itself. The loop stops, the
# task runs on its own thread with its own link, then the loop restarts; the icon says "busy"
# meanwhile and follows the restarted loop afterwards (0.5.0 once stayed on W). A pause on
# before the task is put back.
import queue  # noqa: E402
import threading  # noqa: E402
import updater  # noqa: E402
class FakeLink:
    name = "multiput.local"
    closed = False
    def close(self):
        self.closed = True
app = object.__new__(tray.TrayApp)
app.state, app.icon, app.busy, app.task_cancel = tray.TrayState("Wi-Fi"), FakeIcon(), None, None
app.task_lock, app.commands, app.cfg, app.args = threading.Lock(), queue.Queue(), None, None
app.log_format, app.look = tray.LogFormat(), tray.theme.resolve({}, lambda: False)
app.store = types.SimpleNamespace(load_settings=lambda cfg: {"link": "wifi"}, load_key=lambda cfg: b"k" * 32)
links_opened = []
def open_link(args, cfg, saved, stop):
    links_opened.append((FakeLink(), stop))
    return links_opened[-1][0]
app.mp = types.SimpleNamespace(open_link=open_link)
stopped, restarted = threading.Event(), threading.Event()
app.stop_worker, app.start_worker = stopped.set, restarted.set
app.state.paused = True
finished, gate = queue.Queue(), threading.Event()
def work(link, key, saved):
    assert stopped.is_set() and app.state.busy == "testing" and app.state.badge() == ("W", "waiting")
    gate.wait(2)
    return f"used {link.name} with a {len(key)}-byte key"
assert app.run_task("testing", work, lambda result, error: finished.put((result, error)))
assert app.run_task("another", work) is False                       # one task at a time
gate.set()
assert finished.get(timeout=3) == ("used multiput.local with a 32-byte key", None)
assert restarted.is_set() and app.busy is None and not app.state.busy and links_opened[-1][0].closed
assert app.commands.get_nowait() == "pause"                         # paused before: paused again
app.on_event("Pico session started.", events.PICO_UP)
app.on_event("Controller connected: Pad.", events.CONTROLLER_UP, "Pad")
assert app.icon.shown[-1][0] == ("C", app.look.rgb("connected")), app.icon.shown
# A task's failure comes back as a message, and the loop restarts anyway.
restarted.clear()
def failing(link, key, saved):
    raise updater.UpdateError("Couldn't reach the Pico over multiput.local.")
app.run_task("testing", failing, lambda result, error: finished.put((result, error)))
assert finished.get(timeout=3) == (None, "Couldn't reach the Pico over multiput.local.") and restarted.is_set()
# Cancel while it's still looking for the Pico (open_link gives up when its stop is set).
def slow_open(args, cfg, saved, stop):
    stop.wait(3)
    raise links.Stopped()
app.mp.open_link = slow_open
app.run_task("testing", work, lambda result, error: finished.put((result, error)))
time.sleep(0.1)
app.cancel_task()
assert finished.get(timeout=3) == (None, "Cancelled.") and app.busy is None
print("run_task ok")

# The menu: "Open multiput" is the default (bold; a left click does the same), and Button
# mapping opens the window on its Buttons tab instead of a console editor.
app = object.__new__(tray.TrayApp)
app.state, app.busy = tray.TrayState("Wi-Fi"), "updating the Pico"
app.store, app.cfg = types.SimpleNamespace(load_settings=lambda cfg: {"link": "wifi"}), None
items = app.menu()
first = next(item for item in items if item is not None and item[0])
assert first == (tray.OPEN, "Open multiput", tray.MF_DEFAULT)
assert (tray.MAPPING, "Button mapping", 0) in items                    # not greyed: it needs no console
opened = []
app.open_window = lambda tab=None, action=None: opened.append((tab, action))
for command in (tray.OPEN, tray.MAPPING, tray.UPDATE, tray.PERF, tray.STATUS):
    app.command(command)
assert opened == [(None, None), ("buttons", None), ("connection", "update"), ("connection", "speed"),
                  ("connection", "details")]                             # the tasks run in the window now
print("menu opens the window ok")
# The log: timestamps, a header per connection attempt or task, and a Pico session's messages
# indented under the line that started it (a log that "all runs together" was hard to read).
log = tray.LogFormat(clock=lambda: "10:00:18")
lines = [log.header("Connecting over Wi-Fi"),
         log.line("Sending the first connected controller to multiput.local.", events.INFO),
         log.line("Controller connected: Pad.", events.CONTROLLER_UP),
         log.line("Pico session started.", events.PICO_UP),
         log.line("Pico firmware 0.9.0 (up to date).", events.FIRMWARE_OK),
         log.line("Paused: ...", events.PAUSED),
         log.line("Lost contact with the Pico; reconnecting...", events.PICO_LOST),
         log.line("Controller not connected; waiting...", events.CONTROLLER_LOST),
         log.line("Reconnected to the Pico.", events.PICO_UP),
         log.line("Pico firmware 0.9.0 (up to date).", events.FIRMWARE_OK),
         log.header("Updating the Pico"),
         log.line("Pico session started.", events.PICO_UP),
         log.line("Done: the Pico runs firmware 0.9.0.")]
text = "\n".join(lines)
assert lines[0].startswith("10:00:18 \u2500\u2500 Connecting over Wi-Fi \u2500") and len(lines[0]) == tray.LogFormat.WIDTH
assert lines[10].startswith("\n10:00:18 \u2500\u2500 Updating the Pico")             # later blocks: a blank line first
assert lines[1] == "10:00:18  Sending the first connected controller to multiput.local."   # before a session: flush
assert lines[3] == "10:00:18  Pico session started."                                       # the session line itself
assert lines[4] == "10:00:18    > Pico firmware 0.9.0 (up to date)." and lines[5].startswith("10:00:18    > Paused")
assert lines[6] == "10:00:18  Lost contact with the Pico; reconnecting..."                 # the session ended
assert lines[7] == "10:00:18  Controller not connected; waiting..."
assert lines[9].startswith("10:00:18    > ")                                               # a new session after reconnecting
assert lines[11] == "10:00:18  Pico session started." and lines[12].startswith("10:00:18    > Done")  # a header resets
print("log format ok")
print("ALL OK")
