"""Exception hierarchy used across hwntools."""

from __future__ import annotations

__all__ = [
    "HwnError",
    "HwnTimeoutError",
    "ParseError",
    "SafetyError",
    "ToolNotFoundError",
]


class HwnError(Exception):
    """Base class for every error raised by hwntools."""


class HwnTimeoutError(HwnError, TimeoutError):
    """An expected response did not arrive in time."""


class ParseError(HwnError, ValueError):
    """Device output could not be parsed."""


class SafetyError(HwnError):
    """A destructive operation was requested without ``force=True``."""


class ToolNotFoundError(HwnError, FileNotFoundError):
    """A required external program (flashrom, binwalk, ...) is not on PATH."""
