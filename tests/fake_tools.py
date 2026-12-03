"""Helpers that install fake external programs on PATH for tests."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

FAKE_FLASHROM = r"""
import os, sys
args = sys.argv[1:]
image = os.environ["FAKE_FLASH_IMAGE"]
mode = os.environ.get("FAKE_FLASH_MODE", "")
log = os.environ.get("FAKE_FLASH_LOG")
if log:
    with open(log, "a") as f:
        f.write(" ".join(args) + "\n")
print("flashrom v1.3.0 (fake) on Linux")
if mode == "fail":
    print("No EEPROM/flash device found.", file=sys.stderr)
    sys.exit(2)
if mode == "multi" and "-c" not in args:
    print('Found Winbond flash chip "W25Q128.V" (16384 kB, SPI) on ch341a_spi.')
    print('Found Winbond flash chip "W25Q128.V..M" (16384 kB, SPI) on ch341a_spi.')
    print("Multiple flash chip definitions match the detected chip(s)")
    sys.exit(1)
if mode == "none":
    print("No EEPROM/flash device found.")
    sys.exit(1)
print('Found Winbond flash chip "W25Q128.V" (16384 kB, SPI) on ch341a_spi.')
def counter():
    p = image + ".reads"
    n = int(open(p).read()) if os.path.exists(p) else 0
    open(p, "w").write(str(n + 1))
    return n
if "-r" in args:
    data = bytearray(open(image, "rb").read())
    n = counter()
    if mode == "flaky" and n % 2 == 1 and n < 3:
        data[0] ^= 0xFF
    if mode == "always_flaky" and n % 2 == 1:
        data[0] ^= 0xFF
    open(args[args.index("-r") + 1], "wb").write(data)
    print("Reading flash... done.")
elif "-w" in args:
    open(image, "wb").write(open(args[args.index("-w") + 1], "rb").read())
    print("Erasing and writing flash chip... Verifying flash... VERIFIED.")
elif "-v" in args:
    same = open(image, "rb").read() == open(args[args.index("-v") + 1], "rb").read()
    print("VERIFIED." if same else "FAILED")
    sys.exit(0 if same else 3)
elif "-E" in args:
    size = os.path.getsize(image)
    open(image, "wb").write(b"\xff" * size)
    print("Erasing flash chip... done.")
"""


def install_script(bindir: Path, name: str, body: str) -> Path:
    """Write a Python script called *name* into *bindir* and make it executable."""
    bindir.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":  # pragma: no cover
        script = bindir / f"{name}.py"
        script.write_text(body)
        wrapper = bindir / f"{name}.bat"
        wrapper.write_text(f'@"{sys.executable}" "{script}" %*\n')
        return wrapper
    path = bindir / name
    path.write_text(f"#!{sys.executable}\n{body}")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def prepend_path(monkeypatch: pytest.MonkeyPatch, bindir: Path) -> None:
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")


FAKE_JSON_TOOL = r"""
import os, sys, json, time
name = os.path.basename(sys.argv[0]).upper().replace(".PY", "")
log = os.environ.get("FAKE_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps([name] + sys.argv[1:]) + "\n")
if os.environ.get(f"FAKE_{name}_SLEEP"):
    time.sleep(float(os.environ[f"FAKE_{name}_SLEEP"]))
src = os.environ.get(f"FAKE_{name}_JSON")
if src:
    sys.stdout.write(open(src).read())
err = os.environ.get(f"FAKE_{name}_STDERR")
if err:
    sys.stderr.write(err + "\n")
sys.exit(int(os.environ.get(f"FAKE_{name}_EXIT", "0")))
"""

DATA = Path(__file__).parent / "data" / "tools"


def recorded_exit(case: str) -> int:
    """Exit code stored in the ``.meta`` file of a recording."""
    for line in (DATA / f"{case}.meta").read_text().splitlines():
        if line.startswith("exit_code:"):
            return int(line.split(":", 1)[1])
    raise KeyError(case)


def use_recording(
    monkeypatch: pytest.MonkeyPatch,
    bindir: Path,
    tool: str,
    case: str,
    exit_code: int | None = None,
) -> None:
    """Install fake *tool* that replays ``tests/data/tools/<case>.json``."""
    install_script(bindir, tool, FAKE_JSON_TOOL)
    prepend_path(monkeypatch, bindir)
    monkeypatch.setenv(f"FAKE_{tool.upper()}_JSON", str(DATA / f"{case}.json"))
    code = recorded_exit(case) if exit_code is None else exit_code
    monkeypatch.setenv(f"FAKE_{tool.upper()}_EXIT", str(code))
