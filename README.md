<<<<<<< HEAD
# MSI Mystic Light clean rebuild

This is the modular rebuild described by `NEW_BUILD_SPEC.md`. Phase A contains the core, Phase B adds the Windows daemon lifecycle, Phase C adds Windows Raw Input filtering, and Phase D adds the on-demand settings UI.

## Commands

```powershell
python -m unittest discover -s tests -v
python -m pip install -r requirements.txt
python -m pip install -r requirements-build.txt
python -m mystic list
python -m mystic apply "rainbow wave"
python -m mystic demo "shockwave"
python -m mystic daemon
python -m mystic probe-keys
python -m mystic save-to-keyboard "static pink" --confirm
```

`apply` opens the MSI HID device and therefore requires the real keyboard and `hidapi`. The offline tests use `FakeDevice` and do not touch hardware.

`demo` is for reactive presets only. It injects synthetic hits at `esc`, `q`, `p`, `a`, `space`, and `enter`, one every 0.8 seconds, so Raw Input is not required. Stop it with Ctrl+C.

Normal apply paths send only 64-byte SELECT/EFFECT feature reports. The `02 A0` non-volatile save report is isolated behind an explicit confirmation and a 60-second rate limit; it is not used by `apply` or the daemon lifecycle.

## Phase B and C

`daemon` runs the Windows tray daemon. It registers the hidden `pythonw -m mystic daemon` command under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, loads and applies `last_preset.txt`, retries a missing device every 3 seconds for up to 60 seconds, and re-applies after debounced resume/unlock notifications. The default global hotkey is `ctrl+alt+r` and uses Windows `RegisterHotKey`.

The daemon exposes an authenticated, loopback-only TCP control channel using a random token in `%APPDATA%\MysticLight\control_token`. Supported commands are `apply`, `state`, `reload_presets`, `set_setting`, `list_keyboards`, `save_to_keyboard`, and `quit`.

Phase C uses a Windows message-only Raw Input listener registered for keyboard usage page 1 / usage 6. It resolves each event to a stable device ID, defaults to the measured built-in `\\?\ACPI#MSI0007` family, supports `all` or configured device IDs through the daemon settings, and queues only continuous key positions for the reactive engine. It never logs or stores typed key names or scan codes. `probe-keys` reports stable device IDs and positions and stops with Ctrl+C. If registration fails, reactive daemon presets are disabled with a clear status; there is no unfiltered global-hook fallback. Raw Input can be unavailable while an elevated/admin window has focus because of Windows UIPI.

## Phase D

`python -m mystic ui` opens the separate PySide6 settings process. It connects to the authenticated daemon control channel and provides preset search, apply, duplicate, delete-custom, and per-type editing for hardware, software, zones, and reactive presets. The settings tab provides autostart, grouping, hotkey, reactive-source selection, key calibration with `keymap.json` overrides, and the explicitly confirmed hardware save action. Closing the window exits the UI process; the daemon never imports PySide6.

The settings window uses a presentation-only premium dark control-center layout: a compact left navigation rail, an active-scene hero with a rendered keyboard preview, visual preset cards, a constrained editor with slider/value controls, and a two-column calibration/settings workspace. Built-in presets can be reset individually from the active-scene actions or all at once from Preset management; both actions require confirmation and keep custom presets. Existing controls, validation, confirmations, daemon communication, and preset semantics are unchanged.

Use `python -m mystic demo NAME` when synthetic input is desired without Raw Input.

## Phase E packaging

Phase E uses PyInstaller one-directory builds for the two processes defined by the specification. Install the runtime and build dependencies, then run the checked-in wrapper from the project directory:

```powershell
python -m pip install -r requirements.txt -r requirements-build.txt
.\packaging\build.ps1
```

The verified build creates `dist\mysticd\mysticd.exe` and `dist\mystic-ui\mystic-ui.exe`. Copy each complete output directory when moving the build; do not copy only the executable. In the packaged daemon, the HKCU Run entry points directly to `mysticd.exe`; the tray's Open settings action launches the sibling `mystic-ui.exe`. The packaged binaries were built successfully with PyInstaller 6.22.3 on Windows 11 in this environment, but they were not run against the user's laptop hardware here.

Automated Phase E verification: `python -m compileall -q mystic tests` passed; `python -m unittest discover -s tests -v` passed with 51 tests. The packaging wrapper and both PyInstaller targets also completed successfully. The UI build emits non-fatal warnings for optional Qt SQL driver DLLs that are not used by this application. Laptop-only items still require verification: packaged daemon/UI startup, UI appearance and interactions, built-in versus external Raw Input filtering, sleep/wake behavior, autostart, full zone map accuracy, tray appearance/behavior, actual idle daemon RAM, reactive appearance/speed, and behavior with an elevated/admin window focused.
=======
# MSI-Mystic-Light
>>>>>>> 35cf2924277854b5701cbe51720298037bb12452
