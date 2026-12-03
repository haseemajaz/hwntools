from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from hwntools import HwnError, HwnTimeoutError, LinuxShell, serial
from hwntools.linux_shell import CommandResult
from hwntools.sim import FakeLinuxShell, PtyBridge, SimTube

from .conftest import posix_only

pytestmark = posix_only

BLOB = bytes(range(256)) * 40 + b"\x00tail\xff"  # 10245 bytes, all byte values


def restricted_path(tmp_path: Path, drop: set[str]) -> str:
    """A PATH directory with common tools symlinked, except those in *drop*."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("sh", "dd", "cat", "wc", "base64", "hexdump", "od", "md5sum", "chmod", "tr"):
        if tool in drop:
            continue
        real = shutil.which(tool)
        if real:
            (bindir / tool).symlink_to(real)
    return str(bindir)


@pytest.fixture
def shell(tmp_path: Path) -> Iterator[tuple[FakeLinuxShell, LinuxShell]]:
    (tmp_path / "blob.bin").write_bytes(BLOB)
    dev = FakeLinuxShell(cwd=str(tmp_path))
    sh = LinuxShell(SimTube(dev, timeout=5))
    yield dev, sh
    sh.tube.close()


def test_classify() -> None:
    c = LinuxShell.classify
    assert c(b"\r\ndevice login: ") == "login"
    assert c(b"Password: ") == "password"
    assert c(b"root@dev:~# ") == "root"
    assert c(b"\x1b[1;32muser@dev\x1b[0m:~$ ") == "user"
    assert c(b"booting...") == "unknown"


def test_detect_and_run(shell: tuple[FakeLinuxShell, LinuxShell]) -> None:
    _, sh = shell
    assert sh.detect() == "root"
    res = sh.run("echo hello; echo world")
    assert isinstance(res, CommandResult)
    assert res == "hello\nworld\n"
    assert res.status == 0
    bad = sh.run("exit_code_test() { return 3; }; exit_code_test")
    assert bad.status == 3
    with pytest.raises(HwnError, match="status 1"):
        sh.run("false", check=True)


def test_run_timeout(tmp_path: Path) -> None:
    dev = FakeLinuxShell(cwd=str(tmp_path), command_hook=lambda line: "")
    sh = LinuxShell(SimTube(dev, timeout=1))
    with pytest.raises(HwnTimeoutError):
        sh.run("echo never framed", timeout=0.3)


def test_has_and_file_size(shell: tuple[FakeLinuxShell, LinuxShell]) -> None:
    dev, sh = shell
    assert sh.has("sh") is True
    assert sh.has("definitely-not-a-tool") is False
    n = len(dev.commands)
    sh.has("sh")
    assert len(dev.commands) == n  # cached
    assert sh.file_size("blob.bin") == len(BLOB)
    with pytest.raises(HwnError, match="cannot read"):
        sh.file_size("/nonexistent/file")


@pytest.mark.parametrize("method", ["base64", "hexdump", "od"])
def test_read_file_methods_chunked(shell: tuple[FakeLinuxShell, LinuxShell], method: str) -> None:
    _, sh = shell
    if method != "od" and not shutil.which(method):
        pytest.skip(f"{method} not installed")
    data = sh.read_file("blob.bin", method=method, chunk=4096)  # type: ignore[arg-type]
    assert data == BLOB


def test_read_file_small_and_empty(
    shell: tuple[FakeLinuxShell, LinuxShell], tmp_path: Path
) -> None:
    _, sh = shell
    (tmp_path / "small.txt").write_bytes(b"hi\n")
    (tmp_path / "empty").write_bytes(b"")
    assert sh.read_file(str(tmp_path / "small.txt")) == b"hi\n"
    assert sh.read_file(str(tmp_path / "empty")) == b""


def test_read_file_auto_falls_back_without_base64(tmp_path: Path) -> None:
    (tmp_path / "blob.bin").write_bytes(BLOB[:3000])
    path = restricted_path(tmp_path, {"base64", "hexdump"})
    dev = FakeLinuxShell(cwd=str(tmp_path), path=path)
    sh = LinuxShell(SimTube(dev, timeout=5))
    assert sh._pick_read_method("auto") == "od"
    assert sh.read_file("blob.bin", chunk=1024) == BLOB[:3000]
    assert any("od -An" in c for c in dev.commands)


def test_read_file_no_tools(tmp_path: Path) -> None:
    path = restricted_path(tmp_path, {"base64", "hexdump", "od"})
    sh = LinuxShell(SimTube(FakeLinuxShell(cwd=str(tmp_path), path=path), timeout=5))
    with pytest.raises(HwnError, match="cannot exfiltrate"):
        sh.read_file("x")


def test_read_file_detects_md5_mismatch(tmp_path: Path) -> None:
    if not shutil.which("md5sum"):
        pytest.skip("md5sum not installed")
    (tmp_path / "f").write_bytes(b"real")

    dev = FakeLinuxShell(cwd=str(tmp_path))
    sh = LinuxShell(SimTube(dev, timeout=5))
    sh._tools["md5sum"] = True
    orig = sh.run

    def fake_run(cmd: str, timeout: float | None = None, check: bool = False) -> CommandResult:
        if cmd.startswith("md5sum"):
            return CommandResult("0" * 32 + "  f\n", 0)
        return orig(cmd, timeout, check)

    sh.run = fake_run  # type: ignore[method-assign]
    with pytest.raises(HwnError, match="md5 mismatch"):
        sh.read_file("f")


@pytest.mark.parametrize("method", ["base64", "printf"])
def test_upload_roundtrip(
    shell: tuple[FakeLinuxShell, LinuxShell], tmp_path: Path, method: str
) -> None:
    _, sh = shell
    payload = bytes(range(256)) * 3 + b"'\"\\%\n"
    dest = tmp_path / "up.bin"
    sh.upload(payload, str(dest), method=method, chunk=200, mode="755")  # type: ignore[arg-type]
    assert dest.read_bytes() == payload
    assert os.access(dest, os.X_OK)


def test_upload_size_mismatch_detected(
    shell: tuple[FakeLinuxShell, LinuxShell], tmp_path: Path
) -> None:
    _, sh = shell
    orig = sh.file_size
    sh.file_size = lambda p: orig(p) + 1  # type: ignore[method-assign]
    with pytest.raises(HwnError, match="size mismatch"):
        sh.upload(b"abc", str(tmp_path / "x"))


def test_login_and_default_credentials(tmp_path: Path) -> None:
    dev = FakeLinuxShell(credentials={"admin": "admin"}, root=False, cwd=str(tmp_path))
    sh = LinuxShell(SimTube(dev, timeout=3))
    assert sh.detect() in ("login", "password")
    creds = [("root", ""), ("root", "root"), ("admin", "admin")]
    assert sh.try_default_credentials(creds) == ("admin", "admin")
    assert dev.login_attempts[-1] == ("admin", "admin")
    assert ("root", "root") in dev.login_attempts
    assert sh.run("echo in").strip() == "in"
    assert sh.login("whatever", "x") is True  # already logged in


def test_default_credentials_none_work(tmp_path: Path) -> None:
    dev = FakeLinuxShell(credentials={"root": "s3cret-unguessable"}, cwd=str(tmp_path))
    sh = LinuxShell(SimTube(dev, timeout=3))
    assert sh.try_default_credentials([("root", "root"), ("admin", "admin")]) is None
    assert len(dev.login_attempts) == 2


def test_run_many_and_boot_log(tmp_path: Path) -> None:
    dev = FakeLinuxShell(cwd=str(tmp_path), boot_log="[    1.0] kernel\nBusyBox v1.36\n")
    sh = LinuxShell(SimTube(dev, timeout=3))
    assert [r.strip() for r in sh.run_many(["echo a", "echo b"])] == ["a", "b"]


def test_linux_shell_over_pty(tmp_path: Path) -> None:
    (tmp_path / "blob.bin").write_bytes(BLOB)
    with PtyBridge(FakeLinuxShell(cwd=str(tmp_path))) as bridge:
        io = serial(bridge.port, timeout=5)
        sh = LinuxShell(io)
        assert sh.detect() == "root"
        assert sh.read_file("blob.bin") == BLOB
        io.close()
