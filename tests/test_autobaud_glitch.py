from __future__ import annotations

import csv
import json
import os
import random
import time
from pathlib import Path

import pytest

from hwntools import HwnError, SafetyError, autobaud
from hwntools.glitch import ChipWhispererGlitcher, GlitchSweep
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


# ---------------------------------------------------------------- glitch


def make_trigger(hit: dict[str, int]) -> tuple[list[dict[str, int]], object]:
    calls: list[dict[str, int]] = []

    def trigger(p: dict[str, int]) -> bytes:
        calls.append(p)
        if p["offset"] == 13:
            raise RuntimeError("target hung")
        if all(p[k] == v for k, v in hit.items()):
            return b"# root shell"
        return b"U-Boot reset" if p["width"] > 40 else b"normal boot"

    return calls, trigger


def classify(p: dict[str, int], out: bytes) -> str:
    if b"#" in out:
        return "success"
    return "reset" if b"reset" in out else "normal"


def test_sweep_requires_force() -> None:
    _, trig = make_trigger({})
    sweep = GlitchSweep({"offset": [1], "width": [1]}, trig)  # type: ignore[arg-type]
    with pytest.raises(SafetyError):
        sweep.run()


def test_sweep_full_jsonl(tmp_path: Path) -> None:
    calls, trig = make_trigger({"offset": 10, "width": 45})
    log = tmp_path / "g.jsonl"
    sweep = GlitchSweep(
        {"offset": range(10, 15), "width": [5, 45]},
        trig,
        classify=classify,  # type: ignore[arg-type]
        seed=1,
        repeats=2,
        log_path=log,
    )
    assert sweep.size == 20
    s = sweep.run(force=True)
    assert s.attempts == 20
    assert len(calls) == 20
    assert s.counts["success"] == 2
    assert s.counts["error"] == 4
    assert s.counts["reset"] > 0
    assert s.successes[0].params == {"offset": 10, "width": 45}
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(lines) == 20
    assert {"params", "outcome", "elapsed", "output"} <= set(lines[0])
    assert any(x["outcome"] == "error" and "target hung" in x["output"] for x in lines)
    # randomized order differs from grid order but is reproducible with the seed
    grid = [{"offset": o, "width": w} for o in range(10, 15) for w in (5, 45)] * 2
    assert calls != grid
    calls2, trig2 = make_trigger({})
    GlitchSweep({"offset": range(10, 15), "width": [5, 45]}, trig2, seed=1, repeats=2).run(
        force=True
    )  # type: ignore[arg-type]
    assert calls2 == calls


def test_sweep_csv_stop_and_max(tmp_path: Path) -> None:
    _calls, trig = make_trigger({"offset": 2, "width": 1})
    log = tmp_path / "g.csv"
    s = GlitchSweep(
        {"offset": range(5), "width": [1]},
        trig,
        classify=classify,  # type: ignore[arg-type]
        randomize=False,
        stop_on_success=True,
        log_path=log,
    ).run(force=True)
    assert s.stopped_early
    assert s.attempts == 3
    rows = list(csv.reader(log.open()))
    assert rows[0] == ["time", "attempt", "offset", "width", "outcome", "elapsed", "output"]
    assert rows[-1][4] == "success"
    # appending to an existing CSV does not repeat the header
    GlitchSweep({"offset": [0], "width": [1]}, trig, log_path=log, randomize=False).run(force=True)  # type: ignore[arg-type]
    rows = list(csv.reader(log.open()))
    assert sum(r[0] == "time" for r in rows) == 1
    s2 = GlitchSweep(
        {"offset": range(100), "width": [1]}, lambda p: None, max_attempts=7, delay=0.001
    ).run(force=True)
    assert s2.attempts == 7
    assert s2.stopped_early
    assert s2.counts["normal"] == 7


def test_sweep_output_serialisation(tmp_path: Path) -> None:
    log = tmp_path / "o.jsonl"
    outs = iter([{"x": 1}, 3.5, None])
    GlitchSweep({"a": [1, 2, 3]}, lambda p: next(outs), randomize=False, log_path=log).run(
        force=True
    )
    vals = [json.loads(x)["output"] for x in log.read_text().splitlines()]
    assert vals == ["{'x': 1}", 3.5, None]


def test_sweep_keyboard_interrupt() -> None:
    def trig(p: dict[str, int]) -> None:
        if p["a"] == 2:
            raise KeyboardInterrupt

    s = GlitchSweep({"a": [1, 2, 3]}, trig, randomize=False).run(force=True)  # type: ignore[arg-type]
    assert s.attempts == 1
    assert s.stopped_early


def test_sweep_validation() -> None:
    with pytest.raises(ValueError):
        GlitchSweep({}, lambda p: None)
    with pytest.raises(ValueError):
        GlitchSweep({"a": []}, lambda p: None)


def test_chipwhisperer_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    monkeypatch.setitem(sys.modules, "chipwhisperer", None)
    with pytest.raises(HwnError, match="chipwhisperer"):
        ChipWhispererGlitcher()

    class Glitch:
        offset = width = repeat = ext_offset = 0

    class Scope:
        glitch = Glitch()

    fake = types.ModuleType("chipwhisperer")
    fake.scope = lambda: Scope()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "chipwhisperer", fake)
    cw = ChipWhispererGlitcher()
    cw.apply({"offset": 12, "width": 3, "repeat": 2, "other": 9})
    assert (cw.scope.glitch.offset, cw.scope.glitch.width, cw.scope.glitch.repeat) == (12, 3, 2)
    assert os.environ is not None
