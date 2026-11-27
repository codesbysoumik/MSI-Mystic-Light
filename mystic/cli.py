"""Command-line entry points for the modular rebuild."""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable

from .device import MysticDevice
from .engine import Engine
from .control import ControlClient
from .daemon import run_daemon
from .keys_raw import RawInputListener
from .layout import key_pos
from .paths import control_endpoint_path, control_token_path, data_dir, presets_path
from .presets import PresetStore

DEMO_KEYS = ("esc", "q", "p", "a", "space", "enter")
DEMO_INTERVAL = 0.8
REACTIVE_APPLY_MESSAGE = (
    "Reactive preset applied, but no key source is connected yet; "
    "Raw Input will be added in Phase C."
)


def is_reactive(preset: dict) -> bool:
    return preset.get("type") == "reactive" or preset.get("effect") == "reactive"


def demo_positions() -> list[tuple[str, tuple[float, float]]]:
    """Return the six synthetic key positions used by the offline-input demo."""
    return [(name, key_pos(name)) for name in DEMO_KEYS if key_pos(name) is not None]


def run_demo(
    preset: dict,
    *,
    device_factory=MysticDevice,
    engine_factory=Engine,
    sleep_fn: Callable[[float], None] = time.sleep,
    output: Callable[[str], None] = print,
    max_hits: int | None = None,
) -> int:
    """Run a reactive preset with synthetic positions instead of Raw Input."""
    if not is_reactive(preset):
        output("demo requires a reactive preset")
        return 2
    device = device_factory()
    engine = engine_factory(device)
    positions = demo_positions()
    try:
        device.open()
        engine.apply(preset)
        output("Synthetic reactive demo running; press Ctrl+C to stop.")
        hit = 0
        while max_hits is None or hit < max_hits:
            name, (x, y) = positions[hit % len(positions)]
            engine.add_reactive_hit(x, y)
            output(f"synthetic key hit: {name}")
            hit += 1
            sleep_fn(DEMO_INTERVAL)
        return 0
    except KeyboardInterrupt:
        return 130
    finally:
        engine.halt()
        device.close()


def run_probe(*, listener_factory=RawInputListener, output: Callable[[str], None] = print) -> int:
    """Listen for Raw Input and report positions without retaining key identity."""
    listener = listener_factory(source="all", keymap={}, on_position=lambda x, y: output(f"key position: {x:.4f}, {y:.4f}"), status=output)
    if not listener.start():
        output(f"Raw Input probe unavailable: {listener.error or 'registration failed'}")
        return 1
    output("Listening for Raw Input positions; press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.25)
    except KeyboardInterrupt:
        return 130
    finally:
        listener.stop()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m mystic")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list validated presets")
    apply = sub.add_parser("apply", help="apply a named preset")
    apply.add_argument("name")
    demo = sub.add_parser("demo", help="apply a reactive preset with synthetic key hits")
    demo.add_argument("name")
    sub.add_parser("daemon", help="run the background daemon")
    save = sub.add_parser("save-to-keyboard", help="explicitly save a hardware preset to keyboard memory")
    save.add_argument("name")
    save.add_argument("--confirm", action="store_true", help="confirm the non-volatile keyboard write")
    sub.add_parser("ui", help="open the settings window")
    sub.add_parser("probe-keys", help="probe keyboards (implemented in Phase C)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "daemon":
        return run_daemon()
    if args.command == "ui":
        from .ui import run_ui

        try:
            return run_ui()
        except ImportError as exc:
            print(f"settings UI requires PySide6: {exc}", file=sys.stderr)
            return 1
    if args.command == "probe-keys":
        return run_probe()
    store = PresetStore(presets_path())
    presets = store.load()
    for error in store.errors:
        print(f"warning: {error}", file=sys.stderr)
    if args.command == "list":
        print("\n".join(presets))
        return 0
    if args.command == "save-to-keyboard":
        if not args.confirm:
            print("Refusing keyboard memory write: rerun with --confirm", file=sys.stderr)
            return 2
        client = ControlClient(control_token_path(), control_endpoint_path())
        try:
            print(client.request("save_to_keyboard", {"name": args.name, "confirm": True}))
            return 0
        except Exception as exc:
            print(f"save-to-keyboard failed: {exc}", file=sys.stderr)
            return 1
    if args.name not in presets:
        print(f"unknown preset: {args.name}", file=sys.stderr)
        return 2
    if args.command == "demo":
        return run_demo(presets[args.name])
    device = MysticDevice()
    engine = Engine(device)
    try:
        if is_reactive(presets[args.name]):
            print(REACTIVE_APPLY_MESSAGE)
        device.open()
        engine.apply(presets[args.name])
        if engine.running:
            engine._thread.join()
        return 0
    except KeyboardInterrupt:
        return 130
    finally:
        engine.halt()
        device.close()
