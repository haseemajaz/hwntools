from __future__ import annotations

import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from hwntools import HwnTimeoutError, OpenOCD, SafetyError
from hwntools.openocd import OpenOCDError, _tcl_quote

from .fake_openocd import FakeOpenOCD

MEM = bytearray(bytes(range(256)) * 32)
BASE = 0x20000000


@pytest.fixture(params=[False, True], ids=["modern", "legacy"])
def ocd(request: pytest.FixtureRequest) -> Iterator[tuple[FakeOpenOCD, OpenOCD]]:
    server = FakeOpenOCD(bytearray(MEM), BASE, legacy=request.param)
    client = OpenOCD(port=server.port, timeout=2)
    yield server, client
    client.close()
    server.close()


def test_target_control(ocd: tuple[FakeOpenOCD, OpenOCD]) -> None:
    srv, c = ocd
    assert "0.12.0" in c.version()
    assert c.targets() == ["stm32f1x.cpu"]
    c.halt()
    assert c.state() == "halted"
    c.resume()
    assert c.state() == "running"
    c.resume(0x08000000)
    assert srv.commands[-1] == "resume 0x8000000"
    c.step()
    c.reset("init")
    assert c.state() == "halted"
    with pytest.raises(ValueError):
        c.reset("bogus")
    assert c.reg("pc") == 0x08000123
    assert c.reg("r0", 0x55) == 0x55


def test_read_memory_widths(ocd: tuple[FakeOpenOCD, OpenOCD]) -> None:
    _, c = ocd
    assert c.read_memory(BASE + 4, 8) == bytes(MEM[4:12])
    assert c.read_memory(BASE, 16, width=32) == bytes(MEM[:16])
    assert c.read_memory(BASE, 0) == b""
    assert c.read_u32(BASE) == 0x03020100
    with pytest.raises(ValueError):
        c.read_memory(BASE, 3, width=32)
    with pytest.raises(ValueError):
        c.read_memory(BASE, 4, width=12)
    with pytest.raises(OpenOCDError, match="Failed to read memory"):
        c.read_memory(0x0, 4)


def test_write_memory(ocd: tuple[FakeOpenOCD, OpenOCD]) -> None:
    srv, c = ocd
    c.write_memory(BASE, b"\xaa\xbb\xcc\xdd")
    c.write_u32(BASE + 4, 0x11223344)
    assert bytes(srv.memory[:8]) == b"\xaa\xbb\xcc\xdd\x44\x33\x22\x11"
    c.write_memory(BASE + 0x100, bytes(600))  # spans several commands
    assert bytes(srv.memory[0x100:0x358]) == bytes(600)
    with pytest.raises(ValueError):
        c.write_memory(BASE, b"abc", width=32)


def test_dump_to_file(ocd: tuple[FakeOpenOCD, OpenOCD], tmp_path: Path) -> None:
    _, c = ocd
    out = tmp_path / "ram.bin"
    data = c.dump(BASE, 0x1800, out=out, chunk=0x400)
    assert data == bytes(MEM[:0x1800]) == out.read_bytes()


def test_server_side_file_commands(ocd: tuple[FakeOpenOCD, OpenOCD]) -> None:
    srv, c = ocd
    c.dump_image("/tmp/a b.bin", BASE, 0x100)
    assert srv.commands[-1] == "dump_image {/tmp/a b.bin} 0x20000000 0x100"
    assert "load_image" in c.load_image("/tmp/x.elf", 0x20000000, "elf")
    c.load_image("/tmp/x.elf")
    c.flash_read_bank(0, "/tmp/flash.bin", 0, 0x10000)
    assert srv.commands[-1] == "flash read_bank 0 /tmp/flash.bin 0x0 0x10000"
    c.flash_read_bank(1, "/tmp/f.bin")
    assert "flash banks" in c.flash_banks()
    with pytest.raises(SafetyError):
        c.flash_write_image("/tmp/fw.bin")
    c.flash_write_image("/tmp/fw.bin", 0x08000000, force=True)
    assert srv.commands[-1] == "flash write_image erase /tmp/fw.bin 0x8000000"


def test_unknown_command_and_raw(ocd: tuple[FakeOpenOCD, OpenOCD]) -> None:
    _, c = ocd
    with pytest.raises(OpenOCDError, match="invalid command name"):
        c.cmd("frobnicate")
    assert c.raw("plain") == "raw:plain"


def test_tcl_quote() -> None:
    assert _tcl_quote("/tmp/x.bin") == "/tmp/x.bin"
    assert _tcl_quote("a b{c}") == "{a b\\{c\\}}"
    assert _tcl_quote("") == "{}"


def test_timeout_and_eof() -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    with OpenOCD(port=srv.getsockname()[1], timeout=0.2) as c:
        conn, _ = srv.accept()
        with pytest.raises(HwnTimeoutError):
            c.raw("version")
        conn.close()
        with pytest.raises(EOFError):
            c.raw("version", timeout=1)
    srv.close()
