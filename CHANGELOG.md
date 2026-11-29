# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/); see `docs/development.md` (Versioning and releases) for when each number goes up.

## [Unreleased]

## [0.11.0] - 2026-11-29
### Added
- **Dark mode:** the multiput window and the setup window can be dark, with a dark title bar. **Look** tab → Theme: **Follow Windows** (the default, and it follows Windows switching live), **Light** or **Dark**.
- **Colour schemes,** for the status badge (in the window and the tray icon) and the controller picture. All are checked for contrast in light and dark:
  - **Standard**, today's colours;
  - **Colour-blind safe (blue / orange)**, Okabe–Ito colours;
  - **High contrast**;
  - any role can also get a colour of its own, with **Reset colours** to go back.
- **Clearer tabs:** the selected tab joins the page below, with an accent line along its top, and stands a little taller. Unselected tabs are greyed. In light mode the native tabs used to blend together.
- **Not colour alone:**
  - pressed buttons in the picture also get a thick outline, and a held button's row turns bold;
  - letters on badges and button labels switch to black or white, whichever reads better on the colour.

## [0.10.0] - 2026-11-28
### Added
- **Setup in a window:** the first start shows **Set up multiput** instead of a console wizard, in four steps:
  1. **Connection:** Wi‑Fi (network and password, with **Show**) or Bluetooth only.
  2. **Connect the Pico:** hold BOOTSEL and plug it in. multiput finds it, sets it up, and after 20 s says what to check if it doesn't show up.
  3. **Bluetooth pairing,** if Bluetooth only: a button for Windows' Bluetooth settings, and the COM port found by itself, with a list to pick from as a fallback.
  4. **Done.**
- **Set up again (over USB)** in the window's Connection tab, for a new Pico or a re-flash. It keeps your key and button mapping, and multiput reconnects afterwards.
### Changed
- **Installer:** its last page offers **Start multiput** (setup the first time) instead of **Set up the Pico now** in a console. After an update, multiput simply starts again.
- **Start menu:** the console shortcuts for setup, update, button mapping and the performance test are gone (the window does all of these). **multiput**, **multiput (console window)** and **Uninstall** remain. The command line still has `--setup`, `--update`, `--remap` and `--perf-test`.
- **Messages point to the window:** the ones about updating or re-flashing the Pico now point to the multiput window, not to the removed shortcuts.
- **Uninstalling** offers **Also remove my settings and key** (unticked). It explains that they're kept so a reinstall continues where you left off, because the Pico only works with its key.
- **README:** it explains where multiput keeps the program and your settings and key, and links Raspberry Pi's instructions for wiping a Pico completely.

## [0.9.0] - 2026-11-28
### Added
- **Pico tasks in the window:** the Connection tab runs them itself, with a progress bar and the result, instead of opening console windows.
  - **Update firmware:** asks first, shows the transfer and the restart, and reports the new version.
  - **Change Wi‑Fi network:** a form, with the password hidden as you type. Both values are checked before anything stops.
  - **Speed test:** the current link, with the result in plain words.
  - **Details:** the Pico's diagnostics.
  - **Cancel** gives up while multiput is still looking for the Pico.
- **Firmware line:** the Connection tab shows the Pico's firmware version, and whether this multiput brings a newer one.
### Fixed
- **Wrongly reported update failures:** an update could say it failed, and that the Pico kept its firmware, while the Pico actually installed it. The Pico's "installing" answer was lost or came after the 5 s multiput waited.
  - multiput now waits up to 15 s.
  - Without an answer, it waits for the Pico to come back and checks whether it restarted, so the result it reports is the real one.
  - Task results are also written to the log.
### Changed
- **Tray menu:** **Update the Pico**, **Speed test** (was Performance test) and **Pico details** (was Pico status) open the window's Connection tab and start the task there.
- **While a task runs,** the icon's tooltip says what it's doing, e.g. "Busy: updating the Pico".
- **The log (Open log) is easier to read:** every line has a time, each connection attempt and task starts with a header line, and the messages within a Pico session are indented under the line that started it (`  > `).

## [0.8.1] - 2026-11-28
### Changed
- **The installer is under half the size** (27.7 → 11.5 MB), and multiput starts in about 0.1 s instead of 1.1 s.
  - **Before:** `multiput.exe` (console) and `multiputw.exe` (tray) each carried their own copy of Python, Tk and SDL, and unpacked it to a temporary folder at every start.
  - **Now:** both live in one folder and share a single copy in `_internal\`.
  - **Updating:** installing over an earlier version works as usual.
- **Setup and uninstall close a running multiput first,** after asking. Files in use can't be replaced or removed, so before this an uninstall left `multiputw.exe` and its libraries behind while multiput ran in the tray.

## [0.8.0] - 2026-11-28
### Added
- **The multiput window:** click the tray icon (or choose **Open multiput** in its menu) to see and change everything in one place.
  - **Live view:** the status, the controller in use, a picture of the controller that lights up what you press (buttons, triggers, sticks), and a line saying what reaches the console.
  - **Buttons tab:** a list per button for what it sends, Sticky and Turbo boxes, rows that light up as you press, **Find a button by pressing it**, and **Reset all**.
  - **Pause tab:** record or remove pause combos, the hold time, the keyboard shortcut, and the beep.
  - **Connection tab:** Wi‑Fi or Bluetooth, plus Update the Pico, Speed test, Pico details and Open log.
  - **No restart needed:** every change is saved and used at once. While the window waits for a press, the console gets no input.
  - **Guide button help:** the Buttons tab explains what to do when the Guide button (Xbox, PS or Home) also opens Steam or Game Bar on the PC, with a **How to fix it** link to the README. The console mapping editor shows the same hint.
### Changed
- The tray menu's **Button mapping** opens the window's Buttons tab instead of a console editor. A left click on the icon opens the window; a right click shows the menu.

## [0.7.3] - 2026-11-28
### Fixed
- After the tray restarted its connection, for example after closing the Button mapping window, a PlayStation, Switch Pro or generic controller could stay "not connected" for good. The icon stayed on **W** while the Pico itself was connected. Xbox controllers weren't affected.
  - **Cause:** SDL's controller-detection windows belong to the thread that starts SDL, and Windows removes them when that thread ends. The tray's first connection thread ended at the first restart, so a controller that dropped and came back was never detected again.
  - **Fix:** each connection now shuts SDL down when it ends, and the next one starts it on its own thread.
- If the connection failed to open (for example no Bluetooth port), the keyboard pause shortcut could stay registered, so the next attempt reported it as already in use.

## [0.7.2] - 2026-11-28
### Fixed
- After a few minutes of running, the tray icon stopped answering clicks (no menu), while input still reached the console.
  - **Cause:** SDL's RawInput driver, loaded since 0.7.0 for non-Xbox controllers, leaked about 100 Windows window objects a second, because multiput doesn't pump SDL's events. At Windows' limit of 10,000 per process, the tray menu could no longer be created.
  - **Fix:** SDL now handles controller detection and raw input on its own thread. The console version leaked the same way, without visible symptoms.

## [0.7.1] - 2026-11-19
### Changed
- The author is now credited by the pseudonym **Arsmillis**: in the copyright notices, `NOTICE` (Apache-2.0 attribution), the startup banner and the installer's publisher details.

## [0.7.0] - 2026-11-19
### Added
- PlayStation (DualShock 4, DualSense), Switch Pro and generic controllers, read through SDL 2 (bundled). Xbox controllers stay on XInput.
  - multiput uses the first controller that connects, Xbox controllers first, and keeps it until it disconnects.
  - Every controller uses the Xbox button names in the mapping, by position; Switch Pro buttons map by label, so A presses A on the Switch.
  - A controller whose layout SDL doesn't know is reported once.
### Changed
- The tray's tooltip shows the controller in use on its own line, under the status (e.g. "DualSense Wireless Controller", or "Xbox-compatible controller (slot 0)"), and "multiput" on a line of its own.
- Status messages name the controller: "Controller connected: Xbox-compatible controller (slot 0)." instead of "Controller connected (slot 0)."
- `--controller N` now means "only this Xbox controller", and leaves other controllers out.

## [0.6.0] - 2026-11-18
### Added
- Mapping by pressing buttons: in the mapping editor (tray menu, Start menu, M key, or `multiput --remap`):
  - press a button on the controller to remap it, then pick what it sends from a numbered list (typing changes still works at the same prompt);
  - type **P**, then hold a pause combo on the controller and let go to record it, as another combo or replacing the current ones.

  Buttons already held when the editor opens are ignored until released.
### Changed
- The tray's Button mapping now stops sending to the console while the editor is open (as the M key already did), so buttons pressed to remap them don't reach the console. A pause that was on stays on afterwards, also after Update, Performance test and Pico status.

## [0.5.1] - 2026-11-18
### Fixed
- The tray icon stayed on "W" (busy) after Update the Pico, Performance test or Pico status finished, even once input was reaching the console again.

## [0.5.0] - 2026-11-17
### Added
- multiput runs in the system tray (`multiputw.exe`, opened by the desktop and Start menu shortcuts):
  - **icon:** a letter on a coloured square: **C** green (connected and sending), **W** orange (waiting, reconnecting, or busy), **P** grey (paused), **F** red (failed); hover for details;
  - **notifications** for losing and regaining contact with the Pico, pause and resume, a disconnected controller, and outdated Pico firmware;
  - **menu:** pause, switch link, button mapping (applied as soon as the editor closes), update the Pico, performance test, Pico status, open the log, and quit. Tasks that need the Pico to themselves open in a console window, and the tray reconnects when they finish.

  The console version is still there (Start menu: multiput (console window)). Output from the tray version goes to `%APPDATA%\multiput\multiput.log`.

## [0.4.1] - 2026-11-17
### Changed
- multiput uses the first connected controller, in any of the four XInput slots, instead of always slot 0. If it disconnects, multiput picks the next one it finds. `--controller N` still pins a slot.

## [0.4.0] - 2026-11-17
### Added
- Pause with the keyboard: Ctrl+Alt+P pauses or resumes sending to the console, even while a game has focus. Change it with `PAUSE_KEY=` (e.g. `SHIFT+F12`, or `NONE`).
- Adjustable pause hold time with `PAUSE_HOLD=` (seconds; `0` pauses with a single tap of the combo).
- `BEEP=OFF` silences the pause and resume beep.
- Sticky buttons (`STICKY=A,LT`): tap once to hold the button on the console, tap again to release. For players who can't hold a button down.
- Turbo buttons (`TURBO=B`): while held, the console sees 10 presses a second.
- All of these are set in the mapping editor (M key, Start menu, or `multiput --remap`) and take effect immediately with the M key.

## [0.3.1] - 2026-11-16
### Added
- `multiput --pico-status` shows the Pico's firmware version and diagnostics, such as whether it holds Bluetooth pairing keys and what happened to them at the last update.

### Fixed
- Replies from the Pico over Wi‑Fi longer than 64 bytes were silently dropped on Windows. Until now, every reply fit in 64 bytes.
- A firmware update no longer resets the Pico's Bluetooth pairing. The Pico saves its pairing keys before installing an update and restores them afterwards, so Windows reconnects straight away instead of re-pairing for about a minute. This takes effect for updates *from* 0.3.1 on: updating a 0.3.0 Pico to 0.3.1 still resets the pairing once.

## [0.3.0] - 2026-11-16
### Added
- Over-the-air updates: `multiput --update` (Start menu: multiput update) installs new firmware and can change the Wi‑Fi network while the Pico stays in the dock, over Wi‑Fi or Bluetooth. Updates are signed with your key and checked as a whole before installing, Wi‑Fi details are encrypted, and a failed update leaves the current firmware running.

### Changed
- The Pico keeps its settings in its own flash storage, so updates no longer need the Wi‑Fi password again.
- New flash layout (1 MB firmware, 1 MB storage). Coming from 0.2.0 or earlier, run multiput setup over USB once; after that, updates work in place.

### Fixed
- The firmware version check could wrongly say "0.1.0 or older" after a reconnect: the Pico dropped the version request under its reply rate limit, and multiput only asked once. Version replies now have their own rate limit, and multiput asks again before concluding anything.

## [0.2.0] - 2026-11-16
- `tools/release.sh` to publish or republish a GitHub release (with `--dry-run`).
- The Pico firmware reports its version, and multiput says when the firmware is older (or newer) than itself. Firmware 0.1.0 can't report one, so multiput suggests updating it.

## [0.1.0] - 2026-11-16
First release.

### Added
- Mirror one Xbox (XInput) controller to the PC and a console: the controller stays connected to the PC, and a Pico W in the console's USB port shows up there as a wired HORIPAD S controller. Tested on the Nintendo Switch 2.
- One Pico firmware for Wi‑Fi and Bluetooth; the PC picks the link with `--link`, and the Pico pauses the idle link so they don't compete for the radio.
- Signed input (HMAC-SHA256) with per-boot sessions and replay protection.
- Guided setup that configures and flashes the Pico, remembers the Wi‑Fi name, and auto-detects the Bluetooth COM port.
- Button remapping and pause combos (several alternatives), from setup, the Start menu, `--remap`, or the M key while running.
- Automatic reconnect after Wi‑Fi or Bluetooth drops.
- Performance test (`--perf-test`) measuring both links.
- Windows installer with Start menu and desktop shortcuts.
