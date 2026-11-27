# NEW_BUILD_SPEC: MSI Mystic Light replacement (clean rebuild)

Windows 11, Python 3.11+, MSI Vector 16 HX AI. Read these first, in this order:
1. `MSI_MYSTIC_LIGHT_HANDOFF.md`: protocol, zone layout, hardware facts, decisions.
2. `golden_packets.json`: exact bytes captured from MSI Center. Treat as ground truth.
3. `mystic.py` + `presets.json`: working single-file reference (verified on the user's hardware for hardware effects, grouped zone frames, sweep/ripple/aurora/pulse and the reactive glow/shockwave/big bang/heat effects). Port its logic; do not redesign the math.
4. `rawinput_probe.py`: small Windows Raw Input probe (written but not yet run on hardware).

## 1. Why a rebuild
The previous app (monolithic Qt `ui.py`) is messy, always keeps all of Qt in RAM, does not restore lighting at login, rejects reactive presets and cannot filter which keyboard triggers effects. We now know the protocol and requirements. Build small, modular, testable.

## 2. Product goals (in priority order)
1. Daily driver: after login the keyboard shows the user's last preset with no window open. Tiny idle footprint.
2. Reactive effects (key press glow, shockwave, big bang, heat) that react **only to the laptop's built-in keyboard** (external keyboards must not trigger them; user-configurable).
3. Custom presets: hardware effects, software animations, static per-zone layouts, reactive effects.
4. A settings window that opens on demand and fully exits when closed.
5. Zero accidental writes to the keyboard's permanent memory.

## 3. Hard rules
1. **Never send `02 A0` automatically** (see handoff section 11). Only from an explicit "Save to keyboard" action: confirmation dialog, max one per 60 s, counter in `save_counter.json`, hardware presets only. Add a test that fails if `0xA0` leaves the code path anywhere else.
2. Never change a byte of a golden packet. Protocol functions are pure and covered by golden tests.
3. Only SELECT (`02 01 ...`) and EFFECT (`02 02 ...`) packets in normal use, via `send_feature_report`, 64 bytes.
4. Max 30 fps for software effects. Never send a frame identical to the last sent frame (idle = zero USB traffic).
5. Do not log or store typed keys. The key listener may only compute a position from the key identity and discard it.
6. No network access except a local-only control channel (section 6). No telemetry.
7. Black idle base; `floor` default 0.

## 4. Architecture
Two processes plus a CLI. Keep dependencies small.

- **`mysticd` (daemon, always running):** tray icon (`pystray` + `Pillow`), effect engine, HID device, Raw Input key listener, hotkey, resume handling, local control server, single-instance guard. No Qt in this process.
- **`mystic-ui` (settings window, on demand):** PySide6 (imported lazily, only in this process). Talks to the daemon over the control channel. Closing the window exits the process (frees RAM).
- **CLI (`python -m mystic ...`):** `list`, `apply NAME`, `daemon`, `ui`, `save-to-keyboard NAME` (explicit), `probe-keys`.

### Package layout
```
mystic/
  protocol.py     pure packet builders + constants (SELECT, EFFECT, stops, modes, defaults)
  device.py       HID wrapper: open/close/reopen, lock, send, FakeDevice for tests
  layout.py       zone X/Y, key positions, key_zone, keymap overrides
  effects/        software.py (sweep, ripple, aurora, pulse), reactive.py (glow, shockwave, bigbang, heat)
  presets.py      schema validation, BUILTIN_PRESETS, load/save (atomic), migration, user-preset safety
  engine.py       frame loop: pace, dedupe, grouping, start/stop, error/reconnect
  keys_raw.py     Windows Raw Input listener (ctypes), per-device filtering, VKey/scancode -> key name
  power.py        resume/unlock detection
  hotkey.py       RegisterHotKey based global hotkey (no `keyboard` package)
  control.py      local control channel (server + client)
  daemon.py       tray + wiring
  ui/             PySide6 window (separate process)
  paths.py        data dir (%APPDATA%\MysticLight), settings
tests/            golden protocol tests, engine tests with FakeDevice, presets tests, reactive tests
```
Data files in `%APPDATA%\MysticLight\`: `presets.json`, `settings.json`, `keymap.json`, `last_preset.txt`, `save_counter.json`.

## 5. Behavior requirements

### 5.1 Protocol and device
- Implement from `golden_packets.json`; every golden entry must round-trip.
- Hardware presets: `{type: hardware, mode, colors, speed, b7, direction}` -> select-all packet then effect packet. Modes: static 1, breathing 2, wave 4, dance 5, wheel 6, bounce 7. Bounce ignores colors and zone select. Larger `speed` number = slower.
- Zone frames: group zones with identical color into one SELECT mask (multi-bit masks verified working); setting to disable grouping for debugging.
- Reconnect: on `OSError` retry reopen every 2 s, one status message, one tray notification on reconnect, no dialog spam.

### 5.2 Presets
- Types: `hardware`, `software` (`sweep|ripple|aurora|pulse`), `zones` (24 colors), `reactive` (see 5.4). Strict validation with clear error messages; invalid user preset must **not** stop the app (skip it, report it).
- `BUILTIN_PRESETS`: all presets in `presets.json` accompanying `mystic.py`. On startup add missing built-ins; never overwrite or delete user presets; built-in names are protected from deletion.
- Import the user's old `presets.json` (12 presets incl. user-saved "My static pink") if present: keep user presets, map old built-ins, set legacy built-in `floor` 8/6 to 0 only if unchanged.

### 5.3 Daily-driver behavior (daemon)
- Start at login (HKCU Run key) hidden; connect and apply `last_preset` immediately; if device missing, retry every 3 s for up to 60 s.
- Re-apply the current preset after sleep/wake and session unlock (resume events), debounced.
- Tray menu: preset list (applying never opens a window), Open settings, Cycle, Quit. Real icon (generate one in code).
- Global hotkey (default `ctrl+alt+r`, configurable) cycles presets, implemented with `RegisterHotKey`.
- Single instance: second launch exits (or asks the first to open the settings window).

### 5.4 Reactive effects (port from `mystic.py`)
Styles `glow`, `shockwave`, `bigbang`, `heat`; parameters `colors` ("rainbow" or list), `base` (default [0,0,0]), `radius`, `decay`, `speed`, `width`, `life`, `spread`, `flash`, `fps`. Use the key's continuous (x, y) position (not snapped to a zone). Overrides via `keymap.json`.

### 5.5 Key input: only the laptop keyboard (important)
The old global hook (`keyboard` package) cannot tell keyboards apart: typing on the user's external Bluetooth keyboard lit the laptop keyboard.
- Use Windows **Raw Input** (`RegisterRawInputDevices`, usage page 1 / usage 6, `RIDEV_INPUTSINK`, message-only window, `WM_INPUT`). Each event carries `hDevice`; resolve it to the device path with `GetRawInputDeviceInfoW(RIDI_DEVICENAME)`.
- **Measured on the user's laptop with `rawinput_probe.py` (confirmed):**
  - Built-in keyboard device path: `\\?\ACPI#MSI0007#4&96ed24&0#{884b96c3-56ef-11d1-bc8c-00a0c91...}` (an ACPI device, **not** USB/HID, so there is **no VID/PID** to match; the earlier guess of Sonix `VID_0C45&PID_FEFE` was wrong).
  - External keyboard path: `\\?\HID#{00001812-0000-1000-8000-00805f9b34fb}_Dev_VID&010c4...` (Bluetooth LE HID over GATT).
  - Both report standard scan codes (for example G = vkey 0x47, scan 0x22; H = 0x48 / 0x23; C = 0x43 / 0x2E), so key identity can be taken from scan code + E0 flag, independent of the layout.
- Setting `reactive_source`: `builtin` (default), `all`, or a list of device-id strings. A **device id** is the first two `#`-separated segments of the Raw Input device path (for the built-in keyboard that is `\\?\ACPI#MSI0007`; the instance part after it can change, so never match on it). `builtin` = device id equals `\\?\ACPI#MSI0007`, with a fallback to "any device whose path starts with `\\?\ACPI#`" if that exact id is absent on some unit. Compare case-insensitively. Never hardcode the full path.
- Settings UI helper: "Press a key on the keyboard you want to use" fills the filter.
- Map (scan code, E0 flag) -> the key names used by the layout table (scan codes are standard set-1 on both keyboards); keep a unit-tested table. Keypad keys are distinguished by the NumLock/E0 flag and VKey range.
- Listener thread must not block the engine; events go through a queue. No keystroke content is retained.
- If Raw Input registration fails, disable reactive presets with a clear message (do not fall back to a global hook that cannot filter, unless the setting `reactive_source` is `all`).
- Raw Input may not see keys while an elevated (admin) window has focus because of UIPI; verify and document.

### 5.6 Control channel
- Daemon <-> UI/CLI: loopback only (named pipe or `127.0.0.1` socket) with a random token stored in a per-user file; reject anything else. Commands: `apply`, `state`, `reload_presets`, `set_setting`, `list_keyboards` (recent raw-input devices), `save_to_keyboard` (requires explicit `confirm=true`), `quit`.

### 5.7 Settings window (PySide6, separate process)
- Preset list with search, apply, duplicate, delete (custom only).
- Editors per type: hardware (mode, colors with picker, speed, direction), software, zones (clickable 24-zone map), reactive (style, colors, sliders for all parameters).
- Key calibration: press a key, see name, position and zone; reassign; save `keymap.json`.
- Keyboard source picker (section 5.5), autostart toggle, hotkey field, Save-to-keyboard button (rules in 3.1).
- Look: dark theme; keep it clean and simple, nothing flashy.

## 6. Phases (stop after each phase, report, wait)
- **Phase A: core.** `protocol`, `device` (+ FakeDevice), `presets`, `layout`, software + reactive effects, `engine`, CLI `list/apply`. All golden tests, engine and presets tests green.
- **Phase B: daemon.** tray, autostart, apply-on-launch, resume handling, hotkey, single instance, control channel. Report idle RAM of the daemon.
- **Phase C: Raw Input.** `keys_raw.py`, filtering, `probe-keys` command. Report exactly what you could not test without hardware.
- **Phase D: settings UI.** All editors, calibration, source picker.
- **Phase E: packaging.** PyInstaller (daemon and UI), autostart pointing to the packaged exe, README with setup.

## 7. Acceptance tests (offline, FakeDevice)
1. Every golden effect and select packet matches byte for byte.
2. Never sends `02 A0` during: applying every preset type, running each effect for 2 s, switching presets, resume, reconnect, quit. Save command sends exactly one packet and refuses a second within 60 s.
3. Dedupe: constant frame produces one send burst; changing frame sends again.
4. Grouping: 24 identical colors -> one SELECT/EFFECT pair; 24 distinct -> 24 pairs.
5. Reactive shockwave from the `q` position: peak moves outward with age; all zones black after `life`; `q` and `w` give different frames.
6. Presets: user's old 12-preset file migrates; custom floor preserved; invalid user preset is skipped, app still starts; built-ins re-added after deletion of the file.
7. Apply-on-launch applies last preset exactly once; retries when device missing.
8. Resume event reopens the device and re-applies once.
9. Raw Input filter: using the two real paths above as fixtures (`\\?\ACPI#MSI0007#4&96ed24&0#{884b96c3-...}` and `\\?\HID#{00001812-0000-1000-8000-00805f9b34fb}_Dev_VID&010c4...`), `builtin` creates hits only for the ACPI one, a chosen device id only for that device, `all` for both; a changed instance suffix on the ACPI path still matches `builtin`.
10. Key table: `esc` and `tab` -> zone 0, `a` -> 12, `space` -> 16 (values from `mystic.py`), overrides respected.
11. Control channel rejects wrong token and non-loopback connections.

## 8. Things only the user can verify on the laptop (list them in your final report)
Raw Input filtering with the laptop vs external keyboard; sleep/wake re-apply; autostart; zone map accuracy for every key; tray behavior; idle RAM numbers; reactive look and speed.

## 9. Non-goals
Audio-reactive effects, other MSI models, cloud features, firmware flashing, any write that persists to the keyboard other than the explicit save button.

## 10. Final report format
What was built per phase, test results (counts + names of anything skipped), items from section 8 you could not verify, known issues, idle RAM, and the exact commands to run it.
