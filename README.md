# multiput

**Send one controller's input to your PC and a console at once.**

```
Controller ──(USB/Bluetooth)──► Windows PC ── PC games read it normally
                                   │
                              multiput.exe (XInput/SDL → signed packets over Wi-Fi)
                                   ▼
                    Pico W ──(USB)──► console, e.g. Switch 2 dock (seen as a wired controller)
```

Each press goes to both devices once: the PC gets it directly from the controller, and the console gets it from the Pico. See [Tested consoles](#tested-consoles) for which consoles work; the rest of this guide uses the Switch 2.
For why the Pico W, its hardware requirements, and the end-to-end flow, see [docs/how-it-works.md](docs/how-it-works.md).

## Contents
- [multiput](#multiput)
  - [Contents](#contents)
  - [Personal Intro \& AI Use](#personal-intro--ai-use)
  - [Tested consoles](#tested-consoles)
  - [Controllers](#controllers)
  - [Install](#install)
    - [What you need](#what-you-need)
    - [Steps](#steps)
  - [Use](#use)
  - [Security](#security)
  - [Mapping](#mapping)
    - [The Guide Button (Xbox, PS, and Home buttons)](#the-guide-button-xbox-ps-and-home-buttons)
  - [Notes](#notes)
  - [Wi-Fi or Bluetooth](#wi-fi-or-bluetooth)
  - [Building from source](#building-from-source)
  - [Repository](#repository)
  - [License](#license)

## Personal Intro & AI Use

Hey everyone, I wanted to provide a quick introduction to myself here before getting too deep into the project itself,
providing a bit of the "human element" so to speak. My name's Arsmillis, I work as a software engineer -- really a Site
Reliability Engineer -- in my day-to-day, and I have plenty of other hobbies aside from learning Japanese: reading books
of all sorts (currently reading _The Wildwood Chronicles_ by Colin Meloy), a bit of running and cycling, anime, video
games, traveling, cooking, learning, and overall trying to appreciate what everyone loves about life. Like many of you
reading this, all of that obviously comes _after_ caring for family and friends.

All that being said, I started this project on the side while working on a separate, Japanese-to-English OCR application.
I eventually wanted to use said app when playing games on console and hit a bit of a wall on getting my controller to
properly interface with both the PC and console. This was my solution to that particular problem, one that I realized
could prove beneficial to others in similar situations.

As for the AI use: as you can imagine, living life and having other hobbies leaves me with relatively little spare time
to spend on projects such as these, so I **_do_** use AI to help me code and research more quickly; however I **_do not_**
think AI can truly replace the imagination and caring that people give when they endeavor to create. It sure does
save me _a lot_ of time when coding though. I personally review and try to fully understand all code written here as I also
"play director" with how the app gets made; but once again let me remind you: this is *not* my full-time job or the only
thing I work on in my free time. Please keep that in mind for those of you that would immediately dismiss this tool due
to AI usage. I understand not liking AI -- I have my own reservations -- but it still has its appropriate uses.

## Tested consoles
| Console                        | Status            | Notes                                                                                                                                            |
| ------------------------------ | ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Nintendo Switch 2** (docked) | **Works**, tested | Pico in a USB port on the dock; it appears as a wired HORIPAD S controller. No console settings needed. Tested 2026-11 over Wi‑Fi and Bluetooth. |
| Nintendo Switch 2 (handheld)   | Not tested        | Would need a USB‑C OTG adapter on the console's USB‑C port.                                                                                      |
| Nintendo Switch (original)     | Not tested        | It accepts the same HORIPAD wired controllers, so it's expected to work.                                                                         |
| PlayStation, Xbox              | Not possible      | These consoles only accept controllers with a licensed authentication chip.                                                                      |

If you try multiput on another console, open an issue with what worked and what didn't.

## Controllers
| Controller                                                    | Read through                                  | Status                           |
| ------------------------------------------------------------- | --------------------------------------------- | -------------------------------- |
| **Xbox** (One, Series X\|S, 360, Elite) and other XInput pads | XInput (built into Windows)                   | **Works**, tested                |
| PlayStation (DualShock 4, DualSense)                          | SDL                                           | **Works**, tested (DualShock 4)  |
| Nintendo Switch Pro Controller                                | SDL                                           | **Works**, tested                |
| 8BitDo and other generic pads                                 | SDL, if its controller database knows the pad | **Works**, tested with an 8BitDo |

multiput uses the first controller that connects, checking Xbox controllers first, and keeps it until it disconnects. `--controller N` pins one Xbox controller and ignores the others. A controller whose button layout SDL doesn't know is reported once in the status messages and left out.

Every controller uses the Xbox button names in the [mapping](#mapping), by position:

| Xbox name             | PlayStation                     | Switch Pro                                                           |
| --------------------- | ------------------------------- | -------------------------------------------------------------------- |
| `A` `B` `X` `Y`       | Cross, Circle, Square, Triangle | A, B, X, Y (by label, so each presses the same button on the Switch) |
| `LB` `RB` / `LT` `RT` | L1 R1 / L2 R2                   | L R / ZL ZR                                                          |
| `VIEW` `MENU`         | Share (Create), Options         | −, +                                                                 |
| `LS` `RS`             | L3, R3                          | stick clicks                                                         |
| `XBOX`                | PS                              | Home                                                                 |

With Steam running, Steam Input may present a PlayStation or Switch Pro controller as an Xbox controller. multiput then reads it through XInput, which works the same.

## Install

### What you need
- A **Raspberry Pi Pico W**: the original, not the Pico 2 W or a Pico without the "W". No soldering needed.
- A **micro‑USB to USB‑A data cable**. Charge-only cables won't work.
- A **Windows 10 or 11 PC** and a **controller** connected to it: Xbox, PlayStation, Switch Pro or a generic pad (see [Controllers](#controllers)).
- A **2.4 GHz Wi‑Fi network** that the PC is also on (the PC itself can use 5 GHz or Ethernet).

### Steps
1. **Run the installer.** Download `multiput-setup-<version>.exe` and double-click it.
   - Windows may show "Windows protected your PC", because the installer isn't code-signed. Click **More info → Run anyway**.
   - multiput installs for your user only (no admin prompt) into `%LOCALAPPDATA%\Programs\multiput`. It installs nothing else.
   - Keep **Create a desktop shortcut** ticked.
2. **Start multiput.** On the last page, leave **Start multiput** ticked and click **Finish**. The first time, the **Set up multiput** window opens:
   1. **Connection:** choose **Wi‑Fi** and enter your network's name and password (the password stays hidden; **Show** reveals it), or **Bluetooth only**. The Pico needs a 2.4 GHz network; your PC can be on 5 GHz or wired, as long as it's the same network.
   2. **Connect the Pico:** hold the **BOOTSEL** button on the Pico, plug it into the PC with a USB data cable, then let go. multiput finds it and sets it up, and the Pico restarts by itself. If it doesn't show up within 20 seconds, the window says what to check. If Windows reports an *Unknown USB device*, try another USB port, ideally one on the back of the PC: some front-panel ports and hubs don't work with the Pico.
   3. **Bluetooth only:** pair it. **Open Bluetooth settings**, choose **Add device → Bluetooth**, and pick **multiput**. The window finds the Pico's COM port by itself.
   4. **Done:** click **Finish**. multiput starts in the system tray, next to the clock.
3. **Plug the Pico into a USB port on the Switch 2 dock.** The Switch sees the controller straight away; no setting needs changing. The Pico's LED blinks fast while it joins Wi‑Fi, slowly while it waits for the PC, and stays on once multiput is connected. When the tray icon shows a green **C**, presses go to both devices.

**Where multiput keeps things:**
- **The program** is in `%LOCALAPPDATA%\Programs\multiput`.
- **Your settings, key and log** are in `%APPDATA%\multiput`, apart from the program. Updating, uninstalling and reinstalling keep them, so you continue where you left off: your button mapping stays, and the Pico only works with the key it was set up with.
- **A completely fresh start:** remove that folder, either with the uninstaller's option or by hand. The next start then shows the setup window again.

**Later:**
- **Start multiput** from the desktop shortcut whenever you want to play. Click its tray icon for the multiput window ([Use](#use)).
- **To update the Pico's firmware or change its Wi‑Fi network,** leave the Pico where it is: in the multiput window's **Connection** tab, use **Update firmware** or **Change Wi‑Fi network**. The update goes over Wi‑Fi or Bluetooth, whichever multiput uses, and the Pico restarts with it. Updates keep the Pico's Bluetooth pairing from firmware 0.3.1 on. Updating an older Pico resets the pairing once, and Windows re-pairs by itself, which takes a minute or two. If the Pico has no Wi‑Fi yet, or can't reach its network, switch to Bluetooth first (Connection tab).
- **Coming from multiput 0.2.0 or earlier?** Use **Set up again (over USB)** in the Connection tab once. The new firmware needs a different flash layout, which only a USB flash can set up. After that, updates work in place.
- **To set up a new Pico, or as a fallback if an update ever fails,** use **Set up again (over USB)** in the Connection tab. It offers the network name you used last time, and keeps your key and button mapping.
- **To uninstall,** go to Settings → Apps → Installed apps → multiput → Uninstall. If multiput is running, it asks to close it first. It then offers **Also remove my settings and key** (unticked, so they're kept for a reinstall). Tick it if you won't reinstall, or want a fresh start.
- **To wipe the Pico completely,** for example before giving it away, erase its flash. It stores your Wi‑Fi password and multiput's key. Raspberry Pi's `flash_nuke.uf2` does this: copy it onto the Pico in BOOTSEL mode, as described in [Resetting flash memory](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html#reset-flash-memory). To use it with multiput again afterwards, set it up again (Connection tab → **Set up again (over USB)**).

## Use
Double-click the **multiput** desktop shortcut. multiput starts in the **system tray**, next to the clock; you may need to click ^ to see its icon. The icon is a letter on a coloured square:
- **C** (green): connected, and sending your controller to the console.
- **W** (orange): waiting: looking for the Pico, reconnecting, no controller connected, or busy in another window. Hover over the icon to see which, and which controller is in use (e.g. *DualSense Wireless Controller*, or *Xbox-compatible controller (slot 0)*).
- **P** (grey): paused.
- **F** (red): failed: multiput stopped with an error. Hover to read it, then use the menu, for example to switch link.

Notifications tell you when multiput loses or regains contact with the Pico, when you pause or resume, when the controller disconnects, and when the Pico's firmware should be updated.

**Click the icon** to open the **multiput window**:
- **At the top:** the status (the same letter and colour as the icon), the controller in use, and a **Pause / Resume** button.
- **A picture of the controller** that lights up the buttons, triggers and sticks as you press them. Underneath, a line says what actually reaches the console, e.g. *To the console: A ZL*, *Nothing pressed*, or *Paused: the console gets nothing*.
- **Buttons tab:** what each button sends on the console, plus **Sticky** and **Turbo** boxes. A button's row lights up while you hold it. **Find a button by pressing it** waits for a press on the controller, then opens that button's list. **Reset all** goes back to the defaults.
- **Pause tab:** the pause combos (**Record a combo** by holding it on the controller, or **Remove** one), the hold time, the keyboard shortcut, and the beep.
- **Connection tab:** Wi‑Fi or Bluetooth, and the Pico's firmware version, with whether an update is available. The tasks run right in the tab, with a progress bar and the result underneath:
  - **Update firmware:** asks first, then installs the firmware that came with multiput, while the Pico stays in the dock. If anything goes wrong, the Pico keeps its current firmware.
  - **Change Wi‑Fi network:** a network name and password. The password is sent to the Pico encrypted and never saved on the PC.
  - **Speed test:** measures the current link and says how long a press takes to reach the Pico.
  - **Details:** the Pico's firmware and diagnostics.

- **Look tab:**
  - **Theme:** **Follow Windows** (the default), **Light** or **Dark**. Following Windows also follows it when you switch Windows between light and dark.
  - **Colours:** **Standard**; **Colour-blind safe (blue / orange)**, using Okabe–Ito colours that stay distinguishable with common colour vision deficiencies; or **High contrast**. Any colour can also be changed on its own (**Change**), and **Reset colours** goes back.
  - **Not colour alone:** the tray icon's badge follows the colours too. The letters (C, W, P, F), the thick outline on pressed buttons in the picture, and bold rows carry the same meaning as the colours.

Every change is saved and used at once, with no restart. While the window waits for a press, the console gets no input, so recording a button or combo never reaches the console. The window can stay open while you play, or be closed; multiput keeps running in the tray either way.

**Right-click the icon** for the menu: **Open multiput**, Pause / Resume, Link ▸ Wi‑Fi / Bluetooth, Button mapping (the window's Buttons tab), Update the Pico, Speed test, Pico details (these three open the Connection tab and start there), Open log, and Quit.

While a task has the Pico to itself, the console gets no input and the icon shows **W** ("Busy: updating the Pico"). multiput reconnects by itself when the task ends. The console versions are still there for the command line: `multiput --update`, `--perf-test`, `--pico-status`, `--setup`.

**Prefer a console window?** Use **Start menu → multiput (console window)**. It shows the same messages as text:
```
Sending the first connected controller to multiput.local (192.168.1.50:41234). Ctrl+C or close this window to stop.
Pico session started.
Controller connected: Xbox-compatible controller (slot 0).
```
**Pause the Switch side:** hold **View + Menu** for 1 second, or press **Ctrl+Alt+P** on the keyboard, which works even while a game has focus. You can change the combo, the hold time (down to a single tap) and the shortcut; see [Mapping](#mapping). multiput beeps (low tone), and the Switch sees no buttons pressed until you pause again to resume (high tone). Turn the beep off with `BEEP=OFF`. Your PC game keeps working the whole time, because it reads the controller directly. While a combo is held, its buttons aren't sent to the Switch, so View + Menu doesn't press − and + there.

**Firmware version:** when it connects, multiput shows the Pico's firmware version, and tells you if it's older than multiput and how to update it (normally **multiput update**, with the Pico staying where it is).

**Change the mapping without restarting:** use the multiput window (click the tray icon), or press **M** in the console window (see [Mapping](#mapping)).

To stop, choose **Quit** in the tray menu, or close the console window. You can start multiput before the Pico is plugged in; it keeps looking until it finds it.

If the Pico drops out mid-session, multiput says it lost contact, then that it reconnected, on its own. Meanwhile the PC game keeps working, and the Switch side releases all inputs.

The Pico's LED:
- **Blinking fast:** joining Wi‑Fi. If it never stops, the Wi‑Fi name or password is wrong: run setup again. (Bluetooth still works meanwhile.)
- **Blinking slowly:** waiting for the PC.
- **Solid:** receiving input.
- **Triple blink, repeating:** the firmware was never configured. Run setup instead of copying the generic `.uf2` yourself.

## Security
Every packet is signed with a key that only your PC and your Pico have (HMAC‑SHA256, via BearSSL), so nobody on your network can send inputs to your Switch. Each packet also carries a counter, and the Pico picks a fresh random session value every time it boots, so recorded packets can't be replayed. The full protocol is described in `pico/multiput_pico/protocol.h`.
- **Where things live.** Setup creates the key and keeps it in `%APPDATA%\multiput\multiput.key`. Your Wi‑Fi password is never saved on the PC: setup and updates send it straight to the Pico, which keeps its settings in its own flash.
- **Physical access.** Anyone who can physically take the Pico can read its flash, which includes your Wi‑Fi password and the key. The RP2040 has no secure storage, so encrypting them on the Pico wouldn't help: the decryption key would have to sit right next to them. Treat the Pico like any device that knows your Wi‑Fi password.
- **Updates.** Only your key can update the Pico. An update starts and finishes with signed messages, and the Pico checks a signature over the whole firmware image before installing it. That signature is tied to the Pico's current session, so a recorded update can't be replayed later. A new Wi‑Fi network and password are encrypted with your key before they're sent. An update that fails or is tampered with is discarded, and the Pico keeps its current firmware. Even in the worst case, a USB setup always works: the chip's built-in BOOTSEL mode can't be overwritten.
- **Changing the key:** run setup with `--new-key` (see [Development](docs/development.md)). This re-flashes the Pico with the new key over USB; the key never changes over the air.
- **Not protected against:** someone on the network jamming or dropping packets. The Pico then just releases all inputs.

## Mapping
Buttons map by label by default (Xbox A → Switch A, B → B, X → X, Y → Y). LB/RB → L/R, LT/RT → ZL/ZR, View → −, Menu → +, stick clicks → stick clicks, Xbox button → Home.

**Remapping:** the easiest way is the multiput window: click the tray icon, then use the **Buttons** and **Pause** tabs (see [Use](#use)). In the console window, press **M**. Otherwise, run `multiput --remap` in a terminal. It shows the current mapping and lets you type changes until you press Enter on an empty line. Changes are saved straight away. With **M**, they also take effect immediately; the Switch gets no input while the editor is open. Otherwise they're used the next time multiput starts.

**Prefer pressing to typing?** With the editor open, press the Xbox button you want to change on the controller, then pick what it should send from a numbered list. To record a pause combo, type **P**, hold the combo on the controller, and let go (Esc cancels). The console gets no input while the editor is open.

Changes are `XBOX=SWITCH` pairs, plus `PAUSE=` for the pause combos and the settings below. Put several changes on one line separated by spaces. In `PAUSE=`, join the buttons of a combo with `+`, and list alternative combos with `,`: holding any one of them pauses or resumes, so you can keep one that suits each game. If any change on a line is invalid, none of them are applied.
```
A=B B=A X=Y Y=X      map by position instead of by label
VIEW=CAPTURE         View becomes the Switch's Capture button
LT=NONE              LT does nothing on the Switch
PAUSE=XBOX           pause by holding the Xbox button for 1 s
PAUSE=LB+RB          pause by holding LB + RB for 1 s
PAUSE=VIEW+MENU,XBOX pause by holding either View + Menu or the Xbox button
PAUSE=NONE           turn pausing by buttons off
PAUSE_HOLD=0         pause with a single tap of the combo (or e.g. 0.5 for half a second)
PAUSE_KEY=SHIFT+F12  a different keyboard shortcut (NONE to turn it off)
BEEP=OFF             no beep when pausing or resuming
STICKY=A,LT          A and LT toggle: tap once to hold, tap again to release
TURBO=B              holding B sends 10 presses a second
reset                everything back to the default
```
You can also pass them straight on the command line, e.g. `multiput --remap A=B B=A PAUSE=VIEW+MENU,XBOX`. From a source checkout use `py pc\multiput.py --remap`; for an installed copy without the shortcut, use `"%LOCALAPPDATA%\Programs\multiput\multiput.exe" --remap`.

|            | Names                                                                                      |
| ---------- | ------------------------------------------------------------------------------------------ |
| **Xbox**   | `A` `B` `X` `Y` `LB` `RB` `LT` `RT` `VIEW` `MENU` `LS` `RS` `XBOX`                         |
| **Switch** | `A` `B` `X` `Y` `L` `R` `ZL` `ZR` `MINUS` `PLUS` `LSTICK` `RSTICK` `HOME` `CAPTURE` `NONE` |

**Sticky and turbo** help when holding or repeatedly pressing a button is hard. A sticky button stays held on the Switch until you tap it again. It's released if the controller disconnects, and stays held while paused. A turbo button repeats while you hold it. A button can't be both. Keyboard shortcuts need Ctrl, Alt or Win with a letter or digit, so they don't interfere with typing. F1–F24, Pause, Scroll Lock, Insert, Home, End, Page Up and Page Down also work, with or without modifiers.

The d-pad and sticks always map straight across. Pause combos, sticky and turbo use Xbox (physical) button names, whatever those buttons are remapped to, and a combo's buttons aren't sent to the Switch while it's held. Remapping only affects the Switch; PC games still see the controller as it is.

### The Guide Button (Xbox, PS, and Home buttons)
The Guide button (Xbox, PS, or Home buttons depending on controller) presses "Home" on the console, but the PC sees the same press. Steam may jump to the front, or Xbox Game Bar may open, which breaks your flow. Since multiput only reads the controller, so it can't hide a press from the PC. Two ways to fix it:

**Option 1: stop the PC reacting to the button.** The press then still reaches Home on the console.
- **Steam:** Steam → **Settings** → **Controller** → **Advanced Settings** → turn off **Guide Button Focuses Steam**. This also covers PlayStation and Switch Pro controllers while Steam Input is on.
- **Xbox Game Bar:** Windows **Settings** → **Gaming** → **Xbox Game Bar** → turn off **Allow your controller to open Game Bar**. On Windows 10 it's called **Open Xbox Game Bar using this button on a controller**.

The button then does nothing on the PC. Most games don't use it.

**Option 2: send Home from another button,** if you want the PC to keep its Guide button. Set the Xbox (or PS5 or Home) button to send nothing to the Switch, and give `HOME` to a button you can spare, e.g. `multiput --remap XBOX=NONE VIEW=HOME`, or the same on the multiput window's **Buttons** tab. Press View for the Switch's Home: the PC doesn't react to View. The Xbox button keeps working on the PC and sends nothing to the Switch. View no longer sends − to the Switch.

## Notes
- If no valid input arrives for 250 ms (Wi‑Fi hiccup, multiput closed, controller off), the Pico releases every input, so buttons never get stuck. If the Pico loses Wi‑Fi, it keeps retrying in the background (every 10 s) without disturbing Bluetooth. multiput notices within about 4 s when the Pico stops answering, and reconnects on its own, even if the Pico came back with a new IP address or the Bluetooth link dropped.
- Latency over Wi‑Fi is about 3 ms per button press on a decent 2.4 GHz network ([measurements](docs/performance.md)). Use **Speed test** in the multiput window's Connection tab to check your own setup.

## Wi-Fi or Bluetooth
The Pico listens on both; multiput picks which one to use, and you can switch any time without re-flashing:
```
multiput --link bt      use Bluetooth (remembered from now on)
multiput --link wifi    back to Wi‑Fi
```
- **Wi‑Fi** (default) is the steadiest: measured at about 3 ms per button press, rarely more. The PC and Pico must be on the same network.
- **Bluetooth** needs no network, for example when travelling. It's about as fast typically (about 3.5 ms), but about 1 press in 10 is delayed by over 10 ms, and occasionally by over a frame, so prefer Wi‑Fi for fast games. See [Performance](docs/performance.md) for the measurements and how to test your own setup. First pair **multiput** in Windows under Settings → Bluetooth & devices → Add device, with the Pico powered. multiput finds its COM port by itself, and re-checks it every start in case Windows renumbers it.

The two links share one radio, so the Pico gives way on the one you're not using. While Wi‑Fi carries input, Bluetooth stops accepting connections and stops advertising. While Bluetooth carries input, Wi‑Fi goes into power-save. After switching, the old link is noticed as idle within about 2 seconds, and then the other one is ready.

If you set up the Pico without Wi‑Fi, only Bluetooth is available; run setup again to add Wi‑Fi. Bluetooth pairing uses "Just Works" with no PIN, so anyone nearby can connect while the Pico is listening; the signing is what stops them from sending inputs.

## Building from source
**You need:** Windows with [WSL](https://learn.microsoft.com/windows/wsl/install) (`wsl --install`), Python 3.11+ on Windows, and `gcc`/`g++` in WSL (`sudo apt install build-essential`). Clone the repo onto a **Windows drive** (for example `C:\src\multiput`), so that WSL and Windows build from the same files.

**Build everything** (from a Windows terminal in the repo folder):
```
tools\build.bat
```
This runs three steps and stops at the first failure:
1. **Pico firmware** in WSL → `build\firmware\multiput.uf2` (one firmware for both links). The first run installs `arduino-cli` and the Pico board core (about 500 MB) for you.
2. **Tests** in WSL.
3. **`multiput.exe` and the installer** → `build\installer\multiput-setup-<version>.exe`. The programs themselves are in `build\dist\multiput\`, ready to run. The first run installs Inno Setup with winget. PyInstaller goes in a private venv under `build\`, not your global Python.

Everything the build prints is also saved to `build\logs\build.log`, which is replaced on each run. The full compiler output for the firmware is in `build\logs\firmware.log`; the terminal shows only errors and warnings from multiput's own files.

**Run a single step:**
| Step                                         | Command                                                                                                                                                                                                               |
| -------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Firmware only (WSL)                          | `tools/build_firmware.sh`                                                                                                                                                                                             |
| Tests only (WSL)                             | `tools/run_tests.sh`                                                                                                                                                                                                  |
| Installer only (Windows; needs the firmware) | `tools\build_installer.bat`                                                                                                                                                                                           |
| Run from source without installing (Windows) | `py pc\multiput.py --setup`, then `py pc\multiput.py`, or double-click `multiput.bat`. Bluetooth also needs `py -m pip install pyserial`, and controllers other than Xbox need `py -m pip install pysdl2 pysdl2-dll`. |

**After building:** run `build\installer\multiput-setup-<version>.exe` and follow the [Install steps](#steps), the same as a downloaded install.
- **Changed only PC code?** Reinstall, or close multiput and run it from source (`multiput.bat`).
- **Changed the firmware?** Reflash the Pico with **Set up again (over USB)** in the multiput window's Connection tab (or `multiput --setup`). Your saved key is reused.
- **Sharing your build?** Send only the installer `.exe`, never anything from `%APPDATA%\multiput` (your key) or a `.uf2` made with `--output` (your Wi‑Fi password).

See [Development](docs/development.md) for building from the Arduino IDE, every command-line option, and a file-by-file map.

## Repository
| Folder                | What's in it                                                                                                                                                                                                                                                                                                                            |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pc/`                 | The Windows program (`multiput.exe`); `multiput.py` is the entry point.                                                                                                                                                                                                                                                                 |
| `pico/multiput_pico/` | The Pico W firmware (an Arduino sketch).                                                                                                                                                                                                                                                                                                |
| `tools/`              | Build scripts: `build_firmware.sh` (WSL/Linux) and `build_installer.bat` (Windows).                                                                                                                                                                                                                                                     |
| `tests/`              | Protocol and setup tests.                                                                                                                                                                                                                                                                                                               |
| `docs/`               | [How it works](docs/how-it-works.md): why a Pico W, hardware requirements, and what happens to one button press. [Performance](docs/performance.md): measured Wi‑Fi and Bluetooth delay, and how to test yours. [Development](docs/development.md): command-line options, running from source, building, tests, and a file-by-file map. |
| `build/`              | Everything generated: firmware, exe, installer (git-ignored).                                                                                                                                                                                                                                                                           |

`multiput.bat` in the root runs multiput from source without installing it.

## License
multiput is open source under the [Apache License 2.0](LICENSE). You may use, change and share it, including commercially. **Attribution is required:** if you redistribute multiput, or anything built from it, you must keep the copyright and license notices, mark the files you changed, and include the attribution in [`NOTICE`](NOTICE), as section 4 of the license describes. Each source file starts with its license and copyright line.

The firmware and installer also contain third-party components under their own licenses; see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). In particular, the firmware may only be used on Raspberry Pi hardware such as the Pico W.
