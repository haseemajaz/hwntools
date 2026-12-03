"""TCP client tube (ser2net, telnet consoles, network-exposed UART bridges)."""

from __future__ import annotations

import contextlib
import select
import socket

from ..log import log
from .tube import Tube

__all__ = ["remote"]


class remote(Tube):  # noqa: N801 - pwntools naming
    """Connect to *host*:*port* over TCP.

    Telnet option negotiation is not interpreted; raw ser2net ports work as-is. Set
    ``strip_telnet=True`` to drop basic IAC sequences from received data.
    """

    def __init__(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        connect_timeout: float = 10.0,
        newline: bytes | None = None,
        strip_telnet: bool = False,
        quiet: bool = False,
    ) -> None:
        super().__init__(timeout=timeout, newline=newline)
        self.host = host
        self.port = port
        self.strip_telnet = strip_telnet
        self.sock = socket.create_connection((host, port), timeout=connect_timeout)
        self.sock.setblocking(False)
        if not quiet:
            log.info("Connected to %s:%d", host, port)

    @classmethod
    def from_socket(cls, sock: socket.socket, timeout: float | None = None) -> remote:
        """Wrap an already connected socket."""
        obj = cls.__new__(cls)
        Tube.__init__(obj, timeout=timeout)
        peer = sock.getpeername()
        obj.host, obj.port = str(peer[0]), int(peer[1])
        obj.strip_telnet = False
        obj.sock = sock
        sock.setblocking(False)
        return obj

    @staticmethod
    def _strip_iac(data: bytes) -> bytes:
        out = bytearray()
        i = 0
        while i < len(data):
            b = data[i]
            if b == 0xFF and i + 1 < len(data):
                cmd = data[i + 1]
                if cmd == 0xFF:
                    out.append(0xFF)
                    i += 2
                elif cmd in (0xFB, 0xFC, 0xFD, 0xFE):
                    i += 3
                elif cmd == 0xFA:  # subnegotiation until IAC SE
                    end = data.find(b"\xff\xf0", i)
                    i = len(data) if end == -1 else end + 2
                else:
                    i += 2
            else:
                out.append(b)
                i += 1
        return bytes(out)

    def _recv_raw(self, numb: int, timeout: float | None) -> bytes:
        if self.closed:
            raise EOFError("connection closed")
        r, _, _ = select.select([self.sock], [], [], timeout)
        if not r:
            return b""
        try:
            data = self.sock.recv(numb)
        except BlockingIOError:
            return b""
        except OSError as exc:
            raise EOFError(str(exc)) from exc
        if not data:
            raise EOFError("connection closed by peer")
        return self._strip_iac(data) if self.strip_telnet else data

    def _send_raw(self, data: bytes) -> None:
        if self.closed:
            raise EOFError("connection closed")
        view = memoryview(data)
        while view:
            select.select([], [self.sock], [], None)
            try:
                sent = self.sock.send(view)
            except BlockingIOError:
                continue
            except OSError as exc:
                raise EOFError(str(exc)) from exc
            view = view[sent:]

    def _close(self) -> None:
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()
