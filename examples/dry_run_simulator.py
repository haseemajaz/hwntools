"""Exercise a U-Boot dump script against the built-in simulator over a real pty."""

from hwntools import UBoot, serial
from hwntools.sim import FakeUBoot, PtyBridge

image = bytes(range(256)) * 64

with PtyBridge(FakeUBoot(memory=image, autoboot_delay=3)) as bridge:
    ub = UBoot(serial(bridge.port, 115200))
    ub.interrupt(timeout=5)
    print(ub.printenv())
    data = ub.dump(0x80000000, len(image), chunk=0x800)
    assert data == image
    print("dump OK")
