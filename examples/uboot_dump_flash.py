"""Interrupt U-Boot over UART, copy SPI flash to RAM and dump it with md.b.

Usage: python uboot_dump_flash.py /dev/ttyUSB0 [size]
Power-cycle the target right after starting the script.
"""

import sys

from hwntools import *

port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0"
size = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x1000000
load_addr = 0x82000000

io = serial(port, 115200)
ub = UBoot(io)
ub.interrupt(timeout=60)
log.info("U-Boot: %s", ub.version().splitlines()[0])

env = ub.printenv()
log.info("bootcmd = %s", env.get("bootcmd"))

ub.run("sf probe 0")
ub.run(f"sf read {load_addr:#x} 0x0 {size:#x}", timeout=300)
ub.dump(load_addr, size, out="spi.bin")  # rerun after an interruption to resume
log.success("Saved spi.bin")
