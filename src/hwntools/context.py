"""Global, thread-local-free configuration object, modelled after pwntools' ``context``.

Example::

    from hwntools import context
    context.log_level = "debug"
    context.timeout = 5
    with context.local(endian="big"):
        ...
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field, fields, replace
from typing import Any, Literal

__all__ = ["Context", "SerialDefaults", "context"]

Endian = Literal["little", "big"]

_LEVELS: dict[str, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warn": logging.WARNING,
    "warning": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
    "silent": logging.CRITICAL + 10,
}

_ARCHES: dict[str, tuple[int, Endian]] = {
    "arm": (32, "little"),
    "thumb": (32, "little"),
    "aarch64": (64, "little"),
    "arm64": (64, "little"),
    "mips": (32, "big"),
    "mipsel": (32, "little"),
    "mips64": (64, "big"),
    "mips64el": (64, "little"),
    "riscv32": (32, "little"),
    "riscv64": (64, "little"),
    "i386": (32, "little"),
    "amd64": (64, "little"),
    "x86_64": (64, "little"),
    "powerpc": (32, "big"),
    "xtensa": (32, "little"),
}


@dataclass
class SerialDefaults:
    """Default line settings used by :func:`hwntools.serial` when not given explicitly."""

    baudrate: int = 115200
    bytesize: int = 8
    parity: str = "N"
    stopbits: float = 1
    xonxoff: bool = False
    rtscts: bool = False


@dataclass
class Context:
    """Process-wide settings. Use the module level :data:`context` instance."""

    timeout: float = 10.0
    tool_timeout: float = 600.0
    newline: bytes = b"\n"
    arch: str = "arm"
    bits: int = 32
    endian: Endian = "little"
    serial: SerialDefaults = field(default_factory=SerialDefaults)
    _log_level: int = logging.INFO

    # ----------------------------------------------------------------- log level
    @property
    def log_level(self) -> int:
        """Current log level as an int (``logging.INFO`` etc.).

        Assign either an int or one of ``debug``, ``info``, ``warn``, ``error``, ``silent``.
        """
        return self._log_level

    @log_level.setter
    def log_level(self, value: int | str) -> None:
        if isinstance(value, str):
            try:
                value = _LEVELS[value.lower()]
            except KeyError:
                raise ValueError(f"unknown log level {value!r}") from None
        self._log_level = int(value)

    # ----------------------------------------------------------------- arch
    def set_arch(self, arch: str) -> None:
        """Set ``arch`` and derive ``bits``/``endian`` from it."""
        try:
            bits, endian = _ARCHES[arch.lower()]
        except KeyError:
            raise ValueError(
                f"unknown arch {arch!r}; known: {', '.join(sorted(_ARCHES))}"
            ) from None
        self.arch = arch.lower()
        self.bits = bits
        self.endian = endian

    @property
    def word_size(self) -> int:
        """Word size in bytes (``bits // 8``)."""
        return self.bits // 8

    # ----------------------------------------------------------------- updates
    def update(self, **kwargs: Any) -> None:
        """Set several attributes at once. ``arch`` also updates ``bits``/``endian``."""
        if "arch" in kwargs:
            self.set_arch(kwargs.pop("arch"))
        for key, value in kwargs.items():
            if key == "log_level":
                self.log_level = value
                continue
            if key.startswith("_") or not hasattr(self, key):
                raise AttributeError(f"context has no setting {key!r}")
            if key == "endian" and value not in ("little", "big"):
                raise ValueError("endian must be 'little' or 'big'")
            setattr(self, key, value)

    @contextlib.contextmanager
    def local(self, **kwargs: Any) -> Iterator[Context]:
        """Temporarily override settings inside a ``with`` block."""
        saved = {f.name: getattr(self, f.name) for f in fields(self)}
        saved["serial"] = replace(self.serial)
        try:
            self.update(**kwargs)
            yield self
        finally:
            for key, value in saved.items():
                setattr(self, key, value)

    def reset(self) -> None:
        """Restore every setting to its default value."""
        fresh = Context()
        for f in fields(self):
            setattr(self, f.name, getattr(fresh, f.name))


context = Context()
"""The global :class:`Context` instance."""
