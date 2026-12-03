from __future__ import annotations

import io
import logging

import pytest

from hwntools import HwnError, context, log
from hwntools.log import Logger


class TTY(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_context_defaults_and_arch() -> None:
    assert context.bits == 32
    assert context.endian == "little"
    context.update(arch="mips64")
    assert (context.bits, context.endian, context.word_size) == (64, "big", 8)
    with pytest.raises(ValueError, match="unknown arch"):
        context.set_arch("pdp11")


def test_context_local_restores() -> None:
    context.serial.baudrate = 9600
    with context.local(timeout=1, endian="big", log_level="debug") as ctx:
        assert ctx.timeout == 1
        assert ctx.endian == "big"
        assert ctx.log_level == logging.DEBUG
        context.serial.baudrate = 57600
    assert context.timeout == 5.0
    assert context.endian == "little"
    assert context.serial.baudrate == 9600
    assert context.log_level == logging.INFO


def test_context_update_errors() -> None:
    with pytest.raises(AttributeError):
        context.update(nonsense=1)
    with pytest.raises(ValueError):
        context.update(endian="middle")
    with pytest.raises(ValueError):
        context.log_level = "loud"
    context.log_level = 5
    assert context.log_level == 5


def test_logger_levels_and_symbols() -> None:
    buf = io.StringIO()
    lg = Logger(buf)
    lg.info("hello %s", "world")
    lg.success("ok")
    lg.warn("careful")
    lg.failure("nope")
    lg.debug("hidden")
    text = buf.getvalue()
    assert "[*] hello world" in text
    assert "[+] ok" in text
    assert "[!] careful" in text
    assert "[-] nope" in text
    assert "hidden" not in text
    context.log_level = "debug"
    lg.debug("shown")
    lg.hexdump(b"AB")
    assert "[DEBUG] shown" in buf.getvalue()
    assert "41 42" in buf.getvalue()
    context.log_level = "error"
    lg.info("quiet")
    assert "quiet" not in buf.getvalue()


def test_logger_error_raises() -> None:
    lg = Logger(io.StringIO())
    with pytest.raises(HwnError, match="boom 1"):
        lg.error("boom %d", 1)


def test_progress_plain_and_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    buf = io.StringIO()
    lg = Logger(buf)
    with lg.progress("Dumping") as p:
        p.status("1/2")
        p.status("2/2", force=True)
    assert "[x] Dumping" in buf.getvalue()
    assert "[+] Dumping: Done" in buf.getvalue()

    monkeypatch.delenv("NO_COLOR", raising=False)
    tty = TTY()
    lg2 = Logger(tty)
    p2 = lg2.progress("Work", "start")
    p2.status("%d%%", 50)
    p2.failure("broke")
    p2.success("ignored after done")
    out = tty.getvalue()
    assert "\r\x1b[2K" in out
    assert "broke" in out
    assert "ignored" not in out
    lg2.info("colored")
    assert "\x1b[" in tty.getvalue()


def test_progress_failure_on_exception() -> None:
    buf = io.StringIO()
    lg = Logger(buf)
    with pytest.raises(RuntimeError), lg.progress("Task"):
        raise RuntimeError("x")
    assert "[-] Task: Failed" in buf.getvalue()


def test_global_log_stream_swap() -> None:
    buf = io.StringIO()
    log.stream = buf
    try:
        log.info("to buffer")
    finally:
        log.stream = None
    assert "to buffer" in buf.getvalue()
