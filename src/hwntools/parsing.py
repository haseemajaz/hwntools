"""Pure parsers for device console output.

Everything here takes plain ``bytes``/``str`` and returns plain Python types, with no I/O, so
an accelerated implementation can be swapped in later without touching callers.
"""

from __future__ import annotations

import re

from ._backend import native
from .exceptions import ParseError

__all__ = ["parse_env", "parse_md_b"]

_MD_LINE = re.compile(rb"^\s*([0-9a-fA-F]{8,16}):((?: [0-9a-fA-F]{2})+)")


def parse_md_b(text: bytes | str, start: int, length: int) -> bytes:
    """Parse U-Boot ``md.b`` output into bytes.

    Validates that line addresses are contiguous from *start* and that exactly *length* bytes
    are present. The ASCII column is ignored even when it contains hex-looking text, because
    only as many hex tokens as expected for each line are consumed.

    Raises :class:`~hwntools.exceptions.ParseError` on gaps, garbage or short output.
    """
    if isinstance(text, str):
        text = text.encode("latin-1")
    fast = native("parse_md_b")
    if fast is not None:  # pragma: no cover - no native backend shipped yet
        return bytes(fast(text, start, length))
    out = bytearray()
    expected_addr = start
    for raw in text.splitlines():
        m = _MD_LINE.match(raw)
        if not m:
            continue
        addr = int(m.group(1), 16)
        if addr != expected_addr:
            if addr < expected_addr and len(out) == length:
                break
            raise ParseError(f"md.b address jump: expected {expected_addr:#x}, got {addr:#x}")
        want = min(16, length - len(out))
        if want <= 0:
            break
        tokens = m.group(2).split()
        if len(tokens) < want:
            raise ParseError(f"md.b line at {addr:#x} has {len(tokens)} bytes, expected {want}")
        out += bytes(int(t, 16) for t in tokens[:want])
        expected_addr += want
        if len(out) >= length:
            break
    if len(out) != length:
        raise ParseError(f"md.b output has {len(out)} bytes, expected {length}")
    return bytes(out)


def parse_env(text: bytes | str) -> dict[str, str]:
    """Parse ``printenv`` output into a dict (ignores the trailing size line and errors)."""
    if isinstance(text, bytes):
        text = text.decode("latin-1")
    fast = native("parse_env")
    if fast is not None:  # pragma: no cover - no native backend shipped yet
        return dict(fast(text))
    env: dict[str, str] = {}
    for line in text.splitlines():
        line = line.rstrip("\r")
        if not line or line.startswith(("Environment size", "## ")) or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if not key or " " in key:
            continue
        env[key] = value
    return env
