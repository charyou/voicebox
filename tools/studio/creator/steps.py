"""Undo steps around the Creator's operations (ADR-0014): a decorator shared by the service and its book operations."""

from __future__ import annotations

import functools
from typing import Any


def _shape(value: Any, depth: int = 0) -> str:
    """The keys of a patch (not its values): edits of the same thing share a shape and join one undo step."""
    if isinstance(value, dict) and depth < 2:
        return ",".join(f"{key}.{_shape(item, depth + 1)}" if isinstance(item, dict) else key for key, item in sorted(value.items()))
    return ""


def recorded(label, *, scope: str = "part", coalesce=None):
    """A user edit that becomes one undo step (``label(self, *args)`` or text; ``coalesce(*args)`` joins repeated
    edits of the same thing; ``scope``: ``part`` (args[1]), ``work`` (the work's own aspects) or ``all``)."""
    def wrap(method):
        @functools.wraps(method)
        def run(self, *args, **kwargs):
            return self._recorded(method, label, scope, coalesce, args, kwargs)
        return run
    return wrap
