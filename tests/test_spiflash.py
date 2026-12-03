from __future__ import annotations

from pathlib import Path

import pytest

from hwntools import Flashrom, SafetyError, ToolNotFoundError
from hwntools.spiflash import FlashromError, parse_flashrom_chips

from .conftest import posix_only
from .fake_tools import FAKE_FLASHROM, install_script, prepend_path

IMAGE = bytes(range(256)) * 64

# Fake executables and symlinks are POSIX-specific.
pytestmark = posix_only


@pytest.fixture
def flash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    install_script(tmp_path / "bin", "flashrom", FAKE_FLASHROM)
    prepend_path(monkeypatch, tmp_path / "bin")
    img = tmp_path / "chip.bin"
    img.write_bytes(IMAGE)
    monkeypatch.setenv("FAKE_FLASH_IMAGE", str(img))
    monkeypatch.setenv("FAKE_FLASH_LOG", str(tmp_path / "log.txt"))
    return img


def test_parse_chips() -> None:
    chips = parse_flashrom_chips(
        'Found Macronix flash chip "MX25L6405" (8192 kB, SPI) on linux_spi.\n'
        'Found Generic flash chip "unknown SPI chip (RDID)" (0 kB, SPI) on x.'
    )
    assert chips[0].vendor == "Macronix"
    assert chips[0].size == 8 * 1024 * 1024
    assert chips[1].name == "unknown SPI chip (RDID)"


def test_missing_flashrom(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ToolNotFoundError, match="flashrom"):
        Flashrom()


def test_detect(flash: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fr = Flashrom("ch341a_spi")
    chips = fr.detect()
    assert chips[0].name == "W25Q128.V"
    assert chips[0].size == 16 * 1024 * 1024
    monkeypatch.setenv("FAKE_FLASH_MODE", "multi")
    assert len(fr.detect()) == 2
    monkeypatch.setenv("FAKE_FLASH_MODE", "none")
    with pytest.raises(FlashromError, match="no flash chip"):
        fr.detect()
    monkeypatch.setenv("FAKE_FLASH_MODE", "fail")
    with pytest.raises(FlashromError, match="failed"):
        fr.detect()


def test_read_verified(flash: Path, tmp_path: Path) -> None:
    out = tmp_path / "dump.bin"
    fr = Flashrom("ch341a_spi", chip="W25Q128.V", extra_args=["--noverify-all"])
    assert fr.read(out) == IMAGE == out.read_bytes()
    log = (tmp_path / "log.txt").read_text().splitlines()
    assert len([line for line in log if "-r" in line]) == 2
    assert "-c W25Q128.V" in log[0]
    assert "--noverify-all" in log[0]


def test_read_retries_on_mismatch(flash: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_FLASH_MODE", "flaky")
    assert Flashrom().read() == IMAGE
    monkeypatch.setenv("FAKE_FLASH_MODE", "always_flaky")
    with pytest.raises(FlashromError, match="did not match"):
        Flashrom().read(tries=2)


def test_read_without_verify(flash: Path, tmp_path: Path) -> None:
    assert Flashrom().read(verify=False) == IMAGE
    assert len((tmp_path / "log.txt").read_text().splitlines()) == 1


def test_write_and_erase_require_force(flash: Path, tmp_path: Path) -> None:
    new = tmp_path / "new.bin"
    new.write_bytes(b"\x00" * len(IMAGE))
    fr = Flashrom()
    with pytest.raises(SafetyError):
        fr.write(new)
    with pytest.raises(SafetyError):
        fr.erase()
    assert flash.read_bytes() == IMAGE
    with pytest.raises(FileNotFoundError):
        fr.write(tmp_path / "nope.bin", force=True)
    fr.write(new, force=True)
    assert flash.read_bytes() == new.read_bytes()
    assert fr.verify(new) is True
    fr.write(new, force=True, verify=False)
    assert "-n" in (tmp_path / "log.txt").read_text()
    fr.erase(force=True)
    assert flash.read_bytes() == b"\xff" * len(IMAGE)
    assert fr.verify(new) is False


def test_timeout(flash: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from .fake_tools import install_script

    install_script(tmp_path / "slow", "flashrom", "import time; time.sleep(5)")
    prepend_path(monkeypatch, tmp_path / "slow")
    with pytest.raises(FlashromError, match="timed out"):
        Flashrom(timeout=0.5).detect()
