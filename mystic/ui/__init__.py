"""On-demand settings UI entry point.

PySide6 is intentionally imported only when :func:`run_ui` is called.  The
daemon process must not load Qt or keep its memory footprint.
"""

from __future__ import annotations


def run_ui(*, root=None, client_factory=None) -> int:
    from .app import run_ui as _run_ui

    return _run_ui(root=root, client_factory=client_factory)


__all__ = ["run_ui"]
