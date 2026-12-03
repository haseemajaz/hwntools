from __future__ import annotations

import os
import sys
from collections.abc import Iterator

import pytest

from hwntools import context

posix_only = pytest.mark.skipif(
    sys.platform == "win32" or not os.path.exists("/bin/sh"), reason="needs POSIX pty and /bin/sh"
)


@pytest.fixture(autouse=True)
def _reset_context() -> Iterator[None]:
    context.reset()
    context.timeout = 5.0
    yield
    context.reset()
