"""Frozen executable entrypoint for the on-demand settings UI."""

from __future__ import annotations

from mystic.ui import run_ui


if __name__ == "__main__":
    raise SystemExit(run_ui())
