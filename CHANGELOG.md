# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-03

### Removed
- `glitch` module (`GlitchSweep`, ChipWhisperer adapter) and the `chipwhisperer` extra. It was only a
  parameter-sweep skeleton untested on real glitch hardware; fault injection is better served
  by hardware-specific tooling for now.

### Changed
- `uart`, `openocd`, `spiflash` and `tools` are marked experimental until validated on real
  hardware.
- Tests for autobaud and process tubes are robust on slow and Windows CI runners.

## [0.1.0] - 2026-12-03

### Added
- `context` (log level, timeouts, arch/endianness, serial defaults) and pwntools-style `log`
  with progress lines.
- Tubes with a common API: `serial` (pyserial, optional extra), `remote` (TCP, optional telnet
  IAC stripping) and `process`.
- `UBoot`: autoboot interrupt, prompt detection, commands, env read/write, `saveenv(force=True)`,
  resumable `md.b` dumps with retries, bootargs injection, `audit_env()` via bootlint.
- `LinuxShell`: prompt classification, login, explicit default-credential check, marker-framed
  commands, file exfiltration (base64/hexdump/od) and upload (base64/printf).
- `uart.autobaud` for live ports and `autobaud_from_capture` via baudhound.
- `OpenOCD` TCL RPC client and `Flashrom` wrapper with double-read verification.
- `firmware`: entropy, signature scanning, carving, multi-backend `unpack()` (native unblob,
  unblob in Docker, binwalk v2/v3, pure-Python fallback with path-traversal and
  decompression-bomb guards) and `analyze()` (fwsift + bootlint).
- `tools`: wrappers for the fwsift, bootlint, baudhound and mcpwarden CLIs.
- `glitch.GlitchSweep` with CSV/JSONL logging and an optional ChipWhisperer adapter.
- `sim`: fake U-Boot and Linux shell devices, in-process or on a pseudo-terminal.
- `util`: packing, `flat`, `hexdump`, `xor`, `cyclic`, CRC helpers.
- `hwn` CLI: `uboot dump|env`, `autobaud`, `hexdump`, `entropy`, `sigs`, `fw unpack|analyze`.
