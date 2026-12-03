"""De Bruijn sequences for finding offsets (``cyclic``/``cyclic_find``)."""

from __future__ import annotations

from collections.abc import Iterator

__all__ = ["cyclic", "cyclic_find"]

_DEFAULT_ALPHABET = b"abcdefghijklmnopqrstuvwxyz"


def _de_bruijn(alphabet: bytes, n: int) -> Iterator[int]:
    k = len(alphabet)
    a = [0] * k * n

    def db(t: int, p: int) -> Iterator[int]:
        if t > n:
            if n % p == 0:
                for j in range(1, p + 1):
                    yield alphabet[a[j]]
        else:
            a[t] = a[t - p]
            yield from db(t + 1, p)
            for j in range(a[t - p] + 1, k):
                a[t] = j
                yield from db(t + 1, t)

    return db(1, 1)


def cyclic(length: int | None = None, alphabet: bytes = _DEFAULT_ALPHABET, n: int = 4) -> bytes:
    """Return a De Bruijn sequence where every *n*-byte window is unique.

    Without *length* the full sequence (``len(alphabet) ** n`` bytes) is returned.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    maximum = len(alphabet) ** n
    if length is None:
        length = maximum
    if length > maximum:
        raise ValueError(f"cyclic: length {length} exceeds the maximum {maximum} for this alphabet")
    out = bytearray()
    for byte in _de_bruijn(alphabet, n):
        if len(out) >= length:
            break
        out.append(byte)
    return bytes(out)


def cyclic_find(
    subseq: bytes | int,
    alphabet: bytes = _DEFAULT_ALPHABET,
    n: int | None = None,
    endian: str = "little",
) -> int:
    """Return the offset of *subseq* in :func:`cyclic` output, or ``-1``.

    An int is converted to 4 bytes using *endian* (as read from a crashed register).
    """
    if isinstance(subseq, int):
        subseq = subseq.to_bytes(4, endian)  # type: ignore[arg-type]
    if n is None:
        n = len(subseq)
    if len(subseq) != n:
        subseq = subseq[:n]
    window = bytearray()
    for pos, byte in enumerate(_de_bruijn(alphabet, n)):
        window.append(byte)
        if len(window) > n:
            del window[0]
        if bytes(window) == subseq:
            return pos - n + 1
    return -1
