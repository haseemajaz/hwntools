from __future__ import annotations

import random
import time

import pytest

from hwntools import autobaud
from hwntools.sim import SimDevice, SimTube
from hwntools.uart import score_output

BOOT = (
    b"U-Boot 2020.04\r\nDRAM: 128 MiB\r\nHit any key to stop autoboot: 1\r\nStarting kernel ...\r\n"
)


class BaudDevice(SimDevice):
    """Prints a boot log at the right baud rate and garbage at any other."""

    def __init__(self, baud: int, real: int = 115200) -> None:
        super().__init__()
        rng = random.Random(baud)
        self.data = BOOT if baud == real else bytes(rng.randrange(256) for _ in range(len(BOOT)))
        self.start = time.monotonic()
        self.sent = False

    def tick(self) -> None:
        # Output starts a little after opening, like a board being reset. The delay
        # must clear autobaud's initial clean() but stay well inside sample_time,
        # with margin for slow CI runners.
        if not self.sent and time.monotonic() - self.start > 0.25:
            self.sent = True
            self.emit(self.data)


def test_score_output() -> None:
    assert score_output(b"") == 0.0
    good = score_output(BOOT)
    rng = random.Random(1)
    garbage = score_output(bytes(rng.randrange(256) for _ in range(200)))
    assert good > 0.9 > 0.5 > garbage
    assert score_output(b"ab") < score_output(b"ab" * 40)


def test_autobaud_with_opener() -> None:
    opened: list[int] = []

    def opener(baud: int) -> SimTube:
        opened.append(baud)
        return SimTube(BaudDevice(baud))

    res = autobaud(
        bauds=[9600, 57600, 115200, 230400], sample_time=1.0, opener=opener, stop_score=None
    )
    assert res[0].baud == 115200
    assert res[0].sample.startswith(b"U-Boot")
    assert opened == [9600, 57600, 115200, 230400]
    res2 = autobaud(bauds=[115200, 9600], sample_time=1.0, opener=opener, probe=None)
    assert [r.baud for r in res2] == [115200]  # stopped early


def test_autobaud_silent_and_eof() -> None:
    class Dead(SimDevice):
        def __init__(self) -> None:
            super().__init__()
            self.close()

    res = autobaud(bauds=[9600], sample_time=0.1, opener=lambda b: SimTube(SimDevice()))
    assert res[0].score == 0.0
    res = autobaud(bauds=[9600], sample_time=0.1, opener=lambda b: SimTube(Dead()), probe=None)
    assert res[0].score == 0.0
    with pytest.raises(ValueError):
        autobaud()


def test_autobaud_on_loop_url() -> None:
    res = autobaud("loop://", bauds=[115200], sample_time=0.1, probe=b"U-Boot login: root\r\n" * 3)
    assert res[0].score > 0.9
