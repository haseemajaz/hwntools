"""Halt a target over OpenOCD and read its vector table and internal flash.

Start OpenOCD first, for example:
    openocd -f interface/stlink.cfg -f target/stm32f1x.cfg
"""

from hwntools import OpenOCD, hexdump, log, u32

with OpenOCD("127.0.0.1", 6666) as ocd:
    log.info("%s", ocd.version())
    ocd.halt()
    vectors = ocd.read_memory(0x08000000, 0x40, width=32)
    print(hexdump(vectors, base=0x08000000))
    log.info("initial SP %#x, reset vector %#x", u32(vectors[0:4]), u32(vectors[4:8]))
    ocd.dump(0x08000000, 0x10000, out="internal-flash.bin")
    ocd.resume()
