"""Fault-injection parameter sweeps.

:class:`GlitchSweep` schedules combinations of glitch parameters, calls your ``trigger``
function for each, classifies the outcome and logs every attempt to CSV or JSONL. It is
hardware agnostic: ``trigger`` can drive a ChipWhisperer, a crowbar MOSFET on a Raspberry
Pi, an EMFI probe, or anything else.

Example::

    def trigger(p):
        target_reset()
        glitcher.fire(offset=p["offset"], width=p["width"])
        return io.clean(0.2)

    sweep = GlitchSweep(
        {"offset": range(0, 2000, 10), "width": range(5, 50, 5), "repeat": [1, 2]},
        trigger,
        classify=lambda p, out: "success" if b"# " in out else "normal",
        log_path="glitch.jsonl",
    )
    hits = sweep.run(force=True)
"""

from __future__ import annotations

import csv
import itertools
import json
import os
import random
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from .exceptions import HwnError, SafetyError
from .log import log

__all__ = ["ChipWhispererGlitcher", "GlitchResult", "GlitchSweep", "SweepSummary"]

Params = dict[str, Any]


@dataclass
class GlitchResult:
    attempt: int
    params: Params
    outcome: str
    elapsed: float
    output: Any = None


@dataclass
class SweepSummary:
    attempts: int = 0
    counts: Counter[str] = field(default_factory=Counter)
    successes: list[GlitchResult] = field(default_factory=list)
    stopped_early: bool = False


class GlitchSweep:
    """Drive ``trigger(params)`` over a parameter grid.

    Args:
        space: mapping of parameter name to iterable of values.
        trigger: called with a params dict; its return value is passed to *classify*.
        classify: ``(params, output) -> str``. The default treats truthy output as
            ``"success"``. Exceptions in *trigger* are recorded as ``"error"``.
        success: outcome labels that count as hits.
        randomize: shuffle the grid (recommended so slow drift does not bias results).
        repeats: run every combination this many times.
        log_path: ``.csv`` or ``.jsonl`` file; appended to if it exists.
        max_attempts: stop after this many attempts.
        stop_on_success: stop at the first hit.
    """

    def __init__(
        self,
        space: Mapping[str, Iterable[Any]],
        trigger: Callable[[Params], Any],
        classify: Callable[[Params, Any], str] | None = None,
        success: Iterable[str] = ("success",),
        randomize: bool = True,
        seed: int | None = None,
        repeats: int = 1,
        log_path: str | os.PathLike[str] | None = None,
        max_attempts: int | None = None,
        stop_on_success: bool = False,
        delay: float = 0.0,
    ) -> None:
        if not space:
            raise ValueError("parameter space is empty")
        self.names = list(space)
        self.values = [list(v) for v in space.values()]
        if any(not v for v in self.values):
            raise ValueError("every parameter needs at least one value")
        self.trigger = trigger
        self.classify = classify or (lambda _p, out: "success" if out else "normal")
        self.success = set(success)
        self.randomize = randomize
        self.rng = random.Random(seed)
        self.repeats = repeats
        self.log_path = Path(log_path) if log_path is not None else None
        self.max_attempts = max_attempts
        self.stop_on_success = stop_on_success
        self.delay = delay

    @property
    def size(self) -> int:
        """Number of attempts in a full sweep."""
        n = self.repeats
        for v in self.values:
            n *= len(v)
        return n

    def schedule(self) -> Iterator[Params]:
        """Yield parameter dicts in execution order."""
        combos = list(itertools.product(*self.values)) * self.repeats
        if self.randomize:
            self.rng.shuffle(combos)
        for combo in combos:
            yield dict(zip(self.names, combo, strict=True))

    def _open_log(self) -> tuple[IO[str] | None, Any]:
        if self.log_path is None:
            return None, None
        new = not self.log_path.exists() or self.log_path.stat().st_size == 0
        fh = self.log_path.open("a", newline="", encoding="utf-8")
        if self.log_path.suffix.lower() == ".csv":
            writer = csv.writer(fh)
            if new:
                writer.writerow(["time", "attempt", *self.names, "outcome", "elapsed", "output"])
            return fh, writer
        return fh, None

    def _write(self, fh: IO[str] | None, writer: Any, res: GlitchResult) -> None:
        if fh is None:
            return
        out = res.output
        if isinstance(out, (bytes, bytearray)):
            out = bytes(out[:200]).decode("latin-1")
        elif out is not None and not isinstance(out, (str, int, float, bool)):
            out = repr(out)[:200]
        if writer is not None:
            writer.writerow(
                [
                    f"{time.time():.3f}",
                    res.attempt,
                    *(res.params[n] for n in self.names),
                    res.outcome,
                    f"{res.elapsed:.4f}",
                    out,
                ]
            )
        else:
            fh.write(
                json.dumps(
                    {
                        "time": round(time.time(), 3),
                        "attempt": res.attempt,
                        "params": res.params,
                        "outcome": res.outcome,
                        "elapsed": round(res.elapsed, 4),
                        "output": out,
                    },
                    default=str,
                )
                + "\n"
            )
        fh.flush()

    def run(self, force: bool = False) -> SweepSummary:
        """Execute the sweep. Requires ``force=True`` because glitching can damage hardware."""
        if not force:
            raise SafetyError(
                "glitching can damage the target or corrupt its flash; pass force=True"
            )
        summary = SweepSummary()
        total = self.size if self.max_attempts is None else min(self.size, self.max_attempts)
        fh, writer = self._open_log()
        try:
            with log.progress(f"Glitch sweep ({total} attempts)") as p:
                for params in self.schedule():
                    if self.max_attempts is not None and summary.attempts >= self.max_attempts:
                        summary.stopped_early = True
                        break
                    summary.attempts += 1
                    t0 = time.monotonic()
                    try:
                        output = self.trigger(params)
                        outcome = str(self.classify(params, output))
                    except KeyboardInterrupt:
                        summary.stopped_early = True
                        summary.attempts -= 1
                        break
                    except Exception as exc:
                        output, outcome = f"{type(exc).__name__}: {exc}", "error"
                    res = GlitchResult(
                        summary.attempts, params, outcome, time.monotonic() - t0, output
                    )
                    summary.counts[outcome] += 1
                    self._write(fh, writer, res)
                    if outcome in self.success:
                        summary.successes.append(res)
                        log.success("Hit at attempt %d: %s", res.attempt, params)
                        if self.stop_on_success:
                            summary.stopped_early = True
                            break
                    p.status(
                        f"{summary.attempts}/{total} "
                        + " ".join(f"{k}={v}" for k, v in sorted(summary.counts.items()))
                    )
                    if self.delay:
                        time.sleep(self.delay)
                p.success(f"{len(summary.successes)} hit(s) in {summary.attempts} attempts")
        finally:
            if fh is not None:
                fh.close()
        return summary


class ChipWhispererGlitcher:
    """Minimal adapter that applies sweep params to a ChipWhisperer scope.

    Only usable when the ``chipwhisperer`` package is installed. Parameters named
    ``offset``, ``width``, ``ext_offset`` and ``repeat`` are copied to ``scope.glitch``.
    Call the instance from your trigger function before arming::

        cw = ChipWhispererGlitcher(scope)
        def trigger(p):
            cw.apply(p)
            scope.arm(); target.simpleserial_write("p", b"\\x00" * 5)
            return scope.capture()
    """

    FIELDS = ("offset", "width", "ext_offset", "repeat")

    def __init__(self, scope: Any | None = None) -> None:
        try:
            import chipwhisperer as cw
        except ImportError as exc:
            raise HwnError(
                "chipwhisperer is not installed: pip install 'hwntools[chipwhisperer]'"
            ) from exc
        self.cw = cw
        self.scope = scope if scope is not None else cw.scope()

    def apply(self, params: Mapping[str, Any]) -> None:
        for name in self.FIELDS:
            if name in params:
                setattr(self.scope.glitch, name, params[name])
