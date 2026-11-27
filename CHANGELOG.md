# Changelog

## 2026-10-21 — Built-in preset reset

- Added confirmed `Reset to default` for the selected built-in preset and `Reset all built-in presets` under Preset management.
- Resets remove only saved built-in overrides and reload the canonical factory definitions, preserving custom presets and nested default data through deep copies.
- Resetting the selected built-in reloads the daemon preset set and reapplies it through the existing apply path; malformed saved data is reported without being overwritten.
- Added regression coverage for full-field restoration, isolation between presets, custom-preset preservation, reload persistence, and repeated reset cycles. The complete suite passes: 54 tests.

## 2026-10-21 — UI presentation redesign

- Reworked the existing PySide6 composition around a compact navigation rail, active-scene hero, rendered keyboard preview, visual preset-card gallery, and constrained fine-tuning panel.
- Reworked Calibration & Settings into a two-column daemon/calibration workspace with a second keyboard preview; retained the existing keyboard-memory confirmation strip.
- Added compact slider/value parameter controls and preserved all existing action handlers, validation, daemon communication, and safety protections.
- Kept the dark navy/charcoal visual system, restrained purple/blue accents, readable control sizing, and focused hover/selected/disabled states.
- Automated verification after the redesign: `python -m compileall -q mystic tests` passed and the complete suite passed with 51 tests. Packaged executables were rebuilt successfully; packaged runtime and laptop UI interaction remain verification items.

## 2026-10-21 — Phase E packaging

- Added PyInstaller one-directory specifications for `mysticd.exe` and `mystic-ui.exe`.
- Added frozen entrypoints, bundled `presets.json`, and a PowerShell build wrapper at `packaging\build.ps1`.
- Updated HKCU Run autostart to point directly to the frozen daemon executable and packaged tray settings action to launch the sibling UI executable.
- Added `requirements-build.txt` with the PyInstaller build dependency.
- Added packaging regression tests. The complete suite passes: 51 tests.
- Verified both packaged build targets and the wrapper on Windows 11 with PyInstaller 6.22.3. The UI build reported non-fatal warnings for optional Qt SQL driver DLLs.
- Packaged runtime behavior and hardware interaction remain laptop verification items.

## 2026-10-21 — Phase D settings UI

- Added the separate, on-demand PySide6 settings process; the daemon still does not import Qt.
- Added preset search, apply, duplicate, custom delete, and validated editors for hardware, software, 24-zone, and reactive presets.
- Added color pickers, reactive style parameters, zone color map controls, and preservation of the black idle base/floor defaults.
- Added key calibration with position/zone display and atomic `keymap.json` overrides.
- Added reactive source selection, source-key capture, autostart, group-mask, hotkey settings, and the explicit confirmation flow for keyboard memory saves through the authenticated daemon channel.
- Added Qt-free UI persistence and lazy-import regression tests. The complete offline suite passes: 47 tests.
- No packaging or Phase E work was added. UI behavior and hardware-dependent interactions remain laptop verification items.

## 2026-10-21 — Phase C Raw Input

- Added the Windows Raw Input listener using a message-only window, keyboard usage page 1 / usage 6, `RIDEV_INPUTSINK`, and `WM_INPUT`.
- Added stable device-ID filtering for the built-in `\\?\ACPI#MSI0007` family, `all`, and configured device-ID lists; full instance paths are never hardcoded.
- Added standard scan-code/E0/VKey mapping, keypad handling, keymap overrides, position-only queueing, recent device IDs, and daemon integration.
- Added `python -m mystic probe-keys`; it reports stable device IDs and positions without retaining typed key identity.
- Reactive daemon presets now require a working Raw Input source and report a clear disabled status when registration is unavailable.
- Added Phase C regression tests. The complete offline suite passes: 43 tests.
- Laptop-only verification remains outstanding for actual built-in/external filtering, elevated-window UIPI behavior, reactive appearance, zone accuracy, sleep/wake, autostart, tray behavior, and idle RAM.

## 2026-10-21 — Phase B daemon

- Added the Windows daemon lifecycle with lazy tray icon creation and a generated icon.
- Added HKCU Run autostart using `pythonw -m mystic daemon` when available.
- Added last-preset startup apply, 3-second device retry for up to 60 seconds, and debounced resume/unlock reapply.
- Added `RegisterHotKey` global hotkey support with configurable `ctrl+alt+r` default.
- Added named-mutex single-instance protection.
- Added the authenticated loopback-only control channel with token file and all Phase B commands.
- Added daemon process working-set measurement support.
- Added Phase B tests; 35 tests pass offline.
- Fixed pystray menu actions to use supported `(icon, menu_item)` callbacks with correct preset binding.
- Fixed `DefWindowProcW` and window-procedure declarations for pointer-sized Windows parameters.
- No Raw Input, settings UI, or packaging was added.

## 2026-10-21 — Phase A core

- Added a new modular `mystic/` package for the clean rebuild.
- Added pure SELECT/EFFECT protocol builders and golden packet tests.
- Added HID and `FakeDevice` boundaries with grouped and ungrouped zone writes.
- Added explicit, confirmed, rate-limited save-to-keyboard handling; normal apply paths never send `02 A0`.
- Ported the verified software and reactive effect math.
- Added strict preset validation, built-in merging, invalid-user-preset skipping, atomic save, and built-in deletion protection.
- Added the 24-zone layout and acceptance key mappings.
- Added the capped, deduplicating Phase A engine and `python -m mystic list/apply` CLI.
- Offline verification: 18 tests passed with `python -m unittest discover -s tests -v`.
- Added `python -m mystic demo NAME` for synthetic reactive hits at six keyboard positions every 0.8 seconds.
- Reactive `apply` now reports that no key source is connected until the Raw Input phase.
- Added CLI/demo tests; Phase B was not started.
- No daemon, Raw Input listener, settings UI, packaging, or hardware-dependent verification was performed in Phase A.
