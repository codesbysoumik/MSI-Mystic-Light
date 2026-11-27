# MSI Vector Mystic Light: custom controller (handoff doc)

Paste this whole file into a new chat to continue exactly where we stopped. Any LLM should be able to pick up from here.

## 1. Goal
Replace MSI Center's lighting app (user says it is bloated and bad) with our own from-scratch Python app for the **24-zone RGB keyboard** of an **MSI Vector 16 HX AI** (Windows). Priorities: custom presets and effects, low RAM, tray app. OpenRGB and SignalRGB do not support this laptop yet. MSI Center can stay installed and running; the HID device opens fine alongside it.

User: Soumik, CS undergrad. Style: casual, uses "bro", wants direct recommendations, no hedging, no heavy formatting. He runs code in PyCharm (venv at `D:\pythonProject\JupyterProject\PythonProject\MSICenterAlterantive`), Python 3.13-ish, `pip install hidapi`.

## 2. Device facts
- HID device: **"MysticLight MS-1603"**, VID `0x1462`, PID `0x1603`, usage page `0xFF`, interface 0.
- Opens with `hid.device().open(0x1462, 0x1603)`. MSI Center does not lock it.
- Everything is sent with `send_feature_report` as **64-byte** feature reports, **report ID `0x02`** (byte 0 of what we pass).
- Reading any feature report ID returns the same idle blob `02 a0 00 ... 5a`; reads reveal nothing about colors.
- Other HID devices on the machine (ignore): Sonix keyboard `0x0c45:0xfefe` (typing only), Razer DeathAdder V2 Mini, ITE touchpad, etc.
- Windows captures used USBPcapCMD on **hub 2** (`\\.\USBPcap2`), Wireshark portable did not see USBPcap interfaces. Saved to `C:\Program Files\USBPcap\*.pcap`, dumped with tshark:
  `tshark.exe -r file.pcap -Y "usbhid.setup.bRequest == 0x09" -T fields -e frame.number -e frame.time_relative -e usb.data_fragment -e usb.capdata > out.txt`
  (setup bytes in raw captures: `21 09 01 03 00 00 40 00` = SET_REPORT, feature, report ID 1 in the setup but the data starts with `02`).

## 3. Protocol (decoded from MSI Center captures)
All packets are 64 bytes, zero padded. Two packet types, sent as a pair:

### 3.1 SELECT (which zones the next effect packet applies to)
```
02 01 [m0] [m1] [m2] 00 00 ...        24-bit mask, bit n = zone n  (m0 = bits 0-7)
```
- All zones = `02 01` followed by 32 bytes of `ff` (what MSI Center sends).
- Single zone: only that bit set (MSI Center only ever sent single bits or all-ones).
- **Multi-bit masks are untested on this board** (see open issues).

### 3.2 EFFECT
```
idx: 0  1  2     3       4       5   6   7   8   9    10..
     02 02 MODE  SPD_LO  SPD_HI  00  32  B7  01  DIR  [pos R G B] x N
```
- `MODE`: `01` static, `02` breathing, `04` wave, `05` dance, `06` wheel, `07` bounce. `03` unknown (not captured).
- `SPD_LO/HI`: 16-bit little-endian value. **Bigger = slower.** Known: breathing 400 fast / 600 medium / 800 slow. Captured "fast" values: wave 200, wheel 200, dance 100. Static MSI Center value 350 (`5e 01`). Each mode may have its own scale.
- `B7`: static 8, breathing 8, wave 8, dance 8, wheel 5, bounce 2. Only known meaning: **in bounce it is the bounce size** (0 = nothing lit, 1 = tiny, 2 to 4 = wider). Meaning in other modes unknown.
- `DIR` (byte 9): wave `01` = left to right, `00` = right to left. Wheel `01` = anticlockwise, `00` = clockwise. Static, breathing and dance used `01`; bounce used `00`.
- Color stops: `pos` is 0 to 100 (hex `00`..`64`), then R, G, B. Evenly spaced. Up to 13 stops fit in the packet (not verified past 7).
  - Static one color: `00 RGB`, `64 RGB`.
  - Rainbow (7 stops): red 00, yellow 11, green 21, cyan 32, blue 43, magenta 53, red 64.
  - Breathing: A at 00, B at 32 (50%), A at 64.
- **Bounce ignores the stops and the zone mask.** It is a global firmware effect; MSI Center only exposes speed for it. The captured bounce packet has black stops.
- No commit/apply packet needed; the effect applies immediately.
- MSI Center also sends `01 a0 00...` at the start and `02 a0 00...` at the end of a session. Not needed so far.
- One dance capture began with a reset-looking packet `02 02 00 00 ...` (all zeros after the header) before the real effect.

### 3.3 Verified raw packets (hex, trailing zeros removed)
```
wave R->L:    0202 04 c800 00 32 08 01 00  00ff0000 11ffff00 2100ff00 3200ffff 430000ff 53ff00ff 64ff0000
wave L->R:    same with DIR = 01
wheel CW:     0202 06 c800 00 32 05 01 00  <rainbow>           (ACW: DIR = 01)
dance:        0202 05 6400 00 32 08 01 01  <rainbow>
breath fast:  0202 02 9001 00 32 08 01 01  0000ff00 32ff0000 6400ff00    (green,red,green)
breath med:   0202 02 5802 00 32 08 01 01  (same stops)
breath slow:  0202 02 2003 00 32 08 01 01  (same stops)
bounce:       0202 07 6400 00 32 02 01 00  00000000 64000000
static red:   0202 01 5e01 00 32 08 01 01  00ff0000 64ff0000
```
The app's `effect_packet()` was replayed against these captures offline and reproduces them byte for byte (wave, wheel, dance, breathing x3, bounce).

## 4. Zone layout
24 zones in **two tiers**, bit order = left to right, top tier first:
- **Top tier: zones 0 to 10** (tall blocks covering the Esc/F-row, number row, Tab/QWERTY row). Zone 0 = Esc, `, Tab, Q area (far left).
- **Bottom tier: zones 11 to 23** (Caps/A, Shift/Z, Ctrl row blocks, then numpad/arrow area on the right).
- MSI Center's zone map picture matched this. X positions below are eyeballed from that picture (0 = far left, 1 = far right):
```
TOP = [0.04, 0.11, 0.21, 0.33, 0.45, 0.565, 0.69, 0.80, 0.877, 0.927, 0.975]
BOT = [0.04, 0.10, 0.16, 0.22, 0.29, 0.39, 0.51, 0.63, 0.735, 0.82, 0.877, 0.924, 0.975]
Y   = 0.0 for zones 0-10, 1.0 for zones 11-23
```
- A 6-column grid was tried first and was wrong (made left/right splits look mixed).

## 5. Hardware quirk: light bleed
Lighting zone 0 alone also lights zone 11 (dimmer than zone 0), and zones 1 and 12 faintly. This happens **in MSI Center's own custom mode too**, so it is not a packet bug. Tested: it scales with brightness (zone 11 dims as zone 0 dims; at level 24 it is barely visible). It is not visible in bounce ball (user: maybe because it moves fast, unconfirmed). Workaround in the app: `floor` (raises the black level so neighbors are already glowing).

## 6. Files (delivered in the previous chat)
- `mystic.py`: everything in one file.
  - `effect_packet`, `make_stops`, `select`, `ALL`, `pad`: protocol helpers.
  - `Keyboard`: opens device, `hardware(preset)`, `set_zones(24 rgb colors)` (groups zones with identical colors into one mask unless `group_masks=False`).
  - `EFFECTS`: software effects `sweep`, `ripple`, `aurora`, `pulse`. Signature `fx(i, t, p) -> (r, g, b)`.
  - Reactive styles (`"effect":"reactive"`, `"style":"glow|shockwave|bigbang|heat"`): glow = local fade; shockwave = ring expanding from the pressed key across the board; bigbang = shockwave + white flash, color shifts with distance; heat = additive long-decay typing heatmap. Uses the key's continuous position (`key_pos`) instead of snapping to a zone, which makes the 24 zones look smoother. Params: `speed`, `width`, `life`, `radius`, `decay`, `spread`, `flash`, `base`.
  - `Reactive` + `key_zone()`: key-press effect. Global key hook (`keyboard` lib) maps each key to the nearest zone (positions estimated from the zone map; arrows and right shift are overridden by hand), lights it plus neighbours and fades. Fix wrong keys with `keymap.json` (`{"key name": zone}`); `python mystic.py keys` prints key -> zone. Software frames are only sent when they change, so idle = no USB traffic.
  - `Engine`: runs a software preset in a thread at `fps` (default 20), reopens the device on `OSError`.
  - `tray()`: pystray menu + global hotkey `ctrl+alt+r` (via `keyboard`) to cycle presets; remembers last preset in `last_preset.txt`.
  - CLI: `python mystic.py list | "<preset name>" | tray`.
- `presets.json`: two preset types.
  - `{"type":"hardware","mode":"wave|wheel|dance|breathing|bounce|static","colors":"rainbow"|[[r,g,b],...],"speed":N,"direction":0|1}`
  - `{"type":"software","effect":"sweep|ripple|aurora|pulse","colors":[...],"speed":x,"fps":20,"floor":8}`
- Install: `pip install hidapi pystray pillow keyboard`.

## 7. Status
**Done and confirmed on the real keyboard:** device found and opened; static color on all zones; per-zone single colors; all 24 zones controllable one at a time; bounce replay works; byte3/byte7 experiments on bounce (byte7 = size).
**Done but only verified offline:** the full `mystic.py` app (packets match captures byte for byte). The user had **not yet run `mystic.py` on the keyboard** when this doc was written.

## 8. Open issues and unknowns
1. **Multi-bit mask grouping** in `set_zones` is unconfirmed. If software effects show wrong zones, use `Keyboard(group_masks=False)` (one packet pair per zone, ~48 packets per frame, about 30 ms).
2. **Flash wear unknown:** not known whether effect packets write to non-volatile storage. We saw no separate 'save' packet; MSI Center's captures were one-shot bursts, not streaming, so 'MSI Center does the same' is NOT established. Planned test: set a distinct static color from our script, fully shut down (not sleep/restart), and look at the keyboard on the BIOS/MSI logo screen before Windows loads; if it keeps our color, writes probably persist (wear risk); if it resets to default, writes are RAM-only. The app already sends frames only when they change.
3. **Mode `03`** and any other modes MSI Center offers (not yet captured).
4. **Meaning of B7** outside bounce; stop-count limits; speed scales for wave/wheel/dance beyond the "fast" value.
5. **Bounce speed byte:** the bounce speed encoding was not decoded (eyeball test gave inconsistent results; MSI Center only exposes speed for it). Capture slow vs fast bounce to diff.
6. MSI Center may re-apply its own profile on wake, restart or Fn keys. Possible fix: re-send the current preset on resume.
7. The zone 0/11 bleed (see section 5) cannot be removed from software.

## 9. Method that worked (reuse for new modes)
One variable per capture. USBPcapCMD hub 2, start, wait 2 s, change a single setting in MSI Center, apply once, wait 2 s, stop. Dump with tshark, diff the `0202...` packets, replay from Python. Pure colors (red/green/blue) and 2-color setups make the bytes obvious.

## 10. Next steps (suggested order)
1. Run `python mystic.py "rainbow wave"`, then `aurora`, `ripple`, `sweep`; report anything wrong (zones, lag, flicker).
2. Confirm or fix multi-bit masks (item 1) and check long-run behavior (item 2).
3. Settings UI (color picker, custom preset editor, speed sliders), then autostart on login.
4. Re-apply on wake/MSI Center takeover.
5. Capture remaining MSI Center modes and bounce speed; add them to `DEFAULTS`/`MODE`.
6. Optional: audio-reactive and per-key-press effects as software presets.

## 11. Updates after the first version of this document
- **`02 A0` = save to the keyboard's non-volatile memory (CONFIRMED by the user).** Without it, anything we send (SELECT/EFFECT) is live only and reverts to MSI Center's saved preset at shutdown/restart. After sending `02 a0` (64 bytes, rest zeros) once, the color survived shutdown and reboot. Decision: the app runs on the live layer only and never sends `02 a0` automatically; at most an explicit, rate-limited "Save to keyboard" button. Streaming frames are live-layer writes (very unlikely to wear storage; not strictly provable without the datasheet).
- **Multi-bit masks work** in practice: the user ran sweep/ripple/aurora with grouped masks and they looked right.
- **Reactive effects use a global key hook that cannot tell keyboards apart**: typing on the user's external keyboard (a Bluetooth keyboard) also lights the laptop keyboard. Fix = Windows Raw Input (per-device handle) filtered to the laptop's built-in keyboard. **Measured with `rawinput_probe.py`:** the built-in keyboard is the ACPI device `\\?\ACPI#MSI0007#4&96ed24&0#{884b96c3-...}` (no VID/PID); the external Bluetooth keyboard is `\\?\HID#{00001812-0000-1000-8000-00805f9b34fb}_Dev_VID&010c4...`. Both give standard scan codes. (The Sonix `0C45:FEFE` HID entries seen earlier are not what reports the laptop's key presses.)
- Black idle base is preferred for reactive effects (a dim base looks bad); `floor` should default to 0.
- A second app (PySide6, `mystic_core.py` + `ui.py` from ChatGPT) exists but is monolithic ("messy" per the user), has no reactive effects, does not apply the last preset at launch, and its validator rejects our reactive presets. Decision pending: rebuild from scratch with the new spec (`NEW_BUILD_SPEC.md`) using `golden_packets.json` as ground truth.
