"""CRC helpers: a generic parametrised CRC plus common presets."""

from __future__ import annotations

import zlib

__all__ = [
    "crc8",
    "crc16",
    "crc16_ccitt",
    "crc16_modbus",
    "crc16_xmodem",
    "crc32",
    "crc32c",
    "crc_generic",
]


def _reflect(value: int, width: int) -> int:
    out = 0
    for _ in range(width):
        out = (out << 1) | (value & 1)
        value >>= 1
    return out


def crc_generic(
    data: bytes,
    width: int,
    poly: int,
    init: int = 0,
    refin: bool = False,
    refout: bool = False,
    xorout: int = 0,
) -> int:
    """Bitwise CRC using the Rocksoft/Williams parameter model (any width 1..64)."""
    if not 1 <= width <= 64:
        raise ValueError("width must be between 1 and 64")
    mask = (1 << width) - 1
    top = 1 << (width - 1)
    crc = init & mask
    for byte in data:
        if refin:
            byte = _reflect(byte, 8)
        if width >= 8:
            crc ^= byte << (width - 8)
            for _ in range(8):
                crc = ((crc << 1) ^ poly) if crc & top else (crc << 1)
                crc &= mask
        else:
            for i in range(7, -1, -1):
                bit = (byte >> i) & 1
                fb = bool(crc & top) ^ bool(bit)
                crc = ((crc << 1) & mask) ^ (poly if fb else 0)
    if refout:
        crc = _reflect(crc, width)
    return (crc ^ xorout) & mask


def crc32(data: bytes, init: int = 0) -> int:
    """Standard CRC-32 (zlib/IEEE 802.3, as used by U-Boot env and uImage headers)."""
    return zlib.crc32(data, init) & 0xFFFFFFFF


def crc32c(data: bytes) -> int:
    """CRC-32C (Castagnoli)."""
    return crc_generic(data, 32, 0x1EDC6F41, 0xFFFFFFFF, True, True, 0xFFFFFFFF)


def crc16(
    data: bytes,
    poly: int = 0x1021,
    init: int = 0xFFFF,
    refin: bool = False,
    refout: bool = False,
    xorout: int = 0,
) -> int:
    """Generic CRC-16. Defaults to CRC-16/CCITT-FALSE."""
    return crc_generic(data, 16, poly, init, refin, refout, xorout)


def crc16_ccitt(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF)."""
    return crc16(data)


def crc16_xmodem(data: bytes) -> int:
    """CRC-16/XMODEM (poly 0x1021, init 0)."""
    return crc16(data, init=0)


def crc16_modbus(data: bytes) -> int:
    """CRC-16/MODBUS (poly 0x8005 reflected, init 0xFFFF)."""
    return crc16(data, poly=0x8005, init=0xFFFF, refin=True, refout=True)


def crc8(
    data: bytes,
    poly: int = 0x07,
    init: int = 0,
    refin: bool = False,
    refout: bool = False,
    xorout: int = 0,
) -> int:
    """Generic CRC-8. Defaults to CRC-8/SMBUS (poly 0x07)."""
    return crc_generic(data, 8, poly, init, refin, refout, xorout)
