from __future__ import annotations

import io
import socket
import sys
import threading
import time
from collections.abc import Iterator

import pytest

from hwntools import HwnTimeoutError, context, process, remote, serial
from hwntools.sim import PtyBridge, SimDevice, SimTube

from .conftest import posix_only


class Echo(SimDevice):
    """Echo device that upper-cases input, with optional delayed output."""

    def on_input(self, data: bytes) -> None:
        self.emit(data.upper())


@pytest.fixture
def tube() -> Iterator[SimTube]:
    t = SimTube(Echo(), timeout=1.0)
    yield t
    t.close()


def test_send_recv_line(tube: SimTube) -> None:
    tube.sendline(b"hello")
    assert tube.recvline() == b"HELLO\n"
    tube.sendline("str")
    assert tube.recvline(keepends=False) == b"STR"
    tube.send(42)
    assert tube.recvn(2) == b"42"


def test_recvuntil_drop_and_multi_delims(tube: SimTube) -> None:
    tube.send(b"abc=>def#ghi")
    assert tube.recvuntil([b"#", b"=>"]) == b"ABC=>"
    assert tube.recvuntil("#", drop=True) == b"DEF"
    assert tube.recv() == b"GHI"


def test_recvuntil_timeout_keeps_buffer(tube: SimTube) -> None:
    tube.send(b"partial")
    assert tube.recvuntil(b"never", timeout=0.1) == b""
    assert tube.buffer == bytearray(b"PARTIAL")
    with pytest.raises(HwnTimeoutError, match="PARTIAL"):
        tube.recvuntil(b"never", timeout=0.1, strict=True)
    with pytest.raises(ValueError):
        tube.recvuntil(b"")
    assert tube.recvn(100, timeout=0.05) == b""
    with pytest.raises(HwnTimeoutError):
        tube.recvn(100, timeout=0.05, strict=True)
    assert tube.recv(3) == b"PAR"


def test_recvregex_and_contains(tube: SimTube) -> None:
    tube.send(b"x=12;y=34\n")
    m = tube.recvregex(rb"Y=(\d+)")
    assert m is not None
    assert m.group(1) == b"34"
    assert tube.recvregex(b"zzz", timeout=0.05) is None
    with pytest.raises(HwnTimeoutError):
        tube.recvregex(b"zzz", timeout=0.05, strict=True)
    tube.clean()
    tube.send(b"one\ntwo\nthree\n")
    assert tube.recvline_contains([b"HRE"]) == b"THREE\n"
    assert tube.recvline_contains(b"nothing", timeout=0.05) == b""


def test_recvlines_sendlines(tube: SimTube) -> None:
    tube.sendlines([b"a", "b"])
    assert tube.recvlines(2) == [b"A", b"B"]
    tube.sendline(b"c")
    assert tube.recvlines(3, keepends=True, timeout=0.1) == [b"C\n"]


def test_sendafter_sendlineafter(tube: SimTube) -> None:
    tube.send(b"login: ")
    assert tube.sendlineafter(b"LOGIN: ", b"root") == b"LOGIN: "
    assert tube.recvline() == b"ROOT\n"
    tube.send(b"> ")
    tube.sendafter(b"> ", b"x")
    assert tube.recv() == b"X"
    with pytest.raises(HwnTimeoutError):
        tube.sendafter(b"never", b"x", timeout=0.05)
    tube.send(b"ok")
    assert tube.expect(b"OK") == b"OK"


def test_unrecv_clean_can_recv(tube: SimTube) -> None:
    assert not tube.can_recv(0.01)
    tube.unrecv(b"back")
    assert tube.can_recv()
    tube.send(b"more")
    assert tube.clean(0.05) == b"backMORE"


def test_timeout_property_and_context() -> None:
    t = SimTube(Echo())
    assert t.timeout == context.timeout
    t.timeout = 0.5
    assert t.timeout == 0.5
    t.close()
    t.close()  # idempotent


def test_recvall_until_eof() -> None:
    dev = Echo()
    t = SimTube(dev)
    t.send(b"bye")

    def closer() -> None:
        time.sleep(0.1)
        dev.close()

    threading.Thread(target=closer).start()
    assert t.recvall(timeout=2) == b"BYE"


def test_interactive_round_trip() -> None:
    dev = Echo()
    t = SimTube(dev, newline=b"\r")
    t.unrecv(b"banner\n")
    stdin = io.BytesIO(b"hi\n\x1d\n")
    stdout = io.BytesIO()

    orig = stdin.readline

    def slow_readline(*a: object) -> bytes:
        time.sleep(0.15)
        return orig()

    stdin.readline = slow_readline  # type: ignore[method-assign]
    t.interactive(stdin=stdin, stdout=stdout)
    assert stdout.getvalue().startswith(b"banner\n")
    assert b"HI\r" in stdout.getvalue()


def test_debug_logging_of_traffic(tube: SimTube, capsys: pytest.CaptureFixture[str]) -> None:
    context.log_level = "debug"
    tube.sendline(b"dbg")
    tube.recvline()
    err = capsys.readouterr().err
    assert "Sent 0x4 bytes" in err
    assert "Received" in err


# ---------------------------------------------------------------- remote


@pytest.fixture
def echo_server() -> Iterator[tuple[str, int]]:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    host, port = srv.getsockname()

    def serve() -> None:
        conn, _ = srv.accept()
        conn.sendall(b"\xff\xfb\x01\xff\xfd\x03welcome\xff\xff\r\n")
        while True:
            data = conn.recv(4096)
            if not data or data.strip() == b"quit":
                break
            conn.sendall(b"echo:" + data)
        conn.close()

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    yield host, port
    srv.close()


def test_remote_roundtrip_and_telnet_strip(echo_server: tuple[str, int]) -> None:
    host, port = echo_server
    r = remote(host, port, strip_telnet=True, timeout=2)
    assert r.recvline() == b"welcome\xff\r\n"
    r.sendline(b"ping")
    assert r.recvline() == b"echo:ping\n"
    r.sendline(b"quit")
    with pytest.raises(EOFError):
        r.recvn(1, timeout=2)
    r.close()
    with pytest.raises(EOFError):
        r.send(b"x")


def test_remote_strip_iac_subnegotiation() -> None:
    assert remote._strip_iac(b"a\xff\xfa\x18\x01\xff\xf0b\xff\xf1c") == b"abc"


def test_remote_from_socket() -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    c = socket.create_connection(srv.getsockname())
    s, _ = srv.accept()
    r = remote.from_socket(c, timeout=1)
    s.sendall(b"hey\n")
    assert r.recvline() == b"hey\n"
    r.close()
    s.close()
    srv.close()


# ---------------------------------------------------------------- process


def test_process_echo() -> None:
    code = (
        "import sys\n"
        "for l in sys.stdin:\n"
        "    sys.stdout.buffer.write(b'got ' + l.strip().encode() + b'\\n')\n"
        "    sys.stdout.buffer.flush()"
    )
    p = process([sys.executable, "-u", "-c", code], timeout=5)
    p.sendline(b"one")
    assert p.recvline() == b"got one\n"
    assert p.poll() is None
    p.shutdown_stdin()
    assert p.wait(5) == 0
    with pytest.raises(EOFError):
        p.recvn(1, timeout=2)
    p.close()


def test_process_large_output_split() -> None:
    p = process([sys.executable, "-c", "import sys; sys.stdout.write('A'*20000)"])
    data = p.recvall(timeout=5)
    assert data == b"A" * 20000
    p.close()


def test_process_kill_and_send_after_exit() -> None:
    p = process([sys.executable, "-c", "import time; time.sleep(30)"])
    p.kill()
    p.wait(5)
    p.close()
    with pytest.raises(EOFError):
        p.send(b"x")


# ---------------------------------------------------------------- serial


def test_serial_loop_url() -> None:
    s = serial("loop://", 9600, timeout=1)
    assert s.baudrate == 9600
    s.sendline(b"loopback")
    assert s.recvline() == b"loopback\n"
    s.set_baudrate(115200)
    assert s.conn.baudrate == 115200
    assert s.recv(timeout=0.05) == b""
    s.close()
    with pytest.raises(EOFError):
        s.recv(timeout=0.05)


def test_serial_convert_newlines() -> None:
    s = serial("loop://", convert_newlines=True, timeout=1)
    s.sendline(b"x")
    assert s.recvn(3) == b"x\r\n"
    s.close()


@posix_only
def test_serial_over_pty() -> None:
    with PtyBridge(Echo()) as bridge:
        s = serial(bridge.port, 115200, timeout=2)
        s.sendline(b"through a pty")
        assert s.recvline() == b"THROUGH A PTY\n"
        s.send(b"x" * 5000)
        assert s.recvn(5000) == b"X" * 5000
        s.close()
