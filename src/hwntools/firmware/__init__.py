"""Firmware helpers: entropy, signature scanning, carving and unpacking.

Example::

    from hwntools.firmware import find_signatures, carve, unpack
    blob = open("flash.bin", "rb").read()
    for m in find_signatures(blob):
        print(hex(m.offset), m.description)
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..exceptions import HwnError, ToolNotFoundError
from ..log import log
from .analysis import (
    SIGNATURES,
    EntropyBlock,
    Signature,
    SignatureMatch,
    entropy,
    entropy_map,
    find_signatures,
    shannon_entropy,
)

__all__ = [
    "SIGNATURES",
    "EntropyBlock",
    "Signature",
    "SignatureMatch",
    "carve",
    "entropy",
    "entropy_map",
    "entropy_plot",
    "find_signatures",
    "shannon_entropy",
    "unpack",
]

_BARS = " ▁▂▃▄▅▆▇█"


def entropy_plot(data: bytes, block_size: int = 4096, width: int = 64) -> str:
    """Return a compact text sparkline of the entropy map (one char per bucket)."""
    values = entropy(data, block_size)
    if not values:
        return ""
    per = max(1, -(-len(values) // width))
    buckets = [max(values[i : i + per]) for i in range(0, len(values), per)]
    return "".join(_BARS[min(8, int(v / 8 * 8 + 0.5))] for v in buckets)


def carve(
    data: bytes,
    offset: int,
    size: int | None = None,
    out: str | os.PathLike[str] | None = None,
) -> bytes:
    """Return ``data[offset:offset+size]`` (to the end if *size* is None); optionally save it."""
    if offset < 0 or offset > len(data):
        raise ValueError(f"offset {offset:#x} outside data of size {len(data):#x}")
    piece = data[offset:] if size is None else data[offset : offset + size]
    if size is not None and len(piece) < size:
        log.warn("carve: only %d of %d bytes available at %#x", len(piece), size, offset)
    if out is not None:
        Path(out).write_bytes(piece)
    return piece


def unpack(
    path: str | os.PathLike[str],
    outdir: str | os.PathLike[str],
    tool: str = "auto",
    timeout: float = 3600.0,
) -> Path:
    """Extract *path* into *outdir* with ``unblob`` (preferred) or ``binwalk -e``.

    Returns the output directory. Raises :class:`ToolNotFoundError` if neither is installed.
    """
    src = Path(path)
    dest = Path(outdir)
    if not src.is_file():
        raise FileNotFoundError(src)
    candidates = ["unblob", "binwalk"] if tool == "auto" else [tool]
    for name in candidates:
        exe = shutil.which(name)
        if exe is None:
            continue
        dest.mkdir(parents=True, exist_ok=True)
        if name == "unblob":
            argv = [exe, "--extract-dir", str(dest), str(src)]
        elif name == "binwalk":
            argv = [exe, "-e", "-C", str(dest), str(src)]
        else:
            raise ValueError(f"unsupported tool {name!r}")
        log.info("Unpacking %s with %s", src, name)
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
        if proc.returncode != 0:
            raise HwnError(
                f"{name} failed ({proc.returncode}): {(proc.stdout + proc.stderr)[-500:]}"
            )
        return dest
    raise ToolNotFoundError(f"none of {', '.join(candidates)} found on PATH")
