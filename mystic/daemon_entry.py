"""Frozen executable entrypoint for the background daemon."""

from __future__ import annotations

from mystic.daemon import run_daemon


if __name__ == "__main__":
    raise SystemExit(run_daemon())
