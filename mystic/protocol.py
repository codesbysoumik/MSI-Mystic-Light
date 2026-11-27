"""Pure packet builders for the MSI Mystic Light MS-1603 keyboard."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

REPORT_LENGTH = 64
REPORT_ID = 0x02
VID = 0x1462
PID = 0x1603
ZONE_COUNT = 24

MODE = {
    "static": 1,
    "breathing": 2,
    "wave": 4,
    "dance": 5,
    "wheel": 6,
    "bounce": 7,
}
DEFAULTS = {
    "static": (350, 8, 1),
    "breathing": (400, 8, 1),
    "wave": (200, 8, 1),
    "dance": (100, 8, 1),
    "wheel": (200, 5, 1),
    "bounce": (100, 2, 0),
}
RAINBOW = [
    (255, 0, 0),
    (255, 255, 0),
    (0, 255, 0),
    (0, 255, 255),
    (0, 0, 255),
    (255, 0, 255),
    (255, 0, 0),
]


def pad(payload: Iterable[int]) -> bytes:
    """Return a zero-padded 64-byte feature report."""
    raw = bytes(payload)
    if len(raw) > REPORT_LENGTH:
        raise ValueError(f"feature report is {len(raw)} bytes; maximum is {REPORT_LENGTH}")
    return raw + bytes(REPORT_LENGTH - len(raw))


# MSI Center uses 32 FF bytes for the all-zones selector, not a 24-bit mask.
ALL = pad([REPORT_ID, 0x01] + [0xFF] * 32)


def select(mask: int) -> bytes:
    """Build a SELECT report for a 24-bit zone mask."""
    if not isinstance(mask, int) or not 0 <= mask < (1 << ZONE_COUNT):
        raise ValueError(f"zone mask must be a 24-bit non-negative integer: {mask!r}")
    return pad([REPORT_ID, 0x01, mask & 0xFF, (mask >> 8) & 0xFF, (mask >> 16) & 0xFF])


def _rgb(value: Sequence[int]) -> tuple[int, int, int]:
    if len(value) != 3 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in value):
        raise ValueError(f"RGB color must contain three integers from 0 to 255: {value!r}")
    return int(value[0]), int(value[1]), int(value[2])


def make_stops(colors: object, mode: str) -> list[tuple[int, tuple[int, int, int]]]:
    """Convert preset colors to evenly spaced protocol stops."""
    if colors is None or colors == "rainbow":
        colors = RAINBOW
    if not isinstance(colors, (list, tuple)) or not colors:
        raise ValueError("colors must be 'rainbow' or a non-empty list of RGB colors")
    normalized = [_rgb(c) for c in colors]
    if len(normalized) == 1:
        normalized = normalized * 2
    if mode == "breathing" and len(normalized) == 2:
        normalized = normalized + [normalized[0]]
    if len(normalized) > 13:
        raise ValueError("a feature report supports at most 13 color stops")
    n = len(normalized)
    return [(round(100 * k / (n - 1)), color) for k, color in enumerate(normalized)]


def effect_packet(
    mode: int | str,
    speed: int,
    stops: Iterable[tuple[int, Sequence[int]]],
    b7: int,
    direction: int,
) -> bytes:
    """Build an EFFECT report without changing any captured packet byte."""
    if isinstance(mode, str):
        try:
            mode = MODE[mode]
        except KeyError as exc:
            raise ValueError(f"unknown hardware mode: {mode}") from exc
    if not 0 <= int(mode) <= 255:
        raise ValueError("mode must fit in one byte")
    if not 0 <= int(speed) <= 0xFFFF:
        raise ValueError("speed must fit in an unsigned 16-bit value")
    if not 0 <= int(b7) <= 255 or int(direction) not in (0, 1):
        raise ValueError("b7 must fit in one byte and direction must be 0 or 1")
    payload = [REPORT_ID, 0x02, int(mode), int(speed) & 0xFF, int(speed) >> 8, 0x00, 0x32, int(b7), 0x01, int(direction)]
    for pos, color in stops:
        if not 0 <= int(pos) <= 100:
            raise ValueError("color-stop position must be between 0 and 100")
        payload.extend([int(pos), *_rgb(color)])
    return pad(payload)


def hardware_effect_packet(preset: dict) -> bytes:
    mode_name = preset["mode"]
    default_speed, default_b7, default_direction = DEFAULTS[mode_name]
    return effect_packet(
        MODE[mode_name],
        preset.get("speed", default_speed),
        make_stops(preset.get("colors"), mode_name),
        preset.get("b7", default_b7),
        preset.get("direction", default_direction),
    )


def hardware_pair(preset: dict) -> tuple[bytes, bytes]:
    """Return the normal live-layer SELECT/EFFECT pair for a hardware preset."""
    return ALL, hardware_effect_packet(preset)


def save_packet() -> bytes:
    """Build the explicit non-volatile save report.

    This function is intentionally not used by normal apply/effect paths.
    """
    return pad([REPORT_ID, 0xA0])
