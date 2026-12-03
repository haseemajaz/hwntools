"""Optional accelerated backend hook.

Pure-Python implementations of heavy, side-effect-free functions (entropy, signature scans,
console parsers) look up a same-named function in an optional compiled ``hwntools._native``
extension and use it when present. No such extension ships yet; the hook keeps the public
signatures stable so one can be added later without changing callers.

Set ``HWNTOOLS_NO_NATIVE=1`` to force the pure-Python code paths.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from functools import cache
from typing import Any

__all__ = ["native"]


@cache
def _module() -> Any:
    if os.environ.get("HWNTOOLS_NO_NATIVE"):
        return None
    try:
        return importlib.import_module("hwntools._native")
    except ImportError:
        return None


def native(name: str) -> Callable[..., Any] | None:
    """Return the accelerated implementation of *name*, or ``None``."""
    mod = _module()
    fn = getattr(mod, name, None) if mod is not None else None
    return fn if callable(fn) else None
