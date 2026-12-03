"""Log in on a serial console (if needed) and copy files off the device."""

import sys

from hwntools import *

sh = LinuxShell(serial(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0", 115200))
state = sh.detect()
log.info("console state: %s", state)
if state in ("login", "password") and sh.try_default_credentials() is None:
    log.error("no default credentials worked")

print(sh.run("id; uname -a; cat /proc/mtd"))
for path in ("/etc/passwd", "/etc/shadow", "/proc/cmdline"):
    data = sh.read_file(path)
    out = path.strip("/").replace("/", "_")
    with open(out, "wb") as fh:
        fh.write(data)
    log.success("%s -> %s (%d bytes)", path, out, len(data))
