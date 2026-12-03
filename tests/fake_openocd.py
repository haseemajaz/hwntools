"""A tiny fake OpenOCD TCL RPC server for tests."""

from __future__ import annotations

import re
import socket
import threading

WRAP = re.compile(
    r'^set _hwn_rc \[catch \{(.*)\} _hwn_res\]; set _hwn_o "\$_hwn_rc \$_hwn_res"$', re.S
)


class FakeOpenOCD:
    def __init__(self, memory: bytearray, base: int = 0x20000000, legacy: bool = False) -> None:
        self.memory = memory
        self.base = base
        self.legacy = legacy  # no read_memory command (pre-0.12)
        self.state = "running"
        self.commands: list[str] = []
        self.regs = {"pc": 0x08000123}
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.srv.close()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn: socket.socket) -> None:
        buf = b""
        while True:
            try:
                data = conn.recv(65536)
            except OSError:
                return
            if not data:
                return
            buf += data
            while b"\x1a" in buf:
                raw, _, buf = buf.partition(b"\x1a")
                conn.sendall(self._handle(raw.decode()).encode() + b"\x1a")

    def _handle(self, raw: str) -> str:
        m = WRAP.match(raw)
        if not m:
            if raw == "hang":
                return ""
            return f"raw:{raw}"
        cmd = m.group(1)
        self.commands.append(cmd)
        try:
            return "0 " + self._exec(cmd)
        except Exception as exc:
            return f"1 {exc}"

    def _mem(self, addr: int, n: int) -> bytes:
        off = addr - self.base
        if off < 0 or off + n > len(self.memory):
            raise ValueError(f"Failed to read memory at {addr:#010x}")
        return bytes(self.memory[off : off + n])

    def _exec(self, cmd: str) -> str:
        argv = cmd.split()
        name = argv[0]
        if name == "version":
            return "Open On-Chip Debugger 0.12.0 (fake)"
        if name == "target" and argv[1:] == ["names"]:
            return "stm32f1x.cpu"
        if name == "target" and argv[1:] == ["current"]:
            return "stm32f1x.cpu"
        if name == "stm32f1x.cpu" and argv[1:] == ["curstate"]:
            return self.state
        if name == "halt":
            self.state = "halted"
            return ""
        if name in ("resume", "step"):
            self.state = "running"
            return ""
        if name == "reset":
            self.state = {"halt": "halted", "init": "halted", "run": "running"}[argv[1]]
            return ""
        if name == "reg":
            if len(argv) == 3:
                self.regs[argv[1]] = int(argv[2], 0)
            return f"{argv[1]} (/32): {self.regs.get(argv[1], 0):#010x}"
        if name == "read_memory" and not self.legacy:
            addr, width, count = int(argv[1], 0), int(argv[2]), int(argv[3])
            step = width // 8
            data = self._mem(addr, step * count)
            return " ".join(
                hex(int.from_bytes(data[i : i + step], "little")) for i in range(0, len(data), step)
            )
        if name == "mem2array" and self.legacy:
            width, addr, count = int(argv[2]), int(argv[3], 0), int(argv[4].rstrip(";"))
            step = width // 8
            data = self._mem(addr, step * count)
            vals = [int.from_bytes(data[i : i + step], "little") for i in range(0, len(data), step)]
            return " ".join(f"{{{i} {v}}}" for i, v in enumerate(vals))
        if name == "write_memory":
            addr, width = int(argv[1], 0), int(argv[2])
            vals = re.search(r"\{(.*)\}", cmd)
            assert vals is not None
            step = width // 8
            off = addr - self.base
            for i, v in enumerate(vals.group(1).split()):
                self.memory[off + i * step : off + (i + 1) * step] = int(v, 0).to_bytes(
                    step, "little"
                )
            return ""
        if name in ("dump_image", "load_image", "flash"):
            return f"ok {cmd}"
        raise ValueError(f'invalid command name "{name}"')
