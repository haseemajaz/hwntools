"""Serial-port tube built on pyserial (``pip install hwntools[serial]``)."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from ..context import context
from ..exceptions import HwnError
from ..log import log
from .tube import Tube

if TYPE_CHECKING:
    import serial as _pyserial

__all__ = ["serial", "serialtube"]


def _import_pyserial() -> Any:
    try:
        import serial as pyserial
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise HwnError(
            "pyserial is required for serial tubes: pip install 'hwntools[serial]'"
        ) from exc
    return pyserial


class serialtube(Tube):  # noqa: N801 - pwntools naming
    """A tube over a serial port.

    *port* may be a device path (``/dev/ttyUSB0``, ``COM3``) or any pyserial URL
    (``rfc2217://host:port``, ``socket://host:port``, ``loop://``). Line settings default to
    ``context.serial``.

    Example::

        io = serial("/dev/ttyUSB0", 115200)
        io.sendline(b"")
        print(io.recvline())
    """

    def __init__(
        self,
        port: str,
        baudrate: int | None = None,
        bytesize: int | None = None,
        parity: str | None = None,
        stopbits: float | None = None,
        xonxoff: bool | None = None,
        rtscts: bool | None = None,
        timeout: float | None = None,
        newline: bytes | None = None,
        convert_newlines: bool = False,
        quiet: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(timeout=timeout, newline=newline)
        pyserial = _import_pyserial()
        d = context.serial
        self.port = port
        self.baudrate = baudrate or d.baudrate
        self.convert_newlines = convert_newlines
        self.conn: _pyserial.Serial = pyserial.serial_for_url(
            port,
            baudrate=self.baudrate,
            bytesize=bytesize or d.bytesize,
            parity=parity or d.parity,
            stopbits=stopbits or d.stopbits,
            xonxoff=d.xonxoff if xonxoff is None else xonxoff,
            rtscts=d.rtscts if rtscts is None else rtscts,
            timeout=0,
            **kwargs,
        )
        if not quiet:
            log.info("Opened serial port %s @ %d", port, self.baudrate)

    def _recv_raw(self, numb: int, timeout: float | None) -> bytes:
        if self.closed:
            raise EOFError("serial port closed")
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            waiting = self.conn.in_waiting
            if waiting:
                return bytes(self.conn.read(min(numb, waiting)))
            remaining = None if end is None else end - time.monotonic()
            if remaining is not None and remaining <= 0:
                return b""
            # Block on a single byte with the remaining timeout.
            self.conn.timeout = 0.05 if remaining is None else min(0.05, remaining)
            first = self.conn.read(1)
            self.conn.timeout = 0
            if first:
                more = self.conn.in_waiting
                rest = self.conn.read(min(numb - 1, more)) if more and numb > 1 else b""
                return bytes(first) + bytes(rest)

    def _send_raw(self, data: bytes) -> None:
        if self.convert_newlines:
            data = data.replace(b"\n", b"\r\n")
        self.conn.write(data)
        self.conn.flush()

    def _close(self) -> None:
        self.conn.close()

    def set_baudrate(self, baudrate: int) -> None:
        """Change the baud rate of the open port."""
        self.conn.baudrate = baudrate
        self.baudrate = baudrate

    def send_break(self, duration: float = 0.25) -> None:
        """Send a BREAK condition (some consoles use it as a magic SysRq / interrupt)."""
        self.conn.send_break(duration)


def serial(port: str, baud: int | None = None, **kwargs: Any) -> serialtube:
    """Open *port* at *baud* (default ``context.serial.baudrate``) and return a tube."""
    return serialtube(port, baudrate=baud, **kwargs)
