# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
"""Button mapping, --remap, and the pause combo.

Run: python3 tests/test_controller.py
"""
import contextlib
import io
import json
import pathlib
import struct
import sys
import tempfile
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pc"))
import controller as c  # noqa: E402
import multiput  # noqa: E402
import settings_store as store  # noqa: E402


def pad(buttons=0, lt=0, rt=0):
    g = c.XINPUT_GAMEPAD()
    g.wButtons, g.bLeftTrigger, g.bRightTrigger = buttons, lt, rt
    return g


def switch_buttons(report):
    return struct.unpack_from("<H", report)[0]


# Default mapping is by label, and matches the original hard-coded mapping.
default = c.button_map({})
assert switch_buttons(c.build_report(pad(c.X_A))) == c.S_A
assert switch_buttons(c.build_report(pad(c.X_B | c.X_GUIDE))) == c.S_B | c.S_HOME
assert switch_buttons(c.build_report(pad(lt=255, rt=255))) == c.S_ZL | c.S_ZR
assert switch_buttons(c.build_report(pad(lt=c.TRIGGER_THRESHOLD))) == 0  # at threshold: not pressed
assert c.build_report(pad()) [:3] == c.NEUTRAL_REPORT[:3]
print("default mapping ok")

# Remapping: swap, disable, reach Capture, case-insensitive; unknown names are errors.
m = c.button_map({"a": "b", "B": "A", "VIEW": "capture", "LT": "NONE"})
assert switch_buttons(c.build_report(pad(c.X_A), m)) == c.S_B
assert switch_buttons(c.build_report(pad(c.X_B), m)) == c.S_A
assert switch_buttons(c.build_report(pad(c.X_BACK), m)) == c.S_CAPTURE
assert switch_buttons(c.build_report(pad(lt=255), m)) == 0
for bad in [{"Q": "A"}, {"A": "Q"}, {"UP": "A"}]:
    try:
        c.button_map(bad)
        raise AssertionError(f"accepted {bad}")
    except ValueError:
        pass
print("remapping ok")

# Pause: holding the combo for 1 s toggles once per hold; other buttons don't count.
t = c.PauseToggle()  # default combo: View + Menu
combo = set(c.DEFAULT_PAUSE[0])
assert not t.update(combo, 0.0) and not t.update(combo, 0.9) and not t.paused
assert t.update(combo | {"A"}, 1.0) and t.paused         # extra buttons held is fine
assert not t.update(combo, 5.0) and t.paused             # still the same hold: no second toggle
assert not t.update({"VIEW"}, 5.1)                       # released (one button is enough)
assert not t.update(combo, 6.0) and t.update(combo, 7.0) and not t.paused  # new hold: resume
assert not t.update({"VIEW"}, 0.0) and not t.update({"VIEW"}, 10.0)      # half the combo never toggles
# While the combo is held, its buttons are kept off the Switch; the rest still go through.
r = c.build_report(pad(c.X_BACK | c.X_START | c.X_A), default, t.held_buttons({"VIEW", "MENU", "A"}))
assert switch_buttons(r) == c.S_A
# Custom combos: a single button, or none at all (pausing off).
t = c.PauseToggle(c.parse_pause("xbox"))
assert not t.update({"XBOX"}, 0.0) and t.update({"XBOX"}, 1.0) and t.paused
t = c.PauseToggle(c.parse_pause("NONE"))
assert not t.held(set(c.XBOX_BUTTONS)) and not t.update(set(c.XBOX_BUTTONS), 0.0) and not t.update(set(c.XBOX_BUTTONS), 9.0)
assert c.parse_pause("LB + RB") == (("LB", "RB"),) and c.parse_pause("A+A") == (("A",),)
# Several alternative combos: any one of them toggles; duplicates collapse.
assert c.parse_pause("view+menu, xbox,XBOX") == (("VIEW", "MENU"), ("XBOX",))
t = c.PauseToggle(c.parse_pause("VIEW+MENU,XBOX"))
assert not t.update({"XBOX"}, 0.0) and t.update({"XBOX"}, 1.0) and t.paused          # by the second combo
assert not t.update(set(), 1.1)
assert not t.update({"VIEW", "MENU"}, 2.0) and t.update({"VIEW", "MENU"}, 3.0) and not t.paused  # by the first
assert not t.update({"VIEW"}, 4.0) and not t.update({"VIEW", "XBOX"}, 4.5)            # switching combos mid-hold
assert not t.update({"VIEW", "MENU"}, 5.0)                                              # = one continuous hold
assert t.update({"VIEW", "MENU"}, 5.6)                                                  # 1 s after it began
assert t.held_buttons({"XBOX", "A"}) == {"XBOX"} and t.held_buttons({"VIEW", "A"}) == set()
assert t.held_buttons({"VIEW", "MENU", "XBOX"}) == {"VIEW", "MENU", "XBOX"}
# Settings from before alternatives existed (one combo as a flat list) still load.
assert c.pause_from_settings(["XBOX"]) == (("XBOX",),) and c.pause_from_settings([]) == ()
assert c.pause_from_settings([["LB", "RB"], ["XBOX"]]) == (("LB", "RB"), ("XBOX",))
for bad in ["", "+", "LB+JUMP", "UP", "XBOX,", ",XBOX", "XBOX,,LB"]:
    try:
        c.parse_pause(bad)
        raise AssertionError(f"accepted {bad!r}")
    except ValueError:
        pass
assert c.describe_pause((("VIEW", "MENU"),)) == "hold VIEW + MENU for 1 s" and c.describe_pause(()) == "off"
assert c.describe_pause((("VIEW", "MENU"), ("XBOX",))) == "hold VIEW + MENU or XBOX for 1 s"
print("pause toggle ok")

# multiput --remap saves only real changes, merges with existing settings, and `reset` clears them.
cfg = pathlib.Path(tempfile.mkdtemp())
store.save_settings(cfg, {"link": "wifi", "host": "multiput.local"})
def run_remap(*items):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        multiput.remap(types.SimpleNamespace(remap=list(items)), cfg, store.load_settings(cfg))
    return json.loads((cfg / "settings.json").read_text()), out.getvalue()
saved, out = run_remap("a=b", "B=A", "X=X")
assert saved == {"link": "wifi", "host": "multiput.local", "buttons": {"A": "B", "B": "A"}}, saved
assert "A       -> B   (changed)" in out and "X       -> X\n" in out and "PAUSE   -> hold VIEW + MENU for 1 s\n" in out
saved, out = run_remap("RB=ZR", "PAUSE=lb+rb,xbox")
assert saved["buttons"] == {"A": "B", "B": "A", "RB": "ZR"} and saved["pause"] == [["LB", "RB"], ["XBOX"]]
assert "PAUSE   -> hold LB + RB or XBOX for 1 s   (changed)" in out
saved, _ = run_remap("PAUSE=VIEW+MENU")  # back to the default: not stored
assert "pause" not in saved
saved, _ = run_remap("PAUSE=NONE")
assert saved["pause"] == []
assert multiput.pause_combos(saved) == ()
# An old settings.json with a single flat combo is still shown and used correctly.
store.save_settings(cfg, {"link": "wifi", "host": "multiput.local", "pause": ["XBOX"]})
saved = store.load_settings(cfg)
with contextlib.redirect_stdout(io.StringIO()) as out:
    multiput.print_mapping(saved)
assert multiput.pause_combos(saved) == (("XBOX",),) and "PAUSE   -> hold XBOX for 1 s   (changed)" in out.getvalue()
saved, _ = run_remap("reset")
assert saved == {"link": "wifi", "host": "multiput.local"}
before = (cfg / "settings.json").read_text()
for bad in [("A",), ("A=JUMP",), ("B=A", "PAUSE=JUMP")]:  # nothing is saved if any item is invalid
    try:
        run_remap(*bad)
        raise AssertionError(f"accepted {bad}")
    except ValueError:
        pass
assert (cfg / "settings.json").read_text() == before
# --remap before any setup creates settings.json, and multiput still knows setup hasn't run.
cfg = pathlib.Path(tempfile.mkdtemp())
saved, _ = run_remap("A=B")
assert saved == {"buttons": {"A": "B"}}
print("--remap ok")

# Interactive editor (multiput --remap with no items, and the offer at the end of setup):
# invalid lines are explained and ignored, valid ones are saved, Enter finishes.
cfg = pathlib.Path(tempfile.mkdtemp())
lines = iter(["A=JUMP", "A=B PAUSE=XBOX", ""])
multiput.input = lambda prompt: next(lines)
with contextlib.redirect_stdout(io.StringIO()) as out:
    multiput.edit_mapping(cfg, {})
assert "unknown Switch button 'JUMP'" in out.getvalue()
assert json.loads((cfg / "settings.json").read_text()) == {"buttons": {"A": "B"}, "pause": [["XBOX"]]}
del multiput.input
print("interactive editor ok")

# M key while running: the Switch is released first, the new mapping and pause combo apply
# immediately, the edit gap isn't treated as a lost Pico, and pause can't get stuck on.
class FakeSession:
    def __init__(self):
        self.sent, self.excused = [], None
    def send(self, report):
        self.sent.append(report)
    def excuse_silence(self, now):
        self.excused = now
import hotkey  # noqa: E402

class FakeHotkey:  # stands in for the Windows shortcut (not available on Linux)
    def __init__(self, spec):
        self.spec, self.error, self.active, self.stopped = (hotkey.parse(spec)[2] if spec else ""), None, bool(spec), False
    def fired(self):
        return False
    def stop(self):
        self.stopped = True
real_hotkey = hotkey.Hotkey
hotkey.Hotkey = FakeHotkey

def edit(saved, previous, *lines):
    it = iter([*lines, ""])
    multiput.input = lambda prompt: next(it)
    sess = FakeSession()
    with contextlib.redirect_stdout(io.StringIO()):
        new = multiput.edit_while_running(cfg, saved, previous, sess)
    del multiput.input
    return new, sess

cfg = pathlib.Path(tempfile.mkdtemp())
saved = {"link": "wifi", "host": "multiput.local"}
controls = multiput.Controls(saved)
controls.pause.paused = True
new, sess = edit(saved, controls, "A=B PAUSE=NONE PAUSE_KEY=NONE")
assert sess.sent == [c.NEUTRAL_REPORT] and sess.excused is not None
assert switch_buttons(c.build_report(pad(c.X_A), new.mapping)) == c.S_B
assert new.pause.combos == () and not new.pause.paused   # no way left to resume: not stuck paused
assert controls.hotkey.stopped                           # the old shortcut was released
assert json.loads((cfg / "settings.json").read_text())["buttons"] == {"A": "B"}
new.pause.paused = True
kept, _ = edit(saved, new, "PAUSE=XBOX")
assert kept.pause.paused and kept.pause.combos == (frozenset({"XBOX"}),)   # resumable with the new combo
kept2, _ = edit(saved, kept, "PAUSE=NONE PAUSE_KEY=CTRL+ALT+P")
assert kept2.pause.paused and kept2.hotkey.active          # no combo, but the keyboard shortcut can resume
same, _ = edit(saved, kept2, "B=A")
assert same.hotkey is kept2.hotkey                          # unchanged shortcut: kept registered, not re-created
class QuietLink:
    reconnects = 0
    def send(self, d): pass
    def recv(self): return b""
    def reconnect(self): QuietLink.reconnects += 1
import protocol  # noqa: E402
real = protocol.Session(QuietLink(), None)
real.poll(100.0)
real.excuse_silence(160.0)   # a minute in the editor
real.poll(160.1)
assert QuietLink.reconnects == 0
real.poll(160.1 + protocol.LINK_TIMEOUT_S)   # genuinely quiet afterwards: still detected
assert QuietLink.reconnects == 1
print("M-key editing ok")

# Sticky buttons: each press toggles the button on the Switch; turbo: on/off at TURBO_HZ while held.
m = c.ButtonModes(sticky=["A", "LT"], turbo=["B"])
assert m.apply({"A"}, 0.0) == {"A"}            # press: on
assert m.apply(set(), 0.01) == {"A"}           # released physically: still on
assert m.apply({"A"}, 0.02) == set()           # press again: off
assert m.apply({"A"}, 0.03) == set()           # still held: no second toggle
assert m.apply({"X"}, 0.04) == {"X"}           # other buttons pass through
period = 1 / c.TURBO_HZ
assert "B" in m.apply({"B"}, 1.0) and "B" not in m.apply({"B"}, 1.0 + period * 0.6)
assert "B" in m.apply({"B"}, 1.0 + period) and m.apply(set(), 1.0 + period * 1.1) == set()
m.apply({"LT"}, 2.0)
m.reset()                                      # controller disconnected: everything released
assert m.apply(set(), 2.1) == set()
r = c.build_report(pad(c.X_X), c.button_map({}), (), {"A"})   # `down` overrides the physical buttons
assert switch_buttons(r) == c.S_A
print("sticky and turbo ok")

# Pause hold time: 0 = a single tap; any value toggles once per press/hold; the keyboard toggles too.
t = c.PauseToggle((("XBOX",),), hold=0)
assert t.update({"XBOX"}, 0.0) and t.paused and not t.update({"XBOX"}, 5.0)
assert not t.update(set(), 5.1) and t.update({"XBOX"}, 5.2) and not t.paused
t = c.PauseToggle(hold=0.5)
assert not t.update({"VIEW", "MENU"}, 0.0) and t.update({"VIEW", "MENU"}, 0.5)
t.toggle()
assert not t.paused
assert c.describe_pause((("XBOX",),), 0) == "tap XBOX" and c.describe_pause((("XBOX",),), 2) == "hold XBOX for 2 s"
assert c.parse_hold("0") == 0 and c.parse_hold("0.25") == 0.25
for bad in ["-1", "11", "soon", ""]:
    try:
        c.parse_hold(bad)
        raise AssertionError(f"accepted PAUSE_HOLD={bad!r}")
    except ValueError:
        pass
assert c.parse_button_list("a, lt+A", "STICKY") == ["A", "LT"] and c.parse_button_list("none", "TURBO") == []
for bad in ["", "JUMP", "A,UP"]:
    try:
        c.parse_button_list(bad, "STICKY")
        raise AssertionError(f"accepted STICKY={bad!r}")
    except ValueError:
        pass
print("pause hold ok")

# Keyboard shortcut specs: modifiers + key; letters/digits/Space need Ctrl, Alt or Win.
assert hotkey.parse("ctrl + alt + p") == (0x2 | 0x1, ord("P"), "CTRL+ALT+P")
assert hotkey.parse("SHIFT+F12") == (0x4, 0x70 + 11, "SHIFT+F12") and hotkey.parse("pause")[1] == 0x13
assert hotkey.parse("NONE") is None and hotkey.parse("WIN+1")[1] == ord("1")
for bad in ["P", "SHIFT+A", "CTRL+X+P", "CTRL+F25", "CTRL+", "SPACE", "HYPER+P"]:
    try:
        hotkey.parse(bad)
        raise AssertionError(f"accepted PAUSE_KEY={bad!r}")
    except ValueError:
        pass
assert real_hotkey("").active is False                         # no shortcut: nothing registered
print("keyboard shortcut parsing ok")

# The new settings in --remap / the editor: saved only when changed; reset clears them.
cfg = pathlib.Path(tempfile.mkdtemp())
store.save_settings(cfg, {"link": "wifi"})
saved, out = run_remap("PAUSE_HOLD=0", "PAUSE_KEY=shift+f12", "BEEP=off", "STICKY=A,LT", "TURBO=B")
assert saved == {"link": "wifi", "pause_hold": 0.0, "pause_key": "SHIFT+F12", "beep": False,
                 "sticky": ["A", "LT"], "turbo": ["B"]}, saved
assert "PAUSE   -> tap VIEW + MENU" in out and "PAUSE_KEY  -> SHIFT+F12" in out and "BEEP       -> OFF" in out
assert "STICKY     -> A, LT" in out and "TURBO      -> B" in out
saved, _ = run_remap("PAUSE_HOLD=1", "BEEP=ON", "PAUSE_KEY=CTRL+ALT+P", "STICKY=NONE")  # back to defaults
assert saved == {"link": "wifi", "turbo": ["B"]}, saved
saved, _ = run_remap("PAUSE_KEY=NONE")
assert saved["pause_key"] == ""
before = (cfg / "settings.json").read_text()
for bad in [("STICKY=B",), ("BEEP=LOUD",), ("PAUSE_KEY=P",), ("TURBO=A", "STICKY=A")]:
    try:
        run_remap(*bad)
        raise AssertionError(f"accepted {bad}")
    except ValueError:
        pass
assert (cfg / "settings.json").read_text() == before         # nothing saved from a rejected change
saved, _ = run_remap("reset")
assert saved == {"link": "wifi"}
print("new settings ok")

# Picking the controller: the first connected XInput slot, re-picked if it disconnects;
# empty slots are scanned at most once a second (slow on some machines); --controller N pins one.
class Slots:
    def __init__(self):
        self.connected, self.calls = set(), []
    def __call__(self, slot, ptr):
        self.calls.append(slot)
        return 0 if slot in self.connected else 1167
pads, state = Slots(), c.XINPUT_STATE()
auto = c.ControllerSlot(pads)
assert not auto.read(state, 0.0) and pads.calls == [0, 1, 2, 3]   # nothing connected: one scan
pads.calls.clear()
assert not auto.read(state, 0.5) and pads.calls == []              # no rescan within SCAN_S
pads.connected = {2}
assert not auto.read(state, 0.9)                                   # still waiting for the next scan
assert auto.read(state, 1.0) and auto.current == 2                 # found in slot 2
pads.calls.clear()
assert auto.read(state, 1.001) and pads.calls == [2]               # then only that slot is read
pads.connected = {1}                                               # it disconnects; another appears
assert auto.read(state, 2.5) and auto.current == 1                 # picked again at once
pinned = c.ControllerSlot(pads, fixed=3)
pads.calls.clear()
assert not pinned.read(state, 5.0) and pads.calls == [3] and pinned.current == 3   # never looks elsewhere
print("controller auto-pick ok")

# Other controllers through SDL (sdl_input.py), against a fake of the SDL functions it uses.
import events
import sdl_input
class FakeSDL:
    """Joysticks: dicts with name, mapped (has a known layout), type, attached, buttons, axes."""
    SDL_CONTROLLER_TYPE_XBOX360, SDL_CONTROLLER_TYPE_XBOXONE, SDL_CONTROLLER_TYPE_PS5 = 1, 2, 7
    (SDL_CONTROLLER_BUTTON_A, SDL_CONTROLLER_BUTTON_B, SDL_CONTROLLER_BUTTON_X, SDL_CONTROLLER_BUTTON_Y,
     SDL_CONTROLLER_BUTTON_BACK, SDL_CONTROLLER_BUTTON_GUIDE, SDL_CONTROLLER_BUTTON_START,
     SDL_CONTROLLER_BUTTON_LEFTSTICK, SDL_CONTROLLER_BUTTON_RIGHTSTICK, SDL_CONTROLLER_BUTTON_LEFTSHOULDER,
     SDL_CONTROLLER_BUTTON_RIGHTSHOULDER, SDL_CONTROLLER_BUTTON_DPAD_UP, SDL_CONTROLLER_BUTTON_DPAD_DOWN,
     SDL_CONTROLLER_BUTTON_DPAD_LEFT, SDL_CONTROLLER_BUTTON_DPAD_RIGHT) = range(15)
    (SDL_CONTROLLER_AXIS_LEFTX, SDL_CONTROLLER_AXIS_LEFTY, SDL_CONTROLLER_AXIS_RIGHTX, SDL_CONTROLLER_AXIS_RIGHTY,
     SDL_CONTROLLER_AXIS_TRIGGERLEFT, SDL_CONTROLLER_AXIS_TRIGGERRIGHT) = range(6)
    def __init__(self, *joysticks):
        self.joysticks, self.opened, self.updates = list(joysticks), [], 0
    def SDL_GameControllerUpdate(self): self.updates += 1
    def SDL_NumJoysticks(self): return len(self.joysticks)
    def SDL_IsGameController(self, i): return self.joysticks[i]["mapped"]
    def SDL_JoystickNameForIndex(self, i): return self.joysticks[i]["name"].encode()
    def SDL_GameControllerTypeForIndex(self, i): return self.joysticks[i]["type"]
    def SDL_GameControllerOpen(self, i):
        self.opened.append(self.joysticks[i]["name"])
        return self.joysticks[i]
    def SDL_GameControllerName(self, pad): return pad["name"].encode()
    def SDL_GameControllerGetAttached(self, pad): return pad["attached"]
    def SDL_GameControllerClose(self, pad): pass
    def SDL_GameControllerGetButton(self, pad, b): return int(b in pad["buttons"])
    def SDL_GameControllerGetAxis(self, pad, a): return pad["axes"].get(a, 0)
def joystick(name, type_=7, mapped=True):
    return {"name": name, "type": type_, "mapped": mapped, "attached": True, "buttons": set(), "axes": {}}
said = []
events.set_handler(lambda text, kind, subject: said.append((text, kind)))
xbox, unknown, dualsense = joystick("Xbox 360 Controller", 1), joystick("Odd Stick", mapped=False), joystick("DualSense")
sdl = FakeSDL(xbox, unknown, dualsense)
pads = sdl_input.SdlPads(sdl)
st = c.XINPUT_STATE()
assert pads.read(st, 0.0) and pads.name == "DualSense" and sdl.opened == ["DualSense"]   # Xbox skipped: XInput's
assert [k for _, k in said] == [events.WARNING] and "Odd Stick" in said[0][0]             # unknown layout: said once
pads.pad = None
pads.read(st, 5.0)
assert len(said) == 1                                                                      # ...not on every scan
F = FakeSDL
dualsense["buttons"] = {F.SDL_CONTROLLER_BUTTON_A, F.SDL_CONTROLLER_BUTTON_GUIDE, F.SDL_CONTROLLER_BUTTON_DPAD_LEFT}
dualsense["axes"] = {F.SDL_CONTROLLER_AXIS_LEFTY: -32768, F.SDL_CONTROLLER_AXIS_RIGHTY: 32767,  # left up, right down
                     F.SDL_CONTROLLER_AXIS_LEFTX: -32768, F.SDL_CONTROLLER_AXIS_TRIGGERLEFT: 32767,
                     F.SDL_CONTROLLER_AXIS_TRIGGERRIGHT: 3000}
assert pads.read(st, 5.1)
g = st.Gamepad
assert c.pressed(g) == {"A", "XBOX", "LT"} and g.wButtons & c.X_LEFT                # RT 3000 -> 23: under the threshold
assert (g.sThumbLY, g.sThumbRY, g.sThumbLX, g.bLeftTrigger, g.bRightTrigger) == (32767, -32767, -32768, 255, 23)
report = c.build_report(g, c.button_map({}))
assert struct.unpack_from("<H", report)[0] == c.S_A | c.S_HOME | c.S_ZL and report[3] == 0   # left stick fully up
dualsense["attached"] = False                                                      # unplugged: closed, rescanned
assert not pads.read(st, 5.2) and pads.pad is None
dualsense["attached"] = True
assert not pads.read(st, 5.3) and pads.read(st, 6.3)                               # back after the next scan
# Closing (the loop's end): the controller closed and SDL shut down, so the tray's next loop
# starts SDL afresh on its own thread. SDL's helper windows, device detection among them,
# belong to the thread that started it and die with it.
closed, quits = [], []
sdl.SDL_GameControllerClose = closed.append
sdl.SDL_Quit = lambda: quits.append(1)
sdl_input._sdl = sdl
pads.close()
assert closed == [dualsense] and pads.pad is None and quits == [1] and sdl_input._sdl is None
pads.close()                                                       # twice is harmless
assert quits == [1]
print("sdl controllers ok")

# XInput and SDL together: Xbox first when picking, but the controller in use is kept (no XInput
# rescans while an SDL pad is in use), and picked again when it disconnects.
class Reader:
    def __init__(self, name): self.on, self.reads, self.name, self.current = False, 0, name, 0
    def read(self, state, now):
        self.reads += 1
        return self.on
x, s_ = Reader("xinput"), Reader("DualSense")
both = c.Controllers(x, s_)
assert not both.read(st, 0) and x.reads == 1 and s_.reads == 1
s_.on = True
assert both.read(st, 0) and both.describe() == "DualSense"
x.on, x.reads = True, 0
assert both.read(st, 0) and both.describe() == "DualSense" and x.reads == 0          # kept while connected
s_.on = False
assert both.read(st, 0) and both.describe() == "Xbox-compatible controller (slot 0)"                              # gone: the Xbox pad
s_.on = True
assert both.read(st, 0) and both.describe() == "Xbox-compatible controller (slot 0)"                              # and it's kept in turn
assert c.Controllers(x).read(st, 0) and c.Controllers(x).describe() == "Xbox-compatible controller (slot 0)"      # no SDL: XInput only
s_.close = lambda: s_.__dict__.setdefault("closed", True)
both.close()
assert s_.closed                                                    # Controllers.close closes the SDL side
c.Controllers(x).close()                                            # no SDL: nothing to close
print("controller choice ok")

# Press-to-map captures: anything held at the start must be released first; then the first
# new press wins (ButtonCapture), or everything held together until released (ComboCapture).
cap = c.ButtonCapture()
assert cap.feed({"VIEW"}) is None and cap.feed({"VIEW"}) is None   # still holding what opened the menu
assert cap.feed(set()) is None                                      # released: now listening
assert cap.feed({"LB"}) == "LB"
cap = c.ButtonCapture()
cap.feed(set())
assert cap.feed({"B", "A"}) == "A"                                   # two at once: the first in Xbox order
combo = c.ComboCapture()
assert combo.feed({"A"}) is None and combo.feed(set()) is None       # held at the start: ignored
assert combo.feed({"LS"}) is None and combo.feed({"LS", "RS"}) is None and combo.feed({"RS"}) is None
assert combo.feed(set()) == ("LS", "RS")                            # released: the combo is done
print("press capture ok")

# The editor's prompt listens to the keyboard and the controller at once (a scripted console):
# steps are typed text (str), controller readings (set), or NO_PAD (no controller connected).
NO_PAD = object()
class Console:
    def __init__(self, *steps):
        self.steps = [*steps, "\r"]          # Enter at the end closes the editor
    def kbhit(self):
        return bool(self.steps) and isinstance(self.steps[0], str)
    def getwch(self):
        ch, rest = self.steps[0][0], self.steps[0][1:]
        if rest:
            self.steps[0] = rest
        else:
            self.steps.pop(0)
        return ch
    def read(self):
        if self.steps and not isinstance(self.steps[0], str):
            step = self.steps.pop(0)
            return None if step is NO_PAD else step
        return set()
def run_editor(saved, console, *answers):
    """answers: what's typed at the follow-up questions (input())."""
    it = iter(answers)
    multiput.input = lambda prompt: next(it)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        multiput.edit_mapping(cfg, saved, console.read if console else None, console)
    del multiput.input
    return out.getvalue()
multiput.CAPTURE_TIMEOUT_S = 0.3
cfg = pathlib.Path(tempfile.mkdtemp())
saved = {"link": "wifi"}
# Press LB at the prompt, pick 7 (ZL); then press X and keep it (Enter).
out = run_editor(saved, Console(set(), {"LB"}, set(), {"X"}, set()), "7", "")
assert saved["buttons"] == {"LB": "ZL"} and "X sends X" in out, out
assert json.loads((cfg / "settings.json").read_text())["buttons"] == {"LB": "ZL"}
# A button already held when the editor opens is ignored until released.
out = run_editor(saved, Console({"A"}, {"A"}, set(), {"Y"}, set()), "")
assert "A sends" not in out and "Y sends Y" in out, out
# Not a Switch button: explained, nothing changes.
out = run_editor(saved, Console(set(), {"A"}), "JUMP")
assert "unknown Switch button" in out and saved["buttons"] == {"LB": "ZL"}, out
# Typing still works at the same prompt (backspace included), and a press mid-line doesn't interrupt it.
run_editor(saved, Console("B=X\bA", {"RB"}, "\r"))
assert saved["buttons"] == {"LB": "ZL", "B": "A"}, saved
# P: record LS + RS and add it as another combo; then record XBOX and replace them all.
run_editor(saved, Console("P\r", set(), {"LS"}, {"LS", "RS"}, set()), "")
assert multiput.pause_combos(saved) == (("VIEW", "MENU"), ("LS", "RS")), saved
run_editor(saved, Console("P\r", set(), {"XBOX"}, set()), "r")
assert multiput.pause_combos(saved) == (("XBOX",),)
# P with no controller connected: says so; Esc cancels; nothing changes.
out = run_editor(saved, Console("P\r", NO_PAD, "\x1b"))
assert "No controller connected" in out and multiput.pause_combos(saved) == (("XBOX",),), out
# Nothing pressed: the recording times out.
with contextlib.redirect_stdout(io.StringIO()) as out:
    assert multiput.wait_for_buttons(c.ComboCapture(), lambda: set(), None) is None
assert "Timed out" in out.getvalue()
# Without a console keyboard (not Windows): typed changes through input(), as before.
it = iter(["A=B", ""])
multiput.input = lambda prompt: next(it)
with contextlib.redirect_stdout(io.StringIO()):
    multiput.edit_mapping(cfg, saved, keyboard=None)
del multiput.input
assert saved["buttons"]["A"] == "B"
print("press-to-map editor ok")
print("ALL OK")
